import json
import subprocess

import pcbnew as k
import pytest

import class_widths
import power_vias
from freeze import capture
from test_class_widths import POWER, board, draw
from test_replace_parts import zone


NEAR = [('VCC', .2, 9.6, 10+s*.575, 10.4, 10+s*.575) for s in (1, -1)]  # at 0.2 mm from the via on both sides


def crossing(folder, width=1, ends=(4, 16), others=(), behind=(), drill=.3, size=.55, ring=.1, **options):
    """SIG crosses the board and changes the layer in its middle. (board, its report).

    `others`, `behind`: (net, mm, x1, y1, x2, y2) on the front and on the back. ring: mm of copper around a hole that the board asks for."""
    path = board(folder, **options)
    project = path.with_suffix('.kicad_pro')
    rules = json.loads(project.read_text())
    rules['board']['design_settings']['rules']['min_via_annular_width'] = ring
    project.write_text(json.dumps(rules))
    draw(path, *behind)
    b = k.LoadBoard(str(path))
    for t in b.GetTracks():
        t.SetLayer(k.B_Cu)
    k.SaveBoard(str(path), b, True)
    draw(path, ('SIG', width, ends[0], 10, 10, 10), *others)
    b = k.LoadBoard(str(path))
    back, via = k.PCB_TRACK(b), k.PCB_VIA(b)
    back.SetStart(k.VECTOR2I_MM(10, 10))
    back.SetEnd(k.VECTOR2I_MM(ends[1], 10))
    back.SetWidth(k.FromMM(width))
    back.SetLayer(k.B_Cu)
    via.SetPosition(k.VECTOR2I_MM(10, 10))
    via.SetDrill(k.FromMM(drill))
    via.SetWidth(k.FromMM(size))
    for item in (back, via):
        item.SetNet(b.FindNet('SIG'))
        b.Add(item)
    k.SaveBoard(str(path), b, True)
    report = path.with_name('refill.json')
    subprocess.run(['kicad-cli', 'pcb', 'drc', '--refill-zones', '--severity-all', '--all-track-errors', '--format', 'json', '-o', report, path],
                   check=True, capture_output=True, timeout=100)
    return path, report


def vias(path):
    return sorted((round(v.GetDrillValue()/1e6, 3), round(v.GetWidth(k.F_Cu)/1e6, 3)) for v in k.LoadBoard(str(path)).GetTracks() if v.GetClass() == 'PCB_VIA')


def errors(report):
    data = json.loads(report.read_text())
    return sum(v['severity'] == 'error' for v in data['violations'])


def test_the_drill_follows_the_width():
    assert [round(power_vias.drill(w), 3) for w in (.25, .5, 1, 1.2)] == [.15, .3, .6, .7]


def test_a_via_on_a_wide_track_gets_larger(tmp_path):
    path, report = crossing(tmp_path/'a')
    old = errors(report)
    assert power_vias.audit(k.LoadBoard(str(path))) == dict(wide=1, small=1)
    assert power_vias.strengthen(path, report, .2) == dict(wide=1, small=0)
    assert vias(path) == [(.6, .9)] and errors(report) == old
    assert sorted(p.name for p in path.parent.iterdir() if p.is_dir()) == []


def test_thin_tracks_keep_their_via(tmp_path):
    path, report = crossing(tmp_path/'a', .5, drill=.2, size=.5)  # less than the 0.3 mm that the track asks for, but no wide track
    before = path.read_bytes()
    assert power_vias.strengthen(path, report, .2) is None and path.read_bytes() == before


def test_several_vias_carry_a_very_wide_track(tmp_path):
    path, report = crossing(tmp_path/'a', 2)
    assert power_vias.strengthen(path, report, .2) == dict(wide=1, small=0)
    found = vias(path)
    assert len(found) == 2 and max(found)[0] == .8 and sum(drill for drill, _ in found) >= .9*power_vias.drill(2)


def test_beside_other_tracks_the_hole_grows_inside_its_copper(tmp_path):
    path, report = crossing(tmp_path/'a', .6, others=NEAR)
    old = errors(report)
    assert power_vias.strengthen(path, report, .2) == dict(wide=1, small=0)
    assert vias(path) == [(.35, .55)] and errors(report) == old


def test_without_room_a_second_via_stands_beside(tmp_path):
    # Further along the track there is room. The board asks for more copper than a larger hole would leave.
    path, report = crossing(tmp_path/'a', .7, others=NEAR, drill=.254, ring=.147)
    b = k.LoadBoard(str(path))
    front = next(t for t in b.GetTracks() if t.GetClass() != 'PCB_VIA' and t.GetLayer() == k.F_Cu and t.GetNetname() == 'SIG')
    assert front.GetWidth() == k.FromMM(.7)
    assert power_vias.strengthen(path, report, .2)['small'] == 0
    assert [drill for drill, _ in vias(path)] == [.254]*2 and power_vias.audit(k.LoadBoard(str(path)))['wide'] == 1  # and no hole below the one of the router


def second(path):
    """(place of the smallest via in mm, widths of the tracks to it in mm)"""
    items = k.LoadBoard(str(path)).GetTracks()
    via = min((t for t in items if t.GetClass() == 'PCB_VIA'), key=lambda v: v.GetDrillValue())
    at = via.GetPosition()
    return at.x/1e6, at.y/1e6, [t.GetWidth()/1e6 for t in items if t.GetClass() != 'PCB_VIA' and t.GetNetname() == 'SIG' and t.GetEnd() == at]


def lines(x):
    """Options for crossing(): other tracks cross the way of each track behind the via."""
    return dict(others=[('VCC', .2, 10+x, 7, 10+x, 13)], behind=[('VCC', .2, 10-x, 7, 10-x, 13)])


def test_a_second_via_needs_no_tracks_in_the_copper_that_is_there(tmp_path):
    path, report = crossing(tmp_path/'a', 2, **lines(1.35))
    old = errors(report)
    assert power_vias.strengthen(path, report, .2) == dict(wide=1, small=0) and errors(report) == old
    assert [drill for drill, _ in vias(path)] == [.35, .8] and second(path)[2] == []


@pytest.mark.parametrize('gap, low, high', [(.2, .8, .8), (.22, .53, .55)])
def test_a_second_via_stands_aside_of_the_tracks(tmp_path, gap, low, high):
    # Where there is no room for tracks of the full width they carry the share of their hole.
    path, report = crossing(tmp_path/'a', .8, ring=.2, size=.7, **lines(.7))
    old = errors(report)
    assert power_vias.strengthen(path, report, gap) == dict(wide=1, small=0) and errors(report) == old
    x, y, links = second(path)
    assert x == 10 and abs(y-10) > .5 and len(links) == 2 and all(low <= width <= high for width in links)


def test_a_via_stands_beside_the_outline_of_a_pad(tmp_path):
    path, _ = crossing(tmp_path/'a')
    b = k.LoadBoard(str(path))
    next(p for p in b.GetPads() if p.GetNetname() == 'ALONE').SetShape(k.F_Cu, k.PAD_SHAPE_CIRCLE)  # 1 mm at 17, 3
    k.SaveBoard(str(path), b, True)
    b = k.LoadBoard(str(path))
    via, room = next(t for t in b.GetTracks() if t.GetClass() == 'PCB_VIA'), power_vias.Room(b, .2)

    def free(far):
        return room.fits(via, tuple(round((x-far*.7071)*1e6) for x in (17, 3)), k.FromMM(.55), k.FromMM(.3), True)
    assert free(.98) and not free(.97)


def test_the_limit_for_vias_holds(tmp_path):
    path, report = crossing(tmp_path/'a', 2)
    assert power_vias.strengthen(path, report, .2, 1) == dict(wide=1, small=1) and vias(path) == [(.8, 1.1)]


def test_what_kicad_refuses_is_taken_back(tmp_path):
    path, _ = crossing(tmp_path/'a')
    path.with_suffix('.kicad_dru').write_text('(version 1)\n(rule "small" (condition "A.Type == \'Via\'") (constraint hole_size (max 0.4mm)))\n')
    report = path.with_name('refill.json')
    old = errors(report)
    assert power_vias.strengthen(path, report, .2)['wide'] == 1
    assert all(drill <= .4 for drill, _ in vias(path)) and errors(report) == old


def test_locked_vias_stay(tmp_path):
    path, report = crossing(tmp_path/'a')
    b = k.LoadBoard(str(path))
    next(v for v in b.GetTracks() if v.GetClass() == 'PCB_VIA').SetLocked(True)
    k.SaveBoard(str(path), b, True)
    assert power_vias.strengthen(path, report, .2) == dict(wide=1, small=1) and vias(path) == [(.3, .55)]


def test_a_failure_leaves_the_board(tmp_path, monkeypatch):
    path, report = crossing(tmp_path/'a')
    before = path.read_bytes()

    def fail(*args, **options):
        raise subprocess.TimeoutExpired('kicad-cli', 900)
    monkeypatch.setattr(power_vias.drc_key, 'run', fail)
    with pytest.raises(subprocess.TimeoutExpired):
        power_vias.strengthen(path, report, .2)
    assert path.read_bytes() == before and not [p for p in path.parent.iterdir() if p.is_dir()]


def test_an_area_is_wide_and_a_thin_track_in_it_is_not_the_limit(tmp_path):
    path, _ = crossing(tmp_path/'a')
    b = k.LoadBoard(str(path))
    front = next(t for t in b.GetTracks() if t.GetClass() != 'PCB_VIA' and t.GetLayer() == k.F_Cu)
    front.SetWidth(k.FromMM(.25))
    assert power_vias.audit(b)['wide'] == 0
    zone(b, 'SIG', 1, 1, 12, 18)
    k.SaveBoard(str(path), b, True)
    report = path.with_name('refill.json')
    power_vias.drc_key.refill(path, report)
    old = errors(report)
    assert power_vias.audit(k.LoadBoard(str(path))) == dict(wide=1, small=1)
    assert power_vias.strengthen(path, report, .2) == dict(wide=1, small=0) and vias(path) == [(.6, .9)] and errors(report) == old
    b = k.LoadBoard(str(path))  # with an area on both sides only the tracks are there to go by
    zone(b, 'SIG', 1, 1, 12, 18, k.B_Cu)
    k.ZONE_FILLER(b).Fill(b.Zones())
    assert power_vias.audit(b)['wide'] == 0


def test_a_larger_hole_does_not_touch_a_pad(tmp_path):
    path, _ = crossing(tmp_path/'a')
    b = k.LoadBoard(str(path))
    next(p for p in b.GetPads() if p.GetParentFootprint().GetReference() == 'A').SetAttribute(k.PAD_ATTRIB_SMD)  # 1 mm at 4, 10
    next(p for p in b.GetPads() if p.GetParentFootprint().GetReference() == 'A').SetDrillSize(k.VECTOR2I(0, 0))
    k.SaveBoard(str(path), b, True)
    b = k.LoadBoard(str(path))
    via, room = next(t for t in b.GetTracks() if t.GetClass() == 'PCB_VIA'), power_vias.Room(b, .2)

    def free(x):
        return room.fits(via, (round(x*1e6), 10_000_000), k.FromMM(.9), k.FromMM(.6))
    assert not free(4.8) and free(4.81)


def test_vias_stay_as_they_are_between_the_contacts_of_the_edge(tmp_path, monkeypatch):
    path, report = crossing(tmp_path/'a', 2)
    before = path.read_bytes()
    monkeypatch.setattr(power_vias.contacts, 'edge_boxes', lambda board: [(0, 0, 20_000_000, 20_000_000)])
    assert power_vias.strengthen(path, report, .2) == dict(wide=1, small=1) and path.read_bytes() == before
    monkeypatch.setattr(power_vias.contacts, 'edge_boxes', lambda board: [(10_800_000, 0, 20_000_000, 20_000_000)])
    assert power_vias.strengthen(path, report, .2) == dict(wide=1, small=0)
    assert all(at.x+r <= 10_800_000 for at, r in ((v.GetPosition(), v.GetWidth(k.F_Cu)//2) for v in k.LoadBoard(str(path)).GetTracks() if v.GetClass() == 'PCB_VIA'))


def test_a_fill_that_hangs_is_repeated(tmp_path, monkeypatch):
    path, report = crossing(tmp_path/'a')
    before, real, limits = path.read_bytes(), power_vias.drc_key.run, []

    def once(command, timeout):
        limits.append(timeout)
        if len(limits) == 1:
            command[-1].write_text('half a board')
            raise subprocess.TimeoutExpired('kicad-cli', timeout)
        return real(command, timeout=timeout)
    monkeypatch.setattr(power_vias.drc_key, 'run', once)
    assert power_vias.strengthen(path, report, .2) == dict(wide=1, small=0) and limits == [180, 600]

    def fail(command, timeout):
        command[-1].write_text('half a board')
        raise subprocess.TimeoutExpired('kicad-cli', timeout)
    monkeypatch.setattr(power_vias.drc_key, 'run', fail)
    path.write_bytes(before)
    with pytest.raises(subprocess.TimeoutExpired):
        power_vias.drc_key.refill(path, report)
    assert path.read_bytes() == before


@pytest.mark.parametrize('change, sizes', [({}, [(.6, .9)]), (dict(contact_refs=['J1']), None), (dict(frozen=True), None)])
def test_the_last_step_after_the_optimizer(tmp_path, change, sizes):
    """grid2.py --keep-width leaves the vias alone. Every program that widens the tracks later has to make up for it."""
    path, _ = crossing(tmp_path/'a')
    before, names = path.read_bytes(), ['SIG'] if change.pop('frozen', False) else []
    b = k.LoadBoard(str(path))
    if names:
        for t in b.GetTracks():
            t.SetLocked(True)
        k.SaveBoard(str(path), b, True)
        before = path.read_bytes()
    for name, data in (('p', {}), ('f', capture(b, names)), ('g', dict(gap_mm=.2, **change))):
        (tmp_path/name).write_text(json.dumps(data))
    report = class_widths.finish(path, tmp_path/'out', tmp_path/'g', tmp_path/'p', tmp_path/'f')
    assert path.read_bytes() == before
    if sizes is None:
        assert report is None
        return
    assert report == tmp_path/'out/report' and vias(report/path.name) == sizes and power_vias.audit(k.LoadBoard(str(report/path.name))) == dict(wide=1, small=0)
    assert len(json.loads((report/'metrics.json').read_text())['active']['vias']) == 1


def test_wider_tracks_and_their_vias_end_in_one_report(tmp_path):
    path, _ = crossing(tmp_path/'a', others=[('VCC', .2, 3, 4, 3, 16)], classes=[dict(POWER, track_width=1.2)], patterns=[('Power', 'SIG')])
    for name, data in (('p', {}), ('f', capture(k.LoadBoard(str(path)), [])), ('g', dict(gap_mm=.2))):
        (tmp_path/name).write_text(json.dumps(data))
    report = class_widths.finish(path, tmp_path/'out', tmp_path/'g', tmp_path/'p', tmp_path/'f')
    assert report == tmp_path/'out/report' and vias(report/path.name) == [(.7, 1)] and vias(tmp_path/'out/report-before-vias'/path.name) == [(.3, .55)]
    metrics = json.loads((report/'metrics.json').read_text())
    assert metrics['base']['widths']['classes']['Power']['below'] == 12 and metrics['active']['widths']['classes']['Power']['below'] == 0
