"""Post-route checks for plated via drills and edge gaps on shared layers (mm)."""
from collections import defaultdict
import math
from place import k, xy


def point_distance(p, a, b):
    x, y = b[0]-a[0], b[1]-a[1]
    length2 = x*x+y*y
    if not length2:
        return math.dist(p, a)
    t = min(1, max(0, ((p[0]-a[0])*x+(p[1]-a[1])*y)/length2))
    return math.hypot(p[0]-a[0]-t*x, p[1]-a[1]-t*y)


def segment_gap(first, second):
    def side(p, a, b):
        return (b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0])
    a, b, r = first
    c, d, s = second
    if side(a,c,d)*side(b,c,d) < 0 and side(c,a,b)*side(d,a,b) < 0:
        return -r-s
    return min(point_distance(a,c,d), point_distance(b,c,d),
               point_distance(c,a,b), point_distance(d,a,b))-r-s


def audit(board, cfg):
    out = {'drills': [], 'gaps': [], 'errors': []}
    pairs = cfg.get('separation', [])
    if not cfg.get('no_smd_drill') and not pairs:
        return out
    pads = [(f.GetReference()+'.'+p.GetNumber(), p, p.GetBoundingBox())
            for f in board.GetFootprints() for p in f.Pads()
            if p.GetAttribute() == k.PAD_ATTRIB_SMD] if cfg.get('no_smd_drill') else []
    layers = list(board.GetEnabledLayers().CuStack())
    traces = defaultdict(lambda: defaultdict(list))
    watched = {n for rule in pairs for n in rule['a'] + rule['b']}
    for t in board.GetTracks():
        via = t.GetClass() == 'PCB_VIA'
        if via and pads:
            pos = t.GetPosition()
            radius = (t.GetDrillValue()+1)//2
            for name, p, rect in pads:
                if not (rect.GetX()-radius <= pos.x <= rect.GetRight()+radius and
                        rect.GetY()-radius <= pos.y <= rect.GetBottom()+radius):
                    continue
                if any(t.IsOnLayer(l) and p.IsOnLayer(l) for l in layers) and p.HitTest(pos,radius):
                    out['drills'].append(dict(pad=name, net=t.GetNetname(), xy=xy(t),
                                              center=p.HitTest(pos)))
        n = t.GetNetname()
        if n not in watched:
            continue
        if not via and t.GetClass() != 'PCB_TRACK':
            raise ValueError(f'{n}: unsupported copper shape {t.GetClass()}')
        for layer in layers:
            if t.IsOnLayer(layer):
                width = t.GetWidth(layer) if via else t.GetWidth()
                traces[n][layer].append((xy(t),k.ToMM(t.GetEnd()),k.ToMM(width)/2))
    if out['drills']:
        out['errors'].append(f"Сверление в SMD · площадок {len(out['drills'])}")
    for rule in pairs:
        limit = rule['mm']
        if not math.isfinite(limit) or limit <= 0:
            raise ValueError('Expected positive separation in mm')
        for n in rule['a']+rule['b']:
            if not board.FindNet(n):
                raise ValueError('Unknown net '+n)
        for n in rule['a']:
            for other in rule['b']:
                nearest = min(((segment_gap(a,b),layer,a,b)
                               for layer in traces[n].keys() & traces[other].keys()
                               for a in traces[n][layer] for b in traces[other][layer]), default=None)
                if nearest is None:
                    continue
                gap, layer, a, b = nearest
                out['gaps'].append(dict(nets=[n,other],layer=board.GetLayerName(layer),
                                        mm=round(gap,6),limit=limit,segments=[a,b]))
                if gap < limit-1e-6:
                    out['errors'].append(f'{n} ↔ {other} · {gap:.3f} < {limit:.3f} мм')
    return out


def kicad_rules(cfg):
    """Return a stand-alone .kicad_dru for a new project. Preserve unrelated rules separately."""
    import re
    def group(obj, names):
        if not names or any(not re.fullmatch(r'[-+./_a-zA-Z0-9]+', n) for n in names):
            raise ValueError("Expected literal KiCad net names")
        allowed = " || ".join(f"{obj}.NetName == '{n}'" for n in names)
        return f"(({obj}.Type == 'Track' || {obj}.Type == 'Via') && ({allowed}))"
    rules = ['(version 1)']
    for i, rule in enumerate(sorted(cfg.get('separation', []), key=lambda r:r['mm']),1):
        gap = float(rule['mm'])
        if not math.isfinite(gap) or gap <= 0:
            raise ValueError("Expected positive separation in mm")
        a, b = group('A', rule['a']), group('B', rule['b'])
        rules.append(f'(rule "PCB Assist {i}"\n  (condition "{a} && {b}")\n'
                     f'  (constraint clearance (min {gap}mm)))')
    if 'inner_hole_mm' in cfg:
        gap = float(cfg['inner_hole_mm'])
        if not math.isfinite(gap) or gap <= 0:
            raise ValueError('Expected positive hole clearance in mm')
        rules.append(f'(rule "Inner holes" (layer inner) (constraint hole_clearance (min {gap}mm)))')
    return '\n'.join(rules)+'\n'
