"""What became of the answers about important nets on a routed board: where a net is thinner than its current asks for.

assist.py puts the rows into the report as `asked`. Geometry and the formula of track_current.py only. The whole net counts, thin branches
as well: nobody knows which of them carries the current.
"""
from collections import defaultdict
import math
from pathlib import Path

import pcbnew as k
import net_answers
import net_classes
import power_vias
import track_current

LEAST = .0005       # mm, less is rounding
STEP = .1           # mm between the points of a track that are looked at


def need(answer, answers):
    """{layer kind: mm, None where no track can carry the current}, {} for an answer that asks for nothing."""
    if isinstance(answer, str):
        return {}
    copper = {kind: um for kind, um in net_answers.copper(answers).items() if um}
    if 'width_mm' in answer:
        return dict.fromkeys(copper, answer['width_mm'])
    result = {}
    for kind, um in copper.items():
        try:
            result[kind] = track_current.target(answer['amps'], answers.get('rise', net_answers.RISE), {kind: um})
        except ValueError:
            result[kind] = None
    return result


def carries(mm, kind, answers):
    """A that a track of this width carries."""
    if mm <= 0:
        return 0
    um = net_answers.copper(answers)[kind] or track_current.COPPER
    return track_current.current(min(mm, track_current.WIDEST), answers.get('rise', net_answers.RISE), um, kind)


def kind_of(track):
    return 'outer' if track.GetLayer() in (k.F_Cu, k.B_Cu) else 'inner'


def xy(p):
    return [p.x/1e6, p.y/1e6]


def points(track, step=STEP):
    """Places along the middle of a track or an arc, `step` mm apart at most, both ends included."""
    a, b = power_vias.xy(track.GetStart()), power_vias.xy(track.GetEnd())
    count = max(2, math.ceil(track.GetLength()/k.FromMM(step)))
    if track.GetClass() != 'PCB_ARC':
        return [tuple(round(p+(q-p)*n/count) for p, q in zip(a, b)) for n in range(count+1)]
    x, y = power_vias.xy(track.GetCenter())
    first, turn, r = track.GetArcAngleStart().AsRadians(), track.GetAngle().AsRadians(), track.GetRadius()
    return [a, *((round(x+r*math.cos(w)), round(y+r*math.sin(w))) for w in (first+turn*n/count for n in range(1, count))), b]


def poured(board, track):
    """Whether one filled area of the net holds the whole track. The area carries the current there."""
    line = [k.VECTOR2I(*p) for p in points(track)]
    line.insert(1, line.pop())      # mostly an end is outside
    for zone in board.Zones():
        if zone.GetNetCode() == track.GetNetCode() and zone.IsOnLayer(track.GetLayer()) and not zone.GetIsRuleArea():
            fill = zone.GetFilledPolysList(track.GetLayer())
            if any(all(fill.Contains(p, n) for p in line) for n in range(fill.OutlineCount())):
                return True
    return False


def filled(board):
    """Names of the nets with copper in an area."""
    return {z.GetNetname() for z in board.Zones() if not z.GetIsRuleArea() and any(z.GetFilledPolysList(layer).OutlineCount() for layer in z.GetLayerSet().CuStack())}


def around(board):
    """What stands beside the tracks, with the clearances that KiCad asks for."""
    project, rules = Path(board.GetFileName()).with_suffix('.kicad_pro'), board.GetDesignSettings()
    space = power_vias.Outlines(board, net_classes.table(board, project))
    space.floor = max(rules.m_MinClearance, 0 if project.exists() else rules.m_NetSettings.GetDefaultNetclass().GetClearance())
    space.gap = max(space.gap, space.floor)
    return space


def together(tracks):
    """The tracks of a net that touch each other at their ends on the same layer."""
    ends, left, result = defaultdict(list), dict(enumerate(tracks)), []
    for n, t in left.items():
        for p in (t.GetStart(), t.GetEnd()):
            ends[t.GetLayer(), p.x, p.y].append(n)
    while left:
        queue, place = [next(iter(left))], []
        while queue:
            if t := left.pop(queue.pop(), None):
                place.append(t)
                for p in (t.GetStart(), t.GetEnd()):
                    queue += ends[t.GetLayer(), p.x, p.y]
        result.append(place)
    return result


def place(tracks, mm, space, pads):
    """One narrow place for the report. tight: something else is so near that a track of the full width has no room."""
    layer = tracks[0].GetLayer()
    names = {f'{pad.GetParentFootprint().GetReference()}.{pad.GetNumber()}' for t in tracks for pad in pads
             if pad.IsOnLayer(layer) and (pad.HitTest(t.GetStart()) or pad.HitTest(t.GetEnd()))}
    def fits(t):
        line = points(t) if t.GetClass() == 'PCB_ARC' else [power_vias.xy(t.GetStart()), power_vias.xy(t.GetEnd())]
        return all(space.clear(t, layer, a, b, k.FromMM(mm)) for a, b in zip(line, line[1:]))
    tight = not all(map(fits, tracks))
    return dict(layer=k.LayerName(layer), width=round(min(t.GetWidth() for t in tracks)/1e6, 3), need=mm, mm=round(sum(t.GetLength() for t in tracks)/1e6, 3),
                pads=sorted(names), tight=tight, locked=any(t.IsLocked() for t in tracks), lines=[xy(t.GetStart())+xy(t.GetEnd()) for t in tracks])


def audit(board, answers):
    """dict(rise, copper, nets={net: row}) with every net that has an answer, the ones that fall short first.

    row: answer, need {outer, inner}, state, total and below in mm, share (% of the length at full width), locked (mm of below), poured (mm
        inside an area of the net), zone (whether it has a filled area at all), weakest in mm and amps of the track outside of areas that carries
        least, places, vias (where a wide track changes its layer) and small (those with too thin a wall, places as well).

    state: 'unknown' and 'usual' as answered, 'none' without copper, 'area' when no track on the layer it uses can carry the current, 'short'
    or 'full'. An area without any tracks is 'full', nobody checks whether it is enough.
    """
    answers = net_answers.validate(answers)
    thick = net_answers.copper(answers)
    if board.GetCopperLayerCount() > 2 and thick['inner'] is None:      # answered for a board without inner layers
        answers = dict(answers, copper=dict(thick, inner=track_current.COPPER))
    tracks, vias, result = defaultdict(list), defaultdict(list), {}
    for t in board.GetTracks():
        if t.GetClass() != 'PCB_VIA' and t.GetLength() >= k.FromMM(2*LEAST):
            tracks[t.GetNetname()].append(t)
    nets = answers.get('nets', {})
    zones = filled(board)
    space, pads = None, defaultdict(list)
    if net_answers.said(answers) and tracks:
        copper = net_answers.copper(answers)['outer']/1000
        space = around(board)
        for pad in board.GetPads():
            pads[pad.GetNetname()].append(pad)
        for members, wide, have in power_vias.groups(board, copper):
            vias[members[0].GetNetname()].append((members, wide, have))
    for net, answer in nets.items():
        wanted = need(answer, answers)
        row = result[net] = dict(answer=answer, need=wanted, total=0, below=0, share=None, locked=0, poured=0, zone=net in zones, weakest=None, amps=None, places=[], vias=0, small=[])
        narrow, over = [], False
        for t in tracks[net]:
            mm, width = t.GetLength()/1e6, t.GetWidth()/1e6
            kind = kind_of(t)
            row['total'] += mm
            if row['zone'] and poured(board, t):
                row['poured'] += mm
                continue
            amps = carries(width, kind, answers)
            if row['amps'] is None or (amps, width) < (row['amps'], row['weakest']):
                row['amps'], row['weakest'] = amps, width
            goal = wanted.get(kind)
            over |= kind in wanted and goal is None
            if goal and width < goal-LEAST:
                row['below'] += mm
                row['locked'] += mm if t.IsLocked() else 0
                narrow.append(t)
        if wanted:
            for group in together(narrow):
                row['places'].append(place(group, wanted[kind_of(group[0])], space, pads[net]))
            row['places'].sort(key=lambda p: (p['width'], -p['mm'], p['lines']))
            row['vias'] = len(vias[net])
            row['small'] = [dict(xy=xy(members[0].GetPosition()), count=len(members), need=wide, have=round(have, 3))
                            for members, wide, have in vias[net] if power_vias.short(wide, have)]
        row['state'] = (answer if isinstance(answer, str) else 'none' if not row['total'] and not row['zone'] else 'area' if over else
                        'short' if row['places'] or row['small'] else 'full')
        if row['total'] and wanted:
            row['share'] = min(99, math.floor(100*(1-row['below']/row['total']))) if row['below'] else 100
        for key in ('total', 'below', 'locked', 'poured'):
            row[key] = round(row[key], 3)
        if row['amps'] is not None:
            row['amps'], row['weakest'] = round(row['amps'], 2), round(row['weakest'], 3)
    order = ('short', 'area', 'none', 'full', 'unknown', 'usual')
    return dict(rise=answers.get('rise', net_answers.RISE), copper=net_answers.copper(answers),
                nets=dict(sorted(result.items(), key=lambda item: (order.index(item[1]['state']), item[0]))))
