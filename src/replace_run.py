"""New places for the parts from the desktop app: the list of parts for its window and the run in its worker.

Both take the settings of the window through inputs(), so what the list shows is what the run does. The board of the user is only read."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

import assist
import desktop_runtime
import movable
import place_compare
import replace_parts
from replace_words import say, Why, why

RESULT = 'replace.json'
REFUSED = 'refused'     # besides the outcomes of replace_parts.improve(): recommended, ours and stays


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8')) if path else {}


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tell(name, **data):
    """An event for the window, on a line of its own whatever other programs print at the same time."""
    sys.stdout.write('\n@pcb '+json.dumps(dict(event=name, **data))+'\n')
    sys.stdout.flush()


def inputs(job, folder):
    """The board of `job` in `folder`, with the settings of the window beside it as profile.json and grid2.json."""
    src = Path(job['board'])
    if job.get('edits'):
        raise ValueError(say('edits'))
    if job.get('critical'):
        raise ValueError(say('protected'))
    if not src.is_file():
        raise ValueError(say('no_file', name=src.name))
    pcb = assist.snapshot(src, folder)
    if job.get('sha256') and digest(pcb) != job['sha256']:
        raise ValueError(say('reopen'))
    if 'settings' in job:
        cfg, grid = job['settings']['profile'], job['settings']['grid']
    else:
        try:
            cfg, grid = read(job.get('profile')), read(job.get('grid'))
        except (OSError, ValueError) as error:
            raise ValueError(say('file', name='JSON', text=str(error))) from None
    if not isinstance(cfg, dict) or not isinstance(grid, dict):
        raise ValueError(say('file', name='JSON', text='expected a JSON object'))
    cfg = cfg | {key: job[key] for key in ('access', 'decoupling') if key in job}
    if any(isinstance(names, list) and names for names in (cfg.get('fixed'), (cfg.get('access') or {}).get('ports'))):
        raise ValueError(say('file', name='profile.json', text='wrong form of fixed or access.ports'))      # an ordinary run stops at such a list
    save(folder/'profile.json', cfg)
    if 'settings' in job or job.get('grid'):  # also an empty one: then the defaults count and not the pad escape check in the profile
        save(folder/'grid2.json', grid)
    return pcb


def parts(pcb, fixed=(), move=()):
    """{rows, estimate, gone, gaps} for the window, or {refused} with the reason. `usual` in a row is the answer without the user."""
    try:
        board, usual = replace_parts.listing(pcb)
        answered, rows = replace_parts.listing(pcb, fixed, move) if fixed or move else (board, usual)  # the rows need their board
    except ValueError as error:
        if not error.args or not isinstance(error.args[0], Why):
            raise
        return dict(refused=why(error))
    groups, keys = {}, ('name', 'moves', 'certain', 'box')
    copper = {z.GetNetname() for z in board.Zones() if not z.GetIsRuleArea()}
    vias = [t for t in board.GetTracks() if t.GetClass() == 'PCB_VIA']
    low, high = place_compare.estimate(sum(bool(p.GetNetname()) for p in board.GetPads()))
    return dict(rows=[{key: row[key] for key in keys} | dict(
        side='B' if row['fp'].IsFlipped() else 'F', value=row['fp'].GetValue(), why=why(row['reason']), usual=dict(moves=first['moves'], why=why(first['reason'])),
        group=None if row['group'] is None else groups.setdefault(row['group'], len(groups))) for first, row in sorted(zip(usual, rows), key=lambda pair: replace_parts.natural(pair[1]['name']))],
        estimate=[low/60, high/60], gaps=replace_parts.rules(pcb, replace_parts.profile(pcb)).get('wide_gaps', True), gone=dict(tracks=len(board.GetTracks())-len(vias), vias=len(vias), zone_vias=sum(v.GetNetname() in copper for v in vias),
                                              teardrops=sum(z.IsTeardropArea() for z in board.Zones())))


def show(root, number, base):
    """variants/N: the routed board with a report that compares it with the board of the user."""
    done, out = root/f'replace/routes/{number}', root/f'variants/{number}'
    run = subprocess.run([sys.executable, '-B', Path(assist.__file__), done/'report'/base.name, out, '--base', base, '--profile', done/'profile.json'])
    if run.returncode not in (0, 2) or not (out/'metrics.json').is_file():
        print(f'The report of variant {number} compares it with its own places without tracks', flush=True)
        shutil.rmtree(out, ignore_errors=True)
        shutil.copytree(done/'report', out)
    for name, folder in (('grid2.json', 'replace'), ('profile.json', 'input')):  # for whoever opens the variant and goes on with it
        shutil.copy2(root/folder/name, out/name)


def tidy(root):
    """Keep the logs of the routes only. Everything that anyone needs is in variants/ and in replace.json."""
    logs = [*(root/'replace').glob('routes/*.log')]
    if logs:
        (root/'logs').mkdir(exist_ok=True)
    for log in logs:
        shutil.copy2(log, root/'logs'/log.name)
    shutil.rmtree(root/'replace', ignore_errors=True)


def variants(root, base):
    """The result of improve() with its boards in variants/. Paths are from `root`, because the folder moves when the run is over."""
    result = read(root/'replace/result.json')
    columns = {0: result.get('present', {})} | {row['number']: row.get('routed', {}) for row in result['tries']}
    routed = [number for number, row in columns.items() if 'board' in row]
    (root/'variants').mkdir()
    with ThreadPoolExecutor(max(1, min(len(routed), desktop_runtime.cpu_count()))) as pool:
        list(pool.map(lambda number: show(root, number, base), routed))
    for number in routed:
        columns[number]['board'] = f'variants/{number}/{base.name}'
    for row in result['tries']:
        row.pop('board', None)
    if result.get('chosen'):
        result['board'] = f"variants/{result['chosen']}/{base.name}"
    return result


def run(root, job, event=tell):
    """The whole run in the worker. Everything that a person can expect ends with the event `replaced`, only a defect with an exception."""
    answers, source = job['replace'], Path(job['board'])
    try:
        (root/'input').mkdir()
        event('replace', stage='start')
        pcb = inputs(job, root/'input')
        replace_parts.improve(pcb, root/'replace', answers.get('fixed', ()), answers.get('move', ()), answers.get('tries', 2), answers.get('minutes', 180),
                              job.get('seed', 7), notify=lambda stage, **data: event('replace', stage=stage, **data))
        event('replace', stage='report')
        result = variants(root, pcb)
        if job.get('sha256') and (not source.is_file() or digest(source) != job['sha256']):
            print(say('changed'), flush=True)
            result['changed'] = True    # the variants are good for the board as it was
    except ValueError as error:
        if not error.args or not isinstance(error.args[0], Why):
            raise
        print(error, flush=True)
        result = dict(outcome=REFUSED, why=why(error))
    result.update(source=str(source), answers=answers)
    save(root/RESULT, result)
    tidy(root)
    event('replaced', outcome=result['outcome'], file=RESULT)


if __name__ == '__main__':
    # replace_run.py FOLDER, with dict(job, fixed, move) in stdin. FOLDER keeps the copy of the board from one call to the next.
    folder, data = Path(sys.argv[1]), json.load(sys.stdin)
    try:
        board = folder/Path(data['job']['board']).name
        answer = parts(board if (folder/'profile.json').is_file() else inputs(data['job'], folder), data.get('fixed', ()), data.get('move', ()))
    except ValueError as error:
        if not error.args or not isinstance(error.args[0], Why):
            raise
        answer = dict(refused=why(error))
    print(json.dumps(answer, ensure_ascii=False))
