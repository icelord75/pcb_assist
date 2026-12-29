"""Vias that carry as much copper as the wide tracks they join. Geometry only, no current is computed.

The router has one size of via for all nets. Beside a track of 1 mm its wall is the bottleneck. Such a via gets a larger
drill, which mostly fits into the width of the track itself, and where that is not enough others stand around it.
"""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import pcbnew as k
import contacts
import drc_key
import net_answers
import net_classes
import barriers
from assist import snapshot
from optimize import Space, cells

COPPER, WALL = .035, .02    # mm: a usual outer layer, unless the profile knows better, and the least usual plating of a hole
WIDE = .3                   # mm of the drill. A track that asks for no more is no wide one
STEP, LARGEST = .05, .8     # mm of the drill. Two holes are better than one that is larger still
ENOUGH = .9                 # of the drill that a track asks for. For the rest no second hole is worth its place
RING, LEAST = .15, .1       # mm of copper around a larger hole: what it should have, and what it may have unless the board asks for more
FINER = .025                # mm of the ring from one try to the next
TOUCH = .005                # mm between a hole and a pad of its net. copper.audit() already objects to a hole that touches one
APART = .25                 # mm between two holes, unless the board asks for more
MORE = 3                    # vias beside the first one at most
AROUND, FARTHER = 16, 8     # directions in which they may stand, and steps of APART that they may move away for room
TRIALS = 6


def drill(width, copper=COPPER):
    """The drill in mm whose wall has the cross-section of a track of this width."""
    return round(math.ceil(round(width*copper/(math.pi*WALL)/STEP, 6))*STEP, 3)


def xy(p):
    return p.x, p.y


def uid(item):
    return item.m_Uuid.AsString()


def carried(board):
    """[(via, tracks that end or pass there)]"""
    tracks = defaultdict(list)
    for t in board.GetTracks():
        if t.GetClass() != 'PCB_VIA':
            tracks[t.GetNetCode()].append(t)
    result = []
    for via in board.GetTracks():
        if via.GetClass() == 'PCB_VIA':
            at = via.GetPosition()
            result.append((via, [t for t in tracks[via.GetNetCode()] if t.HitTest(at)]))
    return result


def widest(tracks):
    """{layer: nm} of the widest one"""
    result = {}
    for t in tracks:
        result[t.GetLayer()] = max(result.get(t.GetLayer(), 0), t.GetWidth())
    return result


def together(a, b, tracks):
    """Whether two vias of a net share the current: side by side, or on the same straight track on both layers."""
    if (a.GetPosition()-b.GetPosition()).EuclideanNorm() < (a.GetDrillValue()+b.GetDrillValue())/2+k.FromMM(2*APART):
        return True
    return len({t.GetLayer() for t in tracks if t.HitTest(b.GetPosition())}) > 1


def poured(board, via, layer, spot=None):
    """Whether one filled area of the net holds the via, and this place as well."""
    points = [via.GetPosition(), *([k.VECTOR2I(*spot)] if spot else [])]
    for zone in board.Zones():
        if zone.IsOnLayer(layer) and zone.GetNetCode() == via.GetNetCode() and not zone.GetIsRuleArea():
            fill = zone.GetFilledPolysList(layer)
            if any(all(fill.Contains(p, n) for p in points) for n in range(fill.OutlineCount())):
                return True
    return False


def wanted(board, via, tracks, copper=COPPER):
    """The drill in mm that the narrower side of this via asks for. An area counts as wide, so a thin track in it asks for nothing.

    Where every side is an area the tracks are all there is to go by."""
    width = widest(tracks)
    if len(width) > 1 and drill(max(width.values())/1e6, copper) > WIDE:
        width = {layer: w for layer, w in width.items() if not poured(board, via, layer)} or width
    return drill(min(width.values())/1e6, copper) if width else 0


def groups(board, copper=COPPER):
    """[(vias that stand together, need, have)] where a wide track changes its layer: sums of drills in mm."""
    rows = [(via, wanted(board, via, tracks, copper), tracks) for via, tracks in carried(board)]
    left, result = list(range(len(rows))), []
    while left:
        queue, members = [left.pop(0)], []
        while queue:
            members.append(n := queue.pop())
            via, _, tracks = rows[n]
            near = [m for m in left if rows[m][0].GetNetCode() == via.GetNetCode() and together(via, rows[m][0], tracks)]
            left = [m for m in left if m not in near]
            queue += near
        result.append(([rows[n][0] for n in members], max(rows[n][1] for n in members), sum(rows[n][0].GetDrillValue() for n in members)/1e6))
    return [row for row in result if row[1] > WIDE]


def short(need, have):
    return have < ENOUGH*need-.001


def audit(board, copper=COPPER):
    """dict(wide, small): places where a wide track changes its layer, and those with too little copper in the holes."""
    rows = [(need, have) for _, need, have in groups(board, copper)]
    return dict(wide=len(rows), small=sum(short(*row) for row in rows))


class Outlines(Space):
    """Space with the real outlines of the pads. Their boxes leave no room beside a round pad or a turned one."""

    def __init__(self, board, classes):
        self.pads = defaultdict(list)
        super().__init__(board, classes)

    def insert(self, t, layer, a, b, r, pad=False):
        if not pad:
            return super().insert(t, layer, a, b, r)
        gap = k.FromMM(self.classes.get(t.GetNetClassName(), {}).get('clearance', 0))
        for cell in cells(a, b, r):
            self.pads[layer, cell].append((t, gap))

    def clear(self, t, layer, a, b, w):
        if not super().clear(t, layer, a, b, w):
            return False
        gap = max(self.floor, k.FromMM(self.classes.get(t.GetNetClassName(), {}).get('clearance', 0)))
        near = {id(pad): (pad, g) for cell in cells(a, b, w//2+self.gap) for pad, g in self.pads[layer, cell]}
        line = k.SEG(k.VECTOR2I(*map(round, a)), k.VECTOR2I(*map(round, b)))
        return not any(pad.GetNetCode() != t.GetNetCode() and pad.GetEffectiveShape(layer).Collide(line, w//2+max(gap, g))
                       for pad, g in near.values())


class Room:
    """What stands where on a board: copper of other nets, holes, pads."""

    def __init__(self, board, gap, copper=COPPER):
        project = Path(board.GetFileName()).with_suffix('.kicad_pro')
        self.space = Outlines(board, net_classes.table(board, project))
        self.space.floor = k.FromMM(gap)
        self.space.gap = max(self.space.gap, self.space.floor)
        self.board = board
        self.copper = copper
        rules = board.GetDesignSettings()
        self.apart = max(k.FromMM(APART), rules.m_HoleToHoleMin)
        self.least = max(k.FromMM(LEAST), rules.m_ViasMinAnnularWidth)
        self.smallest = rules.m_ViasMinSize
        self.bare = 2*max(0, rules.m_HoleClearance-self.space.floor)  # what copper keeps from a hole, beyond what it keeps from copper
        self.edges = contacts.edge_boxes(board)
        pads = [p for fp in board.GetFootprints() for p in fp.Pads()]
        self.pads = defaultdict(list)
        for p in pads:
            self.pads[p.GetNetCode()].append(p)
        self.holes = [(xy(p.GetPosition()), max(xy(p.GetDrillSize()))/2, '') for p in pads if p.GetDrillSize().x]
        self.holes += [(xy(t.GetPosition()), t.GetDrillValue()/2, uid(t)) for t in board.GetTracks() if t.GetClass() == 'PCB_VIA']

    def layers(self, via):
        return [layer for layer in self.space.layers if via.IsOnLayer(layer)]

    def fits(self, via, at, width, hole, extra=False):
        """Whether a via of this net may stand at `at`. The one that is there itself may stay in the pad it was routed into."""
        own = uid(via)
        if contacts.in_edge(self.edges, at, max(width, hole)/2):
            return False
        if any(math.dist(at, p) < hole/2+r+self.apart for p, r, name in self.holes if name != own):
            return False
        if any(not self.space.clear(via, layer, at, at, max(width, hole+self.bare)) for layer in self.layers(via)):
            return False
        point, reach = k.VECTOR2I(*map(round, at)), width//2 if extra else hole//2+k.FromMM(TOUCH)
        for pad in self.pads[via.GetNetCode()]:
            if not extra and pad.GetDrillSize().x:
                continue
            for layer in self.layers(via):
                if pad.IsOnLayer(layer) and (shape := pad.GetEffectiveShape(layer)).Collide(point, reach) and (extra or not shape.Collide(point, via.GetDrillValue()//2)):
                    return False
        return True

    def add(self, item):
        self.board.Add(item)
        self.space.add(item)
        if item.GetClass() == 'PCB_VIA':
            self.holes.append((xy(item.GetPosition()), item.GetDrillValue()/2, uid(item)))


def diameters(room, via, hole):
    """Diameters in nm for this drill in nm, the best one first. A larger hole never gets less copper than the via has."""
    width = via.GetWidth(k.F_Cu) if hole >= via.GetDrillValue() else room.smallest
    best = max(k.FromMM(RING), (via.GetWidth(k.F_Cu)-via.GetDrillValue())//2)
    rings = [*range(best, room.least, -k.FromMM(FINER)), min(best, room.least)]
    return list(dict.fromkeys(max(width, hole+2*ring) for ring in rings))


def sizes(top, bottom):
    """Drills in nm from `top` down to above `bottom`, both in mm."""
    n = round(min(top, LARGEST)/STEP)
    return [k.FromMM(round(i*STEP, 3)) for i in range(n, 0, -1) if i*STEP > bottom+.001]


def carries(hole, copper=COPPER):
    """The width in nm of a track with the cross-section of the wall of this hole in nm."""
    return round(hole*math.pi*WALL/copper)


def spots(at, ends, step):
    """Places at this distance: on the tracks to these ends first, then all around."""
    for end in ends:
        if (far := math.dist(at, end)) >= step:
            yield tuple(round(a+(b-a)*step/far) for a, b in zip(at, end))
    for n in range(AROUND):
        yield tuple(round(a+step*f(2*math.pi*n/AROUND)) for a, f in zip(at, (math.cos, math.sin)))


def links(room, via, spot, hole, tracks, width):
    """[(layer, nm)] of the tracks that join a second via at `spot` to this one, None if there is no room for them.

    It needs none where a track goes there anyway, or an area that carries more than a link could. A link carries only the current of its own hole, so it may be as narrow as that asks for.
    """
    result, at = [], xy(via.GetPosition())
    for layer in room.layers(via):
        if any(t.GetLayer() == layer and t.GetWidth() >= min(width[layer], carries(hole, room.copper)) and t.HitTest(k.VECTOR2I(*spot)) for t in tracks):
            continue
        if width.get(layer, 0) < carries(hole, room.copper) and poured(room.board, via, layer, spot):
            continue
        if layer not in width:
            return None
        wide = next((w for w in dict.fromkeys((width[layer], min(width[layer], carries(hole, room.copper)))) if room.space.clear(via, layer, at, spot, w)), None)
        if wide is None:
            return None
        result.append((layer, wide))
    return result


def second(room, via, hole, tracks, width):
    """Put one via with this drill in nm near `via` and join them. [the via, its links], [] if there is no room."""
    at = xy(via.GetPosition())
    ends = [xy(p) for t in sorted(tracks, key=lambda t: (-t.GetWidth(), -t.GetLength())) for p in (t.GetStart(), t.GetEnd())]
    for n in range(FARTHER+1 if len(width) > 1 else 1):  # without a track on both layers only a near one shares the current
        for spot in spots(at, ends, (hole+via.GetDrillValue())/2+room.apart+1000+n*k.FromMM(APART)):
            wide = next((w for w in diameters(room, via, hole) if room.fits(via, spot, w, hole, True)), None)
            if wide is None or (joints := links(room, via, spot, hole, tracks, width)) is None:
                continue
            new = k.PCB_VIA(room.board)
            new.SetPosition(k.VECTOR2I(*spot))
            new.SetDrill(hole)
            new.SetWidth(wide)
            made = [new]
            for layer, w in joints:
                link = k.PCB_TRACK(room.board)
                link.SetLayer(layer)
                link.SetWidth(w)
                link.SetStart(via.GetPosition())
                link.SetEnd(k.VECTOR2I(*spot))
                made.append(link)
            for item in made:
                item.SetNet(via.GetNet())
                room.add(item)
            return made
    return []


def beside(room, via, least, need, have, allowed):
    """Put vias around this one until their holes are enough. `least`: a drill in nm that keeps the rules of the board. ([new objects], how many vias)"""
    result, count = [], 0
    tracks = [t for t in room.board.GetTracks() if t.GetClass() == 'PCB_TRACK' and t.GetNetCode() == via.GetNetCode() and t.HitTest(via.GetPosition())]
    width = widest(tracks)
    while short(need, have) and count < allowed:
        for hole in [*sizes(need-have, least/1e6), least]:
            if made := second(room, via, hole, tracks, width):
                break
        else:
            break
        result += made
        count += 1
        have += hole/1e6
    return result, count


def enlarge(room, via, need, copper=True):
    """Give this via the largest drill up to `need` in mm that fits. copper: its diameter may grow as well. Whether it got one."""
    for hole in sizes(need, via.GetDrillValue()/1e6):
        for width in diameters(room, via, hole):
            if (copper or width == via.GetWidth(k.F_Cu)) and room.fits(via, xy(via.GetPosition()), width, hole):
                via.SetDrill(hole)
                via.SetWidth(width)
                room.space.add(via)
                room.holes = [(p, hole/2 if name == uid(via) else r, name) for p, r, name in room.holes]
                return True
    return False


def change(board, gap, refused, most, frozen=(), copper=COPPER):
    """Enlarge the vias of a board and add others. {ID of a changed or new object: ID of the via it is for}.

    refused: {ID: times}. After the first time only the hole of the via grows, inside its own copper, after the second one it stays.
    frozen: names of nets that keep every via.
    """
    room, result = Room(board, gap, copper), {}
    spare = most-sum(t.GetClass() == 'PCB_VIA' for t in board.GetTracks()) if most is not None else math.inf
    for vias, need, have in sorted(groups(board, copper), key=lambda row: -row[1]):
        vias = sorted((v for v in vias if not v.IsLocked() and v.GetNetname() not in frozen), key=lambda v: -v.GetDrillValue())
        routed = [v.GetDrillValue() for v in vias]
        for via, old in zip(vias, routed):
            if short(need, have) and refused[uid(via)] < 2 and enlarge(room, via, need-have+old/1e6, not refused[uid(via)]):
                have += (via.GetDrillValue()-old)/1e6
                result[uid(via)] = uid(via)
        for via, old in zip(vias, routed):
            if short(need, have) and not refused[uid(via)] and spare > 0:
                made, count = beside(room, via, old, need, have, min(MORE, spare))
                spare -= count
                have += sum(item.GetDrillValue() for item in made if item.GetClass() == 'PCB_VIA')/1e6
                result.update({uid(item): uid(via) for item in made})
    return result


def key(v):
    return v['type'], v['severity'], tuple(sorted(i.get('uuid', '') for i in v['items']))


def count(report):
    """Errors, opens, and holes that are too close: KiCad only warns about these."""
    return Counter(map(key, [v for v in report['violations'] if v['severity'] == 'error' or v['type'] in ('hole_to_hole', 'holes_co_located')]
                       + report['unconnected_items']))


def blame(board, rows, changed):
    """The vias to blame for these findings: the ones they name, else the nearest one of each."""
    places = {uid(t): t.GetPosition() for t in board.GetTracks() if t.GetClass() == 'PCB_VIA' and uid(t) in changed}
    result = set()
    for v in rows:
        named = {changed[i['uuid']] for i in v['items'] if i.get('uuid') in changed}
        if not named and places:
            spots = [k.VECTOR2I_MM(i['pos']['x'], i['pos']['y']) for i in v['items'] if 'pos' in i]
            if spots:
                named = {changed[min(places, key=lambda u: min((places[u]-s).EuclideanNorm() for s in spots))]}
        result |= named or set(changed.values())
    return result


def strengthen(pcb, report, gap, most=None, frozen=(), copper=COPPER):
    """Give the vias of a finished board enough copper, in place. KiCad proves every change, `report` becomes its new one.

    The board is good without this step, so it cannot fail the run. Returns audit() of the board, None if no track is wide.
    """
    before, refused = json.loads(report.read_text()), Counter()
    for _ in range(TRIALS):
        board = k.LoadBoard(str(pcb))
        changed = change(board, gap, refused, most, frozen, copper)
        if not changed:
            break
        with tempfile.TemporaryDirectory(dir=pcb.parent) as folder:
            trial, found = Path(folder)/pcb.name, Path(folder)/'refill.json'
            for suffix in ('.kicad_pro', '.kicad_dru'):
                if (file := pcb.with_suffix(suffix)).is_file():
                    shutil.copy2(file, trial.with_suffix(suffix))
            k.SaveBoard(str(trial), board, True)
            drc_key.refill(trial, found)
            after = json.loads(found.read_text())
            bad = drc_key.extra(after, before, count)
            close = {changed[name] for name in barriers.intruders(pcb, k.LoadBoard(str(trial))) if name in changed}
            if not bad and not close:
                shutil.copy2(trial, pcb)
                shutil.copy2(found, report)
                break
            rows = [v for v in after['violations']+after['unconnected_items'] if key(v) in bad]
            for name in close | (blame(k.LoadBoard(str(trial)), rows, changed) if rows else set(changed.values()) if bad else set()):
                refused[name] += 1
    result = audit(k.LoadBoard(str(pcb)), copper)
    return result if result['wide'] else None


def tell(found):
    """The line for the log about what strengthen() has returned."""
    if found:
        print(f"Grid 2 · wide tracks change the layer at {found['wide']} places"
              + (f", at {found['small']} of them there was no room for a larger via" if found['small'] else ', all vias there are large enough'), flush=True)


def main():
    """The step after the last one that moves or widens tracks, on a copy. Writes OUT/report only when a via has changed."""
    p = argparse.ArgumentParser(description=main.__doc__)
    p.add_argument('board', type=Path)
    p.add_argument('out', type=Path)
    for name in ('grid2', 'profile', 'frozen'):
        p.add_argument('--'+name, type=Path, required=True)
    p.add_argument('--base', type=Path, help='The board to compare with in the report. Default: BOARD')
    p.add_argument('--via-limit', type=int)
    args = p.parse_args()
    cfg, limit = json.loads(args.profile.read_text()), args.via_limit
    folder = args.out.resolve()/'board'
    folder.mkdir(parents=True)
    pcb, copper = snapshot(args.board.resolve(), folder), net_answers.copper_mm(cfg, COPPER)
    found = audit(k.LoadBoard(str(pcb)), copper)
    if found['small']:
        report = folder/'refill.json'
        drc_key.refill(pcb, report)
        before = pcb.read_bytes()
        found = strengthen(pcb, report, json.loads(args.grid2.read_text())['gap_mm'], cfg.get('via_limit') if limit is None else limit,
                           json.loads(args.frozen.read_text())['copper'], copper)
        if pcb.read_bytes() != before:
            done = subprocess.run([sys.executable, '-B', Path(__file__).with_name('assist.py'), pcb, folder.parent/'report', '--base', args.base or args.board,
                                   '--profile', args.profile, '--frozen', args.frozen])
            if done.returncode not in (0, 2):
                return done.returncode
    if found and found['wide']:
        tell(found)


if __name__ == '__main__':
    sys.exit(main())
