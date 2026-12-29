"""Pin-based placement on a rectangular grid. Coordinates in KiCad mm."""
import math
import re
import json
import os
import heapq
import pcbnew as k
from escape_check import checked
from board_outline import Outline, protected
from references import display_refs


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


def through(fp):
    return any(p.GetDrillSize().x or p.GetDrillSize().y for p in fp.Pads())


def cooled(fp):
    """Whether the only holes of a part are thermal vias inside its own SMD pads, as under a QFN. It is soldered on one side."""
    slabs = [(p.GetNumber(), p.GetNetname(), box(p)) for p in fp.Pads() if p.GetAttribute()==k.PAD_ATTRIB_SMD and p.GetNumber()]
    def inside(p):
        a = box(p)
        return p.GetAttribute()==k.PAD_ATTRIB_PTH and any(
            p.GetNumber()==number and p.GetNetname()==net and b[0]<=a[0]+.01 and b[1]<=a[1]+.01 and a[2]<=b[2]+.01 and a[3]<=b[3]+.01
            for number, net, b in slabs)
    holes = [p for p in fp.Pads() if p.GetDrillSize().x or p.GetDrillSize().y]
    return bool(holes) and all(map(inside, holes))


def reverse_pads(fp):
    """The boxes of the pads of a part that reach the side where it does not stand."""
    layer = k.F_Cu if fp.IsFlipped() else k.B_Cu
    return [box(p) for p in fp.Pads() if p.GetDrillSize().x or p.IsOnLayer(layer)]


def validate_part(fp, allow_tht):
    ref = fp.GetReference()
    if not allow_tht:
        if through(fp) and not cooled(fp):
            raise ValueError(f'{ref}: not an SMD footprint (THT disabled)')
        return
    name = str(fp.GetFPID().GetLibItemName())
    if (not list(fp.Pads()) or re.match(r'^(?:J|JP|P|CN|CON|H|SW|XJ|XS|XP|BUS|USB|BTN|MH|HOLE)(?:[$_]?\d|$)',ref,re.I)
            or re.search('conn|jack|mount|hole|switch|button|pinheader|pinsocket|terminalblock|usb|jumper|socket|standoff',name,re.I)):
        raise ValueError(f'{ref}: place ports, switches and mechanics manually')
    if through(fp) and any(p.GetAttribute()!=k.PAD_ATTRIB_PTH or not p.GetDrillSize().x
                           or not p.GetNumber() for p in fp.Pads()):
        raise ValueError(f'{ref}: mixed, mechanical or unnumbered pads')


def envelope(fp):
    """Conservative union including offset copper and rotated drill slots."""
    boxes = [box(fp)]
    for p in fp.Pads():
        boxes.append(box(p))
        if p.GetDrillSize().x:
            x,y = xy(p)
            radius = max(k.ToMM(p.GetDrillSize()))/2
            boxes.append((x-radius,y-radius,x+radius,y+radius))
    return [fn(v) for fn,v in zip((min,min,max,max),zip(*boxes))]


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
    """Place explicitly selected loose SMD and opt-in THT footprints. Caller supplies obstacles."""
    fps = dict(display_refs(board))
    outline = Outline(board)
    pinned = protected(board, cfg, outline) if outline.rings else set()
    from mechanics import orient_ports, obstacles as access_obstacles
    orient_ports(board,cfg,outline,pinned,probe)
    rules = {r:rule for r,rule in cfg['place'].items() if r not in pinned}
    movable = set(rules)
    if movable.intersection(cfg.get('fixed', {})):
        raise ValueError('A fixed part cannot be moved')
    allow_tht = cfg.get('allow_tht') is True
    if allow_tht:
        outline.require()
        if len(board.GetTracks()) or any(z.GetIsRuleArea() for z in board.Zones()):
            raise ValueError('THT requires an unrouted board without rule areas')
    for name in movable:
        validate_part(fps[name], allow_tht)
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
        drilled = allow_tht and through(fp)
        if cfg.get('auto_sides') and not through(fp):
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
        if drilled:
            reverse = 'F' if side=='B' else 'B'
            obstacles.extend(cfg.get('keepout', {}).get(reverse, []))
            obstacles.extend(rect for _,rect in access_obstacles(board,cfg,reverse,ref))
            obstacles.extend(item['cable'] for item in cfg.get('fixed', {}).values()
                             if item['side']==reverse and 'cable' in item)
        for name, other in fps.items():
            if name in movable:
                continue
            if drilled or (allow_tht and through(other)):
                obstacles.append(envelope(other))
                continue
            if other.IsFlipped() == fp.IsFlipped() and other.GetReference() not in cfg.get('pads_only', []):
                obstacles.append(box(other))
            obstacles.extend(box(p) for p in other.Pads()
                             if p.GetDrillSize().x > 0 or
                             (other.GetReference() in cfg.get('pads_only', []) and
                              p.IsOnLayer(k.F_Cu if side == 'F' else k.B_Cu)))
            if other.IsFlipped() != fp.IsFlipped():
                obstacles.extend(reverse_pads(other))
        behind = []
        if not drilled and through(fp):  # thermal vias of this part come out on the other side
            behind = list(cfg.get('keepout', {}).get('F' if side=='B' else 'B', []))
            for name, other in fps.items():
                if name not in movable and other.IsFlipped() != fp.IsFlipped():
                    behind.extend([box(other)] if name not in cfg.get('pads_only', []) else map(box, other.Pads()))
        x0, y0, x1, y1 = rule['area']
        options = []
        candidates = []
        for angle in rule.get('angles', [0, 90, 180, 270]):
            position(fp, 0, 0, angle)
            x, y, r, b = envelope(fp) if drilled else box(fp)
            dx, dy = xy(src)
            holes = reverse_pads(fp) if behind else []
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
                            and outline.fits(rect, gap)
                            and not any(overlap((u+a, v+c, u+d, v+e), ob, gap) for a, c, d, e in holes for ob in behind)):
                        best = (distance, u, v, angle)
            if best:
                options.append(best)
        if probe:
            pending = movable - {ref}
            for candidate, rect in heapq.merge(*candidates):
                if any(overlap(rect, ob, gap) for ob in obstacles) or not outline.fits(rect, gap):
                    continue
                position(fp, *candidate[1:])
                if behind and any(overlap(rect, ob, gap) for rect in reverse_pads(fp) for ob in behind):
                    continue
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
