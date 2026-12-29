"""New places are worked out on copies, and nothing but the places of released parts changes."""
import hashlib
import json
from pathlib import Path
import subprocess

import pytest

import desktop_runtime
import drc_key
import new_places
import replace_parts
from place import k
from project_paths import NATIVE
from test_replace_parts import part, sheet, zone


@pytest.fixture(scope='session')
def binary(tmp_path_factory):
    return desktop_runtime.program(NATIVE/'anneal.cpp', tmp_path_factory.mktemp('anneal')/'anneal')


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(new_places, 'MOVES', 100_000)
    monkeypatch.setattr(new_places, 'PER_PART', 1000)


def sample():
    """Two connectors at the ends, chips between them on the wrong sides, a row of three resistors and a poured net."""
    board = sheet(size=(80, 50))
    part(board, 'J1', 'Connector_JST', 'JST', 8, 25, size=(6, 14), pads=4, drill=1)
    part(board, 'J2', 'Connector_JST', 'JST', 72, 25, size=(6, 14), pads=4, drill=1)
    part(board, 'U1', 'Package_SO', 'SOIC-8', 60, 10, size=(6, 6), pads=8)
    part(board, 'U2', 'Package_SO', 'SOIC-8', 20, 40, size=(6, 6), pads=8)
    for i in range(3):
        part(board, f'R{i+1}', 'Resistor_SMD', 'R_0603', 40, 20+3*i)
    part(board, 'C1', 'Capacitor_SMD', 'C_0603', 30, 10)
    part(board, 'R9', 'Resistor_SMD', 'R_0603', 40, 40, back=True)
    zone(board, 'N3', 1, 1, 78, 48, k.B_Cu)
    track = k.PCB_TRACK(board)
    track.SetStart(k.VECTOR2I_MM(30, 30))
    track.SetEnd(k.VECTOR2I_MM(35, 30))
    track.SetLayer(k.F_Cu)
    board.Add(track)
    via = k.PCB_VIA(board)
    via.SetPosition(k.VECTOR2I_MM(35, 30))
    via.SetNet(board.FindNet('N3'))
    board.Add(via)
    return board


def saved(tmp_path, board):
    path = tmp_path/'b.kicad_pcb'
    k.SaveBoard(str(path), board)
    return path


def places(path):
    return {fp.GetReference(): (*fp.GetPosition(), fp.GetOrientationDegrees()) for fp in k.LoadBoard(str(path)).GetFootprints()}


def test_the_whole_run(tmp_path, capsys):
    src = saved(tmp_path, sample())
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    old = places(src)
    result = replace_parts.place(src, tmp_path/'out')
    assert before == {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    assert result == json.loads((tmp_path/'out/result.json').read_text())
    assert result['stays'] == ['J1', 'J2'] and result['sha256'] == hashlib.sha256(src.read_bytes()).hexdigest()
    assert result['removed'] == dict(tracks=1, vias=1, zone_vias=1, teardrops=0)
    good = [row for row in result['tries'] if 'refused' not in row]
    assert good and good[0]['length'] < .9
    for row in good:
        new = places(tmp_path/'out'/row['board'])
        assert new['J1'] == old['J1'] and new['J2'] == old['J2'] and new['U1'] != old['U1']
        steps = [(new[f'R{i+1}'][0]-new[f'R{i}'][0], new[f'R{i+1}'][1]-new[f'R{i}'][1]) for i in (1, 2)]
        assert max(abs(steps[0][axis]-steps[1][axis]) for axis in (0, 1)) <= 2                          # the row is still a row, 3 mm apart
        assert max(map(abs, steps[0])) == pytest.approx(3e6, abs=2) and min(map(abs, steps[0])) <= 2
        assert len(k.LoadBoard(str(tmp_path/'out'/row['board'])).GetTracks()) == 0
        assert not new_places.made(drc_key.load((tmp_path/'out'/row['board']).with_name('bare.json')), drc_key.load(tmp_path/'out/start/bare.json'))


def described(board, held=()):
    parts = new_places.ordered(board)
    return new_places.describe(board, [fp.GetReference() in held for fp in parts], [None]*len(parts))


def test_the_same_seed_gives_the_same_places(binary):
    text = described(sample(), {'J1', 'J2'})
    runs = [subprocess.run([binary, f'seed={seed}', 'moves=50000'], input=text, text=True, capture_output=True, check=True).stdout for seed in (3, 3, 4)]
    assert runs[0] == runs[1] != runs[2]


def test_a_net_with_400_pads(binary):
    board = sheet()
    for i in range(20):
        fp = part(board, f'U{i}', 'Package_SO', 'SOIC-20', 10+16*(i % 5), 10+15*(i//5), size=(12, 6), pads=20)
        for p in fp.Pads():
            p.SetNet(board.FindNet('N0'))
    done = subprocess.run([binary, 'seed=1', 'moves=20000'], input=described(board), text=True, capture_output=True)
    assert done.returncode == 0 and len(done.stdout.splitlines()) == 20


@pytest.mark.parametrize('damage', [lambda t: '', lambda t: 'x', lambda t: t[:len(t)//2], lambda t: t.replace('P 1 ', 'P 7 ', 1),
                                    lambda t: t.split('\n', 1)[0].replace(' ', ' -', 1)+'\n'+t.split('\n', 1)[1], lambda t: t+'G 0 99\n'])
def test_the_placement_program_refuses_damaged_input(binary, damage):
    done = subprocess.run([binary, 'seed=1', 'moves=100'], input=damage(described(sample())), text=True, capture_output=True, timeout=20)
    assert done.returncode == 2 and done.stderr.startswith('anneal: ')


def test_free_space_around_parts(tmp_path):
    board = sheet()
    fp = part(board, 'R1', 'Resistor_SMD', 'R_0603', 20, 20)
    with_yard = new_places.body(fp, 0, 0, 1000)
    for item in list(fp.GraphicalItems()):
        fp.Remove(item)
    fp.BuildCourtyardCaches()
    bare = new_places.body(fp, 0, 0, 1000)
    pads = new_places.envelope(fp)
    assert with_yard == pytest.approx([18, 19, 22, 21], abs=.11)  # with the line of the courtyard
    assert [abs(a-b) for a, b in zip(bare, pads)] == pytest.approx([new_places.BODY]*4)
    # The wide clearance of one pad counts in full, less the half of the usual gap that the other part brings.
    fp.FindPadByNumber('1').SetLocalClearance(k.FromMM(2))
    fp = k.LoadBoard(str(saved(tmp_path, board))).FindFootprintByReference('R1')
    assert new_places.body(fp, 0, k.FromMM(.2), 1000)[0] == pytest.approx(pads[0]-1.9, abs=.01)


def test_the_map_of_forbidden_places():
    board = sheet(size=(20, 10))
    ban = zone(board, '', 10, 0, 5, 10)
    ban.SetIsRuleArea(True)
    ban.SetDoNotAllowTracks(False)
    ban.SetDoNotAllowVias(False)
    ban.SetDoNotAllowPads(False)
    ban.SetDoNotAllowFootprints(True)
    size, *rows = new_places.forbidden(board, new_places.Outline(board).require(), [])
    assert size == '40 20' and len(rows) == 20 and {len(row) for row in rows} == {40}
    assert set(rows[0]) == {'1'} and rows[10][1:20] == '0'*19 and rows[10][20:30] == '1'*10 and rows[10][30:39] == '0'*9


def test_only_released_places_may_change(tmp_path):
    src = saved(tmp_path, sample())
    names = [fp.GetReference() for fp in new_places.ordered(k.LoadBoard(str(src)))]
    held = [name in ('J1', 'J2') for name in names]
    with pytest.raises(ValueError, match='J1 stays, yet it got a new place'):
        new_places.put(src, held, [(names.index('J1'), 10, 10, 0)], tmp_path/'a')
    out = new_places.put(src, held, [(names.index('R9'), 33.3, 12.1, 90)], tmp_path/'b')
    old, new = places(src), places(out)
    assert {name for name in old if old[name] != new[name]} == {'R9'} and new['R9'][:2] == (33300000, 12100000)


def test_teardrops_and_copper_leave_the_copy(tmp_path):
    board = sample()
    zone(board, 'N1', 18, 18, 4, 4)
    src = saved(tmp_path, board)
    head, *zones = src.read_text().split('(zone')
    zones = [z.replace('(connect_pads', '(attr (teardrop (type padvia)))(connect_pads', 1) if '"N1"' in z else z for z in zones]
    src.write_text('(zone'.join([head, *zones]))
    (tmp_path/'start').mkdir()
    pcb, gone = new_places.start(src, tmp_path/'start', {}, {})
    board = k.LoadBoard(str(pcb))
    assert gone == dict(tracks=1, vias=1, zone_vias=1, teardrops=1)
    assert len(board.GetTracks()) == 0 and [z.GetNetname() for z in board.Zones()] == ['N3']


def test_only_new_errors_that_matter_count():
    def report(*rows):
        return dict(violations=[dict(type=name, severity=severity, items=[dict(uuid=i, description='', pos=dict(x=0, y=0)) for i in ids])
                                for name, severity, ids in rows], unconnected_items=[])
    before = report(('courtyards_overlap', 'error', ['a', 'b']))
    assert not new_places.made(report(('courtyards_overlap', 'error', ['b', 'a'])), before)
    assert new_places.made(report(('courtyards_overlap', 'error', ['a', 'c'])), before) == {'courtyards_overlap': 1}
    assert not new_places.made(report(('silk_overlap', 'error', ['x', 'y']), ('clearance', 'warning', ['x', 'y']), ('starved_thermal', 'error', ['x'])), before)


def test_crystals_and_supply_capacitors_are_tied_to_their_chip():
    board = sheet()
    chip = part(board, 'U1', 'Package_SO', 'SOIC-8', 50, 40, size=(8, 6), pads=8)
    guest = part(board, 'U2', 'Package_SO', 'SOIC-8', 66, 48, size=(8, 6), pads=8)       # shares the capacitor of U1
    crystal = part(board, 'Y1', 'Crystal', 'Crystal_HC49', 40, 40)
    near, far, signal, load = (part(board, ref, 'Capacitor_SMD', 'C_0603', x, y) for ref, x, y in (('C1', 60, 40), ('C2', 90, 40), ('C3', 45, 40), ('C4', 38, 46)))
    for name in ('+5V', 'GND', 'XTAL1', 'XTAL2', 'SIG'):
        board.Add(k.NETINFO_ITEM(board, name))

    def wire(fp, *nets):
        for p in fp.Pads():
            p.SetNet(board.FindNet(nets[(int(p.GetNumber())-1) % len(nets)]))
    wire(chip, 'XTAL1', 'XTAL2', '+5V', 'GND', 'SIG')
    wire(guest, 'SIG', 'SIG', '+5V', 'GND')
    wire(crystal, 'XTAL1', 'XTAL2')
    for fp in (near, far):
        wire(fp, '+5V', 'GND')
    wire(signal, 'SIG', 'GND')
    wire(load, 'XTAL1', 'GND')
    rows = described(board).splitlines()
    names = [fp.GetReference() for fp in new_places.ordered(board)]
    owners = {names[int(row.split()[1])]: int(row.split()[11]) for row in rows if row.startswith('P ')}
    assert owners == {'U1': -1, 'U2': names.index('C1'), 'Y1': names.index('U1'), 'C1': names.index('U1'), 'C2': -1, 'C3': -1,
                      'C4': names.index('Y1')}                                                    # C2 is too far to belong to the chip
    assert sorted(map(float, rows[1].split())) == sorted([.5, .5, 1, new_places.CLOCK, new_places.CLOCK])


def test_the_order_of_the_parts_does_not_depend_on_their_ids(tmp_path):
    board = sample()
    first = described(k.LoadBoard(str(saved(tmp_path, board))))
    for fp in board.GetFootprints():
        fp.ResetUuid()
    assert described(k.LoadBoard(str(saved(tmp_path, board)))) == first


def test_repeated_ids_get_apart(tmp_path):
    path = tmp_path/'b.kicad_pcb'
    path.write_text(f'(a (uuid "11111111-0000-0000-0000-000000000000")) (b (uuid "11111111-0000-0000-0000-000000000000")) (c (uuid "{drc_key.EMPTY}")) (d (uuid "22222222-0000-0000-0000-000000000000"))')
    new_places.distinct(path)
    ids = [text.split('"')[0] for text in path.read_text().split('(uuid "')[1:]]
    assert len(set(ids)) == 4 and drc_key.EMPTY not in ids and ids[0][0] == '1' and ids[3][0] == '2'


def test_an_old_error_that_got_worse_is_new():
    def report(gap):
        return dict(violations=[dict(type='clearance', severity='error', description=f'(board setup clearance 0.2000 mm; actual {gap} mm)',
                                     items=[dict(uuid=i, description='', pos=dict(x=0, y=0)) for i in 'ab'])], unconnected_items=[])
    assert not new_places.made(report('0.1500'), report('0.1500')) and not new_places.made(report('0.1800'), report('0.1500'))
    assert new_places.made(report('0.0500'), report('0.1500')) == {'clearance': 1}


def test_a_net_that_is_everywhere_does_not_pull(monkeypatch):
    monkeypatch.setattr(new_places, 'CROWD', 3)
    board = sheet()
    for i in range(4):
        part(board, f'R{i}', 'Resistor_SMD', 'R_0603', 20+10*i, 20)
    for fp in board.GetFootprints():
        fp.FindPadByNumber('1').SetNet(board.FindNet('N0'))
    assert '0' in described(board).splitlines()[1].split()


def test_a_full_list_of_kicad_cannot_be_compared():
    def report(name, count):
        return dict(violations=[dict(type=name, severity='error', items=[dict(uuid=str(i), description='', pos=dict(x=0, y=0))]) for i in range(count)], unconnected_items=[])
    assert 'clearance' in new_places.full(report('clearance', 600))
    assert not new_places.full(report('clearance', 5)) and not new_places.full(report('silk_overlap', 600)) and not new_places.full(report('starved_thermal', 600))


def test_parts_may_stay_as_close_as_the_user_has_put_them(binary):
    board = sheet(size=(12, 8))                                                   # nowhere else to go
    part(board, 'J1', 'Connector_JST', 'JST', 6, 4, size=(11, 7), pads=4, drill=1)
    part(board, 'R1', 'Resistor_SMD', 'R_0603', 6, 4)
    done = subprocess.run([binary, 'seed=1', 'moves=20000'], input=described(board, {'J1'}), text=True, capture_output=True, check=True)
    assert 'overlap 0.000' in done.stderr.splitlines()[-1] and 'moved 0' in done.stderr.splitlines()[-1]


def test_the_copy_remembers_wide_tracks(tmp_path):
    board = sample()
    for t in board.GetTracks():
        if t.GetClass() != 'PCB_VIA':
            t.SetNet(board.FindNet('N1'))
            t.SetWidth(k.FromMM(1.5))
    src = saved(tmp_path, board)
    (tmp_path/'start').mkdir()
    pcb, _ = new_places.start(src, tmp_path/'start', {}, {})
    names = [fp.GetReference() for fp in new_places.ordered(k.LoadBoard(str(pcb)))]
    out = new_places.put(pcb, [False]*len(names), [(names.index('R9'), 33, 12, 0)], tmp_path/'place')
    assert json.loads(out.with_suffix('.drawn-widths.json').read_text()) == {'N1': 1.5} and not list(tmp_path.glob('*.drawn-*'))


def test_a_part_that_the_list_holds_stays_when_its_group_is_lost(tmp_path):
    board = sample()
    group = k.PCB_GROUP(board)
    board.Add(group)
    for ref in ('J1', 'R9'):
        group.AddItem(board.FindFootprintByReference(ref))
    src = saved(tmp_path, board)
    ids = {fp.GetReference(): fp.m_Uuid.AsString() for fp in k.LoadBoard(str(src)).GetFootprints()}
    src.write_text(src.read_text().replace(f'(uuid "{ids["C1"]}")', f'(uuid "{ids["R9"]}")'))
    listed = {row['name'] for row in replace_parts.listing(src)[1] if not row['moves']}
    result = replace_parts.place(src, tmp_path/'out')
    assert listed <= set(result['stays'])
