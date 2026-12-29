"""Pre-routing estimates for DIP placement. No trial data or placed tracks."""
from collections import defaultdict
import math

GROUPS = ('density', 'escape', 'congestion', 'bus_alignment', 'via_estimate')
NAMES = (*GROUPS, *(k+'_delta' for k in GROUPS))
CELL = 5.0


def transitions(start, end, required):
    """Minimum layer switches along a projected segment (F=1, B=2, both=3)."""
    changes, possible = 0, start
    for mask in [*required, end]:
        if possible & mask:
            possible &= mask
        else:
            changes += 1
            possible = mask
    return changes


def alignment(vectors):
    lengths = [math.hypot(*v) for v in vectors]
    unit = [(x/d, y/d) for (x, y), d in zip(vectors, lengths) if d]
    if len(unit) < 2:
        return 0.
    return math.hypot(sum(x for x, y in unit), sum(y for x, y in unit))/len(unit)


def cell(point):
    return tuple(math.floor(a/CELL) for a in point)


def cells(a, b):
    n = max(1, math.ceil(math.dist(a, b)*2/CELL))
    return {cell((a[0]+(b[0]-a[0])*i/n, a[1]+(b[1]-a[1])*i/n)) for i in range(n+1)}


def crossing(a, b, c, d):
    x, y = b[0]-a[0], b[1]-a[1]
    u, v = d[0]-c[0], d[1]-c[1]
    det = x*v-y*u
    if abs(det) < 1e-10:
        return None
    dx, dy = c[0]-a[0], c[1]-a[1]
    t, s = (dx*v-dy*u)/det, (dx*y-dy*x)/det
    return t if 0 < t < 1 and 0 < s < 1 else None


def occupancy(rect, others):
    x, y, u, v = rect
    left, top, right, bottom = x-CELL, y-CELL, u+CELL, v+CELL
    area = (right-left)*(bottom-top)-(u-x)*(v-y)
    return min(1., sum(max(0, min(right, c)-max(left, a)) *
                       max(0, min(bottom, d)-max(top, b))
                       for a, b, c, d in others)/area)


def enrich(board, moves):
    if not moves:
        return []
    from place import box, envelope, k, xy
    from placement_race import bus
    from board_outline import Outline
    from congestion import tree
    from route_placement import moved, pose

    def pads(fp):
        for pad in fp.Pads():
            mask = int(pad.IsOnLayer(k.F_Cu)) + 2*int(pad.IsOnLayer(k.B_Cu))
            if mask or pad.GetDrillSize().x:
                yield pad.GetNetname(), tuple(xy(pad)), mask or 3, box(pad)

    outline = Outline(board).require()
    origin = outline.bounds[:2]
    def local(pt):
        return (pt[0]-origin[0], pt[1]-origin[1])

    parts = list(board.GetFootprints())
    bodies = [(p.GetReference(), envelope(p)) for p in parts]
    static = [(p.GetReference(), list(pads(p))) for p in parts]
    settings = board.GetDesignSettings()
    width = max(.2, k.ToMM(settings.m_TrackMinWidth))
    gap = max(.2, k.ToMM(settings.m_MinClearance))
    clearance = gap + width/2
    pitch = width+gap
    output = [None]*len(moves)
    by_ref = defaultdict(list)
    for i, move in enumerate(moves):
        by_ref[move['ref']].append((i, move))

    for ref, choices in by_ref.items():
        fp = board.FindFootprintByReference(ref)
        if not fp or any(pose(fp) != m['start'] for _, m in choices):
            raise ValueError(f'Unexpected start pose for {ref}')
        others = [rect for name, rect in bodies if name != ref]
        external = defaultdict(dict)
        obstacles = []
        for name, group in static:
            if name == ref:
                continue
            for net, pt, mask, rect in group:
                obstacles.append((mask, rect))
                if net:
                    external[net][pt] = mask
        channels = defaultdict(set)
        for net, pins in external.items():
            for a, b in tree(pins):
                # Prefer the same side as an SMD endpoint, else horizontal on front.
                common = pins[a] & pins[b]
                side = common if common in (1, 2) else (1 if abs(a[0]-b[0]) >= abs(a[1]-b[1]) else 2)
                for key in cells(local(a), local(b)):
                    channels[key].add((net, a, b, side))

        def measure():
            own = list(pads(fp))
            links, buses, exits = [], defaultdict(list), []
            for j, (net, a, mask, rect) in enumerate(own):
                if not net or not external.get(net):
                    continue
                pins = external[net]
                b = min(pins, key=lambda pt: math.dist(a, pt))
                links.append((net, a, b, mask, pins[b]))
                group = bus(net)
                if group:
                    buses[group].append((b[0]-a[0], b[1]-a[1]))
                # Four short escape corridors on each usable side of the pad.
                x, y, u, v = rect
                probes = [(x-1.5, a[1], x, a[1]), (u, a[1], u+1.5, a[1]),
                          (a[0], y-1.5, a[0], y), (a[0], v, a[0], v+1.5)]
                nearby = [(side, r) for side, r in obstacles if r[0] <= u+2+clearance
                          and r[2] >= x-2-clearance and r[1] <= v+2+clearance and r[3] >= y-2-clearance]
                nearby.extend((p[2], p[3]) for i, p in enumerate(own) if i != j)
                for probe in probes:
                    l, t, r, bot = probe
                    usable = mask if outline.fits(probe, clearance) else 0
                    for side, (x1, y1, x2, y2) in nearby:
                        if x1 < r+clearance and x2 > l-clearance and y1 < bot+clearance and y2 > t-clearance:
                            usable &= ~side
                    exits.append(usable.bit_count()/mask.bit_count())

            demand = defaultdict(int)
            vias = 0
            for net, a, b, first, last in links:
                foreign = set()
                for key in cells(local(a), local(b)):
                    foreign.update(channels.get(key, ()))
                    demand[key] += 1
                required = []
                for other, c, d, side in foreign:
                    if other != net:
                        t = crossing(a, b, c, d)
                        if t is not None:
                            required.append((t, 3-side))
                vias += transitions(first, last, [side for _, side in sorted(required)])
            peak = max((count+len(channels.get(key, ())) for key, count in demand.items()), default=0)
            grouped = [v for v in buses.values() if len(v) >= 2]
            return dict(density=occupancy(envelope(fp), others),
                        escape=sum(exits)/max(1, len(exits)),
                        congestion=peak*pitch/(2*CELL),
                        bus_alignment=sum(alignment(v)*len(v) for v in grouped) /
                                      max(1, sum(map(len, grouped))),
                        via_estimate=vias)

        before = measure()
        for i, move in choices:
            with moved(fp, move['target'], move['unlock']):
                after = measure()
            context = {key: round(after[key], 7) for key in GROUPS}
            context.update({key+'_delta': round(after[key]-before[key], 7) for key in GROUPS})
            output[i] = dict(move, context=context)
    return output
