"""New places for the parts of a finished two-layer board, on copies. The board itself is never written.

Connectors and everything unknown stay. The new places are routed beside the present ones with the same rules, and they are
offered only when nothing gets worse: no longer tracks, more vias, new errors, copper areas without a connection or clearly
thinner tracks, neither than with the present places nor, on a board that has its tracks, than the user drew them, and the wide
gaps between nets stay (barriers.py).
Heat, noise and any other insulation are not judged."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import pcbnew as k
import access
import assist
import barriers
from board_outline import Outline
from grid_rules import settings
import movable
import class_widths
import desktop_runtime
import drc_key
import grid_rules
import limited
import mechanics
import net_answers
import netless
import new_places
import place_compare
from replace_words import say, Why, why
import sides

STAYS = say('still')
OWN = 300, 600  # s for the check of the user's own board. A fill of KiCad that hangs passes as a rule when it is repeated


def read(src, name):
    """A JSON object beside the board, {} without the file."""
    path = src.with_name(name)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except ValueError as error:
        raise ValueError(say('unreadable', name=name, text=str(error))) from None
    if not isinstance(data, dict):
        raise ValueError(say('file', name=name, text='expected a JSON object'))
    return data


def profile(src):
    cfg = read(src, 'profile.json')
    shapes = dict(fixed=(dict, list), access=dict, groups=list, escape=dict)
    if wrong := [key for key, shape in shapes.items() if cfg.get(key) is not None and not isinstance(cfg[key], shape)]:
        raise ValueError(say('file', name='profile.json', text=f"wrong form of {', '.join(wrong)}"))
    if not isinstance((cfg.get('access') or {}).get('ports') or {}, (dict, list)):
        raise ValueError(say('file', name='profile.json', text='wrong form of access.ports'))
    groups, ports = cfg.get('groups') or [], (cfg.get('access') or {}).get('ports') or []
    if not all(isinstance(group, list) for group in groups):
        raise ValueError(say('file', name='profile.json', text='wrong form of groups'))
    if not all(isinstance(name, str) for name in [*(cfg.get('fixed') or []), *ports, *(name for group in groups for name in group)]):
        raise ValueError(say('file', name='profile.json', text='a name of a part is no text'))
    return cfg


def routing(cfg):
    """The part of the profile that the router and its report need. Whatever holds parts is proved in new_places.differs()."""
    return {key: cfg[key] for key in ('power_widths', 'important_nets', 'via_limit', 'separation', 'decoupling') if key in cfg}


def load(src):
    """KiCad gives None for all that it cannot open."""
    if not src.is_file():
        raise ValueError(say('no_file', name=str(src)))
    if board := k.LoadBoard(str(src)):
        return board
    raise ValueError(say('damaged', name=src.name))


def refuse(board, src, cfg):
    """Raise ValueError when this board cannot be placed anew, in words for the user."""
    if (layers := board.GetCopperLayerCount()) != 2:
        raise ValueError(say('layers', count=layers))
    if cfg.get('place'):
        raise ValueError(say('rules'))
    for name, raw in (('grid2.json', read(src, 'grid2.json')), ('The project profile', cfg.get('escape') or {})):
        try:
            rules = settings(raw)
        except ValueError as error:
            raise ValueError(say('file', name=name, text=str(error))) from None
        if rules['contact_refs'] or rules['offsets']:
            raise ValueError(say('contacts', name=name))
    if cfg.get('no_vias'):
        raise ValueError(say('no_vias'))
    if any(t.IsLocked() for t in board.GetTracks()):
        raise ValueError(say('locked_tracks'))
    netless.joints(board)  # raises when a new route would lose a connection
    zones = [*board.Zones(), *(z for fp in board.GetFootprints() for z in fp.Zones())]  # as the router sees them
    if any(z.GetIsRuleArea() and (z.GetDoNotAllowTracks() or z.GetDoNotAllowVias()) for z in zones):
        raise ValueError(say('keepouts'))
    try:
        outline = Outline(board).require()
    except ValueError as error:
        raise ValueError(say('outline', text=str(error))) from None
    if loose := [name for name, fp in movable.display_refs(board) if any(p.GetNetname() for p in fp.Pads()) and not outline.preplaced(fp)]:
        shown = ', '.join(loose[:8])+(' and more' if len(loose) > 8 else '')
        raise ValueError(say('beside', count=len(loose), parts=shown))
    try:
        net_answers.validate(cfg.get('important_nets', {}))
        blocking(board, cfg)
        assist.view(board, routing(cfg))  # the report comes after hours of routing, too late for a mistake in the profile
    except (TypeError, AttributeError, KeyError, ValueError, IndexError) as error:
        raise ValueError(say('file', name='profile.json', text=str(error))) from None
    return outline


def blocking(board, cfg):
    """Names of the parts that stand in an area which the profile keeps free, for example for a cable. The search for places does not know these areas."""
    rules, parts = cfg.get('access') or {}, movable.display_refs(board)
    rules = {key: value for key, value in rules.items() if isinstance(value, dict if key == 'ports' else object) and value is not None}  # names alone keep nothing free
    access.validate(rules)
    areas = [(side, rect, None) for side, *rect in rules.get('zones', [])]
    held = cfg.get('fixed')
    areas += [(rule['side'], rule['cable'], name) for name, rule in (held if isinstance(held, dict) else {}).items() if 'cable' in rule]
    ports = rules.get('ports', {})
    for name, fp in parts:
        if port := next((ports[key] for key in (name, fp.GetReference()) if key in ports), None):
            areas.append((mechanics.side_of(fp), access.corridor(mechanics.box(fp), fp.GetOrientationDegrees(), port), name))
    return {name for name, fp in parts for tag, rect, port in areas if name != port and any(
        mechanics.overlap(body, rect, 0) for side in ('FB' if tag == '*' else tag) for body in mechanics.items(fp, side, cfg))}


def listing(src, fixed=(), move=()):
    """(board, rows of movable.classify) of a board that can be placed anew."""
    cfg = profile(src)
    board = load(src)
    outline = refuse(board, src, cfg)
    return board, movable.classify(board, outline, cfg, fixed, move)


def natural(name):
    return [(int(part), '') if part.isdigit() else (-1, part) for part in re.split(r'(\d+)', name)]


def report(rows):
    width = max((len(row['name']) for row in rows), default=0)
    for row in sorted(rows, key=lambda row: (row['moves'], natural(row['name']))):
        print(f"{'moves' if row['moves'] else 'stays'}  {row['name']:{width}}  {row['reason']}")
    moves, unknown = sum(row['moves'] for row in rows), sum(row['reason'] == 'not recognised' for row in rows)
    print(f'{len(rows)-moves} parts stay, {moves} may move.'+(f' {unknown} of those that stay were not recognised.' if unknown else ''))
    print('Check that every connector, button and display stays. Change the list with --fixed and --move.')


def save(out, result):
    """Write OUT/result.json. Its boards are named from OUT, because the window moves the whole folder when the run is over."""
    def routed(row):
        row = dict(row, why=why(row['failed'])) if 'failed' in row else dict(row)
        if Path(row.get('board', '')).is_relative_to(out):
            row['board'] = Path(row['board']).relative_to(out).as_posix()
        return row

    def told(row):
        row = dict(row, why=why(row['refused'])) if 'refused' in row else dict(row)
        if row.get('beaten'):
            row['beaten_why'] = why(row['beaten'])
        return dict(row, routed=routed(row['routed'])) if 'routed' in row else row
    result = dict(result, tries=[told(row) for row in result['tries']])
    if 'present' in result:
        result['present'] = routed(result['present'])
    (out/'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')


def rules(src, cfg, both=False):
    """The settings of the router for all boards of a run, without what it chose itself in an earlier one."""
    raw = read(src, 'grid2.json') if src.with_name('grid2.json').exists() else cfg.get('escape') or {}
    return dict(class_widths.typed(src, raw), class_widths=grid_rules.class_widths(raw), **(dict(side='both') if both else {}))


def staged(end, function, *args):
    """function(*args) in a process of its own: its programs end with it when the time is over or this one is stopped."""
    try:
        return limited.run(function, *args, limits=(max(1, end-time.monotonic()),))
    except subprocess.TimeoutExpired:
        raise ValueError(say('late' if time.monotonic() >= end-1 else 'hung')) from None


def as_it_is(end, src, folder, *args):
    """place_compare.present(), or None if KiCad hangs twice or fails. That ends no run, yet without it no new places are recommended."""
    left = end-time.monotonic()
    limits = [limit for limit in OWN if limit < left] or [left/3]
    if left > 0:
        try:
            return limited.run(place_compare.present, src, folder, *args, limits=limits, reset=lambda: shutil.rmtree(folder, ignore_errors=True))
        except subprocess.SubprocessError as error:
            print(f'KiCad has not checked your board as it is, so its figures are missing: {error}', flush=True)


def cause(error):
    """The Why of an error, also of one that nobody has foreseen."""
    if isinstance(error, subprocess.TimeoutExpired):
        return say('hung')
    return error.args[0] if error.args and isinstance(error.args[0], Why) else say('other', text=str(error))


def gaps(end, pcb, filled):
    """(barriers.kept() of the user's board, why nobody can tell), with a word about it."""
    try:
        watch = limited.run(barriers.settle, pcb, filled, limits=(max(1, min(OWN[0], end-time.monotonic())),))
    except (ValueError, subprocess.SubprocessError) as error:
        print(blind := say('gaps_unknown', cause=cause(error)), flush=True)
        return None, blind
    if watch:
        print(barriers.told(watch), flush=True)
    return watch, ''


def apart(tries, out, watch):
    """Those of `tries` whose pads alone leave the gaps of the board."""
    for row in tries if watch else ():
        if near := barriers.lost(load(out/row['board']), watch, areas=False):
            row['refused'] = near
            print(f"New places {row['number']} refused: {near}")
    return [row for row in tries if 'refused' not in row]


def promising(tries, own):
    """Those of `tries` that are worth hours of routing. Only 1 of 27 boards that promised less than 3 % got that much with its tracks.

    A board that is not finished has to be routed anyway, and new places may be what it needs."""
    if not own or own['opens']:
        return tries
    for row in tries:
        if row['length'] > 1-place_compare.WORTH:
            row['refused'] = say('poor', share=row['length'])
    return [row for row in tries if 'refused' not in row]


def stuck(tries):
    """Whether every try has new errors. Parts that cannot get better places are no failure."""
    return all('refused' in row for row in tries) and all(row['refused'] != STAYS for row in tries)


def improve(src, out, fixed=(), move=(), tries=2, minutes=180, seed=7, both=False, notify=lambda stage, **data: None):
    """place(), then route and compare. Writes OUT/routes/N, and OUT/result with the best new board if one is recommended.

    notify(stage, done=, total=) is told what goes on: places, own, route, compare.
    result['outcome']: recommended, ours (better only than the present places as this program routes them) or stays."""
    end = time.monotonic()+60*minutes
    cfg = profile(src)
    needed = {'grid2.json': rules(src, cfg, both), 'profile.json': routing(cfg)}
    notify('places')
    result = staged(time.monotonic()+60*minutes/3, place, src, out, fixed, move)
    fit = [row for row in result['tries'] if 'refused' not in row]
    if stuck(result['tries']):
        raise ValueError(say('all_wrong'))
    for name, data in needed.items():
        (out/name).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    notify('own')
    start = out/'start'/src.name
    (start.parent/class_widths.NOTE).unlink(missing_ok=True)
    own = as_it_is(end, src, out/'source', needed['grid2.json'], cfg.get('power_widths') or {},
                   net_answers.copper_mm(needed['profile.json'], place_compare.power_vias.COPPER))
    watch, blind = gaps(end, out/'source'/src.name if own else src, bool(own)) if needed['grid2.json'].get('wide_gaps', True) else ({}, '')
    for board in (start, *(out/row['board'] for row in fit)):
        barriers.remember(watch, board)  # for the router
    result.update(own=own, compared=bool(own and place_compare.finished(own)), chosen=None, outcome='stays', gaps=watch, **(dict(gaps_why=why(blind)) if blind else {}),
                  **({} if needed['grid2.json'].get('wide_gaps', True) else dict(gaps_off=True)))
    worth = promising(fit, own)
    fit = apart(worth, out, watch)[:tries]
    if not fit:
        save(out, result)
        unchanged(src, result['sha256'])
        print('The present places stay, '+('no new ones keep the gaps between the nets' if worth else
              f'new ones promise less than {place_compare.WORTH:.0%} shorter tracks')+'. Nothing was routed')
        return result
    if side := sides.chosen(load(start), needed['grid2.json']):
        print(f'Tracks stay on the {side}, as on your board. --both-sides allows the other side too' if needed['grid2.json'].get('side', 'auto') == 'auto' else
              f'Tracks only on the {side}, as grid2.json says', flush=True)
    result['side'] = side
    low, high = place_compare.estimate(sum(bool(p.GetNetname()) for p in load(start).GetPads()))
    print(f'Routing {1+len(fit)} boards with the same rules, usually {max(1, low/60):.0f} to {max(2, high/60):.0f} minutes. The limit is {minutes:g} minutes', flush=True)
    rows = place_compare.compare({0: start} | {row['number']: out/row['board'] for row in fit}, out, seed, end, 1+tries, notify)
    for row in fit:
        row['routed'] = rows[row['number']]
    notify('compare')
    result['present'] = rows[0]
    save(out, result)
    # What to beat first: the present places routed with the same rules. If the router cannot do them, every complete route is better.
    base, missing = place_compare.measure_of(rows[0], own, place_compare.errors(drc_key.load(start.with_name('bare.json'))))
    for row in fit:
        lost = '' if missing or 'failed' in row['routed'] else barriers.lost(load(Path(row['routed']['board'])), watch)
        if reason := missing or lost or place_compare.judge(row['routed'], base) or place_compare.proof(out/row['board'], row['routed']['board']):
            row['refused'] = reason
        else:
            row['beaten'] = place_compare.beaten(row['routed'], own)
    good = [row for row in fit if 'refused' not in row]
    best = min((row for row in good if not row['beaten']), key=lambda row: (row['routed']['length'], row['routed']['vias']), default={}).get('number')
    result.update(chosen=best, outcome='recommended' if best else 'ours' if good else 'stays')
    print(*place_compare.table(own, rows, best), sep='\n')
    save(out, result)
    unchanged(src, result['sha256'])
    if best:
        result['board'] = str(place_compare.keep(rows[best], out/'result', out).relative_to(out))
        (out/'result/profile.json').write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding='utf-8')     # what holds parts here holds them in the next run
        save(out, result)
    for row in fit:
        if 'refused' in row:
            print(f"New places {row['number']} refused: {row['refused']}")
        elif row['beaten']:
            print(f"New places {row['number']} not recommended: {row['beaten']}. {'The router cannot do the present places at all' if 'failed' in rows[0] else 'Better than the present places as this program routes them'}: {row['routed']['board']}")
    if rows[0].get('unroutable'):
        print('The present places cannot be routed with these rules'+('. The new ones were compared with your own tracks' if good and own and place_compare.finished(own) else ''))
    before, words = (own or {}, 'on your board') if 'failed' in rows[0] else (rows[0], 'with the present places')
    if best and (few := rows[best].get('small_vias', 0)) > (known := before.get('small_vias', few)):
        print(f'Look at the vias of new places {best}: {few} places where a wide track has too small ones, {known} {words}')
    if best and blind:
        print(blind)
    print(f"Better: {out/result['board']}. Look at the places before you use it" if best else
          'The present places stay'+(', the new ones are worse than your own board' if own and good else ', the new ones are not better' if not good else ''))
    return result


def unchanged(src, seen):
    if hashlib.sha256(src.read_bytes()).hexdigest() != seen:
        raise ValueError(say('changed'))


def place(src, out, fixed=(), move=()):
    """Write OUT/start, OUT/place-N for every variant without new errors, the cheapest first, and OUT/result.json."""
    source = load(src)
    seen = hashlib.sha256(src.read_bytes()).hexdigest()
    cfg = profile(src)
    listed = {row['name'] for row in movable.classify(source, refuse(source, src, cfg), cfg, fixed, move) if row['moves']}
    if not listed:
        raise ValueError(say('none_moves'))
    out.mkdir(parents=True)
    folder = out/'start'
    folder.mkdir()
    pcb, gone = new_places.start(src, folder, rules(src, cfg), cfg.get('power_widths') or {})
    board = k.LoadBoard(str(pcb))
    if what := new_places.differs(source, board):
        raise ValueError(say('unsaved', what=what))
    rows = movable.classify(board, Outline(board).require(), cfg, fixed, move)
    for row in rows:
        if row['moves'] and row['name'] not in listed:  # the copy has lost a group of KiCad, because its members shared an ID
            row.update(moves=False, reason=say('in_list'))
    known = {row['fp'].m_Uuid.AsString(): row for row in rows}
    order = [known[fp.m_Uuid.AsString()] for fp in new_places.ordered(board)]
    held, groups = [not row['moves'] for row in order], [row['group'] for row in order]
    if all(held):
        raise ValueError(say('none_moves'))
    report(rows)
    print(f"Taken from the copy: {gone['tracks']} tracks, {gone['vias']} vias ({gone['zone_vias']} of them on nets with a copper area), "
          f"{gone['teardrops']} teardrops")
    before = new_places.check(pcb)
    if cut := new_places.full(before):
        raise ValueError(cut)
    found, begin = new_places.search(new_places.describe(board, held, groups), held.count(False), folder)
    tries, seen_places = [], {}
    for variant in found:
        row = dict(number=len(tries)+1) | {key: variant[key] for key in ('seed', 'cost', 'moved')} | dict(length=round(variant['length']/(begin['length'] or 1), 3))
        tries.append(row)
        if variant['overlap'] > 0:
            row['refused'] = say('overlap')
            continue
        if not variant['moved']:
            row['refused'] = STAYS
            continue
        same = tuple(sorted((i, round(x*1e6), round(y*1e6), turn) for i, x, y, turn in variant['places']))
        if (number := seen_places.setdefault(same, row['number'])) != row['number']:
            row['refused'] = say('same', number=number)
            continue
        target = out/f"place-{row['number']}"
        row['board'] = str(new_places.put(pcb, held, variant['places'], target).relative_to(out))
    ready = [row for row in tries if 'board' in row]
    with ThreadPoolExecutor(max(1, min(len(ready), desktop_runtime.cpu_count()))) as pool:
        for row, after in zip(ready, pool.map(lambda row: new_places.check(out/row['board']), ready)):
            if cut := new_places.full(after):
                row['refused'] = cut
            elif errors := new_places.made(after, before):
                row['refused'] = say('new_errors', errors=place_compare.counted(errors))
    already = blocking(board, cfg)
    for row in ready:
        if 'refused' not in row and (new := blocking(load(out/row['board']), cfg)-already):
            row['refused'] = say('access', parts=', '.join(sorted(new, key=natural)))
    unchanged(src, seen)
    result = dict(source=str(src), sha256=seen, removed=gone, stays=sorted((row['name'] for row in rows if not row['moves']), key=natural), tries=tries)
    save(out, result)
    for row in tries:
        print(f"{row['number']}. {row.get('board', 'not written')}: {row['moved']:.0f} parts moved, estimated length {row['length']:.0%} of the present one"
              + (f". Refused: {row['refused']}" if 'refused' in row else ''))
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('board', type=Path)
    p.add_argument('out', type=Path, nargs='?', help='New folder for the copies')
    p.add_argument('--list', action='store_true', help='Tell which parts stay and why, write nothing')
    p.add_argument('--place-only', action='store_true', help='Stop before routing')
    p.add_argument('--tries', type=int, default=2, choices=(1, 2, 3, 4), help='New placements to route, 2 by default')
    p.add_argument('--minutes', type=float, default=180, help='Time limit for all routes together, 180 by default')
    p.add_argument('--seed', type=int, default=7, help='Of the router')
    p.add_argument('--both-sides', action='store_true', help='Let tracks use both sides although all copper of the board is on one')
    p.add_argument('--fixed', nargs='+', default=[], metavar='REF', help='Keep these parts in place too')
    p.add_argument('--move', nargs='+', default=[], metavar='REF', help='Let these parts move although they would stay')
    p.add_argument('--json', action='store_true', help='With --list: the list for a program')
    args = p.parse_args(argv)
    if not 0 <= args.seed < 2**32:
        p.error('--seed: from 0 to 4294967295')
    if not math.isfinite(args.minutes) or args.minutes < 3:
        p.error('--minutes: 3 or more')
    src = args.board.resolve()
    if not args.list:
        if not args.out:
            p.error('give --list or a new folder')
        if not args.place_only:
            improve(src, args.out.resolve(), args.fixed, args.move, args.tries, args.minutes, args.seed, args.both_sides)
            return
        result = staged(time.monotonic()+60*args.minutes, place, src, args.out.resolve(), args.fixed, args.move)
        if stuck(result['tries']):
            raise ValueError(say('all_wrong'))
        fit = [row for row in result['tries'] if 'refused' not in row]
        result['gaps'], blind = gaps(math.inf, src, False) if rules(src, profile(src)).get('wide_gaps', True) else ({}, '')
        if blind:
            result['gaps_why'] = why(blind)
        for board in (Path('start')/src.name, *(row['board'] for row in result['tries'] if 'board' in row)):
            if (args.out.resolve()/board).is_file():
                barriers.remember(result['gaps'], args.out.resolve()/board)  # for a later route
        if fit and not apart(fit, args.out.resolve(), result['gaps']):
            print('The present places stay, no new ones keep the gaps between the nets')
        save(args.out.resolve(), result)
        return
    _, rows = listing(src, args.fixed, args.move)
    if args.json:
        print(json.dumps([{key: row[key] for key in ('name', 'moves', 'certain', 'reason')} | dict(why=why(row['reason'])) for row in sorted(rows, key=lambda row: natural(row['name']))],
                         ensure_ascii=False))
    else:
        report(rows)
    if not any(row['moves'] for row in rows):
        raise ValueError(say('none_moves'))


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f'replace_parts: {error}')
    except KeyboardInterrupt:
        place_compare.leave()
