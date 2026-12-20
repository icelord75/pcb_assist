"""Pin-based placement on a rectangular grid. Coordinates in KiCad mm."""
import math
import json
import os
import heapq
import pcbnew as k
from escape_check import checked
from board_outline import Outline, protected


def xy(item):
    return k.ToMM(item.GetPosition())


def pad(fp, number):
    pins = [p for p in fp.Pads() if p.GetNumber() == str(number)]
    if len(pins) != 1:
        raise ValueError(f"{fp.GetReference()}.{number}: {len(pins)} pads")
    return pins[0]


def box(item):
    if isinstance(item, k.FOOTPRINT):
        layer = k.B_CrtYd if item.IsFlipped() else k.F_CrtYd
        bb = item.GetCourtyard(layer).BBox()
        if not bb.GetWidth():
            bb = item.GetBoundingBox(False)
    else:
        bb = item.GetBoundingBox()
    return [k.ToMM(x) for x in (bb.GetX(), bb.GetY(), bb.GetRight(), bb.GetBottom())]


def overlap(a, b, gap):
    return (a[0] < b[2]+gap and b[0] < a[2]+gap and
            a[1] < b[3]+gap and b[1] < a[3]+gap)


def position(fp, x, y, angle):
    fp.SetOrientationDegrees(angle)
    fp.SetPosition(k.VECTOR2I(k.FromMM(x), k.FromMM(y)))


def rows(area, bounds, target, step, angle, limit):
    """Merge nearest-first columns without storing every legal grid point."""
    x0, y0, x1, y1 = area
    x, y, r, b = bounds
    tx, ty = target
    xs = range(math.ceil((x0-x)/step), math.floor((x1-r)/step)+1)
    ys = sorted(range(math.ceil((y0-y)/step), math.floor((y1-b)/step)+1),
                key=lambda j: abs(j*step-ty))

    def column(u):
        for j in ys:
            v = j*step
            d = math.hypot(u-tx, v-ty)
            if d > limit:
                break
            yield (d,u,v,angle), (u+x,v+y,u+r,v+b)
    return heapq.merge(*(column(i*step) for i in xs if abs(i*step-tx)<=limit))


@checked
def optimize(board, cfg, probe=None):
    """Place only explicitly selected loose SMD footprints. Caller supplies obstacles."""
    fps = {f.GetReference(): f for f in board.GetFootprints()}
    outline = Outline(board)
    pinned = protected(board, cfg, outline) if outline.rings else set()
    from mechanics import orient_ports, obstacles as access_obstacles
    orient_ports(board,cfg,outline,pinned,probe)
    rules = {r:rule for r,rule in cfg['place'].items() if r not in pinned}
    movable = set(rules)
    if movable.intersection(cfg.get('fixed', {})):
        raise ValueError('A fixed part cannot be moved')
    for name in movable:
        if any(p.GetDrillSize().x for p in fps[name].Pads()):
            raise ValueError(f'{name}: not an SMD footprint')
    step, gap = cfg['step'], cfg['gap']
    if step <= 0 or gap < 0:
        raise ValueError('invalid grid or gap')
    report = {}
    for ref, rule in rules.items():
        fp = fps[ref]
        side = rule['side']
        if side not in ('F', 'B') or fp.IsFlipped() != (side == 'B') or fp.IsLocked():
            raise ValueError(f'{ref}: wrong side or locked')
        pin, target, number = rule['pair']
        if target in movable:
            raise ValueError(f'{ref}: target {target} must be placed first')
        src, dst = pad(fp, pin), pad(fps[target], number)
        if not src.GetNetname() or src.GetNetname() != dst.GetNetname():
            raise ValueError(f'{ref}.{pin} and {target}.{number}: different nets')
        if cfg.get('auto_sides'):
            from side_choice import choose
            report[ref]=choose(board,cfg,fp,rule,dst,fps,movable-{ref},outline,probe)
            movable.remove(ref)
            publish_pose(board,fp)
            continue
        tx, ty = xy(dst)
        obstacles = list(cfg.get('keepout', {}).get(side, []))
        obstacles.extend(rect for _,rect in access_obstacles(board,cfg,side,ref))
        obstacles.extend(rule['cable'] for rule in cfg.get('fixed', {}).values()
                         if rule['side']==side and 'cable' in rule)
        for name, other in fps.items():
            if name in movable:
                continue
            if other.IsFlipped() == fp.IsFlipped() and name not in cfg.get('pads_only', []):
                obstacles.append(box(other))
            obstacles.extend(box(p) for p in other.Pads()
                             if p.GetDrillSize().x > 0 or
                             (name in cfg.get('pads_only', []) and
                              p.IsOnLayer(k.F_Cu if side == 'F' else k.B_Cu)))
        x0, y0, x1, y1 = rule['area']
        options = []
        candidates = []
        for angle in rule.get('angles', [0, 90, 180, 270]):
            position(fp, 0, 0, angle)
            x, y, r, b = box(fp)
            dx, dy = xy(src)
            if probe:
                candidates.append(rows(rule['area'], (x,y,r,b), (tx-dx,ty-dy),
                                       step, angle, rule['max_mm']))
                continue
            best = None
            for i in range(math.ceil((x0-x)/step), math.floor((x1-r)/step)+1):
                u = i*step
                for j in range(math.ceil((y0-y)/step), math.floor((y1-b)/step)+1):
                    v = j*step
                    distance = math.hypot(u+dx-tx, v+dy-ty)
                    if best and distance >= best[0]:
                        continue
                    rect = (u+x, v+y, u+r, v+b)
                    if (not any(overlap(rect, ob, gap) for ob in obstacles)
                            and outline.fits(rect, gap)):
                        best = (distance, u, v, angle)
            if best:
                options.append(best)
        if probe:
            pending = movable - {ref}
            for candidate, rect in heapq.merge(*candidates):
                if any(overlap(rect, ob, gap) for ob in obstacles) or not outline.fits(rect, gap):
                    continue
                position(fp, *candidate[1:])
                blocked = probe(pending)
                if not blocked:
                    options.append(candidate)
                    break
                if os.getenv('PCB_ASSIST_EVENTS'):
                    print('@pcb '+json.dumps(dict(event='reject',ref=ref,targets=blocked.split(),
                        pins=[[p.GetNumber(),*xy(p)] for p in fp.Pads()])),flush=True)
                print(f'{ref} {candidate[1:]} escape rejected: {blocked}')
        if not options:
            raise ValueError(f'{ref}: no placement in {rule["area"]}')
        distance, u, v, angle = min(options)
        position(fp, u, v, angle)
        if distance > rule['max_mm']:
            raise ValueError(f'{ref}: {distance:.2f} mm > {rule["max_mm"]}')
        movable.remove(ref)
        report[ref] = {str(a): round(d, 3) for d, _, _, a in options}
        publish_pose(board,fp)
        print(f'{ref} {side} {angle}° ({u},{v}) {distance:.2f} mm')
    return report


def publish_pose(board,fp):
    """Report only accepted coordinates, never a candidate being scored."""
    if os.getenv('PCB_ASSIST_EVENTS')!='1':
        return
    from pad_view import pad_geometry
    items=list(fp.Pads())
    pads=[[p.GetNumber(),p.GetNetname(),*xy(p),*k.ToMM(p.GetSize()),
           p.GetOrientationDegrees(),k.ToMM(p.GetDrillSize().x)] for p in items]
    print('@pcb '+json.dumps(dict(event='part',ref=fp.GetReference(),xy=xy(fp),side='B' if fp.IsFlipped() else 'F',
          angle=fp.GetOrientationDegrees(),box=box(fp),pads=pads,
          shapes=[pad_geometry(p,board) for p in items])),flush=True)
