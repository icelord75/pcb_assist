"""Pieces of copper areas that new tracks have cut off from their net."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pcbnew as k
import pytest

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT/'src')]
import desktop_runtime
import drc_key
from freeze import capture
import grid2
import grid_rules
import html_ui
import new_places
import pour_ties
from project_paths import NATIVE

CFG = {**grid2.settings(dict(width_mm=.2, gap_mm=.2, edge_mm=.3, via_mm=.6, drill_mm=.3)), 'origin': [0, 0]}
WALL = [(15, 1.1), (15, 18.9)]  # of SIG, from edge to edge


def mm(*v):
    return k.VECTOR2I(*[k.FromMM(a) for a in v])


@pytest.fixture(scope='module')
def binary(tmp_path_factory):
    return desktop_runtime.program(NATIVE/'grid2.cpp', tmp_path_factory.mktemp('router')/'router')


def board(wall=WALL, below=False, link=(), areas=((1, 1, 29, 19),), layers=(k.F_Cu,), islands=k.ISLAND_REMOVAL_MODE_ALWAYS, below_net='GND', far=False):
    """J1 (GND) on the left of a pour that SIG divides. The pour right of it has no pad. below: a pour on B.Cu. link: tracks of GND."""
    b = k.BOARD()
    nets = {n: k.NETINFO_ITEM(b, n) for n in ('GND', 'SIG', 'VCC')}
    for net in nets.values():
        b.Add(net)
    edge = k.PCB_SHAPE(b, k.SHAPE_T_RECT)
    edge.SetLayer(k.Edge_Cuts)
    edge.SetStart(mm(0, 0))
    edge.SetEnd(mm(30, 20))
    b.Add(edge)
    for ref, net, at in [('J1', 'GND', (5, 10)), ('S1', 'SIG', WALL[0]), ('S2', 'SIG', WALL[1]), ('V1', 'VCC', (3, 3))]+[('J2', 'GND', (25, 10))]*far:
        f = k.FOOTPRINT(b)
        f.SetReference(ref)
        f.SetPosition(mm(*at))
        b.Add(f)
        p = k.PAD(f)
        p.SetAttribute(k.PAD_ATTRIB_PTH)
        p.SetSize(mm(1, 1))
        p.SetDrillSize(mm(.5, .5))
        p.SetLayerSet(k.PAD.PTHMask())
        p.SetNumber('1')
        p.SetPosition(mm(*at))
        p.SetNet(nets[net])
        f.Add(p)
    for net, layer, path in [('SIG', k.F_Cu, wall)]+[('GND', layer, path) for layer, path in link]:
        for a, c in zip(path, path[1:]):
            t = k.PCB_TRACK(b)
            t.SetLayer(layer)
            t.SetWidth(k.FromMM(.2))
            t.SetStart(mm(*a))
            t.SetEnd(mm(*c))
            t.SetNet(nets[net])
            b.Add(t)
    for net, layer_set, box in [('GND', layers, box) for box in areas]+[(below_net, (k.B_Cu,), (1, 1, 29, 19))]*below:
        z = k.ZONE(b)
        own = k.LSET()
        for layer in layer_set:
            own.AddLayer(layer)
        z.SetLayerSet(own)
        z.SetNet(nets[net])
        z.SetLocalClearance(k.FromMM(.3))
        z.SetMinThickness(k.FromMM(.25))
        z.SetIslandRemovalMode(islands)
        x, y, u, v = box
        z.AddPolygon(k.VECTOR_VECTOR2I([mm(x, y), mm(u, y), mm(u, v), mm(x, v)]))
        b.Add(z)
    return b


def saved(folder, b):
    folder.mkdir(parents=True, exist_ok=True)
    pcb = folder/'board.kicad_pcb'
    k.SaveBoard(str(pcb), b)
    drc_key.refill(pcb, folder/'refill.json')
    return pcb


def connected(pcb, right=True):
    """mm2 of connected copper on F.Cu right of the wall"""
    return sum(row['mm2'] for row in pour_ties.pieces(k.LoadBoard(str(pcb))) if row['live'] and row['layer'] == k.F_Cu and (row['box'].GetRight() > k.FromMM(16)) == right)


def join(tmp_path, binary, routed, source=None, cfg=None, **more):
    pcb = saved(tmp_path/'out', routed)
    shutil.copy2(binary, tmp_path/'out/router')
    old = {t.m_Uuid.AsString() for t in k.LoadBoard(str(pcb)).GetTracks()}
    found = pour_ties.join(pcb, saved(tmp_path/'source', source or board(wall=WALL[:1])), dict(CFG, **cfg or {}), **more)
    after = {t.m_Uuid.AsString(): t for t in k.LoadBoard(str(pcb)).GetTracks()}
    assert old <= after.keys()  # the finished tracks stay
    new = [t for key, t in after.items() if key not in old]
    if found and not found['tied']:
        assert not new
    return pcb, found, new


def errors(pcb):
    return pour_ties.count(drc_key.load(pcb.parent/'refill.json'))


def test_a_piece_that_kicad_removes_without_a_word_comes_back_with_one_via(tmp_path, binary):
    pcb, found, new = join(tmp_path, binary, board(below=True))
    assert [t.GetClass() for t in new] == ['PCB_VIA'] and new[0].GetNetname() == 'GND'
    assert found['tied'][0]['vias'] == 1 and found['tied'][0]['mm2'] > 200 and not found['left']
    assert connected(pcb) > 200 and not errors(pcb)


def test_without_a_pour_below_the_router_finds_a_way_under_the_wall(tmp_path, binary):
    pcb, found, new = join(tmp_path, binary, board())
    assert found['tied'][0]['vias'] == 2 and connected(pcb) > 200 and not errors(pcb)
    assert found['tied'][0]['length_mm'] == pytest.approx(sum(t.GetLength() for t in new if t.GetClass() != 'PCB_VIA')/1e6, abs=.02)


def test_a_short_track_is_better_than_a_via(tmp_path, binary):
    # A frame that only a track of the user reached, in two areas that touch: one tie is enough.
    frame = ((20, 1, 29, 4), (26, 3, 29, 19))
    pcb, found, new = join(tmp_path, binary, board(areas=frame, far=True, link=[(k.B_Cu, [(5, 10), (25, 10)])]),
                           board(areas=frame, far=True, link=[(k.B_Cu, [(5, 10), (25, 10)]), (k.F_Cu, [(25, 10), (28, 10)])]))
    assert len(found['tied']) == 1 and found['tied'][0]['vias'] == 0 and found['tied'][0]['length_mm'] < 3
    assert {t.GetClass() for t in new} == {'PCB_TRACK'} and pour_ties.loose(k.LoadBoard(str(pcb))) == 0 and not errors(pcb)


@pytest.mark.parametrize('cfg,more,why', [(dict(side='top'), {}, 'no way through'), ({}, dict(via_limit=1), 'the limit of vias is reached'),
                                          ({}, dict(seconds=0), '')])
def test_what_cannot_be_joined_is_named_and_the_board_stays(tmp_path, binary, capsys, cfg, more, why):
    pcb, found, new = join(tmp_path, binary, board(), cfg=cfg, **more)
    assert not new and connected(pcb) == 0
    if why:
        assert [(row['net'], row['why']) for row in found['left']] == [('GND', why)] and f'not connected, {why}' in capsys.readouterr().out


def test_a_piece_that_hung_on_the_board_of_the_user_is_left_alone(tmp_path, binary):
    pcb, found, new = join(tmp_path, binary, board(below=True), board(below=False))
    assert not new and found == dict(tied=[], left=[], small=0)


def test_without_tracks_of_the_user_every_piece_counts(tmp_path, binary):
    source = board(below=True)
    for track in list(source.GetTracks()):
        source.Delete(track)
    joint = k.PCB_TRACK(source)  # grid2.bare() keeps the tracks between pins without a net
    joint.SetEnd(mm(1, 0))
    source.Add(joint)
    assert join(tmp_path, binary, board(below=True), source)[1]['tied']


def test_small_pieces_only_count(tmp_path, binary):
    small = ((1, 1, 14, 19), (14, 8, 18, 12))
    pcb, found, new = join(tmp_path, binary, board(areas=small, below=True), board(areas=small, below=True, wall=WALL[:1]))
    assert not new and not found['tied'] and 5 < found['small'] < pour_ties.LEAST


def test_the_tie_has_the_width_of_the_net_or_says_so(tmp_path, binary, capsys):
    pcb, found, new = join(tmp_path, binary, board(), power=dict(GND=.8))
    assert found['tied'][0]['width_mm'] == .8 and not found['tied'][0]['narrow']
    assert {t.GetWidth() for t in new if t.GetClass() == 'PCB_TRACK'} == {800000}
    lines = pour_ties.words(dict(found, tied=[dict(found['tied'][0], width_mm=.2, narrow=True)]))
    wide = join(tmp_path/'wide', binary, board(), power=dict(GND=3))[1]['tied'][0]
    assert wide['width_mm'] == 2 and wide['narrow']  # the widest track of the router, and still less than the net asks for
    assert any('0.2 mm only' in line and 'Check the current' in line for line in lines)


@pytest.mark.parametrize('reason', ('gap', 'error', 'copper', 'time'))
def test_a_tie_that_harms_the_board_is_taken_back(tmp_path, binary, monkeypatch, reason):
    if reason == 'gap':
        monkeypatch.setattr(pour_ties.barriers, 'intruders', lambda *_: {'x': 'GND'})
    if reason == 'error':
        monkeypatch.setattr(pour_ties, 'worse', lambda *_: ['clearance'])
    run = pour_ties.limited.run
    if reason in ('copper', 'time'):
        def changed(function, *args, **options):
            if function is not pour_ties.state:
                return run(function, *args, **options)
            if reason == 'time':
                raise pour_ties.subprocess.TimeoutExpired('state', 1)
            return ['VCC'], run(function, *args, **options)[1]
        monkeypatch.setattr(pour_ties.limited, 'run', changed)
    pcb, found, new = join(tmp_path, binary, board(below=True))
    assert not new and connected(pcb) == 0
    assert found['left'][0]['why'] == dict(gap='a wide gap between nets would shrink', error='KiCad finds clearance', copper='it would cut the copper of VCC',
                                           time='no time left to check it')[reason]


def test_a_bad_tie_does_not_cost_the_good_ones(tmp_path, binary, monkeypatch):
    split = board(below=True)
    for a, c in (((15.5, 7), (29.5, 7)), ((15.5, 13), (29.5, 13))):  # three pieces on the right
        t = k.PCB_TRACK(split)
        t.SetLayer(k.F_Cu)
        t.SetWidth(k.FromMM(.2))
        t.SetStart(mm(15, a[1]))
        t.SetEnd(mm(29.4, c[1]))
        t.SetNet(split.FindNet('SIG'))
        split.Add(t)
    real = pour_ties.worse

    def worse(after, before, fresh):
        board = k.LoadBoard(str(next((tmp_path/'out/pour-ties').glob(f'{len(seen)+1:02}/*.kicad_pcb'))))
        seen.append(len(fresh))
        middle = any(7 < k.ToMM(t.GetPosition().y) < 13 for t in board.GetTracks() if t.m_Uuid.AsString() in fresh)
        return ['clearance'] if middle else real(after, before, fresh)
    seen = []
    monkeypatch.setattr(pour_ties, 'worse', worse)
    pcb, found, new = join(tmp_path, binary, split)
    assert len(found['tied']) == 2 == len(new) and [row['why'] for row in found['left']] == ['KiCad finds clearance']
    assert seen[0] == 3 and len(seen) <= 5


def test_a_full_list_of_kicad_counts_only_errors_that_name_a_tie():
    def report(number, *names, full=True):
        rows = [dict(type='solder_mask_bridge', severity='error', description='', items=[dict(uuid=f'old{n}', description='', pos={})]) for n in range(number)]
        rows += [dict(type='solder_mask_bridge', severity='error', description='', items=[dict(uuid=name, description='', pos={})]) for name in names]
        return dict(violations=rows, unconnected_items=[], **(dict(limited=dict(types=['solder_mask_bridge'], hidden=['solder_mask_bridge'])) if full else {}))
    assert pour_ties.worse(report(290), report(210), {'tie'}) == []
    assert pour_ties.worse(report(200, 'tie'), report(210), {'tie'}) == ['solder_mask_bridge']
    assert pour_ties.worse(report(5, full=False), report(4, full=False), set()) == ['solder_mask_bridge']


def test_pieces_are_told_apart_within_one_area_and_on_two_layers(tmp_path):
    never = pour_ties.pieces(k.LoadBoard(str(saved(tmp_path/'a', board(islands=k.ISLAND_REMOVAL_MODE_NEVER)))))
    assert sorted(row['live'] for row in never if row['mm2'] > 100) == [False, True]
    pcb = saved(tmp_path/'b', board(areas=((16, 1, 29, 19),), layers=(k.F_Cu, k.B_Cu), link=[(k.B_Cu, [(5, 10), (20, 10)])]))
    assert {k.LayerName(row['layer']): row['live'] for row in pour_ties.pieces(k.LoadBoard(str(pcb)))} == {'F.Cu': False, 'B.Cu': True}
    assert 200 < pour_ties.loose(k.LoadBoard(str(pcb))) < 240


def test_an_area_that_takes_its_place_back_is_no_loss(tmp_path):
    high = board(areas=((16, 1, 29, 19),), layers=(k.B_Cu,), below=True, below_net='VCC')
    for zone in high.Zones():
        zone.SetAssignedPriority(int(zone.GetNetname() == 'GND'))
    low = saved(tmp_path/'low', high)  # GND has no connection there and gives way
    link = [(k.B_Cu, [(5, 10), (20, 10)])]
    high = board(areas=((16, 1, 29, 19),), layers=(k.B_Cu,), below=True, below_net='VCC', link=link)
    for zone in high.Zones():
        zone.SetAssignedPriority(int(zone.GetNetname() == 'GND'))
    lost, _ = pour_ties.state(saved(tmp_path/'high', high), low, [])
    assert lost == []
    empty = saved(tmp_path/'none', board(areas=(), link=link))
    assert pour_ties.state(empty, saved(tmp_path/'vcc', board(areas=(), below=True, below_net='VCC')), [])[0] == ['VCC']


def test_contact_areas_and_boards_without_pours_are_left_alone(tmp_path, binary, capsys):
    _, found, new = join(tmp_path/'a', binary, board(below=True), cfg=dict(contact_refs=['J1']))
    assert not new and 'contact areas' in found['failed']
    assert 'contact areas' in capsys.readouterr().out
    assert join(tmp_path/'b', binary, board(areas=()))[1] is None


def test_the_whole_route_joins_the_pour_and_drops_old_teardrops(tmp_path, monkeypatch, capsys):
    source = board(wall=WALL[:1], below=True, link=[(k.B_Cu, [(5, 10), (8, 10)])])  # SIG has no track yet: the pour is whole
    src = saved(tmp_path/'user', source)
    drop = src.read_text().replace('(connect_pads', '(attr (teardrop (type padvia)))(connect_pads', 1)
    assert [z.IsTeardropArea() for z in source.Zones()] == [False, False]
    teardrop = tmp_path/'drop'
    teardrop.mkdir()
    (teardrop/'board.kicad_pcb').write_text(drop)
    bare = grid2.bare(k.LoadBoard(str(teardrop/'board.kicad_pcb')), True)
    assert len(bare.Zones()) == 1 and len(bare.GetTracks()) == 0
    calls = {}
    for on in (True, False):
        config = tmp_path/f'{on}.json'
        config.write_text(json.dumps(dict(gap_mm=.2, edge_mm=.3, via_mm=.6, drill_mm=.3, pour_ties=on)))
        monkeypatch.setattr(sys, 'argv', ['grid2.py', str(src), str(tmp_path/f'out{on}'), '--reroute', '--config', str(config)])
        assert grid2.main() == 0
        note = json.loads((tmp_path/f'out{on}/routed-width.json').read_text())
        calls[on] = connected(tmp_path/f'out{on}/board.kicad_pcb')
        assert ('pours' in note) == on
    assert calls[False] == 0 and calls[True] > 200


def test_the_report_names_what_is_cut_off():
    page = html_ui.pours_note('<script>let data;</script>')
    assert 'Заливка отрезана дорожками' in page and '被走线切断的铜区' in page and 'widths.router.pours' in page


def test_the_setting_is_a_boolean():
    assert grid_rules.settings(dict(pour_ties=False))['pour_ties'] is False
    with pytest.raises(ValueError, match='pour_ties'):
        grid_rules.settings(dict(pour_ties=0))


def area(b, net, points, priority, layer=k.F_Cu):
    z = k.ZONE(b)
    z.SetLayer(layer)
    z.SetNet(b.FindNet(net))
    z.SetLocalClearance(k.FromMM(.3))
    z.SetMinThickness(k.FromMM(.25))
    z.SetIslandRemovalMode(k.ISLAND_REMOVAL_MODE_ALWAYS)
    z.SetAssignedPriority(priority)
    z.AddPolygon(k.VECTOR_VECTOR2I([mm(*point) for point in points]))
    b.Add(z)


def track(b, net, layer, *path):
    for a, c in zip(path, path[1:]):
        t = k.PCB_TRACK(b)
        t.SetLayer(layer)
        t.SetWidth(k.FromMM(.2))
        t.SetStart(mm(*a))
        t.SetEnd(mm(*c))
        t.SetNet(b.FindNet(net))
        b.Add(t)


def test_a_copper_drawing_connects_as_in_kicad(tmp_path):
    b = board(wall=WALL[:1], areas=((1, 1, 13, 19), (17, 1, 29, 19)))
    bridge = k.PCB_SHAPE(b, k.SHAPE_T_SEGMENT)
    bridge.SetLayer(k.F_Cu)
    bridge.SetStart(mm(12, 10))
    bridge.SetEnd(mm(18, 10))
    bridge.SetWidth(k.FromMM(2))
    bridge.SetNet(b.FindNet('GND'))
    b.Add(bridge)
    rows = pour_ties.pieces(k.LoadBoard(str(saved(tmp_path, b))))
    assert [row['live'] for row in rows if row['mm2'] > 100] == [True, True]


def test_strips_one_behind_the_other_are_all_joined(tmp_path, binary):
    walls = [[(x, 1.1), (x, 18.9)] for x in (9, 15, 22)]  # the far ones are the larger ones and are tried first
    routed = board(wall=())
    for wall in walls:
        track(routed, 'SIG', k.F_Cu, *wall)
    pcb, found, new = join(tmp_path, binary, routed, cfg=dict(via_mm=.6))
    assert len(found['tied']) == 3 and not found['left'] and set(errors(pcb)) == {'unconnected_items'}  # the walls themselves


def test_the_way_keeps_the_hole_clearance_of_the_project(tmp_path, binary):
    pcb = tmp_path/'board.kicad_pcb'
    k.SaveBoard(str(pcb), board(), True)
    pcb.with_suffix('.kicad_pro').write_text(json.dumps(dict(board=dict(design_settings=dict(rules=dict(min_hole_clearance=.65, min_hole_to_hole=.9))))))
    (tmp_path/'ties').mkdir()
    b = k.LoadBoard(str(pcb))
    site = pour_ties.Site(b, [], CFG, tmp_path/'ties', binary, None, pcb)
    holes = [line for line in site.obstacles(pour_ties.class_widths.rules_for(b, dict(CFG), 200000), .2).splitlines() if line.startswith('hole ')]
    assert holes and all('0.65' in line for line in holes) and site.apart == 900000


def test_a_tie_must_not_give_the_copper_of_another_net_away(tmp_path):
    # VCC lies in the pour of GND and has a pad at one end only. A track of GND across it leaves the rest to GND.
    def make(tie):
        b = board(wall=())
        area(b, 'VCC', [(2, 1.5), (28, 1.5), (28, 5), (2, 5)], 1)
        if tie:
            track(b, 'GND', k.F_Cu, (12, .7), (12, 7))
        return b
    before, after = saved(tmp_path/'before', make(False)), saved(tmp_path/'after', make(True))
    assert pour_ties.state(after, before, [])[0] == ['VCC']


def test_copper_that_only_seems_cut_off_is_left_alone(tmp_path, binary):
    # The rear part of VCC is dead on both boards. KiCad removes it, and GND flows there: nothing is cut off.
    def make(more):
        b = board(wall=[(15, 1.1)])
        area(b, 'VCC', [(2, .8), (20, .8), (20, 19.3), (18, 19.3), (18, 4.5), (2, 4.5)], 1)
        track(b, 'SIG', k.F_Cu, (15, 1.1), (10, .6), (10, 5.5))
        if more:
            track(b, 'GND', k.B_Cu, (5, 10), (8, 10))
        return b
    _, found, new = join(tmp_path, binary, make(False), make(True))
    assert not new and not found['tied'] and not found['left']


def test_a_later_report_drops_what_was_joined_since(tmp_path):
    note = dict(tied=[dict(net='GND', width_mm=.1, narrow=True)], small=0, left=[dict(net='GND', layers=['F.Cu'], mm2=240, why='', at=['F.Cu', 25, 10])])
    cut = pour_ties.still(k.LoadBoard(str(saved(tmp_path/'a', board()))), note)
    assert len(cut['left']) == 1 and not cut['tied'][0]['narrow']  # no track of GND is as narrow as that any more
    assert not pour_ties.still(k.LoadBoard(str(saved(tmp_path/'b', board(wall=WALL[:1])))), note)['left']


def test_the_end_of_the_whole_run_limits_the_ties(tmp_path, monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(pour_ties, 'join', lambda *args: seen.append(args[-1]))
    for left in (1000, 200):
        monkeypatch.setenv('PCB_END', str(grid2.time.monotonic()+left))
        grid2.reconnect(None, tmp_path, None, {}, {}, None)
    monkeypatch.undo()
    assert seen[0] == pour_ties.SECONDS and 100 < seen[1] < 111
    pcb = saved(tmp_path/'x', board())
    assert pour_ties.join(pcb, pcb, CFG, seconds=10)['failed'] == 'no time left' and 'no time left' in capsys.readouterr().out


def test_a_library_of_the_project_is_no_reason_against_a_tie():
    report = dict(violations=[dict(type='lib_footprint_issues', severity='error', items=[]), dict(type='clearance', severity='error', items=[])], unconnected_items=[])
    assert dict(pour_ties.count(report)) == dict(clearance=1)


def test_the_live_view_keeps_the_finished_tracks(tmp_path, binary, monkeypatch):
    view = tmp_path/'live.paths'
    monkeypatch.setenv('PCB_ASSIST_FRAME', str(view))
    assert join(tmp_path, binary, board())[1]['tied'] and not view.exists()


def test_what_the_wider_tracks_cut_off_is_joined_at_the_end(tmp_path, monkeypatch):
    # With --keep-width the tracks become wider in a later step. SIG then closes the gap below its pad.
    source = board(wall=WALL[:1], below=True)
    for f in source.GetFootprints():
        if f.GetReference() == 'S2':
            f.SetPosition(mm(15, 17.6))
    src, rules, wide = saved(tmp_path/'user', source), tmp_path/'grid.json', tmp_path/'wide.json'
    rules.write_text(json.dumps(dict(gap_mm=.2, edge_mm=.3, via_mm=.6, drill_mm=.3)))
    wide.write_text(json.dumps(dict(power_widths=dict(SIG=2))))
    monkeypatch.setattr(sys, 'argv', ['grid2.py', str(src), str(tmp_path/'out'), '--reroute', '--keep-width', '--config', str(rules), '--profile', str(wide)])
    assert grid2.main() in (0, 2)
    routed, frozen = tmp_path/'out/report/board.kicad_pcb', tmp_path/'frozen.json'
    frozen.write_text(json.dumps(capture(k.LoadBoard(str(routed)), [])))
    assert connected(routed) > 200
    report = pour_ties.class_widths.finish(routed, tmp_path/'widths', tmp_path/'out/grid2.json', tmp_path/'out/profile.json', frozen)
    done = report/'board.kicad_pcb'
    assert max(t.GetWidth() for t in k.LoadBoard(str(done)).GetTracks() if t.GetNetname() == 'SIG') > 1500000
    assert connected(done) > 200
    assert json.loads((report/'metrics.json').read_text())['active']['widths']['router']['pours']['tied']


def drawing(b, *points, parent=None):
    s = k.PCB_SHAPE(parent or b, k.SHAPE_T_SEGMENT)
    s.SetLayer(k.F_Cu)
    s.SetStart(mm(*points[0]))
    s.SetEnd(mm(*points[1]))
    s.SetWidth(k.FromMM(1))
    s.SetNet(b.FindNet('GND'))
    (parent or b).Add(s)
    return b


def test_a_loose_copper_drawing_is_no_place_for_a_tie(tmp_path, binary):
    areas = ((1, 1, 25, 19),)
    make = lambda wall: drawing(board(wall=wall, below=True, areas=areas), (26.5, 8), (26.5, 12))
    _, found, new = join(tmp_path, binary, make(WALL), make(WALL[:1]))
    assert [t.GetClass() for t in new] == ['PCB_VIA'] and len(found['tied']) == 1 and not found['left']


def test_a_drawing_of_a_footprint_does_not_connect(tmp_path):
    b = board(wall=WALL[:1], areas=((1, 1, 13, 19), (17, 1, 29, 19)), islands=k.ISLAND_REMOVAL_MODE_NEVER)
    drawing(b, (12, 10), (18, 10), parent=next(f for f in b.GetFootprints() if f.GetReference() == 'J1'))
    rows = pour_ties.pieces(k.LoadBoard(str(saved(tmp_path, b))))
    assert sorted(row['live'] for row in rows if row['mm2'] > 100) == [False, True]


def test_areas_of_one_priority_are_ranked_as_in_kicad(tmp_path):
    b = board(wall=(), areas=())
    for net in ('GND', 'VCC'):
        area(b, net, [(2, 2), (28, 2), (28, 18), (2, 18)], 0)
    first, second = b.Zones()
    rows = {row['net']: row['over'] for row in pour_ties.pieces(k.LoadBoard(str(saved(tmp_path, board()))))}
    assert all(isinstance(over, tuple) for over in rows.values())
    ranks = [(zone.GetAssignedPriority(), zone.m_Uuid.AsString()) for zone in (first, second)]
    assert (ranks[0] > ranks[1]) == first.HigherPriority(second)


def test_what_was_not_checked_stays_in_the_note():
    new = dict(tied=[1], small=0, left=[])
    assert pour_ties.merged(dict(tied=[], small=0, left=[2], failed='no time left'), new) == dict(tied=[1], small=0, left=[2], failed='no time left')
    assert 'failed' not in pour_ties.merged(dict(tied=[], small=0, left=[]), new) and pour_ties.merged(None, new) == new


def later(tmp_path, routed, source, rules, answers):
    """pour_ties.py as class_widths.finish() runs it. The folder with its result."""
    for name, data in (('grid.json', dict(CFG, **rules)), ('profile.json', answers), ('frozen.json', capture(k.LoadBoard(str(routed)), []))):
        (tmp_path/name).write_text(json.dumps(data))
    done = subprocess.run([sys.executable, '-B', ROOT/'src/pour_ties.py', routed, tmp_path/'ties', '--grid2', tmp_path/'grid.json', '--profile', tmp_path/'profile.json',
                           '--frozen', tmp_path/'frozen.json', '--base', routed, '--source', source], capture_output=True, text=True)
    assert not done.returncode, done.stdout+done.stderr
    return tmp_path/'ties/board'


def test_the_later_step_keeps_a_board_with_one_side(tmp_path):
    routed = board()  # nothing on B.Cu, and grid2.json does not name the side that the router has found itself
    for f in routed.GetFootprints():
        for pad in f.Pads():
            pad.SetAttribute(k.PAD_ATTRIB_SMD)
            pad.SetLayerSet(k.PAD.SMDMask())
            pad.SetDrillSize(mm(0, 0))
    out = later(tmp_path, saved(tmp_path/'routed', routed), saved(tmp_path/'user', board(wall=WALL[:1])), {}, {})
    b = k.LoadBoard(str(out/'board.kicad_pcb'))
    assert pour_ties.sides.used(b) == 'top' and not any(t.GetClass() == 'PCB_VIA' or t.GetLayer() == k.B_Cu for t in b.GetTracks())


def test_the_later_step_joins_what_the_optimizer_has_cut_off(tmp_path):
    out = later(tmp_path, saved(tmp_path/'smooth', board(below=True)), saved(tmp_path/'route', board(wall=WALL[:1], below=True)), {}, {})
    assert connected(out/'board.kicad_pcb') > 200


def test_the_steps_run_in_the_order_of_the_router(tmp_path, monkeypatch):
    seen, cw = [], pour_ties.class_widths
    monkeypatch.setattr(cw, 'widen', lambda *_: None)
    monkeypatch.setattr(cw.subprocess, 'run', lambda command, **_: seen.append([str(part) for part in command]) or subprocess.CompletedProcess(command, 0))
    (tmp_path/'g').write_text('{}')
    for routed in (None, tmp_path/'routed'):
        cw.finish(tmp_path/'b', tmp_path, tmp_path/'g', 'p', 'f', routed=routed)
    assert [Path(command[3]).name for command in seen] == ['power_vias.py', 'pour_ties.py', 'power_vias.py']  # the vias of the ties may need more copper
    assert seen[1][seen[1].index('--source')+1] == str(tmp_path/'routed')
