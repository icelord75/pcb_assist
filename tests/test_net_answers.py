"""The answers about important nets: what they mean for the widths, how they survive in the profile, what the vias take from them."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

import net_answers
from net_answers import UNKNOWN, USUAL, copper_mm, follow, need, reconcile, rows, usual, validate, widths
import power_vias

ROOT = Path(__file__).resolve().parents[1]
SAID = dict(rise=10, copper=dict(outer=35, inner=None), nets={'+12V': dict(amps=3), 'VIN': dict(width_mm=1.5), 'VREF': USUAL, '+5V': UNKNOWN})


def group(*nets, path=(), fuses=()):
    return dict(nets=list(nets), confidence='high', fuses=list(fuses),
                reasons={net: [dict(code='path' if net in path else 'supply', part='D1' if net in path else '', net='')] for net in nets})


def test_only_a_current_or_a_width_makes_a_track_wide():
    assert widths(SAID) == {'+12V': 1.35, 'VIN': 1.5}
    assert widths({}) == {} and widths(dict(nets={'+5V': UNKNOWN, 'A': USUAL})) == {}


def test_a_current_never_makes_a_net_narrower_than_it_is():
    assert widths(SAID, {'+12V': 1.35, 'VIN': 3}) == {'VIN': 1.5}      # but the user may ask for a narrow one
    assert widths(SAID, {'+12V': 1.3}) == {'+12V': 1.35, 'VIN': 1.5}


def test_copper_and_rise_count():
    thick = dict(SAID, copper=dict(outer=70, inner=None))
    assert widths(thick)['+12V'] == .7 and widths(dict(SAID, rise=30))['+12V'] < 1
    assert widths(dict(SAID, copper=dict(outer=35, inner=17.5)))['+12V'] > 5


def test_too_much_for_a_track_sets_no_width():
    much = dict(nets={'A': dict(amps=30)})
    assert widths(much) == {}
    with pytest.raises(ValueError, match='copper area'):
        need(much['nets']['A'], much)


@pytest.mark.parametrize('bad', [None, [], 'x', dict(nets=[]), dict(more=1), dict(rise=5), dict(rise=True), dict(copper=dict(outer=0)), dict(copper=dict(outer=None)),
    dict(copper=dict(top=35)), dict(nets={'A': 3}), dict(nets={'A': 'maybe'}), dict(nets={'A': dict(amps=0)}), dict(nets={'A': dict(amps=36)}),
    dict(nets={'A': dict(amps=float('nan'))}), dict(nets={'A': dict(amps=1, width_mm=1)}), dict(nets={'A': dict(width_mm=11)}), dict(nets={'A': {}}), dict(nets={'': USUAL})])
def test_answers_that_cannot_be_used(bad):
    with pytest.raises(ValueError, match='important_nets'):
        validate(bad)


def test_answers_are_kept_as_they_are():
    assert validate(SAID) is SAID and validate({}) == {} and validate(json.loads(json.dumps(SAID))) == SAID


def test_what_a_run_gives_without_answers():
    facts = dict(classes={'A': .25, 'B': .5}, drawn={'A': 1.5, 'C': .8})
    assert usual(facts, 2) == {'A': 1.5, 'B': .5, 'C': .8}
    assert usual(facts, 2, tracks=False) == {'A': .25, 'B': .5}
    assert usual(facts, 2, classes=False) == usual(facts, 4) == {}


def test_widths_changed_by_hand_win_over_the_answers():
    assert reconcile(SAID, widths(SAID)) == SAID
    nets = reconcile(SAID, {'+12V': 2, 'NEW': .4})['nets']
    assert nets == {'+12V': dict(width_mm=2), 'VIN': USUAL, 'VREF': USUAL, '+5V': UNKNOWN, 'NEW': dict(width_mm=.4)}
    # A current that the class was enough for has no entry in power_widths. It stays an answer, the class may be narrower next time.
    assert reconcile(SAID, {'VIN': 1.5}) == SAID
    assert follow(SAID, widths(SAID), {'+12V': 1.35, '+5V': 1}) == dict(SAID, nets=dict(SAID['nets'], VIN=USUAL, **{'+5V': dict(width_mm=1)}))


def test_rows_before_and_after_the_first_answers():
    facts = dict(all=['+12V', 'SIG', '+5V', 'LOAD', 'X'], nets=[group('+12V', '+5V', 'SIG', path=['SIG']), group('LOAD')])
    first = rows(facts, {})
    assert [(r['nets'], r['checked'], r['answer']) for r in first] == [(['+12V', '+5V', 'SIG'], ['+12V', '+5V'], UNKNOWN), (['LOAD'], ['LOAD'], UNKNOWN)]
    # Different answers part a row, what was not checked stays so, and an added net has its own row. One that is gone has none.
    again = rows(facts, {'+12V': dict(amps=3), '+5V': dict(amps=1), 'X': USUAL, 'GONE': USUAL})
    assert [(r['nets'], r['checked'], r['answer']) for r in again] == [
        (['+12V', 'SIG'], ['+12V'], dict(amps=3)), (['+5V'], ['+5V'], dict(amps=1)), (['LOAD'], [], UNKNOWN), (['X'], ['X'], USUAL)]


def test_widths_from_elsewhere_are_no_answers_yet():
    facts = dict(all=['+12V', 'SIG', '+5V'], nets=[group('+12V', 'SIG', path=['SIG'])])
    assert [r['checked'] for r in rows(facts, {'+5V': dict(width_mm=1)}, first=True)] == [['+12V'], ['+5V']]
    assert [r['checked'] for r in rows(facts, {'+5V': dict(width_mm=1)}, first=False)] == [[], ['+5V']]


def test_facts_of_a_routed_board_know_whose_width_it_is(tmp_path):
    import class_widths
    pcb = tmp_path/'divider.kicad_pcb'
    pcb.write_bytes((ROOT/'examples/divider/divider.kicad_pcb').read_bytes())
    def follows(rules):
        run = subprocess.run([sys.executable, '-B', ROOT/'src/net_answers.py', pcb, '--stdin'], input=json.dumps(rules), capture_output=True, text=True, check=True)
        return json.loads(run.stdout)['follows']
    assert follows({}) and follows(dict(class_widths=False)) and not follows(dict(width_mm=.2))
    (tmp_path/class_widths.NOTE).write_text(json.dumps(dict(source='default', width_mm=.2)))   # the router has chosen it, not the user
    assert follows(dict(width_mm=.2, class_widths=True)) and not follows(dict(width_mm=.3))


@pytest.mark.parametrize('um,inner', [((35, 0, 35, 35), 35), ((35, .7, 35, 35), 35), ((0, 35), None)])
def test_a_stack_that_nobody_has_filled_in(tmp_path, um, inner):
    from test_track_current import board
    path = board(tmp_path, *um)
    assert net_answers.facts(path, {})['copper'] == dict(outer=35, inner=inner, known=False)


def test_facts_of_a_board():
    run = subprocess.run([sys.executable, '-B', ROOT/'src/net_answers.py', ROOT/'examples/divider/divider.kicad_pcb'], capture_output=True, text=True, check=True)
    facts = json.loads(run.stdout)
    assert facts['all'] == ['/MID', '/RET', '/VIN'] and facts['classes'] == {net: .2 for net in facts['all']} and facts['drawn'] == {} and facts['others'] == []
    assert facts['copper'] == dict(outer=35, inner=None, known=False) and [g['nets'] for g in facts['nets']] == [['/VIN']]


def test_vias_know_the_copper_of_the_answers():
    assert copper_mm({}, .035) == copper_mm(dict(important_nets=dict(nets={})), .035) == .035
    thick = dict(copper=dict(outer=70), nets={'A': UNKNOWN, 'B': USUAL})
    assert copper_mm(dict(important_nets=thick), .035) == .035      # "not sure" changes nothing
    assert copper_mm(dict(important_nets=dict(thick, nets={'A': dict(amps=1)})), .035) == .07
    assert power_vias.drill(.5) == .3 and power_vias.drill(.5, .07) == .6
    assert abs(power_vias.carries(300_000, .07)-power_vias.carries(300_000)/2) <= 1
