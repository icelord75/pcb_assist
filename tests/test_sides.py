"""A board with all copper on one side keeps the other side free."""
from io import StringIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pcbnew as k
import pytest

import class_widths
import desktop_runtime
import grid2
import new_places
import replace_parts
import route_note
import sides
from grid_rules import settings
from project_paths import NATIVE

SRC = Path(grid2.__file__).parent
needs_kicad = pytest.mark.skipif(not shutil.which('g++') or not shutil.which('kicad-cli'), reason='Needs g++ and KiCad CLI')


def cross(size=(30, 20), inset=6, smd=None, rows=((0, 0, 'A'), (1, 1, 'A'), (0, 1, 'B'), (1, 0, 'B'))):
    """Two nets with their pins in the corners, so the straight ways cross. Pads of 2 mm with holes, or SMD pads on the layer `smd`."""
    b = k.BOARD()
    line = k.PCB_SHAPE(b, k.SHAPE_T_RECT)
    line.SetLayer(k.Edge_Cuts)
    line.SetStart(k.VECTOR2I_MM(0, 0))
    line.SetEnd(k.VECTOR2I_MM(*size))
    b.Add(line)
    for i, (x, y, name) in enumerate(rows):
        if not b.FindNet(name):
            b.Add(k.NETINFO_ITEM(b, name))
        fp = k.FOOTPRINT(b)
        fp.SetReference(f'R{i}')
        fp.SetPosition(k.VECTOR2I_MM((inset, size[0]-inset)[x], (inset, size[1]-inset)[y]))
        p = k.PAD(fp)
        p.SetNumber('1')
        p.SetSize(k.VECTOR2I_MM(2, 2))
        if smd is None:
            p.SetAttribute(k.PAD_ATTRIB_PTH)
            p.SetDrillSize(k.VECTOR2I_MM(1, 1))
            p.SetLayerSet(k.PAD.PTHMask())
        else:
            layers = k.LSET()
            layers.AddLayer(smd)
            p.SetAttribute(k.PAD_ATTRIB_SMD)
            p.SetLayerSet(layers)
        p.SetPosition(fp.GetPosition())
        p.SetNet(b.FindNet(name))
        fp.Add(p)
        b.Add(fp)
    return b


def track(b, net, *points, layer=k.B_Cu):
    for a, z in zip(points, points[1:]):
        t = k.PCB_TRACK(b)
        t.SetLayer(layer)
        t.SetWidth(k.FromMM(.5))
        t.SetStart(k.VECTOR2I_MM(*a))
        t.SetEnd(k.VECTOR2I_MM(*z))
        if net:
            t.SetNet(b.FindNet(net))
        b.Add(t)


def drawn(layer=k.B_Cu, **kind):
    """Both nets routed on one side: A straight, B around it."""
    b = cross(**kind)
    track(b, 'A', (6, 6), (24, 14), layer=layer)
    track(b, 'B', (6, 14), (6, 17), (27, 17), (27, 6), (24, 6), layer=layer)
    return b


def area(b, net, layer, rule=False):
    z = k.ZONE(b)
    z.SetLayer(layer)
    z.SetIsRuleArea(rule)
    if net:
        z.SetNet(b.FindNet(net))
    z.AddPolygon(k.VECTOR_VECTOR2I([k.VECTOR2I_MM(*p) for p in ((1, 1), (29, 1), (29, 19), (1, 19))]))
    b.Add(z)


def saved(folder, b, name='b.kicad_pcb'):
    folder.mkdir(exist_ok=True)
    k.SaveBoard(str(folder/name), b)
    return folder/name


def test_what_counts_as_one_side():
    assert sides.used(drawn()) == 'bottom' and sides.used(drawn(k.F_Cu)) == 'top'
    assert sides.used(drawn(smd=k.B_Cu)) == 'bottom'
    assert sides.used(cross()) is None                              # nothing is drawn yet
    b = drawn()
    area(b, 'A', k.B_Cu)
    area(b, '', k.F_Cu, rule=True)                                  # no copper
    via = k.PCB_VIA(b)                                              # the hole for a wire
    via.SetPosition(k.VECTOR2I_MM(15, 10))
    via.SetNet(b.FindNet('A'))
    b.Add(via)
    assert sides.used(b) == 'bottom'


def test_what_needs_both_sides():
    b = drawn()
    area(b, 'A', k.F_Cu)
    assert sides.used(b) is None
    b = drawn()
    track(b, 'A', (6, 6), (6, 8), layer=k.F_Cu)
    assert sides.used(b) is None
    b = drawn()
    shape = k.PCB_SHAPE(b, k.SHAPE_T_SEGMENT)
    shape.SetLayer(k.F_Cu)
    shape.SetStart(k.VECTOR2I_MM(2, 2))
    shape.SetEnd(k.VECTOR2I_MM(4, 2))
    b.Add(shape)
    assert sides.used(b) == 'bottom'                                # a drawing, not a connection
    shape.SetNet(b.FindNet('A'))
    assert sides.used(b) is None
    assert sides.used(drawn(smd=k.F_Cu)) is None                    # the tracks do not even reach the pads
    b = drawn()
    b.SetCopperLayerCount(4)
    assert sides.used(b) is None
    b = cross(rows=((0, 0, 'A'), (1, 1, 'A'), (0, 1, 'B'), (1, 0, 'B'), (0, 0, 'C'), (1, 1, 'C')))
    track(b, 'A', (6, 6), (24, 14))
    assert sides.used(b) is None                                    # one net of three says nothing


def test_the_settings_come_first():
    b = drawn()
    assert sides.settle(b, {}) == {'side': 'bottom'} == sides.settle(b, {'side': 'auto'})
    assert sides.settle(b, {'side': 'both'}) == {'side': 'both'} and sides.settle(b, {'side': 'top'}) == {'side': 'top'}
    assert sides.settle(cross(), {'side': 'auto'}) == {} and settings({'side': 'both'})['side'] == 'both'
    for wrong in ('left', None, 2, ['top']):
        with pytest.raises(ValueError, match='side'):
            settings({'side': wrong})


def test_copies_without_tracks_remember_the_side(tmp_path):
    b = drawn()
    for number in 'XY':                                             # joined without a net: this track stays on the bare copy
        fp = k.FOOTPRINT(b)
        fp.SetReference(number)
        p = k.PAD(fp)
        p.SetNumber('1')
        p.SetSize(k.VECTOR2I_MM(1, 1))
        p.SetDrillSize(k.VECTOR2I_MM(.6, .6))
        p.SetLayerSet(k.PAD.PTHMask())
        fp.Add(p)
        fp.SetPosition(k.VECTOR2I_MM(13 if number == 'X' else 17, 3))
        b.Add(fp)
    track(b, '', (13, 3), (17, 3))
    src = saved(tmp_path/'src', b)
    (tmp_path/'start').mkdir()
    pcb, _ = new_places.start(src, tmp_path/'start', {}, {})
    bare = k.LoadBoard(str(pcb))
    assert len(bare.GetTracks()) == 1 and sides.chosen(bare, {}) == 'bottom' and [f.name for f in src.parent.glob('*side*')] == []
    names = [fp.GetReference() for fp in new_places.ordered(bare)]
    copy = new_places.put(pcb, [False]*len(names), [(names.index('X'), 14, 3, 0)], tmp_path/'place')
    assert sides.chosen(k.LoadBoard(str(copy)), {}) == 'bottom'
    assert sides.chosen(k.LoadBoard(str(copy)), {'side': 'both'}) is None
    copy.with_suffix('.drawn-side.json').write_text('{"side": "left"}')
    with pytest.raises(ValueError, match='b.drawn-side.json cannot be read'):
        sides.chosen(k.LoadBoard(str(copy)), {})


def test_new_tracks_of_the_user_beat_an_old_note(tmp_path):
    pcb = saved(tmp_path, drawn())
    b = k.LoadBoard(str(pcb))
    assert sides.remember(b) == 'bottom'
    track(b, 'A', (6, 6), (6, 8), layer=k.F_Cu)
    assert sides.chosen(b, {}) is None and sides.remember(b) is None and not list(tmp_path.glob('*side*'))


def test_pads_on_the_other_side_are_named():
    with pytest.raises(ValueError, match=r'only lie on the bottom.*R0\.1, R1\.1.*"both"'):
        grid2.export(cross(smd=k.F_Cu), settings({'side': 'bottom'}), StringIO())
    grid2.export(cross(smd=k.F_Cu), settings({'side': 'top'}), StringIO())


@pytest.mark.parametrize('opening', [k.F_Mask, k.B_Mask])
def test_a_pad_without_copper_changes_no_side(opening):
    """Once its layer took the place of the side for tracks."""
    def board(second):
        b = cross(smd=k.B_Cu)
        p = k.PAD(b.GetFootprints()[0])
        p.SetNumber('')
        p.SetAttribute(k.PAD_ATTRIB_SMD)
        p.SetSize(k.VECTOR2I_MM(1, 1))
        layers = k.LSET()
        layers.AddLayer(opening)
        p.SetLayerSet(layers)
        p.SetPosition(k.VECTOR2I_MM(15, 10))
        b.GetFootprints()[0].Add(p)
        if second:
            q = b.GetFootprints()[1].Pads()[0]
            layers = k.LSET()
            layers.AddLayer(k.F_Cu)
            q.SetLayerSet(layers)
        return b
    for second, cfg in ((True, {}), (True, {'side': 'both'}), (False, {}), (False, {'side': 'bottom'})):
        text = StringIO()
        grid2.export(board(second), settings(cfg), text)
        assert ('\nside 2\n' in text.getvalue()) == (cfg.get('side') == 'bottom')


def test_a_hint_when_the_time_is_over(tmp_path, monkeypatch):
    def late(*_, **__):
        raise subprocess.TimeoutExpired('router', 7200)
    monkeypatch.setattr(grid2.run_state, 'engine', late)
    src = saved(tmp_path/'src', drawn())
    monkeypatch.setattr(sys, 'argv', ['grid2.py', str(src), str(tmp_path/'out'), '--reroute', '--keep-side'])
    said = []
    monkeypatch.setattr(sys.stderr, 'write', said.append)
    with pytest.raises(SystemExit):
        grid2.main()
    assert 'time limit. Tracks may only lie on the bottom, --both-sides may help' in ''.join(said)


def dips(b):
    """Three chips. A pin of U1 is joined to the one across it, the net C passes between them."""
    line = k.PCB_SHAPE(b, k.SHAPE_T_RECT)
    line.SetLayer(k.Edge_Cuts)
    line.SetStart(k.VECTOR2I_MM(0, 0))
    line.SetEnd(k.VECTOR2I_MM(45, 30))
    line.SetWidth(k.FromMM(.05))
    b.Add(line)
    for name in 'ATC':
        b.Add(k.NETINFO_ITEM(b, name))
    for ref, x, y, nets in (('U1', 8, 12, {0: 'T', 3: 'T', 5: 'A'}), ('U2', 25, 6, {0: 'A', 3: 'C'}), ('U3', 8, 24, {0: 'C'})):
        fp = k.FOOTPRINT(b)
        fp.SetReference(ref)
        fp.SetFPID(k.LIB_ID('Package_DIP', 'DIP-6'))
        b.Add(fp)
        fp.SetPosition(k.VECTOR2I_MM(x, y))
        for i in range(6):
            p = k.PAD(fp)
            p.SetNumber(str(i+1))
            p.SetAttribute(k.PAD_ATTRIB_PTH)
            p.SetLayerSet(k.LSET.AllCuMask())
            p.SetDrillSize(k.VECTOR2I_MM(.7, .7))
            p.SetSize(k.VECTOR2I_MM(1.4, 1.4))
            p.SetPosition(k.VECTOR2I_MM(x+7*(i//3), y+2.54*(i % 3)))
            fp.Add(p)
            if i in nets:
                p.SetNet(b.FindNet(nets[i]))
    track(b, 'T', (8, 12), (15, 12))
    track(b, 'A', (15, 17.08), (22, 17.08), (22, 6), (25, 6))
    track(b, 'C', (8, 24), (3, 24), (3, 4), (11.5, 4), (11.5, 10.9))
    track(b, 'C', (11.5, 4), (20, 4), (20, 2), (32, 2), (32, 6))
    for t in b.GetTracks():
        t.SetWidth(k.FromMM(.25))
    return b


@needs_kicad
def test_moving_a_single_part_keeps_the_side(tmp_path):
    import local_placement
    src = saved(tmp_path/'src', dips(k.BOARD()))
    result = local_placement.run(src, tmp_path/'out', {'U1'}, set(), [], rounds=1, breadth=8, margin=8, step=1.27)
    for pcb in (tmp_path/'out').rglob('*.kicad_pcb'):
        assert {t.GetLayer() for t in k.LoadBoard(str(pcb)).GetTracks() if t.GetClass() != 'PCB_VIA'} <= {k.B_Cu}, pcb
    assert result['history']


@pytest.mark.skipif(not shutil.which('g++'), reason='Needs g++')
def test_the_router_stays_on_its_side(tmp_path):
    router = desktop_runtime.program(NATIVE/'grid2.cpp', tmp_path/'router')
    used = {}
    for side in ('both', 'top', 'bottom'):
        cfg, text = settings({'side': side, 'width_mm': .5}), StringIO()
        grid2.export(cross(), cfg, text)
        run = subprocess.run([router, tmp_path/side, '7', '500', '.2', '.5', '.2', '.2', '60'], input=text.getvalue(), text=True, capture_output=True, cwd=tmp_path)
        assert run.returncode == 0, run.stderr
        b = cross()
        with (tmp_path/side).open() as paths:
            grid2.apply(b, cfg, paths)
        used[side] = {b.GetLayerName(t.GetLayer()) if t.GetClass() != 'PCB_VIA' else 'via' for t in b.GetTracks()}
        assert not sides.crossed(b, cfg)
    assert used['top'] == {'F.Cu'} and used['bottom'] == {'B.Cu'} and len(used['both']) > 1
    for wrong in ('side 1', 'side', 'side 2\nside 2'):
        damaged = text.getvalue().replace('side 2', wrong, 1)
        assert subprocess.run([router, tmp_path/'no', '7', '500', '.2', '.5', '.2', '.2', '60'], input=damaged, text=True, capture_output=True,
                              cwd=tmp_path).returncode == 3


def reroute(src, out, *more):
    return subprocess.run([sys.executable, '-B', SRC/'grid2.py', src, out, '--reroute', *more], text=True, capture_output=True, timeout=300)


@needs_kicad
def test_a_new_route_keeps_the_board_single_sided(tmp_path):
    src = saved(tmp_path/'src', drawn())
    for name, more, layers in (('one', [], {k.B_Cu}), ('two', ['--both-sides'], {k.F_Cu, k.B_Cu})):
        run = reroute(src, tmp_path/name, *more)
        assert run.returncode in (0, 2), run.stdout+run.stderr
        b = k.LoadBoard(str(tmp_path/name/src.name))
        assert {t.GetLayer() for t in b.GetTracks() if t.GetClass() != 'PCB_VIA'} == layers
        assert ('tracks only on the bottom, as on the board' in run.stdout) == (name == 'one')
        assert json.loads((tmp_path/name/'report/metrics.json').read_text())['active']['drc']['opens'] == 0
    assert 'side' not in json.loads((tmp_path/'one/grid2.json').read_text())  # no wish of the user
    assert json.loads((tmp_path/'two/grid2.json').read_text())['side'] == 'both'


def full(folder):
    """The pins fill the corners, so no way leads around them on one side."""
    tight = cross(size=(12, 10), inset=1.3)
    track(tight, 'A', (1.3, 1.3), (10.7, 8.7))
    return saved(folder, tight)


@needs_kicad
def test_a_board_that_needs_both_sides_gets_them_and_says_so(tmp_path):
    src = full(tmp_path/'src')
    before = src.read_bytes()
    run = subprocess.run([sys.executable, '-B', SRC/'grid2.py', src, tmp_path/'one', '--reroute'], text=True, capture_output=True, timeout=300,
                         env=dict(os.environ, PCB_ASSIST_EVENTS='1'))
    assert run.returncode in (0, 2), run.stdout+run.stderr
    assert [json.loads(line[5:]) for line in run.stdout.splitlines() if line.startswith('@pcb ') and '"both_sides"' in line][0]['side'] == 'bottom'
    data = json.loads((tmp_path/'one/report/metrics.json').read_text())['active']
    assert data['drc']['opens'] == 0 and route_note.one_side(data) == ('bottom', len(data['vias']))
    b = k.LoadBoard(str(tmp_path/'one'/src.name))
    assert {t.GetLayer() for t in b.GetTracks() if t.GetClass() != 'PCB_VIA'} == {k.F_Cu, k.B_Cu}
    assert 'side' not in json.loads((tmp_path/'one/grid2.json').read_text())
    assert (tmp_path/'one'/route_note.ONE_SIDE/'passes.log').is_file() and src.read_bytes() == before
    assert 'One side was not enough' in (tmp_path/'one/report/index.html').read_text()
    # Another seed does not try the single side again, and the reason stays with the board.
    run = reroute(src, tmp_path/'next', '--after', tmp_path/'one')
    assert run.returncode in (0, 2) and not (tmp_path/'next'/route_note.ONE_SIDE).exists(), run.stdout+run.stderr
    assert route_note.given_up(tmp_path/'next') == route_note.given_up(tmp_path/'one')


@needs_kicad
def test_the_folders_of_the_project_stay_when_one_side_fails(tmp_path):
    src = full(tmp_path/'src')
    for file in ('own.pretty/R.kicad_mod', 'sheets/power.kicad_sch'):
        (src.parent/file).parent.mkdir()
        (src.parent/file).write_text('(kicad_sch (version 20250114))' if file.endswith('sch') else '(footprint "R")')
    src.with_suffix('.kicad_sch').write_text('(kicad_sch (version 20250114) (generator "eeschema") (uuid "11111111-1111-4111-8111-111111111111") (paper "A4")\n'
        '(sheet (at 50 50) (size 20 20) (uuid "22222222-2222-4222-8222-222222222222") (property "Sheetname" "p" (at 50 49 0))'
        ' (property "Sheetfile" "sheets/power.kicad_sch" (at 50 71 0))))')
    run = reroute(src, tmp_path/'one')
    assert (tmp_path/'one'/route_note.ONE_SIDE).is_dir(), run.stdout+run.stderr
    for file in ('own.pretty/R.kicad_mod', 'sheets/power.kicad_sch'):
        assert (tmp_path/'one'/file).is_file() and not (tmp_path/'one'/route_note.ONE_SIDE/file).exists()


def test_the_message_goes_when_the_board_is_back_on_its_side(tmp_path):
    (tmp_path/class_widths.NOTE).write_text(json.dumps(dict(width_mm=.2, one_side=dict(side='bottom', reason='x'))))
    b = drawn()
    assert 'one_side' not in class_widths.audit(b, tmp_path)['router']
    track(b, 'A', (6, 6), (8, 6), layer=k.F_Cu)
    assert class_widths.audit(b, tmp_path)['router']['one_side']['side'] == 'bottom'


@needs_kicad
def test_a_wish_for_one_side_is_kept(tmp_path):
    src = full(tmp_path/'src')
    run = reroute(src, tmp_path/'one', '--keep-side')
    assert run.returncode == 1 and 'only lie on the bottom, --both-sides may help' in run.stderr, run.stdout+run.stderr
    src.with_name('grid2.json').write_text('{"side": "bottom"}')
    run = reroute(src, tmp_path/'wish')
    assert run.returncode == 1 and 'only lie on the bottom' in run.stderr, run.stdout+run.stderr
    src.with_name('grid2.json').unlink()
    run = reroute(src, tmp_path/'two', '--both-sides')
    assert run.returncode in (0, 2) and route_note.given_up(tmp_path/'two') is None, run.stdout+run.stderr


def test_all_tries_on_one_side_share_the_time(tmp_path, monkeypatch):
    """The router never ends. The tries on one side get TIME together, the first one on both sides has the usual limit again."""
    clock, given = [0.], []
    def engine(command, out, limit=7200, watch=None, **_):
        given.append((limit, 'side' in (out/'input').read_text().split()))
        clock[0] += limit
        raise subprocess.TimeoutExpired('router', limit)
    monkeypatch.setattr(grid2.run_state, 'engine', engine)
    monkeypatch.setattr(grid2.time, 'monotonic', lambda: clock[0])
    monkeypatch.setattr(grid2.desktop_runtime, 'program', lambda source, output: output)
    src = saved(tmp_path/'src', drawn())
    monkeypatch.setattr(sys, 'argv', ['grid2.py', str(src), str(tmp_path/'out'), '--reroute'])
    with pytest.raises(SystemExit):
        grid2.main()
    one = [limit for limit, side in given if side]
    both = [limit for limit, side in given if not side]
    assert one and sum(one) <= sides.TIME+len(one) and [side for _, side in given] == [True]*len(one)+[False]*len(both)
    assert both[-1] == 7200


def test_the_note_has_one_name():
    import class_widths
    assert route_note.NOTE == class_widths.NOTE and route_note.given_up(None) is None and route_note.one_side({}) is None


def test_new_places_never_take_the_other_side():
    import inspect
    import place_compare
    assert "'--keep-side'" in inspect.getsource(place_compare.grid)


def test_the_command_for_new_places_passes_it_on(tmp_path):
    src = tmp_path/'b.kicad_pcb'
    assert 'side' not in replace_parts.rules(src, {}) and replace_parts.rules(src, {}, True)['side'] == 'both'
    (tmp_path/'grid2.json').write_text('{"side": "top"}')
    assert replace_parts.rules(src, {})['side'] == 'top' and replace_parts.rules(src, {}, True)['side'] == 'both'


def test_the_editor_offers_the_side(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    widgets = pytest.importorskip('PyQt6.QtWidgets')
    app = widgets.QApplication.instance() or widgets.QApplication([])
    from settings_editor import Settings
    data = dict(layers=2, bounds=[0, 0, 20, 10], traces=[], vias=[], preplaced=[], ground_planes=0,
                parts={'C1': dict(side='F', pads=[['1', 'VCC', 0, 0, 1, 1, 0, 0]])})
    for raw in ({}, {'side': 'both'}, {'side': 'bottom'}):
        editor = Settings(None, data, {}, raw, False, 'RU')
        assert editor.values()[1].get('side', 'auto') == raw.get('side', 'auto')
    editor.grid.side.setCurrentIndex(editor.grid.side.findData('top'))
    assert editor.values()[1]['side'] == 'top'
    assert app
