"""What the user has answered about the nets that carry much current, and the track widths that follow from it.

    python3 src/net_answers.py BOARD.kicad_pcb

prints what the window asks about as JSON: the rows of important_nets.py, all nets, their usual widths and the copper of the board.

The profile keeps the answers in important_nets. Routing uses only the widths in power_widths, which are written with them:

    "important_nets": {"rise": 10, "copper": {"outer": 35, "inner": null},
                       "nets": {"+12V": {"amps": 3}, "VIN": {"width_mm": 1.5}, "VREF": "usual", "+5V": "unknown"}}

A net that nobody has answered for keeps the width of its class. Nothing here guesses a current.
"""
import json
import math
from pathlib import Path
import sys

import track_current

USUAL, UNKNOWN = 'usual', 'unknown'
RISE = 10
LEAST = .001    # mm, as power_widths
COPPER_UM = 5, 500


def number(value, low, high):
    return type(value) in (int, float) and math.isfinite(value) and low <= value <= high


def validate(answers):
    """The answers as they are, ValueError when anything in them cannot be used."""
    if not isinstance(answers, dict) or answers.keys()-{'rise', 'copper', 'nets'} or not isinstance(answers.get('nets', {}), dict):
        raise ValueError('important_nets needs rise, copper and nets')
    copper = answers.get('copper', {})
    if (not number(answers.get('rise', RISE), track_current.LEAST_RISE, track_current.MOST_RISE) or not isinstance(copper, dict) or copper.keys()-{'outer', 'inner'}
            or not all(number(um, *COPPER_UM) or layer == 'inner' and um is None for layer, um in copper.items())):
        raise ValueError('important_nets: rise is 10 to 100 °C and copper 5 to 500 µm')
    for net, answer in answers.get('nets', {}).items():
        good = answer in (USUAL, UNKNOWN) if isinstance(answer, str) else isinstance(answer, dict) and (
            answer.keys() == {'amps'} and number(answer['amps'], 0, track_current.MOST_AMPS) and answer['amps'] > 0
            or answer.keys() == {'width_mm'} and number(answer['width_mm'], LEAST, track_current.WIDEST))
        if not net or not good:
            raise ValueError(f'important_nets: the answer for {net} cannot be used')
    return answers


def copper(answers):
    return {'outer': track_current.COPPER, 'inner': None, **answers.get('copper', {})}


def copper_mm(profile, default):
    """The thickness of the outer copper for the vias, `default` as long as nobody has answered with a current or a width."""
    answers = validate(profile.get('important_nets', {}))
    return answers['copper']['outer']/1000 if said(answers) and 'outer' in answers.get('copper', {}) else default


def said(answers):
    """Whether any answer asks for something."""
    return any(isinstance(answer, dict) for answer in answers.get('nets', {}).values())


def need(answer, answers):
    """mm that this answer asks for, None when it asks for none. ValueError when no track can carry the current."""
    if isinstance(answer, str):
        return None
    return answer['width_mm'] if 'width_mm' in answer else track_current.target(answer['amps'], answers.get('rise', RISE), copper(answers))


def told(asked, net, target):
    """Whether the rows of net_report.py, `asked` of a report, already show this net with the same width as power.py does."""
    needs = ((asked or {}).get('nets', {}).get(net) or {}).get('need')
    return bool(needs) and None not in needs.values() and abs(max(needs.values())-target) < 1e-6


def widths(answers, usual=None):
    """The power_widths that follow, {net: mm}.

    usual: {net: mm} that the net gets anyway. A current that this is enough for sets no width, since power_widths would make the net narrower.
    """
    result = {}
    for net, answer in answers.get('nets', {}).items():
        try:
            mm = need(answer, answers)
        except ValueError:      # a copper area has to carry it
            continue
        if mm is not None and ('width_mm' in answer or mm > (usual or {}).get(net, 0)+1e-6):
            result[net] = mm
    return result


def usual(facts, layers, classes=True, tracks=True):
    """{net: mm} that a run gives the nets without any answer. classes, tracks: whether it follows the net classes and the tracks of the board."""
    if layers != 2 or not classes:
        return {}
    result = dict(facts['classes'])
    for net, mm in facts['drawn'].items() if tracks else ():
        result[net] = max(mm, result.get(net, 0))
    return result


def reconcile(answers, chosen):
    """The answers brought in line with power_widths, which the user may have changed by hand since.

    A current without a width is no contradiction: the usual width was enough for it, or no track is.
    """
    expected, nets = widths(answers), dict(answers.get('nets', {}))
    for net, answer in nets.items():
        if isinstance(answer, dict) and 'width_mm' in answer and net not in chosen:
            nets[net] = USUAL
    for net, mm in chosen.items():
        if expected.get(net) is None or abs(expected[net]-mm) > 1e-6:
            nets[net] = dict(width_mm=mm)
    return dict(answers, nets=nets)


def follow(answers, before, now):
    """The answers after the user has turned the power_widths `before` into `now` without the window."""
    nets = dict(answers.get('nets', {}))
    for net in {*before, *now}:
        if before.get(net) != now.get(net):
            nets[net] = dict(width_mm=now[net]) if net in now else USUAL
    return dict(answers, nets=nets)


def rows(facts, nets, first=None):
    """[dict(nets, checked, answer, reasons, fuses)] for the window.

    Nets of one row share an answer, so a row falls apart when they have got different ones. A net that only stands behind some part is
    not checked: most of these are signals. Later the answers tell what is checked.

    first: nobody has answered yet, `nets` are only widths from elsewhere.
    """
    first = not nets if first is None else first
    result, listed, known = [], set(), set(facts['all'])
    for group in facts['nets']:
        listed.update(group['nets'])
        parts = []      # [answer, nets], in the order of the nets
        for net in group['nets']:
            if net in nets:
                row = next((row for row in parts if row[0] == nets[net]), None)
                if row:
                    row[1].append(net)
                else:
                    parts.append([nets[net], [net]])
        rest = [net for net in group['nets'] if net not in nets]
        if not parts:
            parts = [[UNKNOWN, []]]
        for n, (answer, checked) in enumerate(parts):
            members = [net for net in group['nets'] if net in checked or not n and net in rest]
            if first:
                checked = [net for net in members if net in checked or any(r['code'] != 'path' for r in group['reasons'][net])]
            result.append(dict(nets=members, checked=checked, answer=answer, reasons={net: group['reasons'][net] for net in members}, fuses=group['fuses']))
    for net, answer in nets.items():
        if net not in listed and net in known:
            result.append(dict(nets=[net], checked=[net], answer=answer, reasons={net: []}, fuses=[]))
    return result


def facts(pcb, rules):
    """What the window needs to know about a board. Runs in a process of its own because of pcbnew.

    rules: grid2.json of the next run. `follows` tells whether it keeps the wide tracks of the board when the net classes count. `others` are
    the nets that nobody is asked about.
    """
    import class_widths
    import important_nets
    def more(board):
        pads = {}
        for pad in board.GetPads():
            if pad.GetNetname():
                pads[pad.GetNetname()] = pads.get(pad.GetNetname(), 0)+1
        # The pour carries the ground.
        asked = {net for net, count in pads.items() if count > 1 and not important_nets.is_ground(net)}
        return dict(all=sorted(asked), others=sorted({str(net) for net in board.GetNetsByName()}-asked-{''}),
                    follows=class_widths.follows(class_widths.typed(Path(pcb), dict(rules, class_widths=True), True)),
                    classes=class_widths.classes(board), drawn=class_widths.drawn(board))
    copper = track_current.copper_of(pcb)
    if not all(um is None or number(um, *COPPER_UM) for um in (copper['outer'], copper['inner'])):   # a stack nobody has filled in
        copper = dict(outer=track_current.COPPER, inner=None if copper['inner'] is None else track_current.COPPER, known=False)
    return dict(important_nets.scan(pcb, more), copper=copper)


if __name__ == '__main__':
    try:
        print(json.dumps(facts(Path(sys.argv[1]), json.load(sys.stdin) if '--stdin' in sys.argv else {}), ensure_ascii=False))
    except (OSError, ValueError) as error:
        sys.exit(str(error))
