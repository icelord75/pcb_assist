"""Wide gaps between groups of nets, as people leave them around mains and isolated circuits. New tracks and new places must keep them.

No file says why a gap is there. But where the copper of all other nets is close to each other, a group of nets that nothing comes near is no accident."""
import json
import math
from pathlib import Path
import shutil
import tempfile

import numpy as np
import pcbnew as k
from replace_words import say

APART = 2.     # mm between groups. Of 133 finished boards 7 have such groups, with 1.5 mm small boards with much room get them too
FAR = 8.       # mm: more is worth no more
KEPT = .8      # of a gap has to be left
MISSING = .1   # of the connections. With more of them open the gaps say nothing yet
LAYERS = k.F_Cu, k.B_Cu
CHUNK = 64
SLACK = .05    # mm that the router may come nearer, a step of its grid
WORN = .1      # mm that several of them may take together before it counts as the doing of the user
WORSE = .02    # mm that a later step may take from a gap that is too small already
MOST = 31      # groups that the router can tell apart
NOTE = '.drawn-gaps.json'  # travels with a copy of the same name, so that a new route cannot wear the gaps off bit by bit
NET, AX, AY, BX, BY, RADIUS, PART = range(7)


def nets(board):
    """{code: name} of the nets that connect something."""
    pads = {}
    for p in board.GetPads():
        pads[p.GetNetCode()] = pads.get(p.GetNetCode(), 0)+1
    names = {code: net.GetNetname() for code, net in board.GetNetInfo().NetsByNetcode().items()}
    return {code: names[code] for code, count in pads.items() if code > 0 and count > 1 and not names[code].startswith('unconnected-')}


def areas_of(board):
    return [z for z in [*board.Zones(), *(z for fp in board.GetFootprints() for z in fp.Zones())] if not z.GetIsRuleArea()]


def copper(board, known, areas=True):
    """For every layer an array of lines: net, both ends, half of the width, and the part of a pad or -1. Areas and pads are their outlines."""
    rows = {layer: [] for layer in LAYERS}

    def outline(layer, code, shape, part=-1):
        for i in range(shape.OutlineCount()):
            for chain in [shape.Outline(i), *(shape.Hole(i, h) for h in range(shape.HoleCount(i)))]:
                points = [(chain.CPoint(n).x/1e6, chain.CPoint(n).y/1e6) for n in range(chain.PointCount())]
                rows[layer] += [(code, *a, *b, 0, part) for a, b in zip(points, points[1:]+points[:1])]

    def drawn(item):
        for layer in LAYERS:
            if item.GetNetCode() in known and item.IsOnLayer(layer):
                shape = k.SHAPE_POLY_SET()
                item.TransformShapeToPolygon(shape, layer, 0, k.FromMM(.005), k.ERROR_INSIDE)
                outline(layer, item.GetNetCode(), shape)

    for t in board.GetTracks():
        if t.GetClass() == 'PCB_ARC':
            drawn(t)
        elif t.GetNetCode() in known:
            a, b = t.GetStart(), t.GetEnd()
            for layer in LAYERS:
                if t.IsOnLayer(layer):
                    width = t.GetWidth(layer) if t.GetClass() == 'PCB_VIA' else t.GetWidth()
                    rows[layer].append((t.GetNetCode(), a.x/1e6, a.y/1e6, b.x/1e6, b.y/1e6, width/2e6, -1))
    parts = list(board.GetFootprints())
    for part, fp in enumerate(parts):
        for p in fp.Pads():
            for layer in LAYERS:
                if p.GetNetCode() in known and p.IsOnLayer(layer):
                    outline(layer, p.GetNetCode(), p.GetEffectivePolygon(layer, k.ERROR_INSIDE), part)
    for item in [*board.GetDrawings(), *(d for fp in parts for d in fp.GraphicalItems())]:
        if item.GetClass() == 'PCB_SHAPE' and item.IsOnCopperLayer():
            drawn(item)
    if areas:
        for z in areas_of(board):
            for layer in LAYERS:
                if z.GetNetCode() in known and z.IsOnLayer(layer):
                    outline(layer, z.GetNetCode(), z.GetFilledPolysList(layer))
    return [np.array(found, float).reshape(-1, 7) for found in rows.values()]


def reach(px, py, line):
    """Distance of points from the middle of lines."""
    ax, ay, x, y = line[..., AX], line[..., AY], line[..., BX]-line[..., AX], line[..., BY]-line[..., AY]
    square = x*x+y*y
    t = np.clip(((px-ax)*x+(py-ay)*y)/np.where(square > 0, square, 1), 0, 1)
    return np.hypot(px-ax-t*x, py-ay-t*y)


def between(a, b):
    """mm between the copper of lines."""
    gap = np.minimum.reduce([reach(a[..., AX], a[..., AY], b), reach(a[..., BX], a[..., BY], b),
                             reach(b[..., AX], b[..., AY], a), reach(b[..., BX], b[..., BY], a)])-a[..., RADIUS]-b[..., RADIUS]
    return np.where(cross(a, b), 0, gap)


def cross(a, b):
    """Whether lines cross each other. Only their ends are measured otherwise."""
    def side(line, x, y):
        return (line[..., BX]-line[..., AX])*(y-line[..., AY])-(line[..., BY]-line[..., AY])*(x-line[..., AX])
    return ((side(a, b[..., AX], b[..., AY])*side(a, b[..., BX], b[..., BY]) < 0) &
            (side(b, a[..., AX], a[..., AY])*side(b, a[..., BX], a[..., BY]) < 0))


def pairs(layers, group, far):
    """Yield (group, group, mm, net, net) for copper of different groups nearer than `far`, not only the nearest.

    group: {net: number}. Two pads of one part do not count: their distance is the choice of its maker."""
    for lines in layers:
        lines = lines[np.isin(lines[:, NET], list(group))]
        if not len(lines):
            continue
        key = np.array([group[int(code)] for code in lines[:, NET]])
        tile = np.floor((lines[:, [AX, AY]]+lines[:, [BX, BY]])/16)  # neighbours together, so that a chunk is small
        order = np.lexsort((tile[:, 1], tile[:, 0], key))
        lines, key = lines[order], key[order]
        low = np.minimum(lines[:, [AX, AY]], lines[:, [BX, BY]])-lines[:, [RADIUS]]
        high = np.maximum(lines[:, [AX, AY]], lines[:, [BX, BY]])+lines[:, [RADIUS]]
        starts = np.unique(key, return_index=True)[1]
        for start, end in zip(starts, [*starts[1:], len(lines)]):
            for first in range(start, end, CHUNK):
                mine = slice(first, min(end, first+CHUNK))
                near = end+np.nonzero(((low[end:] < high[mine].max(0)+far) & (high[end:] > low[mine].min(0)-far)).all(1))[0]
                if not len(near):
                    continue
                a, b = lines[mine][:, None], lines[near][None]
                gap = between(a, b)
                gap = np.where((a[..., PART] >= 0) & (a[..., PART] == b[..., PART]), np.inf, gap)
                best = gap.min(0)
                for other in np.unique(key[near[best < far]]):
                    i = np.where(key[near] == other, best, np.inf).argmin()
                    yield int(key[start]), int(other), max(0., float(best[i])), int(lines[mine][gap[:, i].argmin(), NET]), int(lines[near[i], NET])


def nearest(layers, group, names):
    """{(group, group): (mm, net, net)} up to FAR."""
    found = {}
    for a, b, mm, one, other in pairs(layers, group, FAR):
        if mm < found.get((a, b), (FAR,))[0]:
            found[a, b] = mm, names[one], names[other]
    return found


def ties(board, known):
    """(net, net) that a net tie joins."""
    rows = [[p.GetNetCode() for p in fp.Pads() if p.GetNetCode() in known] for fp in board.GetFootprints() if fp.IsNetTie()]
    return [(row[0], code) for row in rows for code in row[1:]]


def drawn(layers, known):
    """Those of the nets that have a track or an area."""
    begun = {int(code) for lines in layers for code in np.unique(lines[lines[:, PART] < 0, NET])}
    return {code: name for code, name in known.items() if code in begun}


def groups(board, layers, known):
    """Sets of names of nets with at least APART between them. One set when the board has no such gap."""
    parent = {code: code for code in known}

    def top(code):
        while parent[code] != code:
            parent[code] = code = parent[parent[code]]
        return code

    left = len(parent)
    for a, b in [*ties(board, known), *((a, b) for a, b, *_ in pairs(layers, {code: code for code in known}, APART))]:
        if top(a) != top(b):
            parent[top(a)] = top(b)
            left -= 1
            if left == 1:
                break
    sets = {}
    for code in known:
        sets.setdefault(top(code), set()).add(known[code])
    return list(sets.values())


def kept(pcb, filled=True):
    """What a new board must keep: dict(groups=[[net]], gaps=[[group, group, mm, net, net]]) or {} without such gaps. ValueError when nobody can tell.

    filled: KiCad has just filled the copper areas of this file. A net without any track or area is left out: its gaps are still to come."""
    board = k.LoadBoard(str(pcb))
    known, wanted = nets(board), {}
    for p in board.GetPads():
        if p.GetNetCode() in known:
            wanted[p.GetNetCode()] = wanted.get(p.GetNetCode(), -1)+1
    board.BuildConnectivity()
    if (open_ := board.GetConnectivity().GetUnconnectedCount(False)) > MISSING*sum(wanted.values()):
        raise ValueError(say('gaps_open', count=open_))
    if not filled and any(z.GetNetCode() in known and not any(z.IsOnLayer(x) and z.GetFilledPolysList(x).OutlineCount() for x in LAYERS)
                          for z in areas_of(board)):
        raise ValueError(say('gaps_unfilled'))
    layers = copper(board, known)
    known = drawn(layers, known)
    sets = groups(board, layers, known)
    if len(sets) < 2:
        return {}
    rows = [sorted(names) for names in sorted(sets, key=lambda names: (-len(names), min(names)))]
    number = {name: i for i, names in enumerate(rows) for name in names}
    found = nearest(layers, {code: number[name] for code, name in known.items()}, known)
    watch = dict(groups=rows, gaps=[[a, b, round(mm, 3), one, other] for (a, b), (mm, one, other) in sorted(found.items())])
    return dict(watch, areas=closed(board, layers, {code: number[name] for code, name in known.items()}, watch))


def aims(watch):
    """{(group, group): mm} that the router tries to keep."""
    found = {(a, b): mm for a, b, mm, *_ in watch['gaps']}
    count = range(len(watch['groups']))
    return {(a, b): (found[a, b] if (a, b) in found else KEPT*FAR+2*SLACK)-SLACK for a in count for b in count if a < b}


def closed(board, layers, group, watch):
    """[[ID of an area, layer, [group], its net]]: areas that these groups stay away from. Where a group lies inside an area, the area itself keeps the gap."""
    aim, result = aims(watch), []
    for z in board.Zones():
        if z.GetIsRuleArea() or z.IsTeardropArea() or z.GetNetCode() not in group:
            continue
        own, outline = group[z.GetNetCode()], z.Outline()
        for i, lines in enumerate(layers):
            if not z.IsOnLayer(LAYERS[i]):
                continue
            away = []
            for other in range(len(watch['groups'])):
                if other != own:
                    reach = aim[min(own, other), max(own, other)]
                    rows = lines[np.isin(lines[:, NET], [code for code, n in group.items() if n == other])]
                    if not any(outline.Collide(k.SEG(k.VECTOR2I_MM(ax, ay), k.VECTOR2I_MM(bx, by)), k.FromMM(reach+radius)) for _, ax, ay, bx, by, radius, _ in rows.tolist()):
                        away.append(other)
            if away:
                result.append([z.m_Uuid.AsString(), i, away, z.GetNetname()])
    return result


def note(pcb):
    return Path(pcb).with_suffix(NOTE)


def remember(watch, pcb):
    """Write kept() beside a copy, or take an old file away."""
    if watch:
        note(pcb).write_text(json.dumps(watch, ensure_ascii=False)+'\n', encoding='utf-8')
    else:
        note(pcb).unlink(missing_ok=True)


def read(pcb):
    """What remember() has written, {} without a file."""
    if not pcb or not (file := note(pcb)).is_file():
        return {}
    try:
        watch = json.loads(file.read_text(encoding='utf-8'))
        count = len(watch['groups'])
        good = (all(isinstance(name, str) for row in watch['groups'] for name in row) and all(0 <= a < b < count and mm > 0 for a, b, mm, *_ in watch['gaps'])
                and all(i in (0, 1) and all(0 <= n < count for n in away) for _, i, away, _ in watch['areas'])
                and all(0 <= a < b < count and mm >= 0 for a, b, mm in watch.get('left', ())) and all(isinstance(name, str) for name in watch.get('free', ()))
                and all(isinstance(i, str) for ids in watch.get('pads', {}).values() for i in ids))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise ValueError(f'{file.name} cannot be read: {error}') from None
    if not good:
        raise ValueError(f'{file.name} cannot be read: wrong numbers or names')
    return watch


def trusted(pcb):
    """read(), or {} and a word about a note that cannot be read."""
    try:
        return read(pcb)
    except ValueError as error:
        print(f'{error}. It is left out', flush=True)
        return {}


def settle(pcb, filled=False):
    """The gaps that a new route of this board has to keep: those of an earlier route, with what the user has changed since, else its own."""
    board, old = k.LoadBoard(str(pcb)), trusted(pcb)
    if not any(t.GetNetCode() > 0 for t in board.GetTracks()):
        return old
    old = renamed(board, old)
    names, present = {name for row in old.get('groups', ()) for name in row}, set(nets(board).values())
    return adapted(board, old) if old and 2*len(names & present) >= len(names) else kept(pcb, filled)


def pads_of(board):
    """{net: [ID of a pad]}, three are enough to know a net again under another name."""
    result = {}
    for p in board.GetPads():
        result.setdefault(p.GetNetname(), []).append(p.m_Uuid.AsString())
    return {name: sorted(ids)[:3] for name, ids in result.items()}


def renamed(board, old):
    """The note with the present names of its nets. KiCad renames a net without a label when a part gets another reference."""
    now, present = {p.m_Uuid.AsString(): p.GetNetname() for p in board.GetPads()}, set(nets(board).values())
    names = {}
    for name, ids in old.get('pads', {}).items():
        if name not in present and len(found := {now.get(i) for i in ids}) == 1 and (other := found.pop()) in present and other not in old['pads']:
            names[name] = other
    if not names or len(set(names.values())) < len(names):
        return old

    def to(name):
        return names.get(name, name)
    return dict(old, groups=[sorted(map(to, row)) for row in old['groups']], gaps=[[a, b, mm, to(one), to(other)] for a, b, mm, one, other in old['gaps']],
                areas=[[name, i, away, to(net)] for name, i, away, net in old['areas']], pads={to(name): ids for name, ids in old['pads'].items()},
                **(dict(free=sorted(map(to, old['free']))) if 'free' in old else {}))


def adapted(board, old):
    """The gaps of an earlier route after the user has moved, added or renamed nets and areas. {} if one group is left.

    A gap that the program has lost itself (left) and a net that it has drawn first (free) are no wish of the user."""
    known = nets(board)
    present, count = set(known.values()), len(old['groups'])
    rows = [[name for name in names if name in present] for names in old['groups']]
    number, free = {name: i for i, names in enumerate(rows) for name in names}, [name for name in old.get('free', ()) if name in present]
    layers = copper(board, known)
    new = sorted(name for name in drawn(layers, known).values() if name not in number and name not in free)
    rows += [[name] for name in new]
    number |= {name: count+i for i, name in enumerate(new)}
    group = {code: number[name] for code, name in known.items() if name in number}
    gaps, left = {(a, b): (mm, one, other) for a, b, mm, one, other in old['gaps']}, {(a, b): mm for a, b, mm in old.get('left', ())}
    parent = list(range(len(rows)))

    def top(i):
        while parent[i] != i:
            i = parent[i]
        return i

    def join(a, b):
        a, b = sorted((top(a), top(b)))
        parent[b] = a

    for key, row in nearest(layers, group, known).items():
        if key[1] < count and (row[0] >= KEPT*gaps.get(key, (FAR,))[0] or row[0] >= left.get(key, math.inf)-WORN):
            continue
        gaps[key] = round(row[0], 3), *row[1:]
        left.pop(key, None)
        if row[0] < APART:
            join(*key)
    for a, b in ties(board, group):
        join(group[a], group[b])
    roots = [i for i in range(len(rows)) if top(i) == i and any(rows[j] for j in range(len(rows)) if top(j) == i)]
    if len(roots) < 2:
        return {}
    place = {i: roots.index(top(i)) for i in range(len(rows)) if top(i) in roots}

    def moved(found, size):
        """The smallest value for every pair of the groups as they are now."""
        result = {}
        for (a, b), row in found.items():
            if a in place and b in place and place[a] != place[b]:
                key = tuple(sorted((place[a], place[b])))
                result[key] = min(result.get(key, row), row, key=size)
        return sorted(result.items())

    watch = dict(groups=[sorted(name for i, names in enumerate(rows) if place.get(i) == n for name in names) for n in range(len(roots))],
                 gaps=[[*key, *row] for key, row in moved(gaps, lambda row: row[0])])
    # An area stays closed to the groups of the note, the router may have come near it since. For all others its present copper tells.
    owner, areas = {z.m_Uuid.AsString(): z.GetNetname() for z in board.Zones()}, []
    earlier = {(name, i): set(away) for name, i, away, net in old['areas'] if owner.get(name) == net}
    now = {code: place[number[name]] for code, name in known.items() if name in number and number[name] in place}
    fresh = {(name, i): (away, net) for name, i, away, net in closed(board, layers, now, watch)}
    for name, i in dict.fromkeys([*earlier, *fresh]):
        net, away = owner[name], fresh.get((name, i), ((),))[0]
        if net not in number or number[net] not in place:
            continue
        both = []
        for n in range(len(roots)):
            members = [j for j in place if place[j] == n and rows[j]]
            if n != place[number[net]] and (n in away if any(j >= count for j in members) or (name, i) not in earlier else earlier[name, i].issuperset(members)):
                both.append(n)
        if both:
            areas.append([name, i, both, net])
    watch['areas'] = areas
    if left := moved({key: (mm,) for key, mm in left.items()}, lambda row: row[0]):
        watch['left'] = [[*key, mm] for key, (mm,) in left]
    return dict(watch, free=free) if free else watch


def emit(board, watch, emit, ticks):
    """The gaps for the router. False if there are too many groups for it."""
    if not watch:
        return True
    if len(watch['groups']) > MOST:
        return False
    number = {name: i for i, names in enumerate(watch['groups']) for name in names}
    for code, name in sorted(nets(board).items()):
        if name in number:
            emit('group', code, number[name])
    aim = aims(watch)
    for (a, b), mm in aim.items():
        emit('apart', a, b, round(mm*1000))
    zones = {z.m_Uuid.AsString(): z for z in board.Zones()}
    for name, i, away, net in watch['areas']:
        if (zone := zones.get(name)) and zone.GetNetname() == net:
            shape = k.SHAPE_POLY_SET(zone.Outline())
            shape.Fracture()  # holes become a part of the outline
            for n in range(shape.OutlineCount()):
                ring = shape.Outline(n)
                points = [ticks([ring.CPoint(j).x/1e6, ring.CPoint(j).y/1e6]) for j in range(ring.PointCount())]
                emit('pool', number[net], 2*i, len(away), *away, len(points), *(value for point in points for value in point))
    return True


def short(board, watch, areas=True):
    """[(part that is left, mm, mm before, group, group, net, net)] of the gaps of kept() that have become clearly smaller, the worst one first."""
    if not watch:
        return []
    known, number = nets(board), {name: i for i, names in enumerate(watch['groups']) for name in names}
    before = {(a, b): mm for a, b, mm, *_ in watch['gaps']}
    found = nearest(copper(board, known, areas), {code: number[name] for code, name in known.items() if name in number}, known)
    return sorted((mm/before.get(key, FAR), mm, before.get(key, FAR), *key, one, other) for key, (mm, one, other) in found.items() if mm < KEPT*before.get(key, FAR))


def result(board, watch):
    """The note for a board that the program has routed: what it could not keep, and the nets in no group that it was the first to draw."""
    watch = {key: value for key, value in watch.items() if key not in ('left', 'free', 'pads')} | dict(free=watch.get('free', []))
    if left := [[a, b, round(mm, 3)] for _, mm, _, a, b, *_ in short(board, watch)]:
        watch['left'] = left
    known, ids = nets(board), pads_of(board)
    drawn_ = set(drawn(copper(board, known), known).values()) - {name for names in watch['groups'] for name in names}
    free = sorted(drawn_ | set(watch.pop('free')))
    watch['pads'] = {name: ids[name] for name in [name for names in watch['groups'] for name in names]+free if name in ids}
    return dict(watch, free=free) if free else watch


def report(board):
    """[dict(groups, nets, mm, least)] of the gaps that are too small now, by the note beside the board."""
    watch = trusted(board.GetFileName())
    return [dict(groups=[a, b], nets=[one, other], mm=round(mm, 3), least=round(KEPT*own, 3)) for _, mm, own, a, b, one, other in short(board, watch)]


def worse(before, after):
    """The rows of report() in the later one of two assist.view() that the earlier one did not have, or with more left."""
    had = {tuple(row['groups']): row['mm'] for row in before.get('gaps', ())}
    return [row for row in after.get('gaps', ()) if row['mm'] < had.get(tuple(row['groups']), FAR)-WORSE]


def words(row):
    """A row of report() for the user."""
    return f"{' ↔ '.join(row['nets'])} · {row['mm']:.2f} < {row['least']:.2f} mm"


class Near:
    """The copper that a track or a via of a net has to leave a gap to."""

    def __init__(self, board, watch, step=math.inf):
        """step: mm, the lines of the copper are cut into pieces no longer than that."""
        self.number = {name: i for i, names in enumerate(watch.get('groups', ())) for name in names}
        count = len(watch.get('groups', ()))
        self.least = np.full((count, count), KEPT*FAR)
        np.fill_diagonal(self.least, 0)
        for a, b, mm, *_ in watch.get('gaps', ()):
            self.least[a, b] = self.least[b, a] = KEPT*mm
        known = {code: name for code, name in nets(board).items() if name in self.number}
        self.layers = {layer: (lines, np.array([self.number[known[int(code)]] for code in lines[:, NET]], int))
                       for layer, lines in zip(LAYERS, (pieces(lines, step) for lines in copper(board, known)))} if known else {}

    def close(self, net, layer, a, b, width):
        """(lines, mm) of the copper that is too close. a, b, width: in nm, as KiCad has them."""
        if net not in self.number or layer not in self.layers:
            return np.empty((0, 7)), np.empty(0)
        lines, key = self.layers[layer]
        least = self.least[self.number[net], key]
        lines, least = lines[least > 0], least[least > 0]
        mm = between(np.array([0, *a, *b, width/2, 0])*np.array([1, *[1e-6]*5, 1]), lines)
        return lines[mm < least], mm[mm < least]

    def __call__(self, *row):
        return len(self.close(*row)[1]) > 0


def pieces(lines, step):
    count = np.maximum(1, np.ceil(np.hypot(lines[:, BX]-lines[:, AX], lines[:, BY]-lines[:, AY])/step)).astype(int)
    if not (count > 1).any():
        return lines
    result, at = np.repeat(lines, count, 0), np.concatenate([np.arange(n) for n in count])
    a, way, count = result[:, [AX, AY]].copy(), result[:, [BX, BY]]-result[:, [AX, AY]], np.repeat(count, count)
    result[:, [AX, AY]], result[:, [BX, BY]] = a+way*(at/count)[:, None], a+way*((at+1)/count)[:, None]
    return result


def tracks(board):
    """{(net, layer, end, end, width): ID} of the tracks and vias, in nm."""
    result = {}
    for t in board.GetTracks():
        via, (a, b) = t.GetClass() == 'PCB_VIA', sorted((p.x, p.y) for p in (t.GetStart(), t.GetEnd()))
        result.update({(t.GetNetname(), layer, a, b, t.GetWidth(layer) if via else t.GetWidth()): t.m_Uuid.AsString() for layer in LAYERS if t.IsOnLayer(layer)})
    return result


def intruders(source, board):
    """{ID: net} of the new tracks and vias that are too close to another group by the note beside `source`, and closer than their net was in that place.

    report() knows only the smallest gap between two groups. Once that is lost it cannot tell what happens elsewhere."""
    if not (watch := trusted(source)):
        return {}
    with tempfile.TemporaryDirectory() as folder:  # a board that is loaded twice from one path can lose its project
        before = k.LoadBoard(shutil.copy(source, folder))
        old, known = tracks(before), nets(before)
        new = {row: name for row, name in tracks(board).items() if row not in old}
        had = dict(zip(LAYERS, copper(before, known))) if new else {}
    if not new:
        return {}
    near, codes, result = Near(board, watch, 1), {name: code for code, name in known.items()}, {}
    for row, name in new.items():
        lines, mm = near.close(*row)
        if len(mm):
            own = had[row[1]][had[row[1]][:, NET] == codes.get(row[0], -1)]
            past = between(own[:, None], lines[None]).min(0) if len(own) else np.full(len(mm), np.inf)
            if (mm < past-WORSE).any():
                result[name] = row[0]
    return result


def lost(board, watch, areas=True):
    """The first row of short() in words, or ''."""
    if not (rows := short(board, watch, areas)):
        return ''
    _, mm, own, _, _, one, other = rows[0]
    return say('gap_far' if own == FAR else 'gap', one=one, other=other, mm=round(float(mm), 3), own=round(float(own), 3))


def told(watch):
    """A line for the user."""
    names = [f'{row[0]} and {len(row)-1} more' if len(row) > 1 else row[0] for row in watch['groups']]
    return f"Your board keeps {len(names)} groups of nets at least {APART:g} mm apart: {'; '.join(names[:4])}{'; …' if len(names) > 4 else ''}. A new route must keep the smallest gap between any two of them"
