"""Route the present and the new places of a board with the same rules and decide which of them is better."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import count
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import pcbnew as k
import class_widths
import desktop_runtime
import drc_key
import limited
from assist import snapshot
import net_answers
import new_places
import power
import pour_ties
import power_vias
from replace_words import say

WORTH = .03     # places that promise less than this share of the length are not worth hours of routing. The same places routed anew differ by 1 % as a rule
FEW = 3         # connections may be missing on a board that counts as routed by the user
THIN = 5, .05   # mm or share of a net class, whichever is more, that may be thinner than its width beyond what the present places have
LOOSE = 1, .05  # mm2 or share of the areas that are loose already: every track beside them cuts a little off
WIDE = .4       # mm: a net that should be this wide is judged on its own as well, a class can hide it
SHORT = .5      # of a net that is so short that THIN alone would let all of it get thinner
HALF = 3, .02   # mm of such a net or share of it, whichever is more, that may be thinner than half of its width beyond what the present places have
LEAST = 60      # s: with less time left a route is not worth starting
PACE = .156, 1.24, .5, 3  # s = a * pads^b, and the usual spread around it. Measured on 67 boards


def estimate(pads):
    """(shortest, longest) usual time of one route in seconds."""
    a, b, low, high = PACE
    return tuple(a*pads**b*factor for factor in (low, high))


def grid(pcb, out, rules, seed, end):
    """Run grid2.py in this process group with grid2.json and profile.json from `rules`. Its exit code."""
    env = {name: value for name, value in os.environ.items() if not name.startswith('PCB_')} | dict(PCB_END=str(end))
    with out.with_suffix('.log').open('w', encoding='utf-8') as log:
        return subprocess.run([sys.executable, '-u', '-B', Path(__file__).with_name('grid2.py'), pcb, out, '--config', rules/'grid2.json',
                               '--profile', rules/'profile.json', '--seed', str(seed), '--reroute', '--smooth', '--keep-side'], stdout=log, stderr=log, env=env).returncode


def route(pcb, out, rules, seed, end):
    """What measure() finds on the routed board, or dict(failed=reason, unroutable). `end` is a time.monotonic() that nothing outlives."""
    began, left = time.monotonic(), end-time.monotonic()
    try:
        if left < LEAST:
            raise subprocess.TimeoutExpired('grid2', left)
        # In a process of its own, so that the router and KiCad end with it, whatever happens to this one.
        code = limited.run(grid, pcb, out, rules, seed, end, limits=(left,))
        if code in (0, 2):
            profile = json.loads((rules/'profile.json').read_text(encoding='utf-8'))
            row = measure(out, profile.get('power_widths', {}), net_answers.copper_mm(profile, power_vias.COPPER))
        else:
            said = reason(out.with_suffix('.log'))
            # Only the router itself can tell this. A crash or a lack of memory says nothing about the places.
            row = dict(failed=say('router', text=said), unroutable=bool(re.match(r'Routing failed \([12]\)', said)))
    except subprocess.TimeoutExpired:
        row = dict(failed=say('time'))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        row = dict(failed=say('no_result', text=str(error)))
    return dict(row, seconds=round(time.monotonic()-began))


def reason(log):
    lines = [line.strip() for line in log.read_text(errors='replace').splitlines() if line.strip()]
    said = [line.removeprefix('grid2: ') for line in lines if line.startswith('grid2: ')]
    return (said or lines or ['the router said nothing'])[-1][:300]


def copper(board, thick=power_vias.COPPER):
    """thick: mm of the outer copper"""
    tracks = [t for t in board.GetTracks() if t.GetClass() != 'PCB_VIA']
    return dict(length=round(sum(t.GetLength() for t in tracks)/1e6, 1), vias=len(board.GetTracks())-len(tracks),
                narrowest=round(min((t.GetWidth() for t in tracks), default=0)/1e6, 3), small_vias=power_vias.audit(board, thick)['small'], loose=pour_ties.loose(board))


def widths(board, own):
    """{class or net: length, below, minimum in mm}. `own` are the power_widths of the profile, {net: mm}. Its nets have a row each."""
    rows = {name: dict(length=row['length'], below=row['below'], minimum=row['minimum']) for name, row in class_widths.achieved(board, own).items()}
    return rows | {f'net {name}': dict(length=row['total'], below=row['below'], minimum=row['minimum'])
                   for name, row in power.audit(board, own).items() if row['total']}


def nets(board, own):
    """{net: target, length, below, half in mm}: how much of each net from WIDE on is below its width, and below half of it."""
    goal, result = {**class_widths.wanted(board), **own}, {}
    for t in board.GetTracks():
        target = goal.get(t.GetNetname(), 0)
        if t.GetClass() == 'PCB_VIA' or target < WIDE-.0005:
            continue
        row, width, length = result.setdefault(t.GetNetname(), dict(target=target, length=0, below=0, half=0)), t.GetWidth()/1e6, t.GetLength()/1e6
        row['length'] += length
        row['below'] += length*(width < target-.0005)
        row['half'] += length*(width < target/2-.0005)
    return {name: {key: round(value, 3) for key, value in row.items()} for name, row in sorted(result.items())}


def noted(folder):
    """What the router has written about its widths and vias, or {}."""
    try:
        note = json.loads((folder/class_widths.NOTE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return note if isinstance(note, dict) else {}


def measure(out, own, thick=power_vias.COPPER):
    """Figures and errors of a finished route in `out`. `own` as for widths()."""
    pcb = next((out/'report').glob('*.kicad_pcb'), None)
    if not pcb:
        raise ValueError('the router left no board')
    active = json.loads((out/'report/metrics.json').read_text(encoding='utf-8'))['active']
    board = k.LoadBoard(str(pcb))
    note = noted(out)
    figures = copper(board, thick)
    return dict(figures, routed_vias=note.get('routed_vias', figures['vias']), nets=nets(board, own), board=str(pcb), opens=missing(board, drc_key.load(out/'report/drc.json')), parity=active['drc']['parity'] or 0, issues=len(active['issues']),
                errors=errors(drc_key.load(out/'report/drc.json')), classes=widths(board, own),
                width=note.get('width_mm', 0))


def errors(report):
    """dict(copper, fixed, hidden) of the errors that matter in a report of KiCad.

    copper counts those of tracks, vias and zones by type. fixed is new_places.faults() of the others, whose objects keep their IDs.
    """
    rows = [v for v in report['violations'] if v['severity'] == 'error' and not v['type'].startswith(('silk', 'text'))]
    return dict(copper=dict(Counter(v['type'] for v in rows if not v.get('fixed'))),
                fixed=[[list(key), gaps] for key, gaps in new_places.faults(v for v in rows if v.get('fixed')).items()],
                hidden=[name for name in drc_key.cut_errors(report) if name != 'unconnected_items' and not name.startswith(('silk', 'text'))])


def measure_of(present, own, bare):
    """(what the new places have to beat, why nothing can be compared). `bare` are the errors of the board without tracks.

    Its classes are None when no finished board exists: then no width can have got worse."""
    if 'failed' not in present:
        return present, ''
    if not present.get('unroutable'):
        return None, say('no_present', cause=present['failed'])
    if not own:
        return None, say('no_base')
    return dict(length=math.inf, vias=math.inf, loose=math.inf, parity=math.inf, issues=math.inf, classes=None, width=0, errors=bare), ''


def judge(new, base):
    """What is worse than with the present places, or ''. Equal is good enough. Every reason names the figures behind it."""
    if 'failed' in new:
        return new['failed']
    if new['opens']:
        return say('opens', count=new['opens'])
    if full := sorted({*new['errors']['hidden'], *base['errors']['hidden']}):
        return say('cut', types=', '.join(full))
    more = grown(new, base)
    for name, n in new_places.worse(*({tuple(key): gaps for key, gaps in row['errors']['fixed']} for row in (new, base))).items():
        more[name] = more.get(name, 0)+n
    if more:
        return say('errors', errors=counted(more))
    for key in ('parity', 'issues'):
        if new[key] > base[key]:
            return say(key, new=new[key], old=base[key])
    if hanging := adrift(new, base):
        return hanging
    if not new['classes'] and new['width'] < base['width']-.0005:  # a board without net classes has no other figure
        return say('width', new=new['width'], old=base['width'])
    if base['classes'] is not None and (thin := thinner(new, base)):
        return thin
    return longer(new, base)


def finished(own):
    """Whether the board of the user has tracks worth a comparison. One missing connection does not make it an unrouted one."""
    return bool(own['length'] and own['opens'] <= FEW)


def beaten(new, own):
    """What is worse than on the board of the user, or ''. judge() has found nothing worse than the present places as this program routes them.

    Only the errors of tracks, vias and zones are compared: the copy has given new IDs to the parts of some boards."""
    if not own:
        return say('own_unknown')
    if not finished(own):
        return ''
    if more := grown(new, own):
        return say('own_errors', errors=counted(more))
    return adrift(new, own, 'own_') or longer(new, own, 'own_') or thinner(new, own, 'own_')


def adrift(new, base, side=''):
    """More copper areas without a connection than in `base`, or ''."""
    return say(side+'loose', new=new['loose'], old=base['loose']) if new['loose'] > base['loose']+max(LOOSE[0], LOOSE[1]*base['loose']) else ''


def longer(new, base, side=''):
    """More copper or more vias than in `base`, or ''. Vias that power_vias.py has put beside others for the current do not count."""
    if new['length'] > base['length']:
        return say(side+'longer', new=new['length'], old=base['length'])
    vias, before = (row.get('routed_vias', row['vias']) for row in (new, base))
    return say(side+'vias', new=vias, old=before) if vias > before else ''


def grown(new, base):
    """{type: count} of the errors of tracks, vias and zones beyond those of `base`."""
    before = base['errors']['copper']
    return {name: n-before.get(name, 0) for name, n in new['errors']['copper'].items() if n > before.get(name, 0)}


def counted(errors):
    return ', '.join(f'{n} {name}' for name, n in sorted(errors.items()))


def thinner(new, base, side=''):
    """Which class or net has clearly more thin tracks than in `base`, or ''."""
    for name, row in new['classes'].items():
        before = base['classes'].get(name, dict(below=0))['below']
        if row['below'] > before+max(THIN[0], THIN[1]*row['length']):
            return say(side+'thin', new=row['below'], old=before, name=name)
    for name, row in new.get('nets', {}).items():
        before = base.get('nets', {}).get(name, dict(below=0, half=0))
        if row['below'] > before['below']+max(min(THIN[0], SHORT*row['length']), THIN[1]*row['length']):
            return say(side+'thin_net', new=row['below'], old=before['below'], name=name, target=row['target'])
        if row['half'] > before['half']+max(HALF[0], HALF[1]*row['length']):
            return say(side+'thin_half', new=row['half'], old=before['half'], name=name, target=row['target'])
    return ''


def proof(placed, routed):
    """What the router has changed besides the tracks, or ''. put() has proved the same for the placed board against the start."""
    what = new_places.differs(k.LoadBoard(str(placed)), k.LoadBoard(str(routed)))
    return what and say('more', what=what)


def leave():
    """End now after Ctrl-C. The watchers of limited.py end the routes, no thread waits for them."""
    print('Stopped', flush=True)
    os._exit(130)


def compare(boards, out, seed, end, jobs, notify=lambda stage, **data: None):
    """Route {number: board} side by side into out/routes/number with the rules in `out`, 0 for the present places. {number: row of route()}."""
    done = count(1)

    def one(item):
        row = tell(item[0], route(item[1], routes/str(item[0]), out, seed, end))
        notify('route', done=next(done), total=len(boards))
        return row
    notify('route', done=0, total=len(boards))
    routes = out/'routes'
    routes.mkdir()
    with ThreadPoolExecutor(max(1, min(jobs, len(boards), desktop_runtime.cpu_count()))) as pool:
        rows = pool.map(one, boards.items())
        try:
            return dict(zip(boards, rows))
        except KeyboardInterrupt:
            leave()


def tell(number, row):
    name = f'New places {number}' if number else 'Present places'
    print(f'{name}: '+(row['failed'] if 'failed' in row else f"{row['length']:.0f} mm, {row['vias']} vias")+f", {row['seconds']/60:.1f} min", flush=True)
    return row


def present(src, folder, rules, own, thick=power_vias.COPPER):
    """The figures of the board as the user has it, with its own tracks. `rules` of the router, `own` as for widths()."""
    folder.mkdir()
    pcb = snapshot(src, folder)
    report, board = new_places.check(pcb, True), k.LoadBoard(str(pcb))
    class_widths.remember(board, rules, own)  # measured by the same widths as the new boards
    figures, note = copper(board, thick), noted(folder)
    if type(note.get('vias')) is type(note.get('routed_vias')) is int:  # this program has routed it, and the user may have added or removed vias since
        figures['routed_vias'] = min(figures['vias'], max(0, figures['vias']-note['vias']+note['routed_vias']))
    return dict(figures, classes=widths(board, own), nets=nets(board, own), opens=missing(board, report), errors=errors(report))


def missing(board, report):
    """Connections that the board does not have. A project can tell KiCad to ignore them, and a board half done must not pass for a finished one."""
    try:
        ignored = json.loads(Path(board.GetFileName()).with_suffix('.kicad_pro').read_text(encoding='utf-8'))['board']['design_settings']['rule_severities']['unconnected_items'] == 'ignore'
    except (OSError, ValueError, KeyError, TypeError):  # no project, or one without this setting
        ignored = False
    if not ignored:
        return len(report['unconnected_items'])
    board.BuildConnectivity()
    return board.GetConnectivity().GetUnconnectedCount(False)


def table(own, rows, best):
    """Lines for the console: the board as it is, the present places and the new ones routed by the program."""
    columns = [('as it is', own), ('present places', rows[0]), *((f'new places {n}'+(' *' if n == best else ''), row) for n, row in rows.items() if n)]
    columns = [(name, row) for name, row in columns if row and 'failed' not in row]
    yield ' '*18+''.join(f'{name:>18}' for name, _ in columns)
    for text, value in (('length, mm', lambda r: f"{r['length']:.0f}"), ('vias', lambda r: r['vias']), ('for the current', lambda r: r['vias']-r.get('routed_vias', r['vias'])), ('missing', lambda r: r['opens']),
                        ('errors', lambda r: sum(r['errors']['copper'].values())+sum(len(gaps) for _, gaps in r['errors']['fixed'])),
                        ('loose areas, mm2', lambda r: f"{r['loose']:.0f}"), ('narrowest, mm', lambda r: f"{r['narrowest']:g}"),
                        ('below width, mm', lambda r: f"{sum(row['below'] for row in r['classes'].values()):.0f}"),
                        ('small power vias', lambda r: r.get('small_vias', ''))):
        yield f'{text:18}'+''.join(f'{value(row):>18}' for _, row in columns)


def keep(row, out, rules):
    """The chosen board with its project in a folder of its own."""
    out.mkdir()
    pcb = snapshot(Path(row['board']), out)
    for name in ('grid2.json', 'profile.json'):
        shutil.copy2(rules/name, out/name)
    return pcb
