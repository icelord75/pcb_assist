"""A new board keeps the wide gaps between groups of nets."""
from io import StringIO
import json
import os
import shutil
import subprocess
import sys
import time

import pcbnew as k
import pytest

import assist
import barriers
import desktop_runtime
import grid2
from freeze import capture
from grid_rules import settings
import optimize
import place_compare
from project_paths import NATIVE
import replace_parts
import run_state
import seed_race
from test_place_compare import drawn, fake, quick, row, sample, saved  # noqa: F401


def build(parts, tracks=(), areas=()):
    """parts: {ref: [(net, x, y)]} with round pads of 1 mm on both sides. tracks: (net, layer, width, *points). areas: (net, layer, x0, y0, x1, y1)."""
    b = k.BOARD()

    def net(name):
        if name and not b.FindNet(name):
            b.Add(k.NETINFO_ITEM(b, name))
        return b.FindNet(name)
    for ref, pads in parts.items():
        fp = k.FOOTPRINT(b)
        fp.SetReference(ref)
        for i, (name, x, y) in enumerate(pads):
            p = k.PAD(fp)
            p.SetNumber(str(i+1))
            p.SetShape(k.PAD_SHAPE_CIRCLE)
            p.SetSize(k.VECTOR2I_MM(1, 1))
            p.SetAttribute(k.PAD_ATTRIB_PTH)
            p.SetDrillSize(k.VECTOR2I_MM(.5, .5))
            p.SetLayerSet(k.PAD.PTHMask())
            p.SetPosition(k.VECTOR2I_MM(x, y))
            p.SetNet(net(name))
            fp.Add(p)
        b.Add(fp)
    for name, layer, width, *points in tracks:
        for a, z in zip(points, points[1:]):
            t = k.PCB_TRACK(b)
            t.SetLayer(layer)
            t.SetWidth(k.FromMM(width))
            t.SetStart(k.VECTOR2I_MM(*a))
            t.SetEnd(k.VECTOR2I_MM(*z))
            t.SetNet(net(name))
            b.Add(t)
    for name, layer, x0, y0, x1, y1 in areas:
        z = k.ZONE(b)
        z.SetLayer(layer)
        z.SetNet(net(name))
        z.Outline().NewOutline()
        for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            z.Outline().Append(k.FromMM(x), k.FromMM(y))
        b.Add(z)
    return b


def rail(net, y, x0=0, x1=20, layer=k.F_Cu):
    return net, layer, .5, (x0, y), (x1, y)


def ends(**rows):
    """Two parts for every net, one at each end of its row."""
    return {f'{name}{side}': [(name, x, y)] for name, y in rows.items() for side, x in enumerate((0, 20))}


def of(tmp_path, board, **kw):
    path = tmp_path/'board.kicad_pcb'
    k.SaveBoard(str(path), board)
    return barriers.kept(path, **kw)


MAINS = dict(A=0, B=1.5, L=5.5)  # A and B are 0.5 mm apart by their pads, L is 3 mm from B


def test_a_lonely_net_is_found_and_must_keep_its_gap(tmp_path):
    watch = of(tmp_path, build(ends(**MAINS), [rail(name, y) for name, y in MAINS.items()]))
    assert watch['groups'] == [['A', 'B'], ['L']] and [(row[:2], row[3:]) for row in watch['gaps']] == [([0, 1], ['B', 'L'])]
    assert watch['gaps'][0][2] == pytest.approx(3, abs=.01) and '2 groups' in barriers.told(watch) and 'A and 1 more; L' in barriers.told(watch)

    def moved(y):
        return barriers.lost(build(ends(**MAINS), [rail('A', 0), rail('B', 1.5), ('L', k.F_Cu, .5, (0, 5.5), (5, y), (15, y), (20, 5.5))]), watch)
    assert moved(5.5) == moved(4.8) == '' and 'B and L are only 2.0 mm apart, their circuits have 3.0 mm' in moved(4)
    # A is no neighbour of L on the board of the user, but it belongs to the same circuit as B.
    assert 'A and L are only 0.5 mm' in barriers.lost(build(ends(A=4, B=2, L=5.5), [rail('A', 4), rail('B', 2), rail('L', 5.5)]), watch)
    assert barriers.lost(build(ends(**MAINS)), {}) == ''


@pytest.mark.parametrize('rows,parts,tracks', [
    (dict(A=0, B=1.5, C=3), {}, [('A', 0), ('B', 1.5), ('C', 3)]),              # a chain of near nets is one circuit
    (dict(A=0, B=2.9), {}, [('A', 0), ('B', 2.9)]),                              # 1.9 mm
    (dict(A=0, B=1.5), {'J1': [('N', 0, 9)]}, [('A', 0), ('B', 1.5)]),           # a net of one pad has no copper to keep away
    (dict(A=0, B=1.5), {'J1': [('unconnected-(J1-Pad1)', 0, 9), ('unconnected-(J1-Pad1)', 20, 9)]}, [('A', 0), ('B', 1.5), ('unconnected-(J1-Pad1)', 9)])])
def test_ordinary_boards_have_no_groups(tmp_path, rows, parts, tracks):
    assert of(tmp_path, build(ends(**rows) | parts, [rail(*t) for t in tracks])) == {}


def test_the_pads_of_one_part_do_not_count(tmp_path):
    # The pads of an optocoupler are 1.4 mm apart, its maker has chosen that. The tracks to them are 3 mm apart, and that is up to the user.
    single = {'A0': [('A', 0, 0)], 'L0': [('L', 20, 0)]}
    tracks = [('A', k.F_Cu, .2, (0, 0), (8, 0)), ('A', k.F_Cu, .2, (8, 0), (8, 5)), ('L', k.F_Cu, .2, (20, 0), (12, 0)), ('L', k.F_Cu, .2, (12, 0), (12, 5))]
    ends_ = [('A', 8, 5), ('L', 12, 5)], [('A', 8, 5), ('A', 8, 7.4), ('L', 10.4, 7.4), ('L', 12, 5)]
    routed = [*tracks, ('A', k.F_Cu, .2, (8, 5), (8, 7.4)), ('L', k.F_Cu, .2, (12, 5), (12, 7.4), (10.4, 7.4))]
    watch = of(tmp_path, build(single | {'U1': ends_[0]}, tracks))
    assert watch['groups'] == [['A'], ['L']]
    assert barriers.lost(build(single | {'U1': ends_[1]}, tracks), watch) == ''        # 1.4 mm in one part
    assert 'only 1.4 mm' in barriers.lost(build(single | {'U1': ends_[1][:2], 'U2': ends_[1][2:]}, tracks), watch)
    assert 'only 1.8 mm' in barriers.lost(build(single | {'U1': ends_[1]}, routed), watch)  # a track to the pad of the other circuit


def test_a_net_tie_joins_its_circuits(tmp_path):
    board = build(ends(**MAINS) | {'NT1': [('A', 30, 0), ('L', 30, 9)]}, [rail('A', 0), rail('B', 1.5), rail('L', 5.5), rail('A', 0, 20, 30), ('L', k.F_Cu, .5, (20, 5.5), (30, 9))])
    assert len(of(tmp_path, board)['groups']) == 2
    board.FindFootprintByReference('NT1').AddNetTiePadGroup('1, 2')
    assert of(tmp_path, board) == {}


def test_areas_arcs_and_layers(tmp_path):
    base = [rail(name, y) for name, y in MAINS.items()]
    watch = of(tmp_path, build(ends(**MAINS), base))
    def below(x):
        return barriers.lost(build(ends(**MAINS), [*base, ('L', k.B_Cu, .5, (5, 5.5), (x, 1.5))]), watch)
    assert below(5) == '' and 'only 1.5 mm' in below(2.25)                       # the board is between two tracks, but a pin goes through it

    poured = build(ends(**MAINS), base, [('L', k.F_Cu, 3, 2.75, 17, 8)])
    k.ZONE_FILLER(poured).Fill(poured.Zones())
    assert 'B and L are only 1.0 mm' in barriers.lost(poured, watch) and barriers.lost(poured, watch, areas=False) == ''

    arc = k.PCB_ARC(poured)
    arc.SetLayer(k.F_Cu)
    arc.SetWidth(k.FromMM(.5))
    arc.SetStart(k.VECTOR2I_MM(5, 5.5))
    arc.SetMid(k.VECTOR2I_MM(8, 2.5))
    arc.SetEnd(k.VECTOR2I_MM(11, 5.5))
    arc.SetNet(poured.FindNet('L'))
    curved = build(ends(**MAINS), base)
    arc.SetNet(curved.FindNet('L'))
    curved.Add(arc)
    assert '0.5 mm' in barriers.lost(curved, watch)                              # the chord alone would keep the 3 mm


def test_crossing_tracks_have_no_gap(tmp_path):
    cross = {'A0': [('A', 0, 0)], 'A1': [('A', 20, 0)], 'L0': [('L', 10, -9)], 'L1': [('L', 10, 9)]}
    tracks = [('A', k.F_Cu, .5, (0, 0), (20, 0)), ('L', k.F_Cu, .5, (10, -9), (10, 9))]
    assert of(tmp_path, build(cross, tracks)) == {}
    round_ = ('L', k.F_Cu, .5, (10, -9), (30, -9), (30, 9), (10, 9))
    assert 'only 0.0 mm' in barriers.lost(build(cross, tracks), of(tmp_path, build(cross, [tracks[0], round_])))


def test_a_net_without_tracks_has_no_gaps_yet(tmp_path):
    names = {f'N{i}': 1.5*i for i in range(12)}
    board = build(ends(**names, S=25), [rail(name, y) for name, y in names.items()])
    assert of(tmp_path, board) == {}


def test_nobody_can_tell_from_an_unfinished_board(tmp_path):
    with pytest.raises(ValueError, match='2 connections of your board are missing'):
        of(tmp_path, build(ends(**MAINS), [rail('A', 0)]))
    board = build(ends(**MAINS), [rail(name, y) for name, y in MAINS.items()], [('A', k.F_Cu, 3, -9, 17, -3)])
    with pytest.raises(ValueError, match='not filled'):
        of(tmp_path, board, filled=False)
    assert len(of(tmp_path, board)['groups']) == 2
    inside = build(ends(**MAINS), [rail(name, y) for name, y in MAINS.items()])
    zone = k.ZONE(inside.FindFootprintByReference('L0'))
    zone.SetLayer(k.F_Cu)
    zone.SetNet(inside.FindNet('L'))
    zone.Outline().NewOutline()
    for x, y in ((3, 7), (17, 7), (17, 9)):
        zone.Outline().Append(k.FromMM(x), k.FromMM(y))
    inside.FindFootprintByReference('L0').Add(zone)
    with pytest.raises(ValueError, match='not filled'):
        of(tmp_path, inside, filled=False)


def watched(monkeypatch, answers):
    """improve() with a gap to keep. answers: {pads alone: [text for each call]}"""
    monkeypatch.setattr(barriers, 'settle', lambda pcb, filled: dict(groups=[['A'], ['L']], gaps=[[0, 1, 3, 'A', 'L']], areas=[]))
    monkeypatch.setattr(barriers, 'lost', lambda board, watch, areas=True: answers[areas].pop(0) if answers[areas] else '')


def test_the_command_refuses_a_lost_gap(tmp_path, monkeypatch, capsys, quick):  # noqa: F811
    src = saved(tmp_path, sample())
    drawn(monkeypatch)
    monkeypatch.setattr(place_compare, 'route', fake([row(), row(length=700), row(length=800)]))
    watched(monkeypatch, {False: [], True: ['A and L are only 0.3 mm apart']})
    result = replace_parts.improve(src, tmp_path/'out')
    text = capsys.readouterr().out
    assert result['chosen'] == 2 and result['tries'][0]['refused'] == 'A and L are only 0.3 mm apart' and 'New places 1 refused: A and L' in text
    assert 'keeps 2 groups' in text and json.loads((tmp_path/'out/result.json').read_text())['gaps']['groups'] == [['A'], ['L']]


def test_places_that_lose_a_gap_are_not_routed(tmp_path, monkeypatch, capsys, quick):  # noqa: F811
    src = saved(tmp_path, sample())
    monkeypatch.setattr(place_compare, 'route', fake([row()]*9))
    watched(monkeypatch, {False: ['too near']*9, True: []})
    result = replace_parts.improve(src, tmp_path/'out')
    assert result['chosen'] is None and 'no new ones keep the gaps' in capsys.readouterr().out and not (tmp_path/'out/routes').exists()


def test_a_board_that_tells_nothing_is_no_reason_to_stop(tmp_path, monkeypatch, capsys, quick):  # noqa: F811
    src = saved(tmp_path, sample())
    drawn(monkeypatch)
    monkeypatch.setattr(place_compare, 'route', fake([row(), row(length=700), row(length=800)]))

    def kept(pcb, filled):
        raise ValueError('3 connections of your board are missing')
    monkeypatch.setattr(barriers, 'settle', kept)
    result = replace_parts.improve(src, tmp_path/'out')
    assert result['chosen'] == 1 and result['gaps'] is None
    assert capsys.readouterr().out.count('Gaps between nets cannot be compared: 3 connections') == 2  # at the start and beside the result


def test_without_routing_the_pads_are_checked(tmp_path, monkeypatch, capsys, quick):  # noqa: F811
    src = saved(tmp_path, sample())
    watched(monkeypatch, {False: ['', 'too near'], True: []})
    replace_parts.main([str(src), str(tmp_path/'out'), '--place-only'])
    result = json.loads((tmp_path/'out/result.json').read_text())
    assert result['gaps']['groups'] == [['A'], ['L']] and [row.get('refused') for row in result['tries'] if 'board' in row][:2] == [None, 'too near']
    assert 'New places' in capsys.readouterr().out


def framed(board, x0=-3, y0=-3, x1=23, y1=12):
    line = k.PCB_SHAPE(board, k.SHAPE_T_RECT)
    line.SetLayer(k.Edge_Cuts)
    line.SetStart(k.VECTOR2I_MM(x0, y0))
    line.SetEnd(k.VECTOR2I_MM(x1, y1))
    board.Add(line)
    return board


def solve(tmp_path, router, board, watch, name, **more):
    """The board routed by the program itself, without the steps of KiCad."""
    path = tmp_path/f'{name}.kicad_pcb'
    k.SaveBoard(str(path), grid2.bare(board, True))
    barriers.remember(watch, path)
    b, cfg, text = k.LoadBoard(str(path)), settings(dict(width_mm=.5, **more)), StringIO()
    grid2.export(b, cfg, text)
    run = subprocess.run([router, tmp_path/name, '7', '500', '.2', '.5', '.2', '.2', '60', '--smooth'], input=text.getvalue(), text=True, capture_output=True, cwd=tmp_path)
    assert run.returncode == 0, run.stderr
    with (tmp_path/name).open() as paths:
        grid2.apply(b, cfg, paths)
    return b, text.getvalue(), run.stderr


@pytest.fixture(scope='module')
def router(tmp_path_factory):
    if not shutil.which('g++'):
        pytest.skip('Needs g++')
    return desktop_runtime.program(NATIVE/'grid2.cpp', tmp_path_factory.mktemp('native')/'router')


def test_the_router_leads_around_another_group(tmp_path, router):
    pins = dict(A0=[('A', 0, 0)], A1=[('A', 20, 0)], B0=[('B', 0, 1.5)], B1=[('B', 20, 1.5)], L0=[('L', 10, 4.5)], L1=[('L', 10, 11)])
    board = framed(build(pins, [rail('A', 0), ('B', k.F_Cu, .5, (0, 1.5), (4, 0.9), (16, 0.9), (20, 1.5)), ('L', k.F_Cu, .5, (10, 4.5), (10, 11))]), y1=14)
    watch = of(tmp_path, board)
    assert watch['groups'] == [['A', 'B'], ['L']] and watch['gaps'][0][2] == pytest.approx(2.85, abs=.02)
    free, text, _ = solve(tmp_path, router, board, {}, 'free')
    assert 'apart' not in text and 'only 2.3 mm' in barriers.lost(free, watch)        # straight on
    held, text, said = solve(tmp_path, router, board, watch, 'held')
    assert '\napart 0 1 ' in text and '@barrier_pass' in said and barriers.lost(held, watch) == ''


def test_the_router_stays_out_of_an_area_of_another_group(tmp_path, router):
    pins = dict(A0=[('A', 0, 0)], A1=[('A', 20, 0)], L0=[('L', 0, 11)], L1=[('L', 20, 11)])
    board = framed(build(pins, [rail('A', 0), ('L', k.F_Cu, .5, (0, 11), (0, 14), (20, 14), (20, 11))], [('A', k.F_Cu, 4, -1, 16, 9.5)]), y1=16)
    k.ZONE_FILLER(board).Fill(board.Zones())
    watch = of(tmp_path, board)
    assert watch['areas'] and watch['areas'][0][1:] == [0, [1], 'A']
    free, *_ = solve(tmp_path, router, board, {}, 'free')
    held, text, _ = solve(tmp_path, router, board, watch, 'held')
    assert '\npool 0 0 1 1 ' in text
    for b, near in ((free, True), (held, False)):
        k.ZONE_FILLER(b).Fill(b.Zones())
        assert bool(barriers.lost(b, watch)) == near
    # A group that already lies inside the outline has its gap from the area itself, so nothing is closed to it.
    inside = framed(build(pins, [rail('A', 0), ('L', k.F_Cu, .5, (0, 11), (20, 11))], [('A', k.F_Cu, 4, -1, 16, 11)]), y1=16)
    inside.Zones()[0].SetLocalClearance(k.FromMM(2.5))
    k.ZONE_FILLER(inside).Fill(inside.Zones())
    assert of(tmp_path, inside)['groups'] and of(tmp_path, inside)['areas'] == []


def test_a_gap_that_cannot_be_kept_still_gives_a_board(tmp_path, router):
    pins = dict(A0=[('A', 0, 0)], A1=[('A', 20, 0)], L0=[('L', 0, 4)], L1=[('L', 20, 4)])
    board = framed(build(pins, [rail('A', 0), rail('L', 4)]), y0=-1.5, y1=5.5)
    watch = of(tmp_path, board)
    watch['gaps'][0][2] = 6
    held, _, said = solve(tmp_path, router, board, watch, 'held')
    held.BuildConnectivity()
    assert '@barrier ' in said and barriers.lost(held, watch) and not held.GetConnectivity().GetUnconnectedCount(False)


def test_wrong_gaps_stop_the_router(tmp_path, router):
    for line in ('group 0 1', 'group 1 40', 'apart 1 0 2000', 'apart 0 1 0', 'pool 0 1 1 1 3 0 0 1 0 1 1', 'pool 0 0 1 1 2 0 0 1 0', 'apart'):
        run = subprocess.run([router, tmp_path/'no', '7', '500', '.2', '.5', '.2', '.2', '60'], input=f'0 20 0 20\n{line}\n', text=True, capture_output=True, cwd=tmp_path)
        assert run.returncode == 3, line


def test_the_note_beside_a_copy(tmp_path):
    board = build(ends(**MAINS), [rail(name, y) for name, y in MAINS.items()])
    watch = of(tmp_path, board)
    pcb = tmp_path/'board.kicad_pcb'
    barriers.remember(watch, pcb)
    assert barriers.read(pcb) == watch == barriers.settle(pcb)
    (tmp_path/'copy').mkdir()
    assert barriers.read(assist.snapshot(pcb, tmp_path/'copy')) == watch
    # A route that has used up some of the gap does not become the new measure, a user who moves nets closer does.
    near = lambda y: k.SaveBoard(str(pcb), build(ends(A=0, B=1.5, L=5.5), [rail('A', 0), rail('B', 1.5), ('L', k.F_Cu, .5, (0, 5.5), (5, y), (15, y), (20, 5.5))]))  # noqa: E731
    near(4.8)
    assert barriers.settle(pcb) == watch
    near(4.1)
    assert barriers.settle(pcb)['gaps'][0][2] == pytest.approx(2.1, abs=.02)
    k.SaveBoard(str(pcb), build(ends(**MAINS)))
    assert barriers.settle(pcb) == watch                                         # nothing is drawn, so only the note can tell
    for text in ('{', '[]', '{"groups": [["A"]], "gaps": [[0, 1, 3, "A", "B"]], "areas": []}', '{"groups": [[1], ["B"]], "gaps": [], "areas": []}', '{"groups": [["A"], ["B"]], "gaps": [], "areas": [["x", 0, [1]]]}'):
        barriers.note(pcb).write_text(text)
        with pytest.raises(ValueError, match='board.drawn-gaps.json cannot be read'):
            barriers.read(pcb)
        assert barriers.settle(pcb) == {}                                        # no reason to stop, and nothing drawn to measure
    barriers.remember({}, pcb)
    assert not barriers.note(pcb).exists() and barriers.read(pcb) == {}


def test_the_report_names_a_lost_gap(tmp_path):
    pcb = tmp_path/'board.kicad_pcb'
    watch = of(tmp_path, framed(build(ends(**MAINS), [rail(name, y) for name, y in MAINS.items()])))
    k.SaveBoard(str(pcb), framed(build(ends(**MAINS), [rail('A', 0), rail('B', 1.5), ('L', k.F_Cu, .5, (0, 5.5), (5, 3), (15, 3), (20, 5.5))])))
    assert 'gaps' not in assist.view(k.LoadBoard(str(pcb)), {})
    barriers.remember(watch, pcb)
    after = assist.view(k.LoadBoard(str(pcb)), {})
    assert not after['issues'] and [barriers.words(row) for row in after['gaps']] == ['B ↔ L · 1.00 < 2.41 mm']  # a warning: a board may have no room
    assert barriers.worse({}, after) == after['gaps'] and not barriers.worse(after, after) and not barriers.worse(after, {})
    barriers.note(pcb).write_text('{')
    assert 'gaps' not in assist.view(k.LoadBoard(str(pcb)), {})


def test_a_gap_that_the_program_has_lost_stays_the_measure(tmp_path):
    def drawn(y):
        return build(ends(**MAINS), [rail('A', 0), rail('B', 1.5), ('L', k.F_Cu, .5, (0, 5.5), (5, y), (15, y), (20, 5.5))])
    watch, pcb = of(tmp_path, drawn(5.5)), tmp_path/'routed.kicad_pcb'
    for y in (4.1, 3):                                                           # at 1 mm the groups would even become one
        k.SaveBoard(str(pcb), drawn(y))
        barriers.remember(barriers.result(drawn(y), watch), pcb)
        assert barriers.settle(pcb)['gaps'] == watch['gaps']
        k.SaveBoard(str(pcb), drawn(4.5))
        assert barriers.settle(pcb)['gaps'] == watch['gaps']                     # better than that is no reason either
    k.SaveBoard(str(pcb), drawn(4.1))
    barriers.remember(barriers.result(drawn(4.3), watch), pcb)
    assert barriers.settle(pcb)['gaps'][0][2] == pytest.approx(2.1, abs=.02)      # the user has moved it closer still
    assert 'left' not in barriers.result(drawn(5.5), barriers.result(drawn(3), watch))


def test_new_nets_and_areas_join_the_groups(tmp_path):
    pcb, base = tmp_path/'board.kicad_pcb', [rail(name, y) for name, y in MAINS.items()]
    old = of(tmp_path, build(ends(**MAINS), base))

    def now(rows, tracks=(), areas=()):
        k.SaveBoard(str(pcb), build(ends(**MAINS | rows), [*base, *(rail(*t) for t in tracks)], areas))
        barriers.remember(old, pcb)
        return barriers.settle(pcb)
    assert now({}) == old
    assert now(dict(N=7)) == old                                                 # nothing drawn yet
    near = now(dict(N=7), [('N', 7)])
    assert near['groups'] == [['A', 'B'], ['L', 'N']] and near['gaps'] == old['gaps']
    lone = now(dict(N=9, M=10.5), [('N', 9), ('M', 10.5)])
    assert lone['groups'] == [['A', 'B'], ['L'], ['M', 'N']] and [row[:2]+row[3:] for row in lone['gaps']] == [[0, 1, 'B', 'L'], [0, 2, 'B', 'N'], [1, 2, 'L', 'N']]
    both = now(dict(N=3.5), [('N', 3.5)])                                        # 1 mm from each: the user has joined them
    assert both == {}
    poured = now({}, areas=[('L', k.B_Cu, 3, 12, 17, 16)])
    assert poured['areas'] and poured['areas'][0][1:] == [1, [0], 'L']


@pytest.mark.parametrize('drawn', [True, False])
def test_an_area_may_get_another_net(tmp_path, drawn):
    pins, tracks = ends(**MAINS), [rail(name, y) for name, y in MAINS.items()]
    old = of(tmp_path, build(pins, tracks, [('L', k.B_Cu, 3, 12, 17, 16)]))
    assert old['areas']
    board = framed(build(pins | ends(N=9), tracks if drawn else (), [('N', k.B_Cu, 3, 12, 17, 16)]), y1=18)
    pcb = tmp_path/'board.kicad_pcb'
    k.SaveBoard(str(pcb), board)
    text = json.loads(json.dumps(old))
    text['areas'][0][0] = board.Zones()[0].m_Uuid.AsString()
    barriers.remember(text, pcb)
    out = StringIO()
    grid2.export(k.LoadBoard(str(pcb)), settings({}), out) if not drawn else barriers.settle(pcb)
    assert '\npool' not in out.getvalue()


def test_wider_tracks_stay_narrow_only_beside_the_other_group(tmp_path):
    def rows(l, m=11, width=.2):
        return [('A', k.F_Cu, .5, (0, 0), (20, 0)), ('L', k.F_Cu, width, (0, 8), (6, 8), (6, l), (12, l), (12, 8), (20, 8)), ('M', k.F_Cu, width, (0, m), (20, m))]
    pins = ends(A=0, L=8, M=11)
    for l, least in ((3, 2.65), (2.3, 1.95)):                                     # the gap is fine, or lost already
        before = build(pins, rows(l))
        watch = dict(groups=[['L', 'M'], ['A']], gaps=[[0, 1, 2.65, 'L', 'A']], areas=[])
        after = build(pins, rows(l, width=2))
        for new, own in zip(after.GetTracks(), before.GetTracks()):
            new.SetUuidDirect(own.m_Uuid) if hasattr(new, 'SetUuidDirect') else None
        held = optimize.crowded(before, after, watch)
        assert held and {row[0] for row in held} == {'L'}
        assert all(min(a[1], b[1])/1e6 < 3.4 for _, _, a, b in held)


@pytest.mark.skipif(not shutil.which('kicad-cli'), reason='Needs KiCad CLI')
@pytest.mark.parametrize('y', [3.2, 2.4])
def test_a_short_gap_does_not_stop_the_other_widths(tmp_path, y):
    pins = ends(A=0, L=8, M=13)
    board = framed(build(pins, [('A', k.F_Cu, .2, (0, 0), (20, 0)), ('L', k.F_Cu, .2, (0, 8), (6, 8), (6, y), (12, y), (12, 8), (20, 8)), ('M', k.F_Cu, .2, (0, 13), (20, 13))]), y1=16)
    pcb = tmp_path/'board.kicad_pcb'
    k.SaveBoard(str(pcb), board)
    barriers.remember(dict(groups=[['L', 'M'], ['A']], gaps=[[0, 1, 3.7, 'L', 'A']], areas=[]), pcb)
    (tmp_path/'profile.json').write_text(json.dumps(dict(power_widths=dict(L=1.0, M=1.0))))
    (tmp_path/'frozen.json').write_text(json.dumps(capture(board, [])))
    run = subprocess.run([sys.executable, '-B', optimize.__file__, pcb, tmp_path/'out', '--class-widths', '--profile', tmp_path/'profile.json', '--frozen', tmp_path/'frozen.json'],
                         text=True, capture_output=True, timeout=300)
    assert run.returncode in (0, 2), run.stdout+run.stderr
    result = k.LoadBoard(str(tmp_path/'out/report/board.kicad_pcb'))
    width = {name: sorted({round(t.GetWidth()/1e6, 2) for t in result.GetTracks() if t.GetNetname() == name}) for name in 'ALM'}
    assert width['A'] == [.2] and width['M'] == [1.0] and width['L'][0] == .2 and width['L'][-1] == 1.0, run.stdout
    before, after = (assist.view(k.LoadBoard(str(p)), {}) for p in (pcb, tmp_path/'out/report/board.kicad_pcb'))
    assert not barriers.worse(before, after)


def test_the_nets_that_the_program_has_drawn_are_no_wish_of_the_user(tmp_path):
    pcb, base = tmp_path/'board.kicad_pcb', [rail(name, y) for name, y in MAINS.items()]
    old = of(tmp_path, build(ends(**MAINS), base))
    routed = build(ends(**MAINS | dict(N=3.5)), [*base, rail('N', 3.5)])          # 1 mm from both groups
    k.SaveBoard(str(pcb), routed)
    barriers.remember(barriers.result(routed, old), pcb)
    for _ in range(2):
        again = barriers.settle(pcb)
        assert again['free'] == ['N'] and again['groups'] == old['groups'] and again['gaps'] == old['gaps']
        barriers.remember(barriers.result(routed, again), pcb)


def test_every_pair_of_groups_is_settled_on_its_own(tmp_path):
    rows, pcb = dict(A=0, L=5, M=10), tmp_path/'board.kicad_pcb'

    def drawn(l=5, m=10, name='M'):
        return build(ends(**{'A': 0, 'L': 5, name: 10}), [rail('A', 0), ('L', k.F_Cu, .5, (0, 5), (5, l), (15, l), (20, 5)), (name, k.F_Cu, .5, (0, 10), (5, m), (15, m), (20, 10))])
    old = of(tmp_path, build(ends(**rows), [rail(name, y) for name, y in rows.items()]))
    assert old['groups'] == [['A'], ['L'], ['M']] and [row[:2] for row in old['gaps']] == [[0, 1], [1, 2]]
    note = barriers.result(drawn(2), old)                                        # the program has left 1.5 mm between A and L

    def now(board):
        k.SaveBoard(str(pcb), board)
        barriers.remember(note, pcb)
        found = barriers.settle(pcb)
        return found['groups'], {tuple(row[:2]): round(row[2], 1) for row in found['gaps']}
    assert now(drawn(2)) == (old['groups'], {(0, 1): 4, (1, 2): 4})
    assert now(drawn(2, 5.0)) == (old['groups'], {(0, 1): 4, (0, 2): 4.5, (1, 2): 2.1})  # the user has moved M
    assert now(drawn(2, name='P')) == ([['A'], ['L'], ['P']], {(0, 1): 4, (1, 2): 4})
    assert now(drawn(2, 3.5)) == ([['A'], ['L', 'M']], {(0, 1): 3})               # M is one circuit with L now, and 3 mm from A


def test_a_known_area_is_closed_to_a_new_group(tmp_path):
    area, pcb, base = [('L', k.B_Cu, 3, 12, 17, 16)], tmp_path/'board.kicad_pcb', [rail(name, y) for name, y in MAINS.items()]
    old = of(tmp_path, build(ends(**MAINS), base, area))
    board = build(ends(**MAINS | dict(N=30)), [*base, rail('N', 30)], area)
    old['areas'][0][0] = board.Zones()[0].m_Uuid.AsString()
    k.SaveBoard(str(pcb), board)
    barriers.remember(old, pcb)
    assert old['areas'][0][2] == [0] and barriers.settle(pcb)['areas'][0][2] == [0, 2]


def lead(**y):
    """Three tracks of one circuit along another one. A is the other one, and `y` their distance in the middle."""
    return build(ends(A=0, L=5, M=10, N=15), [rail('A', 0), *((name, k.F_Cu, .5, (0, row), (5, y.get(name, row)), (15, y.get(name, row)), (20, row)) for name, row in dict(L=5, M=10, N=15).items())])


def test_a_lost_gap_hides_no_other(tmp_path):
    pcb = tmp_path/'board.kicad_pcb'
    k.SaveBoard(str(pcb), lead(L=2))                                             # 1.5 mm are left
    barriers.remember(dict(groups=[['L', 'M', 'N'], ['A']], gaps=[[0, 1, 4.5, 'L', 'A']], areas=[]), pcb)
    assert barriers.intruders(pcb, lead(L=2)) == {} == barriers.intruders(pcb, lead(L=2.2)) == barriers.intruders(pcb, lead(L=2, M=8))
    assert set(barriers.intruders(pcb, lead(L=2, M=3)).values()) == {'M'}
    assert set(barriers.intruders(pcb, lead(L=1.8, N=3)).values()) == {'L', 'N'}


def test_a_lost_gap_hides_no_other_of_the_same_net(tmp_path):
    def drawn(y):
        """L starts 0.5 mm from a pad of A and leads around another one at x = 30, in the reach of a long track of A."""
        pins = {'A0': [('A', 0, 1.5)], 'A1': [('A', 30, 4)], 'A2': [('A', 60, 14)], 'L0': [('L', 0, 0)], 'L1': [('L', 60, 0)]}
        return build(pins, [('A', k.F_Cu, .5, (0, 1.5), (0, 14), (60, 14)), ('A', k.F_Cu, .5, (30, 4), (30, 14)), ('L', k.F_Cu, .5, (0, 0), (25, 0), (27, y), (33, y), (35, 0), (60, 0))])
    pcb = tmp_path/'board.kicad_pcb'
    k.SaveBoard(str(pcb), drawn(-2))
    barriers.remember(dict(groups=[['L'], ['A']], gaps=[[0, 1, 5, 'L', 'A']], areas=[]), pcb)
    assert barriers.intruders(pcb, drawn(-2)) == {} == barriers.intruders(pcb, drawn(-2.5)) and set(barriers.intruders(pcb, drawn(0)).values()) == {'L'}


def test_a_net_is_known_again_under_another_name(tmp_path):
    pcb = tmp_path/'board.kicad_pcb'

    def save(board, names):
        for net in board.GetNetInfo().NetsByNetcode().values():
            if net.GetNetname() in names:
                net.SetNetname(names[net.GetNetname()])
        k.SaveBoard(str(pcb), board)
    old = of(tmp_path, build(ends(**MAINS), [rail(name, y) for name, y in MAINS.items()]))
    for rows, y in ((dict(N=3.5), 5.5), ({}, 3)):                                 # N is drawn by the program, or the gap is lost
        board = build(ends(**MAINS | rows), [rail('A', 0), rail('B', 1.5), *(rail(*row) for row in rows.items()), ('L', k.F_Cu, .5, (0, 5.5), (5, y), (15, y), (20, 5.5))])
        note = barriers.result(board, old)
        save(board, dict(N='P', L='Q'))
        barriers.remember(note, pcb)
        now = barriers.settle(pcb)
        assert now['groups'] == [['A', 'B'], ['Q']] and now['gaps'] == [[0, 1, old['gaps'][0][2], 'B', 'Q']] and now.get('free', []) == ['P']*len(rows)


@pytest.mark.skipif(not shutil.which('kicad-cli'), reason='Needs KiCad CLI')
def test_finishing_leaves_the_way_around_and_does_the_rest(tmp_path):
    from finish import Finish
    jog = lambda net, y: (net, k.F_Cu, .3, (0, y), (8, y), (8, y-.6), (12, y-.6), (12, y), (20, y))  # noqa: E731
    pins = ends(A=0, Z=12) | {'L0': [('L', 10, 3)], 'L1': [('L', 30, 3)]}
    pcb = tmp_path/'board.kicad_pcb'
    k.SaveBoard(str(pcb), framed(build(pins, [jog('A', 0), jog('Z', 12), ('L', k.F_Cu, .3, (10, 3), (30, 3))]), x1=34, y1=16))
    barriers.remember(dict(groups=[['L'], ['A'], ['Z']], gaps=[[0, 1, 3.4, 'L', 'A']], areas=[]), pcb)
    job = Finish(pcb, tmp_path/'finish', dict(steps=['smooth']))
    before = assist.view(k.LoadBoard(str(pcb)), {})['nets']
    done = job.run(lambda cuts: [])
    after = assist.view(k.LoadBoard(done['board']), {})['nets']
    assert after['Z'][0] < before['Z'][0]-.5 and after['A'][0] == before['A'][0], job.history


def test_vias_leave_the_gap(tmp_path):
    def drawn(width, hole=.4, x=5):
        board = build(ends(A=0, L=5), [rail('A', 0), rail('L', 3)])
        via = k.PCB_VIA(board)
        via.SetPosition(k.VECTOR2I_MM(x, 3))
        via.SetWidth(k.FromMM(width))
        via.SetDrill(k.FromMM(hole))
        via.SetNet(board.FindNet('L'))
        board.Add(via)
        return board
    pcb = tmp_path/'board.kicad_pcb'
    k.SaveBoard(str(pcb), drawn(.8))
    for gap, wide in ((2.6, 2), (3.2, 1.2)):                                       # the via is fine, or too close already
        barriers.remember(dict(groups=[['A'], ['L']], gaps=[[0, 1, gap, 'A', 'L']], areas=[]), pcb)
        assert set(barriers.intruders(pcb, drawn(wide)).values()) == {'L'} and barriers.intruders(pcb, drawn(.8, .6)) == {}


def test_the_router_hears_when_the_whole_run_ends(tmp_path, monkeypatch):
    program = tmp_path/'router'
    program.write_text(f'#!{sys.executable}\nimport os, sys\nsys.stderr.write(os.environ["PCB_LIMIT"]+" "+str("PCB_END" in os.environ))\n')
    program.chmod(0o755)
    (tmp_path/'input').write_text('')
    monkeypatch.setenv('PCB_END', str(time.monotonic()+50))
    run_state.engine([str(program)], tmp_path, 900)
    limit, passed = (tmp_path/'passes.log').read_text().split()
    assert 40 < float(limit) <= 50 and passed == 'False'


@pytest.mark.skipif(not shutil.which('kicad-cli'), reason='Needs KiCad CLI')
@pytest.mark.parametrize('off', [False, True])
def test_optimization_leaves_the_ways_around_and_does_the_rest(tmp_path, off):
    """Six nets lead around another circuit, more than there are attempts, and one has a needless way."""
    pins, tracks = {}, []
    for i in range(6):
        y = 12*i
        pins |= {f'A{i}a': [(f'A{i}', 0, y)], f'A{i}b': [(f'A{i}', 20, y)], f'L{i}': [('L', 10, y+3)], f'M{i}': [('L', 30, y+3)]}
        tracks += [(f'A{i}', k.F_Cu, .3, (0, y), (4, y), (6, y-2), (14, y-2), (16, y), (20, y)), ('L', k.F_Cu, .3, (10, y+3), (30, y+3)), ('L', k.F_Cu, .3, (30, y+3), (30, 63))]
    pins |= {'Z0': [('Z', 0, 72)], 'Z1': [('Z', 20, 72)]}
    tracks.append(('Z', k.F_Cu, .3, (0, 72), (4, 72), (6, 74), (14, 74), (16, 72), (20, 72)))
    pcb = tmp_path/'board.kicad_pcb'
    board = framed(build(pins, tracks), y0=-5, x1=34, y1=78)
    k.SaveBoard(str(pcb), board)
    barriers.remember(dict(groups=[['L'], [f'A{i}' for i in range(6)]], gaps=[[0, 1, 4.3, 'L', 'A0']], areas=[]), pcb)
    for name, data in dict(profile={}, frozen=capture(board, []), grid2=dict(wide_gaps=not off)).items():
        (tmp_path/f'{name}.json').write_text(json.dumps(data))
    run = subprocess.run([sys.executable, '-B', optimize.__file__, pcb, tmp_path/'out', '--profile', tmp_path/'profile.json', '--frozen', tmp_path/'frozen.json', '--grid2', tmp_path/'grid2.json'],
                         text=True, capture_output=True, timeout=300)
    assert run.returncode in (0, 2), run.stdout+run.stderr
    after = assist.view(k.LoadBoard(str(tmp_path/'out/report/board.kicad_pcb')), {})['nets']
    before = assist.view(board, {})['nets']
    assert after['Z'][0] < before['Z'][0]-1 and (after['A3'][0] < before['A3'][0]-1) == off, run.stdout


def test_a_race_prefers_kept_gaps():
    row = dict(state='ok', length=9, vias=1, bends=1)
    assert seed_race.choose([dict(row, seed=1, length=5, gaps=1), dict(row, seed=2, gaps=0)], 'length')['seed'] == 2
    assert seed_race.choose([dict(row, seed=1, length=5, gaps=1), dict(row, seed=2, gaps=1)], 'length')['seed'] == 1


def test_the_router_ends_in_time(tmp_path, router):
    pins = dict(A0=[('A', 0, 0)], A1=[('A', 20, 0)], L0=[('L', 0, 4)], L1=[('L', 20, 4)])
    board = framed(build(pins, [rail('A', 0), rail('L', 4)]), y0=-1.5, y1=5.5)
    watch = of(tmp_path, board)
    watch['gaps'][0][2] = 6
    pcb = tmp_path/'tight.kicad_pcb'
    k.SaveBoard(str(pcb), grid2.bare(board, True))
    barriers.remember(watch, pcb)
    text, gate = StringIO(), tmp_path/'gate'
    grid2.export(k.LoadBoard(str(pcb)), settings(dict(width_mm=.5)), text)
    gate.touch()

    def passes(**env):
        run = subprocess.run([router, tmp_path/'tight', '7', '500', '.2', '.5', '.2', '.2', '60'], input=text.getvalue(), text=True, capture_output=True, cwd=tmp_path,
                             env=dict(os.environ, **env))
        assert run.returncode == 0 and '@barrier ' in run.stderr
        return run.stderr.count('@barrier_pass')
    assert passes() == passes(PCB_LIMIT='900') > 5
    assert passes(PCB_LIMIT='.000001') == 1 and passes(PCB_PAUSE=str(gate), PCB_SAVE=str(tmp_path/'state')) == 1


@pytest.mark.skipif(not shutil.which('g++') or not shutil.which('kicad-cli'), reason='Needs g++ and KiCad CLI')
@pytest.mark.parametrize('raw,kept', [({}, True), ({'wide_gaps': False}, False)])
def test_a_whole_reroute(tmp_path, raw, kept):
    pins = dict(A0=[('A', 0, 0)], A1=[('A', 20, 0)], B0=[('B', 0, 1.5)], B1=[('B', 20, 1.5)], L0=[('L', 10, 4.5)], L1=[('L', 10, 11)])
    src = tmp_path/'board.kicad_pcb'
    k.SaveBoard(str(src), framed(build(pins, [rail('A', 0), ('B', k.F_Cu, .5, (0, 1.5), (4, 0.9), (16, 0.9), (20, 1.5)), ('L', k.F_Cu, .5, (10, 4.5), (10, 11))]), y1=14))
    (tmp_path/'grid2.json').write_text(json.dumps(raw))
    run = subprocess.run([sys.executable, '-B', grid2.__file__, src, tmp_path/'out', '--reroute', '--smooth'], text=True, capture_output=True, timeout=300)
    assert run.returncode in (0, 2), run.stdout+run.stderr
    assert ('keeps 2 groups' in run.stdout) == kept == (tmp_path/'out/report/board.drawn-gaps.json').is_file()
    routed = k.LoadBoard(str(tmp_path/'out/report/board.kicad_pcb'))
    assert not kept or barriers.lost(routed, barriers.read(tmp_path/'out/report/board.kicad_pcb')) == ''
    assert not list(tmp_path.glob('*gaps*'))                                     # nothing beside the board of the user


def test_the_settings(monkeypatch):
    assert settings({'wide_gaps': False})['wide_gaps'] is False
    with pytest.raises(ValueError, match='wide_gaps'):
        settings({'wide_gaps': 1})
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    widgets = pytest.importorskip('PyQt6.QtWidgets')
    app = widgets.QApplication.instance() or widgets.QApplication([])
    from settings_editor import Settings
    data = dict(layers=2, bounds=[0, 0, 20, 10], traces=[], vias=[], preplaced=[], ground_planes=0, parts={'C1': dict(side='F', pads=[['1', 'VCC', 0, 0, 1, 1, 0, 0]])})
    for raw in ({}, {'wide_gaps': False}):
        editor = Settings(None, data, {}, raw, False, 'RU')
        assert editor.values()[1].get('wide_gaps', True) == raw.get('wide_gaps', True)
    editor.grid.gaps.setChecked(True)
    assert editor.values()[1].get('wide_gaps', True) and app
