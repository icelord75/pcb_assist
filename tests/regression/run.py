"""Fixed-placement PCB Assist regression suite. See docs/REGRESSION.md."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
sys.path.insert(0,str(PROJECT/"src"))
import run_workspace
SEEDS = {'micro':7, 'pro':42, 'icesio':7, '16Ch':42, 'trellis_core':42, 'thatmicpre':7}
EXTRA = dict(openfc=42,zest=42,marble=42)
ALL={**SEEDS,**EXTRA}
KEYS = ('opens','errors','warnings','parity','vias','mm','bends','short')


def verify(source, names):
    pinned = {}
    sources=[HERE/'inputs.sha256']
    if set(names)&EXTRA.keys():
        sources.append(HERE/'multilayer.sha256')
    for line in (line for file in sources for line in file.read_text().splitlines()):
        digest, filename = line.split('  ',1)
        path = Path(filename)
        if path.parts[0] in names:
            pinned[path] = digest
    for name in names:
        found = {p.relative_to(source) for p in (source/name).rglob('*')
                 if (name in EXTRA and p.suffix in {'.lib','.kicad_sym'}) or p.suffix in {'.kicad_pcb','.kicad_sch','.kicad_dru','.kicad_pro','.sch','.pro'}
                 or p.name in {'critical.json','grid.json','profile.json','grid2.json'}}
        expected = {p for p in pinned if p.parts[0]==name}
        if not expected or expected != found:
            raise ValueError(f'{name}: input list differs: {expected ^ found}')
    for path,digest in pinned.items():
        if hashlib.sha256((source/path).read_bytes()).hexdigest()!=digest:
            raise ValueError(f'Input checksum mismatch: {path}')


MARGINS = {'16Ch':{'via_mm':.55}, 'trellis_core':{'gap_mm':.16}}


def case(source, root, name, quick, margin):
    folder = root/name
    folder.mkdir()
    try:
        for key in ('tmp','cache'):
            (folder/key).mkdir()
        env = dict(os.environ,TMPDIR=str(folder/'tmp'),XDG_CACHE_HOME=str(folder/'cache'))
        for key in list(env):
            if key.startswith('PCB_'):
                del env[key]
        work = folder/'work'
        shutil.copytree(source/name,work,ignore=shutil.ignore_patterns('~*.lck','*.kicad_prl'))
        probe = quick and name=='micro'
        if margin and name in MARGINS:
            pcb, = work.rglob('*.kicad_pcb')
            grid = {key:[] for key in 'power digital sensitive pair partial mounts connected start'.split()}
            with (pcb.parent/'grid.json').open('x') as f:
                json.dump({**grid,**MARGINS[name]}, f)
        if probe:
            pcb, = work.rglob('*.kicad_pcb')
            with (pcb.parent/'grid2.json').open('x') as f:
                json.dump({'passes':3}, f)
        print(name, 'start', flush=True)
        start = time.monotonic()
        with (folder/'route.log').open('x') as log:
            route = subprocess.run([sys.executable,'-B',HERE/'route_case.py',folder,str(ALL[name])],
                                   stdout=log,stderr=subprocess.STDOUT,env=env)
        elapsed = round(time.monotonic()-start,2)
        with (folder/'audit.log').open('x') as log:
            subprocess.run([sys.executable,'-B',HERE/'audit_case.py',source/name,folder],
                           stdout=log,stderr=subprocess.STDOUT,env=env,check=True)
        data = json.loads((folder/'audit-summary.json').read_text())
        data.setdefault('seconds',elapsed)
        if probe and data.get('passes')==3 and data.get('conflicts') and data.get('code')==1:
            data['probe'] = True
        elif 'after' not in data or route.returncode not in (0,2):
            data['failure'] = f'route exit {route.returncode}, see route.log'
        print(name, status(data), flush=True)
        return data
    except Exception as exc:
        (folder/'failure.txt').write_text(traceback.format_exc())
        return {'failure':str(exc)}


def status(row):
    if row.get('failure'):
        return 'FAILED'
    if row.get('probe'):
        return 'PROBE'
    after = row.get('after')
    if not after:
        return 'FAILED'
    if after['opens'] or row['added'] or row['added_parity'] or row['issues']:
        return 'CHECK'
    if after['errors'] or after['parity'] or after['parity'] is None:
        return 'BASE'
    return 'OK'


def compare(current, previous):
    if status(previous)=='PROBE':
        return {'conflicts':current['conflicts']-previous['conflicts']} if status(current)=='PROBE' else {}
    if not previous.get('after') or not current.get('after'):
        return {}
    diff = {}
    for key in (*KEYS,'seconds'):
        a,b = (r.get(key) if key=='seconds' else r['after'].get(key) for r in (current,previous))
        if a is not None and b is not None:
            diff[key] = round(a-b,2)
    return diff


def regression(row):
    delta = row.get('delta', {})
    return any(delta.get(k,0)>0 for k in ('opens','errors','parity','vias','mm','bends','short','conflicts'))


def failed(row, prior):
    if status(row)=='FAILED' or regression(row):
        return True
    if status(row)!='CHECK':
        return False
    if not prior or status(prior)!='CHECK' or row['after']['opens'] or row['added_parity']:
        return True
    # Only accept an unchanged, explicitly selected reference with known DRC findings.
    return (not row['after'].get('tracks_hash') or
            any(row['after'][key]!=prior['after'][key] for key in ('tracks_hash','types')) or
            row['issues']!=prior['issues'] or row['added']!=prior['added'])


def report(root, rows, metadata, previous):
    lines = ['# PCB Assist · Регрессия / Regression', '',
             'KiCad '+metadata['kicad']+' · '+metadata['mode']+' · '+metadata['revision'], '',
             'Значения до → после / Input → output. DRC = errors. ≤0.15 mm = short segments.', '',
             '| Board | State | Passes | s | Opens | DRC | Warn | SCH | Vias | mm | Bends | ≤0.15 mm |',
             '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    notes = []
    def show(x):
        return '—' if x is None else str(x)
    for name,row in rows.items():
        values = [f"[{name}]({name}/)",status(row),show(row.get('passes')),show(row.get('seconds'))]
        for key in KEYS:
            values.append(' → '.join(show(row.get(side,{}).get(key)) for side in ('before','after')))
        lines.append('| '+' | '.join(values)+' |')
        if row.get('failure') or row.get('probe'):
            notes.append(f"- [{name}]({name}/route.log) · "+(row.get('failure') or str(row.get('conflicts'))+' conflicts'))
        else:
            notes.append(f"- [{name}]({name}/changes.json) · +{row['added']} DRC · +{row['added_parity']} SCH · "
                         f"{len(row['issues'])} assistant findings")
        if name in previous:
            row['delta'] = compare(row,previous[name])
            notes.append('  - Δ previous '+str(row['delta'])+(' **REGRESSION**' if regression(row) else ''))
    lines.extend(['','OK = zero errors and opens · BASE = existing findings or no schematic · '
                  'CHECK = review changes · PROBE = limited run only · FAILED = no verified result','',*notes])
    (root/'summary.json').write_text(json.dumps(dict(metadata=metadata,boards=rows),indent=2,ensure_ascii=False))
    (root/'README.md').write_text('\n'.join(lines)+'\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixtures',type=Path,default=PROJECT/'tests/fixtures/boards')
    parser.add_argument('--boards',nargs='+',choices=ALL,default=None)
    parser.add_argument('--nine',action='store_true',help='Include OpenFC, Zest and Marble Mini')
    parser.add_argument('--jobs',type=int,choices=range(1,7),default=2)
    parser.add_argument('--margin',action='store_true',help='Trellis 0.16 mm gap, Sensor Hub 0.55 mm vias')
    parser.add_argument('--quick',action='store_true',help='Limit only Micro 8088 to three passes')
    parser.add_argument('--compare',type=Path,help='Previous summary.json')
    parser.add_argument('--check',action='store_true',help='Only verify fixtures')
    args = parser.parse_args()
    source = args.fixtures.resolve()
    seeds=ALL if args.nine or set(args.boards or [])&EXTRA.keys() else SEEDS
    names = list(dict.fromkeys(args.boards or seeds))
    verify(source,names)
    if args.check:
        print('Verified:',*names)
        return 0
    mode = 'quick' if args.quick else 'full'
    if args.margin:
        mode += '+margin'
    git = subprocess.run(['git','rev-parse','--short','HEAD'],cwd=PROJECT,capture_output=True,text=True)
    meta = dict(mode=mode,kicad=subprocess.check_output(['kicad-cli','version'],text=True).strip(),
                revision=git.stdout.strip() or 'local', seeds=seeds,jobs=args.jobs,
                inputs=hashlib.sha256((HERE/'inputs.sha256').read_bytes()).hexdigest())
    if seeds is ALL:
        meta['inputs']=hashlib.sha256((HERE/'inputs.sha256').read_bytes()+(HERE/'multilayer.sha256').read_bytes()).hexdigest()
    sources = sorted(p for base in ('src','native','tests/regression')
                     for p in (PROJECT/base).rglob('*') if p.suffix in ('.py','.cpp','.h'))
    meta['source_sha256'] = hashlib.sha256(b''.join(
        str(p.relative_to(PROJECT)).encode()+b'\0'+hashlib.sha256(p.read_bytes()).digest()
        for p in sources)).hexdigest()
    previous = {}
    if args.compare:
        prior = json.loads(args.compare.read_text())
        if any(meta[k]!=prior['metadata'][k] for k in ('mode','kicad','inputs','seeds')):
            parser.error('Incompatible previous run')
        previous = prior['boards']
        if set(names)-previous.keys():
            parser.error('Previous run lacks requested boards')
    root = run_workspace.results()/'regression'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    destination = root
    root = run_workspace.start(destination)
    print(root,flush=True)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = dict(zip(names,pool.map(lambda n: case(source,root,n,args.quick,args.margin),names)))
    report(root,rows,meta,previous)
    verify(source,names)
    run_workspace.publish(root,destination,regression=True)
    print(destination/'README.md')
    return int(any(failed(row,previous.get(name)) for name,row in rows.items()))


if __name__=='__main__':
    sys.exit(main())
