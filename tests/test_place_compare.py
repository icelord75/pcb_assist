"""The new places win only when every figure allows it, and a hung route ends with all of its programs."""
import ast
import json
import math
import os
from pathlib import Path
import pickle
import signal
import subprocess
import sys
import time

import pytest

import place_compare as pc
import replace_parts
import replace_words
from place import k
from test_new_places import sample, saved
from test_replace_parts import part, sheet


def row(length=1000, vias=40, loose=0, opens=0, parity=0, issues=0, thin=0, wide=1000, width=.25, copper=None, fixed=(), hidden=(), net=None, **more):
    return dict(length=length, vias=vias, loose=loose, nets={'+5V': dict(zip(('target', 'length', 'below', 'half'), net))} if net else {}, **more, opens=opens, parity=parity, issues=issues, width=width, classes={'Power': dict(length=wide, below=thin, minimum=.2)} if wide else {},
                narrowest=.2, errors=dict(copper=copper or {}, fixed=[[list(key), list(gaps)] for key, gaps in fixed], hidden=list(hidden)))


OVERLAP = ('courtyards_overlap', 'a', 'b'), (0,)


@pytest.mark.parametrize('new,old,reason', [
    ({}, {}, ''), (dict(length=1000.1), {}, 'longer tracks: 1000.1 mm, 1000.0 mm with the present places'), (dict(length=5, vias=41), {}, 'more vias: 41, 40 with the present places'),
    (dict(length=900, opens=1), {}, '1 connections are missing'), (dict(length=900, opens=1), dict(opens=1), '1 connections are missing'),
    (dict(length=900, copper={'clearance': 2}), dict(copper={'clearance': 1}), 'more errors: 1 clearance'),
    (dict(length=900, copper={'clearance': 1}), dict(copper={'clearance': 2}), ''),
    # The same number of errors, but between other parts, and a fixed error that must not make room for one of the tracks.
    (dict(length=900, fixed=[(('courtyards_overlap', 'a', 'c'), (0,))]), dict(fixed=[OVERLAP]), 'more errors: 1 courtyards_overlap'),
    (dict(length=900, copper={'clearance': 1}), dict(fixed=[(('clearance', 'a', 'b'), (50,))]), 'more errors: 1 clearance'),
    (dict(length=900, fixed=[(('clearance', 'a', 'b'), (90,))]), dict(fixed=[(('clearance', 'a', 'b'), (50,))]), 'more errors: 1 clearance'),
    (dict(length=900, fixed=[OVERLAP]), dict(fixed=[OVERLAP]), ''),
    (dict(length=900, hidden=['clearance']), {}, 'only a part of the errors'), (dict(length=900), dict(hidden=['clearance']), 'only a part of the errors'),
    (dict(length=900, parity=1), {}, '1 differences from the schematic, 0'), (dict(length=900, issues=3), dict(issues=1), '3 remarks of the check, 1'),
    (dict(length=900, thin=50), {}, ''), (dict(length=900, thin=51), {}, '51.0 mm of Power are below its width, 0.0 mm'), (dict(length=900, thin=60), dict(thin=15), ''),
    (dict(length=900, thin=5, wide=10), {}, ''), (dict(length=900, thin=6, wide=10), {}, 'thinner tracks'),
    # A net on its own: how much of it is thin, a short one that a class hides, and how thin it is.
    (dict(length=900, net=(2, 200, 12, 0)), dict(net=(2, 200, 2, 0)), ''), (dict(length=900, net=(2, 200, 12.1, 0)), dict(net=(2, 200, 2, 0)), '12.1 mm of the net +5V are below its 2 mm, 2.0 mm'),
    (dict(length=900, net=(1, 3.4, 3.4, 0)), dict(net=(1, 3.4, 0, 0)), '3.4 mm of the net +5V'), (dict(length=900, net=(1, 3.4, 1.7, 0)), dict(net=(1, 3.4, 0, 0)), ''),
    (dict(length=900, net=(2.5, 200, 48, 10)), dict(net=(2.5, 200, 41, 0)), '10.0 mm of the net +5V are below half of its 2.5 mm, 0.0 mm'),
    (dict(length=900, net=(2.5, 200, 48, 4)), dict(net=(2.5, 200, 41, 0)), ''), (dict(length=900, net=(2.5, 20, 4, 3.1)), dict(net=(2.5, 20, 4, 0)), '3.1 mm of the net +5V'),
    # Vias that only stand beside others on a wide track say nothing about the places, on either side.
    (dict(length=900, vias=60, routed_vias=40), dict(vias=41, routed_vias=40), ''), (dict(length=900, vias=45, routed_vias=45), dict(vias=60, routed_vias=40), 'more vias: 45, 40'),
    (dict(length=900, vias=60, routed_vias=45), {}, 'more vias: 45, 40'),
    (dict(loose=460.4), dict(loose=454.8), ''), (dict(loose=1), {}, ''), (dict(loose=490), dict(loose=454.8), 'connected to nothing'), (dict(length=900, loose=19.1), {}, '19.1 mm2 of the copper areas are connected to nothing, 0.0 mm2 with the present places'),
    (dict(length=900, width=.2), {}, ''), (dict(length=900, width=.2, wide=0), dict(wide=0), '0.2 mm, 0.25 mm')])
def test_the_decision(new, old, reason):
    found = pc.judge(row(**new), row(**old))
    assert reason in found if reason else not found, found
    if reason:
        assert replace_words.why(found)['code'] in replace_words.TEXT and json.loads(json.dumps(replace_words.why(found))) == replace_words.why(found)


@pytest.mark.parametrize('new,own,reason,code', [
    ({}, {}, '', ''), (dict(length=1000.1), {}, 'longer tracks: 1000.1 mm, 1000.0 mm on your board', 'own_longer'), (dict(length=900, vias=41), {}, 'more vias: 41, 40 on your board', 'own_vias'),
    (dict(vias=60, routed_vias=40), {}, '', ''),                                              # vias for the current are welcome
    (dict(thin=51), {}, '51.0 mm of Power are below its width, 0.0 mm on your board', 'own_thin'), (dict(net=(2, 200, 12.1, 0)), dict(net=(2, 200, 2, 0)), 'of the net +5V are below its 2 mm', 'own_thin_net'),
    (dict(net=(2.5, 200, 48, 10)), dict(net=(2.5, 200, 41, 0)), 'below half of its 2.5 mm', 'own_thin_half'),
    (dict(copper={'clearance': 2}), dict(copper={'clearance': 1, 'x': 5}), 'more errors than on your board: 1 clearance', 'own_errors'),
    (dict(fixed=[OVERLAP]), {}, '', ''),                                                      # the IDs of the copy may be others
    (dict(loose=454.8), {}, 'connected to nothing, 0.0 mm2 on your board', 'own_loose'), (dict(loose=99), dict(opens=4), '', ''),
    (dict(length=1001), dict(opens=3), 'longer tracks', 'own_longer'), (dict(length=1001), dict(opens=4), '', ''), (dict(length=1001), dict(length=0), '', '')])
def test_the_tracks_of_the_user_have_to_be_matched_too(new, own, reason, code):
    found = pc.beaten(row(**new), row(**own))
    assert reason in found if reason else not found, found
    assert not reason or replace_words.why(found)['code'] == code


def test_nobody_recommends_against_an_unknown_board():
    assert 'nobody can tell' in pc.beaten(row(), None)


def test_a_reason_keeps_its_figures():
    said = replace_words.say('no_present', cause=replace_words.say('router', text='Routing failed (3). {x}'))
    assert said == 'nothing to compare with, the present places were not routed: Routing failed (3). {x}'
    for copy in (said, pickle.loads(pickle.dumps(said)), ValueError(said), pickle.loads(pickle.dumps(ValueError(said)))):
        assert replace_words.why(copy) == dict(code='no_present', cause=dict(code='router', text='Routing failed (3). {x}'))
    for foreign in ('odd {text}', ValueError('odd {text}'), OSError('odd {text}')):
        assert replace_words.why(foreign) == dict(code='other', text='odd {text}')
    assert replace_words.why(OSError(2, 'gone'))['code'] == 'other'


def test_only_the_router_can_call_the_present_places_unroutable():
    bare = dict(copper={}, fixed=[], hidden=[])
    for failed in ('no route within the time limit', 'MemoryError', 'no result: x', 'Routing failed (3). x'):
        base, why = pc.measure_of(dict(failed=failed, unroutable=False), row(), bare)
        assert base is None and 'nothing to compare with' in why and failed in why
    lost = dict(failed='Routing failed (1). x', unroutable=True)
    base, why = pc.measure_of(lost, row(length=800, copper={'clearance': 9}), bare)
    assert not why and pc.judge(row(length=801, loose=9), base) == ''                          # beaten() compares with the tracks of the user
    assert 'more errors' in pc.judge(row(length=700, copper={'clearance': 1}), base)      # the errors of the user's own tracks excuse nothing
    base, why = pc.measure_of(lost, row(opens=3), bare)                                   # not even the user has a complete board
    assert not why and pc.judge(row(length=5000, vias=900), base) == '' and 'missing' in pc.judge(row(opens=1), base)
    assert pc.judge(row(length=5000, thin=60, net=(2, 200, 200, 200)), base) == ''             # and nothing to compare the widths with
    assert pc.judge(dict(failed='no way'), row()) == 'no way'


@pytest.mark.parametrize('said,unroutable', [('grid2: Routing failed (1). x', True), ('grid2: Routing failed (-9). x', False), ('MemoryError', False)])
def test_a_crash_is_no_verdict_about_the_places(tmp_path, monkeypatch, said, unroutable):
    def grid(pcb, out, rules, seed, end):
        out.with_suffix('.log').write_text(said+'\n')
        return 1
    monkeypatch.setattr(pc, 'grid', grid)
    monkeypatch.setattr(pc.limited, '_inside', True)
    assert pc.route(tmp_path/'b.kicad_pcb', tmp_path/'0', tmp_path, 7, time.monotonic()+100)['unroutable'] is unroutable


def test_the_reason_of_a_failure(tmp_path):
    log = tmp_path/'log'
    for text, reason in (('a\ngrid2: Routing failed (1). x\n', 'Routing failed (1). x'), ('Traceback\nKeyError: 1\n', 'KeyError: 1'), ('', 'the router said nothing')):
        log.write_text(text)
        assert pc.reason(log) == reason


def hang(pcb, out, rules, seed, end):
    """Like grid(), with a program that starts another one and never ends."""
    child = subprocess.Popen([sys.executable, '-c', 'import subprocess,sys,time; p=subprocess.Popen(["sleep","300"]); print(p.pid,flush=True); time.sleep(300)'],
                             stdout=subprocess.PIPE, text=True)
    (Path(rules)/'pids').write_text(f'{child.pid} {child.stdout.readline()}')
    return child.wait()


def alive(pid):
    try:
        return Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[0] != 'Z'
    except OSError:
        return False


def test_a_route_past_the_limit_takes_its_programs_along(tmp_path, monkeypatch):
    monkeypatch.setattr(pc, 'grid', hang)
    monkeypatch.setattr(pc, 'LEAST', 1)
    config = tmp_path/'pids'
    found = pc.route(tmp_path/'b.kicad_pcb', tmp_path/'0', tmp_path, 7, time.monotonic()+6)
    assert found['failed'] == 'no route within the time limit' and found['seconds'] < 9
    pids = [int(pid) for pid in config.read_text().split()]
    time.sleep(.3)
    assert len(pids) == 2 and not any(map(alive, pids))
    assert pc.route(tmp_path/'b.kicad_pcb', tmp_path/'0', tmp_path, 7, time.monotonic()+.5)['failed'] == 'no route within the time limit'


@pytest.mark.skipif(os.name == 'nt', reason='signals')
@pytest.mark.parametrize('sign', [signal.SIGKILL, signal.SIGINT, signal.SIGTERM])
def test_the_end_of_the_command_ends_the_routes(tmp_path, sign):
    pids_of, code = tmp_path/'pids', tmp_path/'main.py'
    code.write_text(f"""import sys,time
from pathlib import Path
sys.path[:0]={[str(Path(pc.__file__).parent), str(Path(__file__).parent)]!r}
import place_compare as pc
from test_place_compare import hang
if __name__=='__main__':
    pc.grid=hang
    pc.compare({{0:Path('a')}},Path({str(tmp_path)!r}),7,time.monotonic()+300,1)
""")
    run = subprocess.Popen([sys.executable, '-B', code], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    end = time.monotonic()+40
    while not (pids_of.exists() and len(pids_of.read_text().split()) == 2) and time.monotonic() < end:
        time.sleep(.1)
    pids = [int(pid) for pid in pids_of.read_text().split()]
    assert len(pids) == 2 and all(map(alive, pids))
    run.send_signal(sign)
    out, err = run.communicate(timeout=10)
    time.sleep(1)
    assert not any(map(alive, pids)) and 'Traceback' not in err
    if sign == signal.SIGINT:
        assert run.returncode == 130 and out == 'Stopped\n'


def test_the_proof_finds_every_change_besides_the_tracks(tmp_path):
    src = saved(tmp_path, sample())
    assert pc.proof(src, src) == ''
    for name, change, words in (('a', lambda b: b.FindFootprintByReference('J1').Move(k.VECTOR2I(10, 0)), 'part J1'),
                                ('b', lambda b: b.Delete(b.FindFootprintByReference('R1')), 'the number of parts'), ('c', lambda b: b.Delete(next(iter(b.Zones()))), 'the zones'),
                                ('d', lambda b: b.FindFootprintByReference('R1').SetValue('x'), 'part R1'), ('e', lambda b: b.Delete(b.GetTracks()[0]), '')):
        board = k.LoadBoard(str(src))
        change(board)
        path = tmp_path/f'changed-{name}.kicad_pcb'
        k.SaveBoard(str(path), board)
        found = pc.proof(src, path)
        assert words in found if words else not found


def test_both_routes_get_the_rules_of_the_user(tmp_path):
    src = saved(tmp_path, sample())
    assert replace_parts.rules(src, {}) == {'class_widths': True}
    (tmp_path/'grid2.json').write_text(json.dumps({'width_mm': .3, 'gap_mm': .18}))
    assert replace_parts.rules(src, {}) == {'width_mm': .3, 'gap_mm': .18, 'class_widths': False}
    # Beside a board that the program has routed, the width is its own choice and must not bind the new run.
    (tmp_path/'grid2.json').write_text(json.dumps({'width_mm': .25, 'class_widths': True}))
    (tmp_path/'routed-width.json').write_text(json.dumps(dict(width_mm=.25, source='net classes')))
    assert replace_parts.rules(src, {}) == {'class_widths': True}


def fake(figures):
    """A route() that answers with stored figures and the unrouted board."""
    def route(pcb, out, rules, seed, end):
        found = figures[int(out.name)]
        return dict(found, seconds=1) if 'failed' in found else dict(found, seconds=1, board=str(pcb))
    return route


@pytest.fixture
def quick(monkeypatch):
    import new_places
    monkeypatch.setattr(new_places, 'MOVES', 100_000)
    monkeypatch.setattr(new_places, 'PER_PART', 1000)
    monkeypatch.setattr(pc.limited, '_inside', True)                              # a child would not see the changes made here
    # KiCad itself is asked in test_new_places.py.
    def check(pcb, refill=False):
        report = dict(violations=[], unconnected_items=[])
        pcb.with_name('bare.json').write_text(json.dumps(report))
        return report
    monkeypatch.setattr(new_places, 'check', check)


def drawn(monkeypatch, **figures):
    """The board of the user with these figures instead of those of the sample."""
    present = pc.present
    monkeypatch.setattr(pc, 'present', lambda *args: present(*args) and row(**figures))


@pytest.mark.parametrize('figures,own,chosen,outcome,words', [
    ([row(), row(length=900), row(length=800)], {}, 2, 'recommended', 'Better: '), ([row(), row(length=1010), dict(failed='no way')], {}, None, 'stays', 'the new ones are not better'),
    ([row(), row(length=900), row(length=900, vias=39)], {}, 2, 'recommended', 'Better: '),
    # Better than what this program makes of the present places, worse than the user's own tracks. The other one is not the shortest, but it is.
    ([row(), row(length=900), row(length=800)], dict(length=700), None, 'ours', 'worse than your own board'),
    ([row(), row(length=900, vias=30), row(length=800, vias=35)], dict(vias=32), 1, 'recommended', 'New places 2 not recommended: more vias: 35, 32 on your board'),
    ([row(), row(length=900), row(length=800)], dict(length=700, opens=9), 2, 'recommended', 'Better: '),
    ([dict(failed='no route within the time limit'), row(length=1), row()], {}, None, 'stays', 'nothing to compare with')])
def test_the_command_from_end_to_end(tmp_path, monkeypatch, capsys, quick, figures, own, chosen, outcome, words):
    src = saved(tmp_path, sample())
    drawn(monkeypatch, **own)
    monkeypatch.setattr(pc, 'route', fake(figures))
    replace_parts.main([str(src), str(tmp_path/'out')])
    text = capsys.readouterr().out
    result = json.loads((tmp_path/'out/result.json').read_text())
    assert words in text and 'as it is' in text and result['chosen'] == chosen
    assert (tmp_path/'out/result').is_dir() == bool(chosen)
    if chosen:
        assert (tmp_path/'out'/result['board']).is_file() and 'refused' not in result['tries'][chosen-1]
    else:
        assert all(try_.get('refused') or try_['beaten'] for try_ in result['tries'] if 'routed' in try_) and ('refused: ' in text or outcome == 'ours')
    assert result['outcome'] == outcome and not Path(result.get('board', '')).is_absolute()
    for try_ in result['tries']:                                                          # the window reads the codes and moves the folder
        assert ('refused' in try_) == ('why' in try_) and bool(try_.get('beaten')) == ('beaten_why' in try_)
    for found in [result['present'], *(try_['routed'] for try_ in result['tries'] if 'routed' in try_)]:
        assert 'failed' in found or not Path(found['board']).is_absolute() and (tmp_path/'out'/found['board']).is_file()


@pytest.mark.parametrize('lengths,opens,routed,stays', [
    ((.98, 1.02), 0, None, True), ((.98, .9), 0, {0, 2}, False), ((.97, .98), 0, {0, 1}, False), ((.98, 1.02), 3, {0, 1, 2}, False)])
def test_places_that_promise_nothing_are_not_routed(tmp_path, monkeypatch, capsys, quick, lengths, opens, routed, stays):
    src, place, present = saved(tmp_path, sample()), replace_parts.place, pc.present

    def placed(*args):
        result = place(*args)
        result['tries'] = [dict(result['tries'][0], number=n+1, length=length) for n, length in enumerate(lengths)]
        return result
    seen = []
    monkeypatch.setattr(replace_parts, 'place', placed)
    monkeypatch.setattr(pc, 'present', lambda *args: dict(present(*args), opens=opens))
    monkeypatch.setattr(pc, 'route', lambda pcb, out, *args: seen.append(int(out.name)) or dict(row(), seconds=1, board=str(pcb)))
    result = replace_parts.improve(src, tmp_path/'out')
    assert (set(seen) or None) == routed and ('Nothing was routed' in capsys.readouterr().out) == stays
    if stays:
        assert result['chosen'] is None and all('not worth routing' in try_['refused'] for try_ in result['tries'])
        assert json.loads((tmp_path/'out/result.json').read_text())['own']['length'] and not (tmp_path/'out/result').exists()


def test_the_estimate_grows_with_the_board():
    low, high = pc.estimate(300)
    assert 60 < low < 150 < high < 900 and pc.estimate(3000)[0] > 5*low and math.isfinite(high)


@pytest.mark.parametrize('words', [['--seed', '-1'], ['--seed', '4294967296'], ['--minutes', 'nan'], ['--minutes', 'inf'], ['--minutes', '1']])
def test_wrong_numbers_are_refused_before_the_work(tmp_path, words, capsys):
    with pytest.raises(SystemExit):
        replace_parts.main([str(tmp_path/'none.kicad_pcb'), str(tmp_path/'out'), *words])
    assert words[0] in capsys.readouterr().err and not (tmp_path/'out').exists()


@pytest.mark.parametrize('cfg,words', [
    (dict(fixed=[1]), 'a name of a part is no text'), (dict(groups=[['R1', 5]]), 'a name of a part is no text'), (dict(access=dict(ports=[dict(a=1)])), 'a name of a part'),
    (dict(power_widths=dict(N0='1')), 'profile.json: Invalid power_widths'), (dict(power_widths=[]), 'profile.json: Expected power_widths'),
    (dict(no_vias=[['J1', '1']]), 'forbids vias')])
def test_a_wrong_profile_is_refused_before_the_work(tmp_path, cfg, words):
    src = saved(tmp_path, sample())
    (tmp_path/'profile.json').write_text(json.dumps(cfg))
    with pytest.raises(ValueError, match=words):
        replace_parts.main([str(src), str(tmp_path/'out')])
    assert not (tmp_path/'out').exists()


def test_an_unknown_part_leaves_no_folder(tmp_path):
    src = saved(tmp_path, sample())
    with pytest.raises(ValueError, match='R77'):
        replace_parts.place(src, tmp_path/'out', fixed=['R77'])
    assert not (tmp_path/'out').exists()


def test_the_router_hears_only_what_it_understands(tmp_path, monkeypatch, capsys, quick):
    src = saved(tmp_path, sample())
    (tmp_path/'profile.json').write_text(json.dumps(dict(fixed=['R9'], access=dict(ports=['J1']), groups=[['R1', 'R2']], power_widths=dict(N0=.5), title='x')))
    drawn(monkeypatch)
    monkeypatch.setattr(pc, 'route', fake([row(), row(length=900), row(length=800)]))
    replace_parts.main([str(src), str(tmp_path/'out')])
    assert json.loads((tmp_path/'out/profile.json').read_text()) == dict(power_widths=dict(N0=.5))
    assert json.loads((tmp_path/'out/result/profile.json').read_text()) == json.loads((tmp_path/'profile.json').read_text())     # but the next run needs all of it
    assert 'R9' in json.loads((tmp_path/'out/result.json').read_text())['stays']


def test_missing_connections_do_not_hide_errors():
    report = dict(violations=[], unconnected_items=[dict(type='unconnected_items', severity='error', items=[]) for _ in range(600)])
    assert pc.errors(report)['hidden'] == []


def test_the_board_of_the_user_is_measured_with_fresh_copper_areas(tmp_path):
    board = sheet(size=(40, 30))
    board.Add(k.NETINFO_ITEM(board, 'N3'))
    for ref, x in (('J1', 10), ('J2', 30)):
        fp = part(board, ref, 'Connector_JST', 'JST', x, 15, size=(4, 4), pads=1, drill=1)
        fp.FindPadByNumber('1').SetNet(board.FindNet('N3'))
        fp.FindPadByNumber('1').SetSize(k.VECTOR2I_MM(2, 2))                         # copper around the hole, for the area to reach
    from test_replace_parts import zone
    zone(board, 'N3', 1, 1, 38, 28, k.B_Cu)
    src = saved(tmp_path, board)                                                  # the area is not filled in the file
    assert pc.present(src, tmp_path/'source', {}, {})['opens'] == 0


def test_no_net_counts_twice(tmp_path):
    board = sample()
    for t in board.GetTracks():
        if t.GetClass() != 'PCB_VIA':
            t.SetNet(board.FindNet('N1'))
            t.SetWidth(k.FromMM(.3))
    board = k.LoadBoard(str(saved(tmp_path, board)))
    rows = pc.widths(board, {'N1': 3})
    assert [name for name, r in rows.items() if r['below']] == ['net N1'] and rows['net N1']['below'] == pytest.approx(5)
    assert 'net N1' not in pc.widths(board, {})


def hung(src, folder, rules, own):
    """Like present(), with a KiCad that hangs the first time."""
    folder.mkdir()
    mark = src.with_name('once')
    if not mark.exists():
        mark.write_text('')
        time.sleep(60)
    return {'length': 1}


def test_a_hung_check_of_the_own_board_is_repeated_and_never_fatal(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pc, 'present', hung)
    monkeypatch.setattr(replace_parts, 'OWN', (4, 20))
    src = tmp_path/'b.kicad_pcb'
    assert replace_parts.as_it_is(time.monotonic()+100, src, tmp_path/'source', {}, {}) == {'length': 1}
    (tmp_path/'once').unlink()
    (tmp_path/'source').rmdir()
    monkeypatch.setattr(replace_parts, 'OWN', (4,))
    assert replace_parts.as_it_is(time.monotonic()+100, src, tmp_path/'source', {}, {}) is None
    assert 'its figures are missing' in capsys.readouterr().out
    base, why = pc.measure_of(dict(failed='Routing failed (1). x', unroutable=True), None, {})
    assert base is None and 'your own tracks' in why
    assert len(list(pc.table(None, {0: row(), 1: row()}, 1))) == 10


def broken(*args):
    os._exit(3)


def test_a_failed_check_of_the_own_board_is_not_fatal(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(pc, 'present', broken)
    assert replace_parts.as_it_is(time.monotonic()+1000, tmp_path/'b.kicad_pcb', tmp_path/'source', {}, {}) is None
    assert 'its figures are missing' in capsys.readouterr().out


def test_figures_of_every_wide_net(tmp_path):
    board = sample()
    for t in board.GetTracks():
        if t.GetClass() != 'PCB_VIA':
            t.SetNet(board.FindNet('N1'))
            t.SetWidth(k.FromMM(.3))
    board = k.LoadBoard(str(saved(tmp_path, board)))
    assert pc.nets(board, {'N1': .39}) == {} and pc.nets(board, {}) == {}
    for target, half in ((.3, 0), (.6, 0), (.7, 5)):
        found = pc.nets(board, {'N1': target}).get('N1')
        assert found == (dict(target=target, length=5, below=5, half=half) if target > .4 else None)


def test_more_small_vias_are_no_secret(tmp_path, monkeypatch, capsys, quick):
    src = saved(tmp_path, sample())
    drawn(monkeypatch)
    monkeypatch.setattr(pc, 'route', fake([row(small_vias=4), row(length=800, small_vias=9), row(length=900, small_vias=1)]))
    assert replace_parts.improve(src, tmp_path/'out')['chosen'] == 1
    assert '9 places where a wide track has too small ones, 4 with the present places' in capsys.readouterr().out
    monkeypatch.setattr(pc, 'route', fake([row(small_vias=4), row(length=1010, small_vias=9), row(length=900, small_vias=1)]))
    assert replace_parts.improve(src, tmp_path/'again')['chosen'] == 2 and 'too small' not in capsys.readouterr().out


def test_the_same_places_are_routed_once(tmp_path, monkeypatch, capsys, quick):
    import new_places
    src, real, seen = saved(tmp_path, sample()), new_places.search, []

    def twice(*args):
        found, begin = real(*args)
        one, two = found[0], next(v for v in found if v['places'] != found[0]['places'])
        return [one, dict(one, seed=9), two, dict(two, moved=0)], begin
    monkeypatch.setattr(new_places, 'search', twice)
    monkeypatch.setattr(pc, 'route', lambda pcb, out, *args: seen.append(int(out.name)) or dict(row(), seconds=1, board=str(pcb)))
    tries = replace_parts.improve(src, tmp_path/'out')['tries']
    assert set(seen) == {0, 1, 3} and tries[1]['refused'] == 'the same places as 1' and tries[3]['refused'] == replace_parts.STAYS
    monkeypatch.setattr(new_places, 'search', lambda *args: (lambda found, begin: ([dict(v, moved=0) for v in found], begin))(*real(*args)))
    seen.clear()
    assert replace_parts.improve(src, tmp_path/'none')['chosen'] is None and not seen
    assert 'The present places stay' in capsys.readouterr().out


def test_every_reason_has_its_words_and_is_used():
    """The window translates by code, so a code without a sentence, or a sentence nobody says, is a mistake."""
    said = set()
    for file in Path(pc.__file__).parent.glob('*.py'):
        for call in ast.walk(ast.parse(file.read_text(encoding='utf-8'))):
            if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id in ('say', 'answers') and call.args):
                continue
            for arg in call.args if call.func.id == 'say' else call.args[2:]:
                for part_ in ast.walk(arg):
                    if isinstance(part_, ast.Constant) and isinstance(part_.value, str):
                        said |= {part_.value, 'own_'+part_.value} if isinstance(arg, ast.BinOp) else {part_.value}
    said |= {'no_part', 'parity', 'issues', 'other', 'name_says', 'value_says', 'about_says'}  # a default, two loops, and the words of others
    assert said == set(replace_words.TEXT)


def test_a_refusal_keeps_its_code_in_another_process(tmp_path):
    with pytest.raises(ValueError) as caught:
        pc.limited.run(replace_parts.profile, tmp_path/'none'/'x.kicad_pcb', limits=(60,)) or replace_parts.staged(time.monotonic()+60, replace_parts.load, tmp_path/'x.kicad_pcb')
    assert replace_words.why(caught.value) == dict(code='no_file', name=str(tmp_path/'x.kicad_pcb'))


def test_the_check_of_the_own_board_gets_a_share_of_a_short_run(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(pc.limited, 'run', lambda *args, limits, reset: seen.append(limits))
    for left in (1000, 400, 90, -1):
        replace_parts.as_it_is(time.monotonic()+left, tmp_path/'x', tmp_path/'y')
    assert seen[:2] == [[300, 600], [300]] and len(seen) == 3 and 29 < seen[2][0] <= 30


def finish(tmp_path, monkeypatch, figures, own):
    """(result.json, result) of a run with these routes and these figures of the user's board, None when KiCad has not checked it."""
    src = saved(tmp_path, sample())
    monkeypatch.setattr(pc, 'route', fake(figures))
    if own is None:
        monkeypatch.setattr(replace_parts, 'as_it_is', lambda *args: None)
    else:
        drawn(monkeypatch, **own)
    result = replace_parts.improve(src, tmp_path/'out')
    return json.loads((tmp_path/'out/result.json').read_text()), result


def test_nothing_is_recommended_when_the_own_board_was_not_checked(tmp_path, monkeypatch, capsys, quick):
    note, _ = finish(tmp_path, monkeypatch, [row(), row(length=900), row(length=800)], None)
    assert note['outcome'] == 'ours' and note['chosen'] is None and note['own'] is None and not (tmp_path/'out/result').exists()
    assert [try_['beaten_why'] for try_ in note['tries'] if 'routed' in try_] == [dict(code='own_unknown')]*2


def test_the_figures_of_a_reason_reach_the_file(tmp_path, monkeypatch, capsys, quick):
    note, _ = finish(tmp_path, monkeypatch, [row(), row(length=900, vias=35), dict(failed=replace_words.say('time'))], dict(vias=32))
    first, second = [try_ for try_ in note['tries'] if 'routed' in try_]
    assert first['beaten_why'] == dict(code='own_vias', new=35, old=32) and 'why' not in first
    assert second['why'] == second['routed']['why'] == dict(code='time') and note['outcome'] == 'ours'


@pytest.mark.parametrize('length,outcome', [(800, 'ours'), (950, 'recommended')])
def test_present_places_without_a_route_leave_the_tracks_of_the_user(tmp_path, monkeypatch, capsys, quick, length, outcome):
    lost = dict(failed=replace_words.say('router', text='Routing failed (1). x'), unroutable=True)
    note, _ = finish(tmp_path, monkeypatch, [lost, row(length=900, small_vias=5), row(length=990)], dict(length=length, small_vias=2))
    text = capsys.readouterr().out
    assert note['outcome'] == outcome and note['present']['why'] == dict(code='router', text='Routing failed (1). x')
    assert note['tries'][1]['beaten_why'] == dict(code='own_longer', new=990, old=length)
    assert ('5 places where a wide track has too small ones, 2 on your board' in text) == (outcome == 'recommended')
    assert 'compared with your own tracks' in text and 'with the present places' not in text and 'cannot do the present places at all' in text


def test_own_tracks_are_named_only_when_they_were_compared(tmp_path, monkeypatch, capsys, quick):
    lost = dict(failed=replace_words.say('router', text='Routing failed (1). x'), unroutable=True)
    finish(tmp_path, monkeypatch, [lost, dict(failed=replace_words.say('time')), row(opens=2)], {})
    text = capsys.readouterr().out
    assert 'cannot be routed with these rules' in text and 'own tracks' not in text


@pytest.mark.parametrize('error,why', [
    (ValueError(replace_words.say('gaps_open', count=3)), dict(code='gaps_open', count=3)), (subprocess.TimeoutExpired('x', 3), dict(code='hung')),
    (subprocess.CalledProcessError(-11, 'x'), None), (ValueError('odd'), dict(code='other', text='odd'))])
def test_the_file_tells_why_gaps_were_not_compared(tmp_path, monkeypatch, capsys, quick, error, why):
    def unknown(pcb, filled):
        raise error
    monkeypatch.setattr(replace_parts.barriers, 'settle', unknown)
    note, _ = finish(tmp_path, monkeypatch, [row(), row(length=900), row(length=800)], {})
    assert note['gaps'] is None and note['gaps_why']['code'] == 'gaps_unknown'
    assert note['gaps_why']['cause'] == why if why else note['gaps_why']['cause']['code'] == 'other'


def framed(link=True, joined=True):
    """Two joined pads, and a frame of ground at the edge in two overlapping areas that only a track can reach."""
    from test_replace_parts import zone
    board = sheet(size=(40, 30))
    board.Add(k.NETINFO_ITEM(board, 'N3'))
    for ref, x in (('J1', 15), ('J2', 25)):
        part(board, ref, 'Connector_JST', 'JST', x, 15, size=(4, 4), pads=1, drill=1).FindPadByNumber('1').SetNet(board.FindNet('N3'))
    zone(board, 'N3', 1, 1, 38, 2, k.F_Cu)
    zone(board, 'N3', 1, 2, 2, 26, k.F_Cu)
    for start, end in [((15, 15), (25, 15))]*joined+[((15, 15), (15, 2))]*link:
        track = k.PCB_TRACK(board)
        track.SetStart(k.VECTOR2I_MM(*start))
        track.SetEnd(k.VECTOR2I_MM(*end))
        track.SetWidth(k.FromMM(.5))
        track.SetLayer(k.F_Cu)
        track.SetNet(board.FindNet('N3'))
        board.Add(track)
    k.ZONE_FILLER(board).Fill(board.Zones())
    return board


def test_areas_without_a_connection_are_found_although_kicad_says_nothing(tmp_path):
    figures = {}
    for link in (True, False):
        folder = tmp_path/str(link)
        folder.mkdir()
        src = saved(folder, framed(link))
        figures[link] = pc.present(src, folder/'source', {}, {})
    assert figures[True]['loose'] == 0 and figures[False]['loose'] > 80
    assert figures[False]['opens'] == 0 and 'isolated' not in str(figures[False]['errors'])
    assert replace_words.why(pc.beaten(dict(row(), **{**figures[False], 'length': 1}), figures[True]))['code'] == 'own_loose'


def test_an_earlier_route_and_an_ignored_check_are_seen(tmp_path):
    board = framed(joined=False)
    for x in (5, 8, 11):
        via = k.PCB_VIA(board)
        via.SetPosition(k.VECTOR2I_MM(x, 2))
        via.SetNet(board.FindNet('N3'))
        board.Add(via)
    src = saved(tmp_path, board)
    rules = src.with_suffix('.kicad_pro')
    # The router has left 5 vias, 2 of them for the current, and the user has taken 2 away. Then: 2 vias, 1 of them for the current, and one more by hand.
    for number, (level, note, vias) in enumerate((('error', dict(routed_vias=3, vias=5), 1), ('ignore', dict(routed_vias=1, vias=2), 2), ('ignore', dict(routed_vias=3), None))):
        rules.write_text(json.dumps(dict(board=dict(design_settings=dict(rule_severities=dict(unconnected_items=level))))))
        (tmp_path/pc.class_widths.NOTE).write_text(json.dumps(note))
        found = pc.present(src, tmp_path/f'source{number}', {}, {})
        assert (found['opens'], found['vias'], found.get('routed_vias')) == (1, 3, vias)


def test_a_route_that_misses_a_connection_is_seen_although_the_project_ignores_it(tmp_path):
    board = framed(joined=False)
    report = tmp_path/'report'
    report.mkdir()
    src = saved(report, board)
    for level in ('error', 'ignore'):
        src.with_suffix('.kicad_pro').write_text(json.dumps(dict(board=dict(design_settings=dict(rule_severities=dict(unconnected_items=level))))))
        pc.new_places.check(src)
        (report/'bare.json').replace(report/'drc.json')
        (report/'metrics.json').write_text(json.dumps(dict(active=dict(drc=dict(opens=0, parity=0), issues=[]))))
        assert pc.measure(tmp_path, {})['opens'] == 1


def test_loose_areas_with_the_same_id_or_on_two_layers_are_found(tmp_path):
    """Boards of KiCad 5 give every area the ID 0. A part of the copper is reached, so only the rest counts, whatever comes first in the file."""
    for number, (first, second) in enumerate((((1, 1, 38, 2), (1, 27, 38, 2)), ((1, 27, 38, 2), (1, 1, 38, 2)))):
        board = framed()
        for zone_ in list(board.Zones()):
            board.Delete(zone_)
        from test_replace_parts import zone
        for box in (first, second):
            zone(board, 'N3', *box)
        path = saved(tmp_path, board)
        text = path.read_text(encoding='utf-8')
        ids = [z.m_Uuid.AsString() for z in k.LoadBoard(str(path)).Zones()]
        for one in ids:
            text = text.replace(one, '00000000-0000-0000-0000-000000000000')
        path.write_text(text, encoding='utf-8')
        assert 70 < pc.present(path, tmp_path/f'same{number}', {}, {})['loose'] < 80
    board = framed()
    for zone_ in list(board.Zones()):
        board.Delete(zone_)
    both = zone(board, 'N3', 1, 1, 38, 2)
    layers = k.LSET()
    for layer in (k.F_Cu, k.B_Cu):
        layers.AddLayer(layer)
    both.SetLayerSet(layers)
    path = saved(tmp_path, board)
    assert 70 < pc.present(path, tmp_path/'both', {}, {})['loose'] < 80
    board = framed()                                                                      # a net without a pad has no connection to lose
    board.Add(k.NETINFO_ITEM(board, 'lonely'))
    zone(board, 'lonely', 5, 25, 30, 3)
    assert pc.present(saved(tmp_path, board), tmp_path/'lonely', {}, {})['loose'] == 0
