"""Work out new places for parts on copies of a two-layer board and prove that nothing else has changed."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import groupby
import math
import re
import subprocess
import uuid

import class_widths
import desktop_runtime
import drc_key
import grid2
import sides
from assist import snapshot
from board_outline import Outline
from decouple import ground, supply
from movable import PORTS, SMALL, extent, prefix, quartz, side
from place import box, envelope, k
from project_paths import NATIVE
from replace_words import say

SEEDS = (1, 2, 3, 4)
MOVES = 2_000_000    # of the optimiser. About 7 s for 200 parts
PER_PART = 16_000    # more parts need more moves
MARGIN = .5          # mm: size of a map cell and free space along the outline
BODY = .25           # mm around a part without a courtyard
LINE = .05           # mm: how exactly parts of a row stand in line
REACH = 15           # mm: a supply capacitor this near to a chip belongs to it
PULL = 1.5           # price of a mm between a supply capacitor and its pin
CLOCK = 3            # price of a mm of a net at a crystal. 1 is an ordinary net
BEAT = 4             # price of a mm between a crystal and its pin
LONGER = 2           # mm that a tie may grow before every further one gets very dear
CROWD = 150          # a net with more pads is everywhere, so the places hardly change its length, and measuring it takes long
LAYERS = (k.F_Cu, k.B_Cu, k.F_Mask, k.B_Mask)

ROUNDING = 20        # nm
SIDES = (*LAYERS, k.F_Paste, k.B_Paste)  # of a pad on a two-layer board. The full set also names layers that the board does not have


def mm(value):
    return value/1e6


def rect(item):
    b = item.GetBoundingBox()
    return [mm(v) for v in (b.GetX(), b.GetY(), b.GetRight(), b.GetBottom())]


def joined(a, b):
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def spread(b, by):
    return [b[0]-by, b[1]-by, b[2]+by, b[3]+by]


def ordered(board):
    """The footprints in an order that depends on nothing but the parts. A file without IDs gets random ones, and KiCad sorts by them."""
    return sorted(board.GetFootprints(), key=lambda fp: (fp.GetReference(), *fp.GetPosition(), fp.GetOrientationDegrees(), fp.GetLayer(),
                                                         str(fp.GetFPID().GetUniStringLibId()), fp.GetValue(), fp.m_Uuid.AsString()))


def clearance(pad, gap=0):
    return max([gap, *(pad.GetOwnClearance(layer) for layer in (k.F_Cu, k.B_Cu) if pad.IsOnLayer(layer))])


def body(fp, web, gap, share):
    """What no other part may cover: courtyard, drawn body and pads with the clearance and the mask web that they need.

    KiCad wants the larger clearance of two pads. `gap` is the least one of the board, and half of it comes from the other part.
    """
    area = extent(fp, share)
    if other := yard(fp, not fp.IsFlipped()):
        area = joined(area, other)
    if not fp.GetCourtyard(k.B_CrtYd if fp.IsFlipped() else k.F_CrtYd).OutlineCount():
        area = spread(area, BODY)
    for p in fp.Pads():
        own = clearance(p, gap)
        mask = max(p.GetSolderMaskExpansion(layer) for layer in (k.F_Mask, k.B_Mask))
        area = joined(area, spread(box(p), mm(max(own-gap/2, (2*mask+web)/2))))
    for item in fp.GraphicalItems():
        if item.GetLayer() in LAYERS:
            area = joined(area, rect(item))
    return area


def yard(fp, back):
    """The box of the courtyard on one side, None without one."""
    shape = fp.GetCourtyard(k.B_CrtYd if back else k.F_CrtYd)
    if shape.OutlineCount():
        b = shape.BBox()
        return [mm(v) for v in (b.GetX(), b.GetY(), b.GetRight(), b.GetBottom())]


def distinct(pcb):
    """Give objects that share an ID, as copied footprints of KiCad 5 do, IDs of their own. KiCad names errors by them."""
    seen = set()

    def fresh(found):
        old = found[2]
        new = old if old not in seen and old != drc_key.EMPTY else str(uuid.uuid5(uuid.NAMESPACE_OID, f'{old} {len(seen)}'))
        seen.add(new)
        return f'{found[1]}{new}{found[3]}'
    pcb.write_text(re.sub(r'(\(uuid ")([0-9a-fA-F-]+)("\))', fresh, pcb.read_text(encoding='utf-8')), encoding='utf-8')


def start(src, folder, rules, own):
    """A copy without copper that all variants come from, so its objects keep their IDs. Returns (pcb, what was removed).

    `rules` of the router and `own`, the power_widths of the profile, tell whether the track widths of the board count.
    """
    pcb = snapshot(src, folder)
    board = k.LoadBoard(str(pcb))
    class_widths.remember(board, rules, own)
    sides.remember(board)
    poured = {z.GetNetname() for z in board.Zones() if not z.GetIsRuleArea()}
    vias = [t for t in board.GetTracks() if t.GetClass() == 'PCB_VIA']
    gone = dict(tracks=len(board.GetTracks())-len(vias), vias=len(vias), zone_vias=sum(v.GetNetname() in poured for v in vias),
                teardrops=sum(z.IsTeardropArea() for z in board.Zones()))
    for t in grid2.bare(board, True).GetTracks():  # those that join pins without a net
        gone['vias' if t.GetClass() == 'PCB_VIA' else 'tracks'] -= 1
    for z in board.Zones():
        z.UnFill()
    if not k.SaveBoard(str(pcb), board, True):
        raise OSError(f'Cannot write {pcb}')
    distinct(pcb)
    return pcb, gone


def lines(parts, items):
    """Rows of three or more equal parts with one pitch, by index."""
    def look(i):
        fp = parts[i]
        return str(fp.GetFPID().GetLibItemName()), fp.IsFlipped(), round(fp.GetOrientationDegrees() % 180, 2)
    found = []
    for _, same in groupby(sorted(items, key=lambda i: (look(i), i)), look):
        same = list(same)
        for axis in (0, 1):
            at = {i: (mm(parts[i].GetPosition()[axis]), mm(parts[i].GetPosition()[1-axis])) for i in same}
            for i in same:
                area = envelope(parts[i])
                size = max(area[2]-area[0], area[3]-area[1])
                for j in same:
                    step = at[j][1]-at[i][1]
                    if i == j or abs(at[i][0]-at[j][0]) > LINE or not 0 < step <= 2.2*size:
                        continue
                    row = [i, j]
                    while following := [n for n in same if n not in row and abs(at[n][0]-at[i][0]) < LINE
                                        and abs(at[n][1]-at[row[-1]][1]-step) < LINE]:
                        row.append(following[0])
                    if len(row) > 2:
                        found.append(row)
    return found


def bodies(parts, loose, keys):
    """Parts that travel as one: groups, then the longest rows of what is left. `keys` names the group of each part or is None."""
    groups = {}
    for i in loose:
        if keys[i] is not None:
            groups.setdefault(keys[i], []).append(i)
    used, result = set(), []
    rows = lines(parts, [i for i in loose if keys[i] is None])
    for group in [*groups.values(), *sorted(rows, key=lambda row: -len(row))]:
        if len(group) > 1 and not used.intersection(group):
            used.update(group)
            result.append(group)
    return result


def ties(parts, pins, power):
    """{part: (owner, pad of the owner, own pad, price of a mm, free length)}. A supply capacitor belongs to the nearest supply pin of a chip.

    A chip without a capacitor of its own belongs to the nearest one of a neighbour, a crystal to the pin it drives. `pins` is {net: [(chip, pad, place)]}.
    """
    found, caps = {}, {}
    for i, fp in enumerate(parts):
        pads = list(fp.Pads())
        names = {p.GetNetname() for p in pads}-{''}
        if prefix(fp.GetReference()) == 'C' and len(pads) == 2 and names and all(map(power, names)):
            near = [(math.dist(p.GetPosition(), place)/1e6, one, pin, j) for j, p in enumerate(pads) for one, pin, place in pins.get(p.GetNetname(), [])]
            for j, p in enumerate(pads):
                caps.setdefault(p.GetNetname(), []).append((i, j, p.GetPosition()))
            if near and min(near)[0] < REACH:
                far, one, pin, j = min(near)
                found[i] = one, pin, j, PULL, far+LONGER
    served = {(owner, parts[i].Pads()[j].GetNetname()) for i, (owner, _, j, *_) in found.items()}
    lone = {}
    for net, places in pins.items():
        for one, pin, place in places:
            if (one, net) not in served:
                lone.setdefault(one, []).extend((math.dist(place, at)/1e6, cap, j, pin) for cap, j, at in caps.get(net, []))
    for one, near in lone.items():
        if near and min(near)[0] < REACH:
            far, cap, j, pin = min(near)
            found[one] = cap, j, pin, PULL, far+LONGER
    chips = [i for i, fp in enumerate(parts) if chip(fp)]
    for i, fp in enumerate(parts):
        if quartz(fp):
            near = [(math.dist(p.GetPosition(), q.GetPosition())/1e6, other, pin, j) for j, p in enumerate(fp.Pads()) if p.GetNetname() and not power(p.GetNetname())
                    for other in chips for pin, q in enumerate(parts[other].Pads()) if q.GetNetname() == p.GetNetname()]
            if near and min(near)[0] < REACH:
                far, other, pin, j = min(near)
                found[i] = other, pin, j, BEAT, far+LONGER
    # The load capacitors belong to their crystal.
    beats = [(p.GetNetname(), i, j, p.GetPosition()) for i, fp in enumerate(parts) if quartz(fp) for j, p in enumerate(fp.Pads())
             if p.GetNetname() and not power(p.GetNetname())]
    for i, fp in enumerate(parts):
        if prefix(fp.GetReference()) == 'C' and i not in found:
            near = [(math.dist(p.GetPosition(), at)/1e6, other, pin, j) for j, p in enumerate(fp.Pads()) for net, other, pin, at in beats if net == p.GetNetname()]
            if near and min(near)[0] < REACH:
                far, other, pin, j = min(near)
                found[i] = other, pin, j, PULL, far+LONGER
    return found


def chip(fp):
    """Whether supply capacitors and crystals can belong to this part. A regulator or a power inductor is one as well."""
    count, name = len(list(fp.Pads())), prefix(fp.GetReference())
    return name not in PORTS and not quartz(fp) and (count >= 5 or count >= 3 and name in ('U', 'IC', 'VR', 'REG') or count == 2 and name == 'L')


def describe(board, held, groups):
    """The input of native/anneal.cpp. `held` tells for each of ordered() whether it stays, `groups` its group or None."""
    outline = Outline(board).require()
    x0, y0, x1, y1 = outline.bounds
    width, height = x1-x0, y1-y0
    settings = board.GetDesignSettings()
    parts = ordered(board)
    gap = min((clearance(p) for fp in parts for p in fp.Pads() if p.GetNetname()), default=0)
    areas = [z for z in board.Zones() if not z.GetIsRuleArea() and abs(z.Outline().Area())/1e12 > SMALL*width*height]
    poured = {z.GetNetname() for z in areas}

    def last(net):
        return net.split('/')[-1]

    def power(net):
        return net in poured or ground(last(net)) or last(net).startswith('+') or supply(last(net))
    pins = {}
    for i, fp in enumerate(parts):
        if chip(fp):
            for j, p in enumerate(fp.Pads()):
                if (net := p.GetNetname()) and power(net) and not ground(last(net)):
                    pins.setdefault(net, []).append((i, j, p.GetPosition()))
    owners = ties(parts, pins, power)
    nets, rows = {}, []
    for i, fp in enumerate(parts):
        pads = list(fp.Pads())
        at = fp.GetPosition()
        x, y = mm(at.x), mm(at.y)
        if pads or fp.GetCourtyard(k.B_CrtYd if fp.IsFlipped() else k.F_CrtYd).OutlineCount():
            b = body(fp, settings.m_SolderMaskMinWidth, max(gap, settings.m_MinClearance), width*height)
            b = [b[0]-x, b[1]-y, b[2]-x, b[3]-y]
            layer = 3 if yard(fp, not fp.IsFlipped()) else side(fp) if pads else 2 if fp.IsFlipped() else 1
        else:
            b, layer = [0, 0, 0, 0], 0  # a logo or a mark
        rows.append(f'P {i} {int(held[i])} {int(len(pads) >= 6)} {layer} {x-x0:.6f} {y-y0:.6f} '+' '.join(f'{v:.4f}' for v in b) +
                    ' {} {} {} {} {:.3f}'.format(*owners.get(i, (-1, -1, -1, 0, 0)))+f' {len(pads)}')
        for p in pads:
            net = p.GetNetname()
            rows.append(f'{nets.setdefault(net, len(nets)) if net else -1} {mm(p.GetPosition().x)-x:.6f} {mm(p.GetPosition().y)-y:.6f}')
    clocks = {p.GetNetname() for fp in parts if quartz(fp) for p in fp.Pads()}
    many = Counter(p.GetNetname() for fp in parts for p in fp.Pads())
    weights = [0 if net in poured or many[net] > CROWD else .5 if power(net) else CLOCK if net in clocks else 1 for net in nets]
    return '\n'.join([f'{width:.3f} {height:.3f} {len(parts)} {len(nets)}', ' '.join(map(str, weights)), *rows,
                      *forbidden(board, outline, parts), *('G '+' '.join(map(str, group)) for group in
                      bodies(parts, [i for i in range(len(parts)) if not held[i]], groups))])+'\n'


def forbidden(board, outline, parts):
    """The map of places for no part: past the outline, in areas that forbid parts, on kept tracks, text and drawings in copper or mask."""
    x0, y0, x1, y1 = outline.bounds
    columns, rows = math.ceil((x1-x0)/MARGIN), math.ceil((y1-y0)/MARGIN)
    material = outline.inset(MARGIN)
    areas = [z.Outline() for z in [*board.Zones(), *(z for fp in parts for z in fp.Zones())]
             if z.GetIsRuleArea() and (z.GetDoNotAllowFootprints() or z.GetDoNotAllowPads())]
    for t in board.GetTracks():  # only those that join pins without a net are left
        shape = k.SHAPE_POLY_SET()
        t.TransformShapeToPolygon(shape, t.GetLayer(), k.FromMM(MARGIN/2), 5000, k.ERROR_OUTSIDE)
        areas.append(shape)
    marks = [rect(item) for item in [*board.GetDrawings(), *(item for fp in parts if not list(fp.Pads()) for item in fp.GraphicalItems())]
             if item.GetLayer() in LAYERS]
    marks = [spread(m, .25) for m in marks if (m[2]-m[0])*(m[3]-m[1]) < SMALL*(x1-x0)*(y1-y0)]
    yield f'{columns} {rows}'
    for j in range(rows):
        y = y0+(j+.5)*MARGIN
        near = [m for m in marks if m[1] < y < m[3]]
        line = []
        for i in range(columns):
            x = x0+(i+.5)*MARGIN
            point = k.VECTOR2I_MM(x, y)
            free = material.Contains(point) and not any(m[0] < x < m[2] for m in near) and not any(a.Contains(point) for a in areas)
            line.append('0' if free else '1')
        yield ''.join(line)


STATE = re.compile(r'length (\S+) crowd (\S+) .* overlap (\S+) .* moved (\d+) cost (\S+)')


def search(text, loose, folder, seeds=SEEDS, moves=None):
    """One result per seed: [dict(seed, places, overlap, cost, length, moved)], the cheapest first, and the start as a dict."""
    binary = desktop_runtime.program(NATIVE/'anneal.cpp', folder/'anneal')
    (folder/'anneal.txt').write_text(text)

    def run(seed):
        done = subprocess.run([str(binary), f'seed={seed}', f'moves={moves or max(MOVES, PER_PART*loose)}'], input=text, text=True, capture_output=True)
        if done.returncode:
            raise ValueError(f'The placement program failed: {done.stderr.strip()[-300:]}')
        (folder/f'anneal-{seed}.log').write_text(done.stderr)
        states = [dict(zip(('length', 'crowd', 'overlap', 'moved', 'cost'), map(float, m.groups()))) for m in STATE.finditer(done.stderr)]
        places = [(int(i), float(x), float(y), int(turn)) for i, x, y, turn in map(str.split, done.stdout.splitlines())]
        if len(places) != loose or len(states) < 2:
            raise ValueError('The placement program gave an incomplete answer')
        return states[0], dict(states[-1], seed=seed, places=places)
    with ThreadPoolExecutor(min(len(seeds), desktop_runtime.cpu_count())) as pool:
        found = list(pool.map(run, seeds))
    return sorted((row for _, row in found), key=lambda row: (row['overlap'] > 0, row['cost'], row['seed'])), found[0][0]


def looks(fp):
    """What a part is, where it stands, and its pads as [(what the pad is, place relative to the part in nm)]."""
    x, y = fp.GetPosition()
    turn = math.radians(fp.GetOrientationDegrees())
    pads = [((p.GetNumber(), p.GetNetname(), *p.GetSize(), *p.GetDrillSize(), p.GetShape(), p.GetAttribute(), sum(p.IsOnLayer(layer) << n for n, layer in enumerate(SIDES))),
             ((p.GetPosition().x-x)*math.cos(turn)-(p.GetPosition().y-y)*math.sin(turn), (p.GetPosition().x-x)*math.sin(turn)+(p.GetPosition().y-y)*math.cos(turn)))
            for p in fp.Pads()]
    return ((fp.GetReference(), fp.GetValue(), str(fp.GetFPID().GetUniStringLibId()), fp.GetLayer(), fp.IsLocked()),
            (x, y, round(fp.GetOrientationDegrees() % 360, 4)), pads)


def alike(a, b):
    """Whether two parts have the same pads. Turning and saving round their places by a few nm, so each pad looks for the nearest one."""
    left = {}
    for what, at in b:
        left.setdefault(what, []).append(at)
    for what, at in a:
        places = left.get(what)
        if not places:
            return False
        near = min(range(len(places)), key=lambda i: math.dist(at, places[i]))
        if math.dist(at, places.pop(near)) > ROUNDING:
            return False
    return not any(left.values())


def differs(old, new, free=()):
    """The first difference between two boards besides tracks, vias, teardrops and fills, or ''. Parts in `free` (IDs of `old`) may stand elsewhere."""
    before, after = ({fp.m_Uuid.AsString(): fp for fp in board.GetFootprints()} for board in (old, new))
    if len(before) != len(old.GetFootprints()) or before.keys() != after.keys():
        # The user's own file may lack IDs or repeat them. Then the parts are matched by what they are and where they stand.
        before, after = (dict(enumerate(ordered(board))) for board in (old, new))
        if len(before) != len(after):
            return 'the number of parts'
        free = ()
    for key, fp in before.items():
        (what, at, pads), (other, there, others) = looks(fp), looks(after[key])
        if what != other or at != there and key not in free or not alike(pads, others):
            return f'part {fp.GetReference()}'

    def drawn(board):
        # As sets: KiCad drops the second of two equal drawings. The size of a text may depend on the name of the folder.
        return {((item.GetClass(), item.GetLayer(), item.GetText()), tuple(map(mm, item.GetPosition()))) if hasattr(item, 'GetText') else
                ((item.GetClass(), item.GetLayer()), tuple(rect(item))) for item in board.GetDrawings()}

    def missing(a, b):
        # Saving rounds the ends of arcs.
        return any(not any(what == other and math.dist(at, there) < .001 for other, there in b) for what, at in a-b)

    def poured(board):
        return sorted((z.GetNetname(), z.GetIsRuleArea(), z.GetLayerSet().FmtHex(), z.GetNumCorners(), *rect(z)) for z in board.Zones() if not z.IsTeardropArea())
    a, b = drawn(old), drawn(new)
    return 'the drawings' if missing(a, b) or missing(b, a) else 'the zones' if poured(old) != poured(new) else ''


def put(pcb, held, places, folder):
    """A copy of the start board with new places. Raises when anything but the places of released parts differs."""
    folder.mkdir()
    out = snapshot(pcb, folder)
    board = k.LoadBoard(str(pcb))
    parts = ordered(board)
    x0, y0 = Outline(board).require().bounds[:2]
    old = [fp.GetPosition() for fp in parts]
    wanted = {}
    for i, x, y, turn in places:
        if held[i]:
            raise ValueError(f'{parts[i].GetReference()} stays, yet it got a new place')
        if turn:
            parts[i].SetOrientationDegrees((parts[i].GetOrientationDegrees()+turn) % 360)
        parts[i].SetPosition(k.VECTOR2I(*(old[i][axis]+round((v+zero-mm(old[i][axis]))*1e6) for axis, (v, zero) in enumerate(((x, x0), (y, y0))))))
        wanted[parts[i].m_Uuid.AsString()] = looks(parts[i])[1]
    if not k.SaveBoard(str(out), board, True):
        raise OSError(f'Cannot write {out}')
    saved = k.LoadBoard(str(out))
    if what := differs(k.LoadBoard(str(pcb)), saved, wanted):
        raise ValueError(f'More than the places has changed: {what}')
    if any(looks(fp)[1] != wanted[fp.m_Uuid.AsString()] for fp in saved.GetFootprints() if fp.m_Uuid.AsString() in wanted):
        raise ValueError('The saved board differs from the wanted one')
    return out


def check(pcb, refill=False):
    """The KiCad report of a board. refill: the copper areas of this copy may be older than its tracks or not filled at all."""
    path = pcb.with_name('bare.json')
    drc_key.run(['kicad-cli', 'pcb', 'drc', *(['--refill-zones', '--save-board'] if refill else []),
                 '--severity-all', '--all-track-errors', '--format', 'json', '-o', path, pcb],
                timeout=900, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return drc_key.load(path)


def matters(violation):
    """Labels are easy to move by hand, and spokes depend on the tracks to come."""
    return violation['severity'] == 'error' and not violation['type'].startswith(('silk', 'text')) and violation['type'] != 'starved_thermal'


def lacking(violation):
    """How many um a distance is too short, 0 for errors without a distance. The text depends on the language, its numbers do not."""
    if violation['type'] not in ('clearance', 'hole_clearance', 'copper_edge_clearance', 'creepage', 'hole_to_hole'):
        return 0
    found = re.findall(r'(-?\d+(?:[.,]\d+)?) (?:mm|мм)', violation.get('description', ''))[-2:]
    return round(1000*(float(found[0].replace(',', '.'))-float(found[1].replace(',', '.')))) if len(found) == 2 else 0


def faults(rows):
    """{(type, objects): [how much each error lacks]}. A position would not do: the parts have moved."""
    found = {}
    for v in rows:
        found.setdefault((v['type'], *sorted(i.get('uuid', '') for i in drc_key.items(v))), []).append(lacking(v))
    return {key: sorted(gaps, reverse=True) for key, gaps in found.items()}


def worse(after, before):
    """{type: count} of errors that are new or lack more than before. Both as faults() gives them."""
    count = Counter()
    for key, gaps in after.items():
        old = before.get(key, [])
        if n := len(gaps)-len(old) if len(gaps) > len(old) else sum(new > was+1 for new, was in zip(gaps, old)):
            count[key[0]] += n
    return dict(count)


def full(report):
    """The reason why the errors of a board cannot be compared, or ''. KiCad stops listing a type after some 200 of them."""
    cut = sorted(name for name in drc_key.cut_errors(report) if name not in ('unconnected_items', 'starved_thermal') and not name.startswith(('silk', 'text')))
    return say('cut', types=', '.join(cut)) if cut else ''


def made(after, before):
    """{type: count} of the errors that came with the new places."""
    return worse(*(faults(v for v in report['violations'] if matters(v)) for report in (after, before)))
