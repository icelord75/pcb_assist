"""New places from the desktop app: the settings of its window, the list for it, the run in the worker and what it leaves behind."""
import hashlib
import json
from pathlib import Path
import shutil

import pytest

import new_places
import place_compare as pc
import replace_parts
import replace_run
import replace_words
from place import k
from test_new_places import sample, saved
from test_place_compare import drawn, quick, row  # noqa: F401, quick is a fixture
from test_replace_parts import part, sheet, zone


def job(src, **more):
    return dict(board=str(src), sha256=hashlib.sha256(src.read_bytes()).hexdigest(), seed=7, profile='', grid='', critical='', routing='', edits={}) | more


def refused(function, *args):
    with pytest.raises(ValueError) as error:
        function(*args)
    return replace_words.why(error.value)['code']


def test_the_window_settings_reach_the_list_and_the_run(tmp_path):
    held = dict(R1=dict(xy=[0, 0], side='F', angle=0))
    src = saved(tmp_path, sample())
    (tmp_path/'profile.json').write_text(json.dumps(dict(fixed=held)))           # beside the board, yet the window decides which files count
    folder = tmp_path/'a'
    folder.mkdir()
    pcb = replace_run.inputs(job(src), folder)
    assert pcb.read_bytes() == src.read_bytes() and json.loads((folder/'profile.json').read_text()) == {} and not (folder/'grid2.json').exists()
    folder = tmp_path/'b'
    folder.mkdir()
    grid = tmp_path/'my-grid.json'
    grid.write_text('{"gap_mm": 0.3}')
    ports = dict(ports={'R1': dict(face='N', width=1, depth=1, inset=0)})
    pcb = replace_run.inputs(job(src, profile=str(tmp_path/'profile.json'), grid=str(grid), access=ports), folder)
    assert json.loads((folder/'grid2.json').read_text()) == dict(gap_mm=.3)
    assert json.loads((folder/'profile.json').read_text()) == dict(fixed=held, access=ports)
    assert replace_run.parts(pcb)['gaps'] is True
    folder = tmp_path/'d'
    folder.mkdir()
    checked = dict(escape=dict(gap_mm=.3, wide_gaps=False))             # of the pad escape check, not of the route
    pcb = replace_run.inputs(job(src, settings=dict(profile=checked, grid={})), folder)
    assert replace_parts.rules(pcb, replace_parts.profile(pcb)).get('gap_mm') != .3 and replace_run.parts(pcb)['gaps'] is True
    (folder/'grid2.json').unlink()
    assert replace_parts.rules(pcb, replace_parts.profile(pcb))['gap_mm'] == .3 and replace_run.parts(pcb)['gaps'] is False
    folder = tmp_path/'c'
    folder.mkdir()
    replace_run.inputs(job(src, profile=str(tmp_path/'profile.json'), settings=dict(profile=dict(power_widths={'A': 1}), grid=dict(gap_mm=.2))), folder)
    assert json.loads((folder/'profile.json').read_text()) == dict(power_widths={'A': 1}) and json.loads((folder/'grid2.json').read_text()) == dict(gap_mm=.2)


def test_what_the_window_has_changed_in_the_meantime(tmp_path):
    src = saved(tmp_path, sample())
    out = tmp_path/'out'
    out.mkdir()
    assert refused(replace_run.inputs, job(src, edits={'R1': {}}), out) == 'edits'
    assert refused(replace_run.inputs, job(src, critical='x.json'), out) == 'protected'
    assert refused(replace_run.inputs, job(src, sha256='0'), out) == 'reopen'
    assert refused(replace_run.inputs, job(src, profile=str(src)), out) == 'file'
    assert refused(replace_run.inputs, job(src, settings=dict(profile=dict(fixed=['R1']), grid={})), out) == 'file'
    src.unlink()
    assert refused(replace_run.inputs, dict(board=str(src)), out) == 'no_file'


def test_the_list_knows_the_usual_answer_and_the_groups(tmp_path):
    board = sheet()
    for number, refs in enumerate((('J1', 'R1'), ('R2', 'R3'))):
        group = k.PCB_GROUP(board)
        board.Add(group)
        for n, ref in enumerate(refs):
            group.AddItem(part(board, ref, *(('Connector_JST', 'JST') if ref == 'J1' else ('Resistor_SMD', 'R_0603')), 20+20*n, 20+20*number, value=ref+'!'))
    part(board, 'R4', 'Resistor_SMD', 'R_0603', 60, 60, back=True).SetLocked(True)
    zone(board, 'N0', 5, 5, 90, 70)
    path = tmp_path/'b.kicad_pcb'
    k.SaveBoard(str(path), board)
    plain = replace_run.parts(path)
    rows = {one['name']: one for one in plain['rows']}
    assert [name for name, one in rows.items() if one['moves']] == ['R2', 'R3'] and rows['R4']['certain'] and rows['R4']['side'] == 'B'
    assert rows['J1']['group'] == rows['R1']['group'] != rows['R2']['group'] == rows['R3']['group'] is not None and rows['R4']['group'] is None
    assert rows['R1']['why'] == dict(code='group', part='J1') and rows['J1']['value'] == 'J1!' and 0 < plain['estimate'][0] < plain['estimate'][1]
    assert json.loads(json.dumps(plain)) == plain and plain['gone'] == dict(tracks=0, vias=0, zone_vias=0, teardrops=0)
    rows = {one['name']: one for one in replace_run.parts(path, ['R2'], ['J1', 'R1'])['rows']}
    assert [name for name, one in rows.items() if one['moves']] == ['J1', 'R1'] and rows['R3']['why'] == dict(code='group', part='R2')
    assert rows['R3']['usual']['moves'] and rows['J1']['why']['code'] == 'released' and rows['J1']['usual']['why']['code'] != 'released'
    assert replace_run.parts(path, ['R2'])['rows'] and not any(one['moves'] for one in replace_run.parts(path, ['R2'])['rows'])     # no error
    assert replace_run.parts(path, ['nobody']) == dict(refused=dict(code='no_part', parts='nobody'))


@pytest.fixture
def routed(monkeypatch, quick):  # noqa: F811
    """run() with stored figures instead of the router. The boards and their reports are real."""
    figures = {}

    def route(pcb, out, rules, seed, end):
        found = dict(figures[int(out.name)], seconds=1)
        out.with_suffix('.log').write_text('said')
        if 'failed' in found:
            return found
        shutil.copytree(pcb.parent, out/'report')
        (out/'profile.json').write_text('{}')
        (out/'router').write_text('x'*1000)
        return dict(found, board=str(out/'report'/pcb.name))
    monkeypatch.setattr(pc, 'route', route)
    drawn(monkeypatch)

    def start(root, src, answers={}, **more):
        root.mkdir()
        seen = []
        replace_run.run(root, job(src, replace=answers, **more), lambda name, **data: seen.append((name, data)))
        return seen, json.loads((root/'replace.json').read_text())
    return figures, start


def test_a_run_leaves_the_variants_and_no_rubbish(tmp_path, routed):
    figures, start = routed
    figures.update({0: row(), 1: row(length=900), 2: row(length=800)})
    held = dict(R9=dict(xy=[0, 0], side='F', angle=0))
    src = saved(tmp_path, sample())
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir() if path.is_file()}
    seen, result = start(tmp_path/'run', src, settings=dict(profile=dict(fixed=held, groups=[['R1', 'R2']]), grid=dict(wide_gaps=False)))
    assert result['gaps_off'] is True
    assert json.loads((tmp_path/'run/variants/2/profile.json').read_text()) == dict(fixed=held, groups=[['R1', 'R2']])   # they hold for the next run too
    assert [data['stage'] for name, data in seen if name == 'replace' and data.get('done', 0) == 0] == ['start', 'places', 'own', 'route', 'compare', 'report']
    assert sorted(data['done'] for name, data in seen if data.get('stage') == 'route') == [0, 1, 2, 3]
    assert seen[-1] == ('replaced', dict(outcome='recommended', file='replace.json'))
    assert result['source'] == str(src) and result['chosen'] == 2 and result['board'] == f'variants/2/{src.name}'
    shutil.move(tmp_path/'run', tmp_path/'moved')                       # as the app does when the run is over
    root = tmp_path/'moved'
    assert sorted(path.name for path in root.iterdir()) == ['input', 'logs', 'replace.json', 'variants']
    assert sorted(path.name for path in (root/'logs').iterdir()) == ['0.log', '1.log', '2.log']
    old = len(k.LoadBoard(str(src)).GetTracks())
    for one in (result['present'], *(try_['routed'] for try_ in result['tries'] if 'routed' in try_)):
        folder = (root/one['board']).parent
        report = json.loads((folder/'metrics.json').read_text())
        assert k.LoadBoard(str(root/one['board'])) and (folder/'index.html').is_file() and (folder/'grid2.json').is_file() and (folder/'profile.json').is_file()
        assert len(report['base']['traces'])+len(report['base']['vias']) == old > 0 == len(report['active']['traces'])    # the board of the user is the one before
    assert not any('board' in try_ for try_ in result['tries'])
    assert before == {path.name: path.read_bytes() for path in tmp_path.iterdir() if path.is_file()}


def test_a_run_without_a_better_board_is_a_result(tmp_path, routed):
    figures, start = routed
    figures.update({0: row(), 1: row(length=1100), 2: dict(failed=replace_words.say('router', text='no way'), unroutable=True)})
    src = saved(tmp_path, sample())
    seen, result = start(tmp_path/'run', src)
    assert seen[-1][1]['outcome'] == 'stays' and result['chosen'] is None and 'board' not in result
    assert [try_['why']['code'] for try_ in result['tries'][:2]] == ['longer', 'router'] and sorted(path.name for path in (tmp_path/'run/variants').iterdir()) == ['0', '1']


def test_a_refusal_is_a_result_and_a_defect_is_none(tmp_path, routed, monkeypatch):
    figures, start = routed
    src = saved(tmp_path, sample())
    everything = [one['name'] for one in replace_run.parts(src)['rows'] if one['moves']]
    seen, result = start(tmp_path/'none', src, dict(fixed=everything))
    assert seen[-1] == ('replaced', dict(outcome='refused', file='replace.json')) and result['why'] == dict(code='none_moves') and not (tmp_path/'none/replace').exists()
    assert start(tmp_path/'old', src, sha256='0')[1]['why'] == dict(code='reopen')
    monkeypatch.setattr(replace_parts, 'place', lambda *args: 1/0)
    with pytest.raises(ZeroDivisionError):
        start(tmp_path/'defect', src)
    monkeypatch.setattr(replace_parts, 'place', lambda *args: (_ for _ in ()).throw(ValueError('KiCad has a new format')))
    with pytest.raises(ValueError, match='new format'):
        start(tmp_path/'another', src)


def test_a_board_changed_during_the_run_keeps_the_variants(tmp_path, routed, monkeypatch):
    figures, start = routed
    figures.update({0: row(), 1: row(length=900), 2: row(length=800)})
    src, compare = saved(tmp_path, sample()), pc.compare

    def saves(*args):
        src.write_text(src.read_text()+'\n')                            # the user goes on in KiCad
        return compare(*args)
    monkeypatch.setattr(pc, 'compare', saves)
    seen, result = start(tmp_path/'run', src)
    assert result['changed'] is True and result['outcome'] == 'recommended' and (tmp_path/'run'/result['board']).is_file()


def test_a_failed_report_does_not_cost_the_boards(tmp_path, routed, monkeypatch, capfd):
    figures, start = routed
    figures.update({0: row(), 1: row(length=900), 2: row(length=800)})
    monkeypatch.setattr(replace_run.assist, '__file__', str(tmp_path/'missing.py'))
    seen, result = start(tmp_path/'run', saved(tmp_path, sample()))
    assert seen[-1][1]['outcome'] == 'recommended' and (tmp_path/'run'/result['board']).is_file()


def test_an_event_starts_its_own_line(capfd):
    print('half a line', end='')
    replace_run.tell('replace', stage='route', done=1)
    assert json.loads(capfd.readouterr().out.splitlines()[1].removeprefix('@pcb ')) == dict(event='replace', stage='route', done=1)


def test_the_worker_takes_no_other_step_along(tmp_path):
    import gui_worker
    src = saved(tmp_path, sample())
    for more in (dict(route=True), dict(straighten={}), dict(area=[0, 0, 1, 1])):
        (tmp_path/'job.json').write_text(json.dumps(job(src, replace={}, **more)))
        with pytest.raises(ValueError, match='separate run'):
            gui_worker.execute(tmp_path)


def test_places_in_the_way_of_a_cable_are_refused(tmp_path, quick, monkeypatch):  # noqa: F811
    board = sheet()
    part(board, 'J1', 'Connector_JST', 'JST', 50, 4, size=(8, 4))
    part(board, 'R1', 'Resistor_SMD', 'R_0603', 20, 40)
    part(board, 'R2', 'Resistor_SMD', 'R_0603', 50, 60)
    path = tmp_path/'b.kicad_pcb'
    k.SaveBoard(str(path), board)
    ways = dict(access=dict(zones=[['F', 15, 35, 25, 45], ['B', 45, 55, 55, 65]], ports={'J1': dict(face='S', width=10, depth=20, inset=0)}))
    assert replace_parts.blocking(k.LoadBoard(str(path)), ways) == {'R1'}   # R2 is on the other side
    cable = dict(fixed={'J1': dict(xy=[50, 4], side='F', angle=0, cable=[15, 35, 55, 65])})
    assert replace_parts.blocking(k.LoadBoard(str(path)), cable) == {'R1', 'R2'} and not replace_parts.blocking(k.LoadBoard(str(path)), dict(fixed=['J1']))
    moved = k.LoadBoard(str(path))
    moved.FindFootprintByReference('R2').SetPosition(k.VECTOR2I_MM(50, 20))
    assert replace_parts.blocking(moved, ways) == {'R1', 'R2'} and replace_parts.blocking(moved, {}) == set()
    src = saved(tmp_path, sample())
    everywhere = dict(access=dict(zones=[['*', -500, -500, 500, 500]]))
    (tmp_path/'profile.json').write_text(json.dumps(everywhere))
    assert any('refused' not in try_ for try_ in replace_parts.place(src, tmp_path/'same')['tries'])            # they stood there before
    calls = []
    monkeypatch.setattr(replace_parts, 'blocking', lambda board, cfg: calls.append(1) or ({'R9'} if len(calls) > 2 else set()))
    tries = replace_parts.place(src, tmp_path/'out')['tries']
    assert [replace_words.why(try_['refused'])['code'] for try_ in tries if 'board' in try_] == ['access']*sum('board' in try_ for try_ in tries) != []
