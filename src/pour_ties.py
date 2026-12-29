"""Join the pieces of copper areas that new tracks have cut off from their net.

The router leads tracks from pad to pad and knows nothing of the pours. A piece that no pad reaches any more hangs on
nothing, or KiCad removes it without a word. After routing every piece that was connected on the board of the user gets a
short track or a via of its own. The finished tracks stay as they are.
"""
import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import numpy as np
import pcbnew as k

from assist import snapshot
import barriers
import class_widths
import desktop_runtime
import detour
import drc_key
import grid2
from grid import net_token
import limited
from project_paths import NATIVE
import sides

LEAST = 20.     # mm2. Smaller pieces only count in the report: there are many of them, and each would cost a via
SECONDS = 300   # for one board, with the checks of KiCad
SHORT = 3.      # mm of a track on the same side that is better than a via
VIAS = 2        # for one piece
HOLES = .3      # mm between two holes
BESIDE = 1.     # mm between two areas at most, where one gives way to the other
REACH = 6.      # mm around a piece where its net is looked for
TRIES = 7       # pairs of points for each way
SIDES = {k.F_Cu: 0, k.B_Cu: 2}


def copper_items(board):
    """What connects areas: pads, tracks, vias and copper drawings. KiCad leaves out those that belong to footprints."""
    return [*board.GetPads(), *board.GetTracks(), *(d for d in board.GetDrawings() if d.GetClass() == 'PCB_SHAPE' and d.IsOnCopperLayer())]


def pieces(board):
    """[dict(net, layer, shape, mm2, group, live)] of every filled piece of a copper area whose net has pads.

    live: a pad reaches it over tracks, vias or other pieces. KiCad itself tells this only of whole areas.
    Pieces of one group touch each other. Objects of old boards share their IDs, so the objects themselves are told apart.
    """
    board.BuildConnectivity()
    links, name, nets, above = board.GetConnectivity(), lambda item: int(item.this), {p.GetNetCode() for p in board.GetPads()}-{0}, {}

    def root(a):
        while above.setdefault(a, a) != a:
            above[a] = above[above[a]]
            a = above[a]
        return a

    found, copper = {}, {}
    for number, zone in enumerate([*board.Zones(), *(z for fp in board.GetFootprints() for z in fp.Zones())]):
        net = zone.GetNetCode()
        if zone.GetIsRuleArea() or net not in nets:
            continue
        for layer in zone.GetLayerSet().CuStack():
            fill = zone.GetFilledPolysList(layer)
            for i in range(fill.OutlineCount()):
                shape = k.SHAPE_POLY_SET(fill.Outline(i))
                for hole in range(fill.HoleCount(i)):
                    shape.AddHole(fill.Hole(i, hole))
                found.setdefault(net, []).append(dict(net=zone.GetNetname(), layer=layer, shape=shape, mm2=shape.Area()/1e12, box=shape.BBox(),
                                                      drop=zone.IsTeardropArea(), zone=number, gap=zone.GetOwnClearance(layer)/1e6,
                                                      over=(zone.GetAssignedPriority(), zone.m_Uuid.AsString())))  # KiCad ranks areas by it
    for item in copper_items(board):
        net = item.GetNetCode()
        if net not in found:
            continue
        copper.setdefault(net, []).append((item, item.GetBoundingBox()))
        if item.GetClass() == 'PAD':
            above[root(name(item))] = root(('pad', net))
        for other in links.GetConnectedItems(item):
            if other.GetClass() != 'ZONE':
                above[root(name(item))] = root(name(other))
    for net, rows in found.items():
        for i, row in enumerate(rows):  # comparing shapes is slow, so not where the answer is known
            layer, shape, box = row['layer'], row['shape'], row['box']
            for item, around in copper.get(net, ()):
                if item.IsOnLayer(layer) and box.Intersects(around) and root((net, i)) != root(name(item)) and shape.Collide(item.GetEffectiveShape(layer), 0):
                    above[root((net, i))] = root(name(item))
            for j, other in enumerate(rows[:i]):
                if other['zone'] != row['zone'] and other['layer'] == layer and box.Intersects(other['box']) and root((net, i)) != root((net, j)) and shape.Collide(other['shape'], 0):
                    above[root((net, i))] = root((net, j))
        for i, row in enumerate(rows):
            row.update(group=root((net, i)), live=root((net, i)) == root(('pad', net)))
    return [row for rows in found.values() for row in rows]


def loose(board):
    """mm2 of the filled copper that no pad of its net reaches. KiCad says nothing about it."""
    return round(sum(row['mm2'] for row in pieces(board) if not row['live']), 1)


def live(rows):
    """{(net, layer): shape} of the connected copper."""
    result = {}
    for row in rows:
        if row['live']:
            result.setdefault((row['net'], row['layer']), k.SHAPE_POLY_SET()).BooleanAdd(row['shape'])
    return result


def common(a, b):
    shape = k.SHAPE_POLY_SET(a)
    shape.BooleanIntersection(b)
    return shape


def whole(board):
    """pieces() with those that KiCad would remove. The board is filled anew and must not be saved."""
    for zone in board.Zones():
        if not zone.GetIsRuleArea():
            zone.SetIslandRemovalMode(k.ISLAND_REMOVAL_MODE_NEVER)
    k.ZONE_FILLER(board).Fill(board.Zones())
    return pieces(board)


def severed(board, source):
    """(pieces, groups to join, mm2 of those that are too small) of a routed board.

    A group counts if the net reached at least half of it on the board of the user. Without tracks there every group counts.
    """
    now = live(pieces(board))  # as KiCad has filled it: without its dead pieces a lower area may be whole
    rows, groups, small = whole(board), {}, 0.
    for row in rows:
        if not row['live'] and not row['drop']:
            groups.setdefault((row['net'], row['group']), []).append(row)
    if not groups:
        return rows, [], 0.
    before = k.LoadBoard(str(source))
    had = None
    if any(t.GetNetCode() > 0 for t in before.GetTracks()):
        k.ZONE_FILLER(before).Fill(before.Zones())
        had = live(pieces(before))
    result = []

    def shared(net, parts, copper):
        return sum(common(row['shape'], copper[net, row['layer']]).Area()/1e12 for row in parts if (net, row['layer']) in copper)

    for (net, _), parts in groups.items():
        area = sum(row['mm2'] for row in parts)
        if shared(net, parts, now) >= area/2 or had is not None and shared(net, parts, had) < area/2:
            continue
        if area < LEAST:
            small += area
        else:
            result.append(dict(net=net, parts=parts, mm2=area))
    return rows, sorted(result, key=lambda row: (-row['mm2'], row['net'])), small


class Site:
    """A routed board and the ways from its loose pieces to the rest of their nets."""

    def __init__(self, board, rows, cfg, folder, exe, side, pcb):
        self.copy = folder/'obstacles.kicad_pcb'
        for file, suffix in [(pcb.with_suffix(suffix), suffix) for suffix in ('.kicad_pro', '.kicad_dru')]+[(barriers.note(pcb), barriers.NOTE)]:
            if file.is_file():  # detour.obstacles() reads the rules there
                shutil.copy2(file, self.copy.with_suffix(suffix))
        self.apart = max(HOLES*1e6, board.GetDesignSettings().m_HoleToHoleMin)
        self.board, self.cfg, self.folder, self.exe, self.side = board, cfg, folder, exe, side
        self.origin = [round(v*1e6) for v in cfg['origin']]
        self.layers = [sides.LAYERS[side]] if side else list(SIDES)
        self.good = {}
        for row in rows:
            if row['live']:
                self.good.setdefault((row['net'], row['layer']), []).append(row)
        self.pads = [(p, p.GetBoundingBox()) for p in board.GetPads()]
        self.holes = [(p.GetPosition(), max(p.GetDrillSizeX(), p.GetDrillSizeY())) for p in board.GetPads() if p.GetDrillSizeX()]
        self.known = {}

    def tick(self, x, y):
        return tuple(round((v-o)/detour.TICK) for v, o in zip((x, y), self.origin))

    def point(self, i, j):
        return k.VECTOR2I(self.origin[0]+detour.TICK*int(i), self.origin[1]+detour.TICK*int(j))

    def lattice(self, shape, shrink, most):
        """About `most` points of the routing grid inside the shape, `shrink` mm from its edge."""
        inner = k.SHAPE_POLY_SET(shape)
        inner.Deflate(round(shrink*1e6), k.CORNER_STRATEGY_CHAMFER_ALL_CORNERS, 5000)
        if not inner.OutlineCount():
            return []
        box = inner.BBox()
        (left, top), (right, bottom) = self.tick(box.GetX(), box.GetY()), self.tick(box.GetRight(), box.GetBottom())
        step = max(1, round(math.sqrt(inner.Area()/most)/detour.TICK))
        while (right-left)/step*(bottom-top)/step > 6000:
            step += 1
        return [(i, j) for i in range(left, right+1, step) for j in range(top, bottom+1, step) if inner.Contains(self.point(i, j))]

    def inside(self, row, width, most):
        """lattice() where the router finds room for a track: it may ask for a wider gap than the area."""
        return self.lattice(row['shape'], width/2+max(0, self.cfg['gap_mm']-row['gap']), most) or self.lattice(row['shape'], width/2, most)

    def hop(self, piece, rules):
        """Where a via alone joins the piece with connected copper on the other side, None if nowhere."""
        holes = self.holes+[(t.GetPosition(), t.GetDrillValue()) for t in self.board.GetTracks() if t.GetClass() == 'PCB_VIA']
        shared = [common(row['shape'], other['shape']) for row in sorted(piece['parts'], key=lambda row: -row['mm2']) for layer in SIDES
                  if layer != row['layer'] for other in self.good.get((piece['net'], layer), ()) if row['box'].Intersects(other['box'])]
        for more in (.6, .3, .1, .02):  # away from the edge if there is room, the pour shrinks when it is filled again
            for shape in shared:
                for i, j in self.lattice(shape, rules['via_mm']/2+more, 120):
                    at = self.point(i, j)
                    if (all(math.dist(tuple(at), tuple(hole)) > (size+rules['drill_mm']*1e6)/2+self.apart for hole, size in holes)
                            and not any(box.Contains(at) for _, box in self.pads)):
                        return i, j

    def targets(self, piece, width):
        """[(x, y, layer)] in ticks on the copper of the net that a pad reaches, near the piece."""
        near = k.SHAPE_POLY_SET(piece['parts'][0]['shape']).BBox()
        for row in piece['parts']:
            near.Merge(row['box'])
        near.Inflate(round(REACH*1e6))
        around = k.SHAPE_POLY_SET()
        around.NewOutline()
        for x, y in ((near.GetLeft(), near.GetTop()), (near.GetRight(), near.GetTop()), (near.GetRight(), near.GetBottom()), (near.GetLeft(), near.GetBottom())):
            around.Append(x, y)
        result = {}
        for item in [*(p for p, _ in self.pads), *self.board.GetTracks()]:
            if item.GetNetname() != piece['net'] or not near.Intersects(item.GetBoundingBox()):
                continue
            on = [layer for layer in self.layers if item.IsOnLayer(layer)]
            if not on or any(row['layer'] == layer and row['shape'].Collide(item.GetEffectiveShape(layer), 0) for layer in on for row in piece['parts']):
                continue  # it hangs there as well
            spots = [item.GetPosition()]
            if item.GetClass() == 'PCB_TRACK':
                a, b = item.GetStart(), item.GetEnd()
                count = max(1, round(item.GetLength()/5e5))
                spots = [k.VECTOR2I(round(a.x+(b.x-a.x)*n/count), round(a.y+(b.y-a.y)*n/count)) for n in range(count+1)]
            for spot in spots:
                i, j = self.tick(spot.x, spot.y)
                if item.HitTest(self.point(i, j)):
                    result[i, j, 3 if len(on) == 2 else SIDES[on[0]]] = None
        for layer in self.layers:
            number = SIDES[layer]
            for good in self.good.get((piece['net'], layer), ()):
                if not near.Intersects(good['box']):
                    continue
                for i, j in self.inside(dict(good, shape=common(good['shape'], around)), width, 200):
                    result[i, j, number] = None
                for row in piece['parts']:
                    if row['layer'] != layer and row['box'].Intersects(good['box']):
                        for i, j in self.lattice(common(row['shape'], good['shape']), self.cfg['via_mm']/2, 200):
                            result[i, j, number] = None
        return list(result)

    def pairs(self, piece, width):
        """([(mm, start, goal)] on one side, the same over a via), the nearest first and apart from each other."""
        starts = [(i, j, SIDES[row['layer']]) for row in piece['parts'] if row['layer'] in self.layers for i, j in self.inside(row, width, 300)]
        goals = self.targets(piece, width)
        if not starts or not goals:
            return [], []
        a, best, which = np.array(starts), [], []
        for n in range(0, len(goals), 2000):
            b = np.array(goals[n:n+2000])
            step = np.abs(a[:, None, :2]-b[None, :, :2]).astype(float)
            far = step.max(2)+.414*step.min(2)+60*((a[:, None, 2] != b[None, :, 2])&(b[None, :, 2] != 3))
            best.append(far.min(0))
            which.append(far.argmin(0))
        best, which, found = np.concatenate(best), np.concatenate(which), ([], [])
        for n in np.argsort(best, kind='stable'):
            start, goal = starts[which[n]], goals[n]
            rows = found[goal[2] not in (3, start[2])]
            if len(rows) < TRIES and all(max(abs(goal[0]-g[0]), abs(goal[1]-g[1])) >= 10 for _, _, g in rows):
                rows.append((best[n]*detour.TICK/1e6, start, goal))
            if len(found[0]) == len(found[1]) == TRIES:
                break
        return found

    def obstacles(self, rules, width):
        """All copper of the board for the router. It is the same until a tie is added."""
        if width not in self.known:
            k.SaveBoard(str(self.copy), self.board, True)
            self.known[width] = detour.obstacles(k.LoadBoard(str(self.copy)), dict(rules), dict(remove=[]))+('planar\n' if self.side else '')
        return self.known[width]

    def path(self, piece, rules, width, start, goal, until):
        """(length in mm, vias, rows) of a way that KiCad may accept, else None."""
        net, found = piece['net'], self.folder/'paths'
        code = self.board.FindNet(net).GetNetCode()
        ask = self.obstacles(rules, width)+f'n {code} 0 {net_token(net)}\n'+''.join(f'p {x} {y} {l} terminal{n}\n' for n, (x, y, l) in enumerate((start, goal)))
        run = subprocess.run([self.exe, found, '0', str(math.ceil(rules['width_mm']*1000)), *[str(rules[key]) for key in ('gap_mm', 'via_mm', 'drill_mm', 'edge_mm')], '1'],
                             text=True, input=ask, capture_output=True, timeout=max(1, until-time.monotonic()),
                             env={name: value for name, value in os.environ.items() if name != 'PCB_ASSIST_FRAME'})  # the live view keeps the finished tracks
        if run.returncode == 2:
            return
        if run.returncode:
            raise ValueError(f'the router has stopped with code {run.returncode}')
        rows = class_widths.exact(found.read_text().splitlines(), round(width*1e6))
        old = {int(t.this): t for t in self.board.GetTracks()}
        grid2.apply(self.board, rules, rows)
        new, own = [t for t in self.board.GetTracks() if int(t.this) not in old], [t for t in old.values() if t.GetNetname() == net]
        length, vias = sum(t.GetLength() for t in new if t.GetClass() != 'PCB_VIA')/1e6, [t for t in new if t.GetClass() == 'PCB_VIA']
        good = (len(vias) <= (0 if self.side else VIAS) and not any(detour.overlap(a, b) for a in new for b in own)
                and not any(box.Contains(v.GetPosition()) for v in vias for _, box in self.pads))
        for track in new:
            self.board.Delete(track)
        return (length, len(vias), rows) if good else None

    def way(self, piece, widths, until):
        """dict(width_mm, length_mm, vias, paths, rules) of the best tie, None if there is no way."""
        for width in widths:
            rules = class_widths.rules_for(self.board, dict(self.cfg), round(width*1e6))
            if not rules:
                continue
            beside, across = self.pairs(piece, width)
            spot = None if self.side else self.hop(piece, rules)
            best = None
            for mm, start, goal in [row for row in beside if not spot or row[0] < SHORT]+([] if spot or self.side else across):
                if best and mm >= best[0]+1:
                    continue
                if found := self.path(piece, rules, width, start, goal, until):
                    best = min(best or (math.inf,), (found[0]+SHORT*found[1], *found))
            if spot and (not best or best[0] > SHORT):
                i, j = spot
                best = SHORT, 0., 1, [f"{net_token(piece['net'])} {width*1000:g} {i} {j} 0 {i} {j} 3 {i} {j} 2"]
            if best:
                return dict(width_mm=width, length_mm=round(best[1], 2), vias=best[2], paths=best[3], rules=rules)

    def add(self, piece, tie):
        grid2.apply(self.board, tie['rules'], tie['paths'])
        self.known.clear()
        for row in piece['parts']:
            self.good.setdefault((piece['net'], row['layer']), []).append(row)

    def marks(self, piece):
        """[(layer, x, y, mm2)]: a point well inside each part, to see later whether it is still there and connected."""
        result = []
        for row in piece['parts']:
            spot = next((spots[len(spots)//2] for shrink in (1, .5, .25, .1, .05) if (spots := self.lattice(row['shape'], shrink, 30))), None)
            if spot:
                result.append((row['layer'], *self.point(*spot), row['mm2']))
        return result


def search(pcb, source, cfg, power, exe, folder, most, seconds):
    """What to join on the routed board and how. For limited.run(): KiCad may hang in a zone fill.

    most: vias that may still be added, None for any number. Returns dict(ties, left, small).
    """
    until = time.monotonic()+seconds
    board, copy = k.LoadBoard(str(pcb)), k.LoadBoard(str(pcb))
    names = {layer: board.GetLayerName(layer) for layer in SIDES}
    rows, groups, small = severed(copy, source)
    side = cfg.get('side') if cfg.get('side') in sides.LAYERS else None
    site, wide = Site(board, rows, cfg, folder, exe, side, pcb), {**class_widths.wanted(board), **power}
    ties, waiting, spent = [], groups, 0

    def spot(names, piece):
        """[layer, x, y] in mm inside the piece, so that a later report can tell whether it is still cut off."""
        found = max(site.marks(piece), key=lambda mark: mark[3], default=None)
        return found and [names[found[0]], found[1]/1e6, found[2]/1e6]

    while waiting:  # a piece may only be in reach once another one is joined
        again = []
        for piece in waiting:
            own = wide.get(piece['net'], cfg['width_mm'])
            piece['why'] = 'no time left' if time.monotonic() >= until else ''
            tie = None
            if not piece['why']:
                try:
                    tie = site.way(piece, sorted({min(own, class_widths.LIMIT), cfg['width_mm']}, reverse=True), until)
                except subprocess.TimeoutExpired:
                    piece['why'] = 'no time left'
            if tie and most is not None and spent+tie['vias'] > most:
                tie, piece['why'] = None, 'the limit of vias is reached'
            if not tie:
                piece['why'] = piece['why'] or 'no way through'
                again.append(piece)
                continue
            spent += tie['vias']
            ties.append(dict(tie, net=piece['net'], mm2=round(piece['mm2'], 1), layers=sorted({names.get(row['layer'], '') for row in piece['parts']}),
                             marks=site.marks(piece), narrow=bool(tie['length_mm']) and tie['width_mm'] < own-.0005,
                             at=spot(names, piece)))
            site.add(piece, tie)
        if len(again) == len(waiting):
            break
        waiting = again
    return dict(ties=ties, small=round(small, 1),
                left=[dict(net=piece['net'], mm2=round(piece['mm2'], 1), layers=sorted({names.get(row['layer'], '') for row in piece['parts']}), why=piece['why'],
                           at=spot(names, piece))
                      for piece in waiting])


def state(trial, pcb, marks):
    """(nets that have lost LEAST of connected copper against pcb, [connected mm2 at the marks of each tie]) of a filled board.

    An area that is connected again takes its place back from the one below it. That is no loss.
    """
    rows, lost = [row for row in pieces(k.LoadBoard(str(trial))) if row['live']], Counter()
    after = live(rows)
    for old in pieces(k.LoadBoard(str(pcb))):
        if not old['live']:
            continue
        net, layer, gone = old['net'], old['layer'], k.SHAPE_POLY_SET(old['shape'])
        if (net, layer) in after:
            gone.BooleanSubtract(after[net, layer])
        for new in rows:
            if new['layer'] == layer and new['net'] != net and new['over'] > old['over'] and new['box'].Intersects(old['box']) and gone.Area():
                near = k.SHAPE_POLY_SET(new['shape'])
                near.Inflate(round(BESIDE*1e6), k.CORNER_STRATEGY_CHAMFER_ALL_CORNERS, 5000)
                gone.BooleanSubtract(near)
        lost[net, layer] += gone.Area()/1e12
    return (sorted({net for (net, _), mm2 in lost.items() if mm2 >= LEAST}),
            [sum(mm2 for layer, x, y, mm2 in spots if (net, layer) in after and after[net, layer].Contains(k.VECTOR2I(x, y))) for net, spots in marks])


def count(report):
    """Errors, open connections and holes that are too close, by type: a tie may move the place that KiCad names for an old error."""
    return Counter(v['type'] for group in ('violations', 'unconnected_items') for v in report[group]
                   if v['type'] not in drc_key.FIXED and (v['severity'] == 'error' or v['type'] in ('hole_to_hole', 'holes_co_located')))


def worse(after, before, fresh):
    """The types of errors that the ties have added. fresh: IDs of the new tracks and vias.

    KiCad cuts long lists, and what is left of them differs from run to run. Of such a type only errors that name a tie count.
    """
    hidden = {*drc_key.hidden(after), *drc_key.hidden(before)}
    return sorted({*drc_key.new(after, before, count),
                   *(v['type'] for v in after['violations'] if v['type'] in hidden-drc_key.FIXED and v['severity'] == 'error' and any(i.get('uuid') in fresh for i in v['items']))})


def join(pcb, source, cfg, power=None, via_limit=None, seconds=SECONDS):
    """Add the ties to the routed board in place. The board is good without them, so nothing here can fail the run.

    refill.json beside the board is its report and becomes the one of the new board. Returns dict(tied, left, small) and
    failed with the reason if the pieces could not be looked at, None if the board has no areas.
    """
    def stop(reason):
        print(f'Copper areas · pieces that the tracks have cut off are not joined: {reason}', flush=True)
        return dict(tied=[], small=0, left=[], failed=str(reason))

    board = k.LoadBoard(str(pcb))
    pads = {p.GetNetCode() for p in board.GetPads()}-{0}
    if not any(z.GetNetCode() in pads and not z.GetIsRuleArea() and not z.IsTeardropArea() for z in board.Zones()):
        return
    if cfg.get('contact_refs'):
        return stop('the board has contact areas that must not change')
    if seconds < 30:
        return stop('no time left')
    began, report = time.monotonic(), pcb.parent/'refill.json'
    folder = pcb.parent/'pour-ties'
    exe = pcb.parent/'router'
    try:
        folder.mkdir()
        if not exe.is_file():
            exe = desktop_runtime.program(NATIVE/'grid2.cpp', folder/'router')
        most = None if via_limit is None else max(0, via_limit-sum(t.GetClass() == 'PCB_VIA' for t in board.GetTracks()))
        found = limited.run(search, pcb, source, cfg, power or {}, exe, folder, most, seconds*.6, limits=(seconds,))
        kept, refused = prove(pcb, report, folder, found['ties'], began+seconds) if found['ties'] else ([], [])
        result = dict(tied=[{key: tie[key] for key in ('net', 'layers', 'mm2', 'width_mm', 'length_mm', 'vias', 'narrow', 'at')} for tie in kept], small=found['small'],
                      left=found['left']+[dict(net=tie['net'], layers=tie['layers'], mm2=tie['mm2'], why=why, at=tie['at']) for tie, why in refused])
    except (subprocess.SubprocessError, OSError, ValueError, RuntimeError) as error:
        return stop(error)
    for trial in folder.glob('[0-9]*'):
        shutil.rmtree(trial, ignore_errors=True)
    try:
        (folder/'ties.json').write_text(json.dumps(result, indent=2, ensure_ascii=False)+'\n')
    except OSError as error:  # the board is done
        print(f'Copper areas · ties.json is missing: {error}', flush=True)
    for line in words(result):
        print('Copper areas · '+line, flush=True)
    return result


def prove(pcb, report, folder, ties, until):
    """(accepted ties, [(tie, why not)]). KiCad checks all at once and halves a refused batch. The best board replaces pcb and its report."""
    before, marks = drc_key.load(report), [(tie['net'], tie['marks']) for tie in ties]
    kept, refused, best, waiting, number = [], [], None, [list(range(len(ties)))], 0
    while waiting:
        batch = waiting.pop(0)
        left = until-time.monotonic()
        if left < 5:
            refused += [(ties[n], 'no time left to check it') for n in batch]
            continue
        number += 1
        trial = folder/f'{number:02}'/pcb.name
        trial.parent.mkdir()
        for suffix in ('.kicad_pro', '.kicad_dru'):
            if (file := pcb.with_suffix(suffix)).is_file():
                shutil.copy2(file, trial.with_suffix(suffix))
        board = k.LoadBoard(str(pcb))
        old = {t.m_Uuid.AsString() for t in board.GetTracks()}
        for n in kept+batch:
            grid2.apply(board, ties[n]['rules'], ties[n]['paths'])
        fresh = {t.m_Uuid.AsString() for t in board.GetTracks()}-old
        k.SaveBoard(str(trial), board, True)
        path, why = trial.with_name('refill.json'), ''
        try:
            for limit in (left/3, None):  # a zone fill that hangs usually passes when it is repeated
                try:
                    drc_key.run(['kicad-cli', 'pcb', 'drc', '--refill-zones', '--save-board', '--severity-all', '--all-track-errors',
                                 '--format', 'json', '-o', path, trial], timeout=limit or max(1, until-time.monotonic()), stdout=subprocess.DEVNULL)
                    break
                except subprocess.TimeoutExpired:
                    if not limit:
                        raise
            after = drc_key.load(path)
            lost, joined = limited.run(state, trial, pcb, marks, limits=(max(1, until-time.monotonic()),))
        except (subprocess.SubprocessError, OSError, ValueError) as error:
            why = 'no time left to check it' if isinstance(error, subprocess.TimeoutExpired) else f'KiCad has not checked it: {error}'
        idle = []
        if not why:
            idle = [n for n in batch if joined[n] < ties[n]['mm2']/2]
            if bad := worse(after, before, fresh):
                why = 'KiCad finds '+', '.join(bad)
            elif lost:
                why = 'it would cut the copper of '+', '.join(lost)
            elif barriers.intruders(pcb, k.LoadBoard(str(trial))):
                why = 'a wide gap between nets would shrink'
            elif idle:
                why = 'the piece is still not connected'
        if not why:
            kept, best = kept+batch, trial
        elif why == 'the piece is still not connected' and len(idle) < len(batch):
            refused += [(ties[n], why) for n in idle]
            waiting.insert(0, [n for n in batch if n not in idle])
        elif len(batch) == 1:
            refused.append((ties[batch[0]], why))
        else:
            waiting[:0] = [batch[:len(batch)//2], batch[len(batch)//2:]]
    if best:
        shutil.copy2(best, pcb)
        shutil.copy2(best.with_name('refill.json'), report)
    return [ties[n] for n in sorted(kept)], refused


def words(result):
    """The lines for the log and the report."""
    lines, on = [], lambda row: f"{row['net']} on {' and '.join(row['layers'])}, {row['mm2']:.0f} mm2"
    if tied := result['tied']:
        lines.append(f"{len(tied)} pieces that the tracks had cut off are connected again, {sum(row['mm2'] for row in tied):.0f} mm2: "
                     f"{sum(row['length_mm'] for row in tied):.1f} mm of tracks and {sum(row['vias'] for row in tied)} vias")
    lines += [f"{on(row)}: joined with {row['width_mm']:g} mm only, the net asks for more. Check the current yourself" for row in tied if row['narrow']]
    lines += [f"{on(row)}: cut off by the tracks and not connected, {row['why']}" for row in result['left']]
    if result['small'] >= 1:
        lines.append(f"{result['small']:.0f} mm2 in pieces below {LEAST:.0f} mm2 are cut off as well")
    return lines


def still(board, pours):
    """What of the note `pours` holds for this board: the user or a later step may have joined a piece since."""
    copper = live(pieces(board))
    kept = [row for row in pours['left'] if not (row.get('at') and (shape := copper.get((row['net'], board.GetLayerID(row['at'][0])))) and shape.Contains(k.VECTOR2I_MM(*row['at'][1:])))]
    thin = lambda tie: any(t.GetNetname() == tie['net'] and t.GetClass() != 'PCB_VIA' and t.GetWidth()/1e6 <= tie['width_mm']+.0005 for t in board.GetTracks())
    return dict(pours, left=kept, tied=[dict(tie, narrow=tie['narrow'] and thin(tie)) for tie in pours['tied']])


def merged(old, new):
    """The note of a board that was joined twice."""
    if not old:
        return new
    failed = new.get('failed') or old.get('failed')  # what was not checked then has not been checked since
    return dict(new, tied=old.get('tied', [])+new['tied'], left=old.get('left', [])+new['left'], **dict(failed=failed) if failed else {})


def main():
    """The step after the last one that moves or widens tracks, on a copy. Writes OUT/report only if a piece was joined or is still cut off."""
    p = argparse.ArgumentParser(description=main.__doc__)
    p.add_argument('board', type=Path)
    p.add_argument('out', type=Path)
    for name in ('grid2', 'profile', 'frozen', 'base'):
        p.add_argument('--'+name, type=Path, required=True)
    p.add_argument('--source', type=Path, help='The board whose areas were whole, as routed. Default: the one of --base')
    p.add_argument('--via-limit', type=int)
    args = p.parse_args()
    cfg, profile = json.loads(args.grid2.read_text()), json.loads(args.profile.read_text())
    folder = args.out.resolve()/'board'
    folder.mkdir(parents=True)
    pcb = snapshot(args.board.resolve(), folder)
    cfg = sides.settle(k.LoadBoard(str(pcb)), grid2.settings(cfg))  # a board with one side keeps it
    drc_key.refill(pcb, folder/'refill.json')
    found = join(pcb, (args.source or args.base).resolve(), cfg, profile.get('power_widths'), profile.get('via_limit') if args.via_limit is None else args.via_limit)
    if not found or not (found['tied'] or found['left'] or found.get('failed')):
        return
    note = folder/class_widths.NOTE
    old = json.loads(note.read_text()) if note.is_file() else {}
    if old:
        note.write_text(json.dumps(dict(old, pours=merged(old.get('pours'), found)), indent=2, ensure_ascii=False)+'\n')
    done = subprocess.run([sys.executable, '-B', Path(__file__).with_name('assist.py'), pcb, folder.parent/'report', '--base', args.base,
                           '--profile', args.profile, '--frozen', args.frozen])
    return done.returncode if done.returncode not in (0, 2) else 0


if __name__ == '__main__':
    sys.exit(main())
