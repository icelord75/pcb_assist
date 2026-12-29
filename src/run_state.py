"""Immutable pause points. A continuation always has its own working directory."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

PAUSED=75
FILES=('profile','grid','critical','routing')


class Paused(Exception):
    pass


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def read(path):
    return json.loads(path.read_text())


def publish(path,data):
    tmp=path.with_suffix('.tmp')
    with tmp.open('x') as f:
        json.dump(data,f,ensure_ascii=False,indent=2)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def fingerprint(folder):
    if not folder.is_dir() or folder.is_symlink():
        raise ValueError("Missing or linked run directory")
    hashes={}
    for p in folder.rglob('*'):
        if p.is_symlink():
            raise ValueError('Linked files cannot be checkpointed')
        if p.is_file() and p.suffix!='.kicad_prl':
            hashes[str(p.relative_to(folder))]=digest(p)
    return hashes


class Mismatch(ValueError):
    """The paused run belongs to another program, board or settings."""


class GivenUp(subprocess.SubprocessError):
    """The watch over a running router has stopped it. The argument says why."""


def watched(command,limit,verdict,**options):
    end=time.monotonic()+limit
    with subprocess.Popen(command,**options) as process:
        try:
            while True:
                left=end-time.monotonic()
                if left<=0:
                    raise subprocess.TimeoutExpired(command,limit)
                try:
                    return subprocess.CompletedProcess(command,process.wait(min(left,1)))
                except subprocess.TimeoutExpired:
                    why=verdict()
                    if why:
                        raise GivenUp(why) from None
        except BaseException:
            process.kill()
            raise


def engine(command,out,limit=7200,watch=None,**extra):
    env=dict(os.environ,PCB_LIMIT=str(limit),**extra)
    if end:=env.pop('PCB_END',None):  # when place_compare.py stops the whole run
        env['PCB_LIMIT']=str(max(1,min(limit,float(end)-time.monotonic())))
    state=out/'state.dat'
    for k in ('PCB_LOAD','PCB_SAVE'):
        env.pop(k,None)
    binding=dict(binary=digest(Path(command[0])),args=command[2:],board=digest(out/'input'))
    old=env.pop('PCB_PREVIOUS',None)
    if old:
        prev=Path(old)
        if read(prev/'state.json')!=dict(binding,sha=digest(prev/'state.dat')):
            raise Mismatch('Routing checkpoint does not match engine, inputs or settings')
        env['PCB_LOAD']=str(prev/'state.dat')
        shutil.copyfile(prev/'passes.log',out/'passes.log')
    if env.get('PCB_PAUSE'):
        env['PCB_SAVE']=str(state)
    with (out/'input').open() as data, (out/'passes.log').open('a' if old else 'x') as log:
        if watch:
            result=watched(command,limit,watch(out/'passes.log',limit),stdin=data,stderr=log,env=env)
        else:
            result=subprocess.run(command,stdin=data,stderr=log,timeout=limit,env=env)
    if result.returncode==PAUSED:
        publish(out/'state.json',dict(binding,sha=digest(state)))
        raise SystemExit(PAUSED)
    return result


def prepare(root,spec):
    """Freeze the original inputs before any optional edits or zone work."""
    from assist import snapshot
    previous=None
    if (root/'continue.json').is_file():
        previous=Path(read(root/'continue.json')['from'])
        verify(previous)
        if read(previous/'job.json')!=spec:
            raise ValueError('Changed job')
    # In-memory profile/grid values supersede any stale external filenames.
    keys=[k for k in FILES if not ('settings' in spec and k in ('profile','grid'))]
    dst=root/'source'
    if previous:
        shutil.copytree(previous/'source',dst)
    else:
        dst.mkdir()
        snapshot(Path(spec['board']),dst)
        for key in keys:
            if spec.get(key):
                shutil.copyfile(spec[key],dst/(key+'.json'))
    spec['board']=str(dst/Path(spec['board']).name)
    for key in keys:
        if spec.get(key):
            spec[key]=str(dst/(key+'.json'))
    return previous


def manifest(root):
    items={'job':digest(root/'job.json'),'source':fingerprint(root/'source'),
           'round':read(root/'round.json')}
    if (root/'placement-state').exists():
        items['placement']=fingerprint(root/'placement-state')
    if (root/'race.json').is_file():
        race=read(root/'race.json')
        items['race']=race
        for row in race['rows']:
            if row['state'] in ('ok','review','paused','failed'):
                key=str(int(row['seed']))
                items[key]=fingerprint(root/'trials'/key)
    else:
        items['route']=fingerprint(root/'route')
    return items


def verify(root):
    if read(root/'paused.json')!=manifest(root):
        raise ValueError('Changed or damaged pause point')


def suspend(root,base,iteration,seed):
    if read(root/'job.json')['place']:
        shutil.copytree(base.parent,root/'placement-state',symlinks=True)
    publish(root/'round.json',dict(iteration=iteration,seed=seed))
    publish(root/'paused.json',manifest(root))
    raise SystemExit(PAUSED)
