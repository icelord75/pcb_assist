"""Full Grid2 runs on previously sampled two-layer placements."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import shutil
import tempfile
from pathlib import Path
from queue import Queue, Empty
import subprocess
import time

import placement_ml as ml
from full_resources import wait_memory


def quality(r):
    if r['status'] in ('incomplete', 'timeout'):
        return (3,)
    if r['status'] != 'routed':
        return None
    if r['opens']:
        return (2, r['opens'])
    if r['added']:
        return (1, r['added'])
    return (0, r['vias'], r['mm'])


def write(path, data):
    # A concurrent audit must never observe a partially written JSON document.
    with tempfile.NamedTemporaryFile(dir=path.parent, mode='w', encoding='utf8',
                                     delete=False) as f:
        json.dump(data, f, ensure_ascii=False)
    try:
        os.link(f.name, path)
    finally:
        Path(f.name).unlink()


def locate(data, archive, output):
    roots = [archive/'run1', archive/'run2', *(archive/'expand'/n for n in ('scale','corpus','supplement'))]
    index = {}
    for root in roots:
        for f in root.glob('boards/*/placement.jsonl'):
            with f.open() as stream:
                index[json.loads(next(stream))['group']] = f.parent
    jobs = []
    binary = archive/'expand/test00/router'
    sha = ml.digest(binary)
    for group in ml.groups([json.loads(x) for x in data.read_text().splitlines()]):
        folder = index[group[0]['group']]
        src = ml.board_file(folder)
        if ml.digest(src) != group[0]['board']:
            raise ValueError(f'Board changed: {src}')
        moves = ml.read(folder/'search/moves.json')
        if len(moves) != len(group):
            raise ValueError('Missing candidates')
        for r in group:
            i = r['index']
            trial = folder/'search'/f'trial-{i}'
            cfg = ml.read(trial/'rules.json')
            if (r['router'] != sha or r['rules'] != ml.digest(trial/'rules.json')
                    or cfg['passes'] != 350 or r['seed'] != 7 or not (trial/'input').is_file()):
                raise ValueError(f'Source mismatch: {trial}')
            job = dict(board=r['board'], group=r['group'], index=i, trial=str(trial),
                       src=str(src), move=moves[i], cost=r['elapsed'], sha=sha)
            jobs.append(job)
    output.mkdir(parents=True)
    write(output/'jobs.json', sorted(jobs, key=lambda j:j['cost']))
    write(output/'config.json', dict(binary=str(binary), sha=sha, dataset=ml.digest(data)))


def location(root, job):
    return root/job['board']/str(job['index'])


def route(root, job, binary, remote):
    dest = location(root, job)
    dest.mkdir(parents=True, exist_ok=True)
    src = Path(job['trial'])
    cfg = ml.read(src/'rules.json')
    args = ['/dev/stdout', '7', str(round(cfg['width_mm']*1000)),
            *(str(float(cfg[k])) for k in ('gap_mm','via_mm','drill_mm','edge_mm')), '350']
    prefix = (['ssh','-o','BatchMode=yes','-o','ConnectTimeout=8','ip',
               'ulimit -v 3500000 && timeout 900 nice -n 10 ~/tmp/pcb-recon-20261222/router']
              if remote else ['timeout','900','nice','-n','10',binary])
    env = {k:v for k,v in os.environ.items() if not k.startswith('PCB_')}
    started = time.monotonic()
    try:
        result = subprocess.run(prefix+args, input=(src/'input').read_bytes(), capture_output=True,
                                env=env, timeout=930)
    except subprocess.TimeoutExpired:
        return 'transport'
    if result.returncode not in (0,1,2,124) or (result.returncode == 0 and not result.stdout):
        (dest/f'failure-{time.time_ns()}').write_bytes(result.stderr)
        return 'unknown'
    (dest/'passes.log').write_bytes(result.stderr)
    if result.returncode == 0:
        (dest/'paths').write_bytes(result.stdout)
        shutil.copyfile(src/'input',dest/'input')
    info = dict(code=result.returncode, remote=remote, seconds=round(time.monotonic()-started,2))
    write(dest/'engine.json',info)
    return str(result.returncode)


def dispatch(root, local, remote, limit):
    if min(local,remote) < 0 or not local+remote:
        raise ValueError('Set a positive worker count')
    config = ml.read(root/'config.json')
    if ml.digest(Path(config['binary'])) != config['sha']:
        raise ValueError('Grid2 changed')
    if remote:
        sha = subprocess.check_output(['ssh','-o','BatchMode=yes','ip',
                'sha256sum ~/tmp/pcb-recon-20261222/router'],text=True).split()[0]
        if sha != config['sha']:
            raise ValueError('IP binary mismatch')
    queue = Queue()
    jobs = ml.read(root/'jobs.json')
    if not limit:
        jobs = sorted(jobs, key=lambda j: j['cost'] if j['index'] % 3 else -j['cost'])
    for job in jobs:
        if not (location(root,job)/'engine.json').exists():
            queue.put(job)
            if limit and queue.qsize() >= limit:
                break

    def worker(number):
        on_ip = number < remote
        if on_ip:
            time.sleep(number*.25)
        while True:
            try:
                job = queue.get_nowait()
            except Empty:
                return
            if not on_ip:
                wait_memory()
            status = route(root, job, config['binary'], on_ip)
            if status in ('transport','unknown') and on_ip:
                time.sleep(2)
                status = route(root, job, config['binary'], True)
            print(job['board'][:8], job['index'], status, queue.qsize(), flush=True)
    with ThreadPoolExecutor(local+remote) as pool:
        list(pool.map(worker, range(local+remote)))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('--init',type=Path)
    p.add_argument('--archive',type=Path,default=Path.home()/'tmp/pcb-recon-20261222')
    p.add_argument('--local',type=int,default=1)
    p.add_argument('--remote',type=int,default=0)
    p.add_argument('--limit',type=int)
    a = p.parse_args()
    if a.init:
        locate(a.init,a.archive,a.root)
    dispatch(a.root,a.local,a.remote,a.limit)
