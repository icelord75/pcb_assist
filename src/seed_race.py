"""Run independent router processes on one prepared layout. KiCad stays on the main thread."""
from collections import defaultdict
import desktop_runtime
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import run_state
import sys
import time

HOME=Path(__file__).resolve().parent
GOALS=('balanced','vias','length','bends')


def parse_seeds(text):
    names=re.split(r'[,;\s]+',text.strip(' ,;\t\n'))
    if not all(s.isascii() and s.isdecimal() and int(s)<=2147483647 for s in names):
        raise ValueError('seed: 0 … 2147483647')
    values=list(dict.fromkeys(map(int,names)))
    if not 2<=len(values)<=64:
        raise ValueError('2 … 64 seed')
    return values


def available():
    if desktop_runtime.WINDOWS:
        import ctypes
        status=(ctypes.c_uint64*8)()
        status[0]=ctypes.sizeof(status)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            raise ctypes.WinError()
        return status[2]
    mem=Path('/proc/meminfo').read_text()
    amount=int(re.search(r'MemAvailable:\s+(\d+)',mem)[1])*1024
    cg=Path('/sys/fs/cgroup')
    try:
        amount=min(amount,int((cg/'memory.max').read_text())-int((cg/'memory.current').read_text()))
    except (OSError,ValueError):
        pass
    return amount


def workers(requested,count,bounds,layers,cpus=None,memory=None):
    if type(requested)!=int or not 0<=requested<=64:
        raise ValueError('Invalid worker count')
    if cpus is None:
        cpus=desktop_runtime.cpu_count()
    if memory is None:
        memory=available()
    # Upper bound on grid arrays including halo, search headroom and per-process tooling.
    ticks=math.prod(math.ceil(mm*20)+128 for mm in bounds[2:])
    budget=(768<<20)+ticks*(144 if layers==2 else 212 if layers==4 else 52*(layers+1))*3
    slots=int(memory*.75)//budget
    if not slots:
        raise ValueError('Not enough memory for seed race')
    return min(requested or 4,count,cpus,slots)


def corners(traces):
    """Count non-collinear degree-two track junctions per layer and net."""
    ends=defaultdict(list)
    for net,layer,x,y,u,v,_ in traces:
        dx,dy=round((x-u)*1e6),round((y-v)*1e6)
        for pt in ((x,y),(u,v)):
            ends[net,layer,pt].append((dx,dy))
    return sum(len(e)==2 and e[0][0]*e[1][1]!=e[0][1]*e[1][0] for e in ends.values())


def reject(row,limit):
    reasons=[key for key in ('errors','opens','parity','issues') if row[key]]
    if row['parity'] is None:
        reasons.append('no_schematic')
    if limit is not None and row['vias']>limit:
        reasons.append('via_limit')
    return reasons


def choose(rows,goal):
    valid=[r for r in rows if r['state']=='ok']
    if not valid:
        return None
    if goal not in GOALS:
        raise ValueError(goal)
    metrics=GOALS[1:]
    means={k:sum(r[k] for r in valid)/len(valid) or 1 for k in metrics}
    for r in valid:
        r['score']=sum(r[k]/means[k] for k in metrics)/3
    # A shorter board is no reason to lose a wide gap, or the single side when another seed got along with it.
    return min(valid,key=lambda r:(r.get('gaps',0),r.get('both_sides',False),r['score'] if goal=='balanced' else r[goal],
                                    r['score'],r.get('warnings',0)))


def read(path):
    return json.loads(path.read_text())


def progress(folder):
    log=folder/'route/passes.log'
    if log.is_file():
        with log.open('rb') as stream:
            stream.seek(max(0,os.fstat(stream.fileno()).st_size-4096))
            for line in reversed(stream.read().splitlines()):
                fields=line.split()
                if len(fields)>=3 and all(v.isdigit() for v in fields[:3]):
                    return dict(step=int(fields[0])+1,conflicts=int(fields[1]))
    return {}


def reject_for_repair(data,limit):
    return (data['issues'] or data['drc']['opens'] or data['drc']['parity']!=0
            or (limit is not None and len(data['vias'])>limit))


def repair_result(folder,base,data,profile,protected,limit,env,log=None):
    """Only publish the audited copy after the independent final DRC succeeds."""
    d=data['drc']
    if data['issues'] or d['opens'] or d['parity']!=0:
        raise ValueError('Detour requires connectivity, profile checks and schematic parity')
    count=len(data['vias'])
    if limit is None:
        limit=count+1
    if count>limit:
        raise ValueError(f'Detour: {count} vias exceed via limit {limit}')
    out=folder/'detour'
    scratch=folder/'detour-tmp'
    scratch.mkdir()
    child=dict(env,PCB_ASSIST_EVENTS='0',TMPDIR=str(scratch),TMP=str(scratch),TEMP=str(scratch))
    child.pop('PCB_ASSIST_FRAME',None)
    cmd=[sys.executable,'-B','-u',HOME/'detour.py',folder/'optimized'/'report'/base.name,out,
         '--base',base,'--grid2',folder/'route'/'grid2.json','--profile',profile,
         '--frozen',protected,'--via-limit',str(limit)]
    rc=subprocess.run(cmd,cwd=folder,env=child,stdout=log,
                      stderr=subprocess.STDOUT if log else None).returncode
    report=out/'report'
    if rc or not (report/'metrics.json').is_file():
        raise RuntimeError('Detour failed verification. See detour/attempts.json or log')
    record=read(out/'attempts.json')
    final=read(report/'metrics.json')['active']
    if (not record.get('selected') or not record.get('after') or not (report/base.name).is_file()
            or not (report/'contacts.json').is_file() or final['issues'] or final['drc']['opens']
            or final['drc']['parity']!=0 or len(final['vias'])>min(limit,count+1)):
        raise RuntimeError('Incomplete detour audit')
    return report,final


def trial(folder,script,args,seed,optimize,env,protected,detour=False,limit=None):
    """No pcbnew calls here. Each child inherits the GUI worker's stop group."""
    started=time.monotonic()
    stage=folder/'stage'
    route=folder/'route'
    source=Path(args[0])
    shutil.copytree(source.parent,stage,symlinks=True)
    cmd=[stage/source.name,route,'--seed',str(seed),*args[4:]]
    # Separate scratch space for compiler, KiCad and descendants. Keep the user's
    # library configuration, otherwise the footprint audit yields false warnings.
    scratch=folder/'tmp'
    scratch.mkdir()
    child=dict(env,TMPDIR=str(scratch),TMP=str(scratch),TEMP=str(scratch),
               PCB_ASSIST_EVENTS='0',PCB_ASSIST_FRAME=str(folder/'live.paths'))
    with (folder/'run.log').open('x') as log:
        def run(tool,params,report):
            rc=subprocess.run([sys.executable,'-B','-u',HOME/tool,*params],
                              cwd=folder,env=child,stdout=log,stderr=subprocess.STDOUT).returncode
            if rc==run_state.PAUSED:
                raise run_state.Paused()
            if rc not in (0,2) or not (report/'metrics.json').is_file():
                with (folder/'run.log').open('rb') as stream:
                    stream.seek(max(0,os.fstat(stream.fileno()).st_size-4096))
                    last=stream.read().decode(errors='replace').strip().splitlines()
                reason=last[-1][:240] if last else ''
                raise RuntimeError(f'{tool} exit {rc} · {reason}')
            return read(report/'metrics.json')['active']

        report=route/'report'
        data=run(script,cmd,report)
        d=data['drc']
        if optimize and not (data['issues'] or d['opens'] or d['parity'] or
                             (script=='grid.py' and d['errors'])):
            out=folder/'optimized'
            params=[route/source.name,out,'--profile',folder.parent.parent/'profile.json',
                    '--frozen',protected]
            if script=='grid2.py':
                params+=['--grid2',route/'grid2.json']
            elif (route/'layer-map.json').exists():
                params+=['--grid',route/'grid.json']
            report=out/'report'
            data=run('optimize.py',params,report)
        if detour and not reject_for_repair(data,limit):
            report,data=repair_result(folder,stage/source.name,data,folder.parent.parent/'profile.json',
                                      protected,limit,child,log)
        grid=route/'grid2.json'
        if script=='grid2.py' and '--keep-width' in args and read(grid).get('class_widths'):
            from class_widths import finish
            wider=finish(report/source.name,folder/'widths',grid,folder.parent.parent/'profile.json',protected,child,log,
                         routed=route/source.name)
            if wider:
                report,data=wider,read(wider/'metrics.json')['active']
    return report,data,round(time.monotonic()-started,2)


def compete(root,spec,pcb,script,args,cfg,env,event,limit,previous=None):
    from gui_worker import keep_answers,load,verify_manual
    from assist import changed, view
    from route_note import one_side
    from reroute4 import locked_signature, verify_locks
    from freeze import capture,verify
    options=spec['race']
    seeds=parse_seeds(options['seeds'])
    goal=options['goal']
    if goal not in GOALS:
        raise ValueError('Invalid race goal')
    board=load(pcb)
    initial=view(board,{})
    locks=locked_signature(board)
    layers=spec['layers']
    frozen=(read(pcb.parent/'critical.json') if layers in (4,6,8) else capture(board,[]))
    protected=root/'race-frozen.json'
    protected.write_text(json.dumps(frozen))
    slots=workers(options['workers'],len(seeds),initial['bounds'],layers)
    rows=[dict(seed=s,state='queued') for s in seeds]
    summary=dict(goal=goal,workers=slots,rows=rows,winner=None,limit=limit,
                 via_limit=cfg.get('via_limit'),finished=False)
    trials=root/'trials'
    trials.mkdir()
    pending={}
    cached={}
    if previous:
        cached={r['seed']:r for r in read(previous/'race.json')['rows']}
        for row in rows:
            old=cached[row['seed']]
            if old['state'] in ('ok','review','failed'):
                row.update(old)
                key=str(row['seed'])
                shutil.copytree(previous/'trials'/key,trials/key,symlinks=True)
    todo=iter(r for r in rows if r['state']=='queued')
    def pausing():
        return bool(env.get('PCB_PAUSE') and Path(env['PCB_PAUSE']).is_file())

    def publish():
        tmp=root/'race.tmp'
        tmp.write_text(json.dumps(summary,ensure_ascii=False,indent=2))
        tmp.replace(root/'race.json')
        event('race',summary=summary)

    def launch():
        if pausing():
            return
        row=next(todo,None)
        if row:
            folder=trials/str(row['seed'])
            folder.mkdir()
            row.update(state='routing')
            child=env.copy()
            if cached.get(row['seed'],{}).get('state')=='paused':
                child['PCB_PREVIOUS']=str(previous/'trials'/folder.name/'route')
            job=pool.submit(trial,folder,script,args,row['seed'],spec.get('optimize'),child,protected,
                            spec.get('detour'),cfg.get('via_limit'))
            pending[job]=(row,folder)

    with ThreadPoolExecutor(max_workers=slots) as pool:
        for _ in range(slots):
            launch()
        publish()
        while pending:
            done,_=wait(pending,timeout=1,return_when=FIRST_COMPLETED)
            for future in done:
                row,folder=pending.pop(future)
                row.update(progress(folder))
                try:
                    report,data,seconds=future.result()
                    result=report/pcb.name
                    saved=load(result)
                    verify(saved,frozen)
                    verify_locks(saved,locks)
                    verify_manual(saved,cfg,spec.get('edits',{}))
                    if changed(initial,view(saved,{}),'parts'):
                        raise ValueError('Footprint or pad changed')
                    keep_answers(result,cfg)
                    row.update(data['drc'],length=data['length'],vias=len(data['vias']),
                               bends=corners(data['traces']),seconds=seconds,issues=data['issues'],gaps=len(data.get('gaps',())),both_sides=bool(one_side(data)),
                               folder=str(report.relative_to(root)),pcb=str(result.relative_to(root)))
                    if (folder/'detour/report/contacts.json').is_file():
                        row['detour']=read(folder/'detour/attempts.json')['selected']
                        row['windows']=len(read(folder/'detour/report/contacts.json'))
                    problems=reject(row,cfg.get('via_limit'))
                    row.update(state='review' if problems else 'ok',reasons=problems)
                except run_state.Paused:
                    row.update(state='paused')
                except Exception as exc:
                    row.update(state='failed',error=str(exc))
                    print(f"Seed {row['seed']}: {exc} · {folder}/run.log",flush=True)
                launch()
            for row,folder in pending.values():
                row.update(progress(folder))
                if (folder/'detour').exists():
                    row.update(state='detour')
                elif (folder/'optimized').exists():
                    row.update(state='optimizing')
                elif (folder/'route/paths').exists():
                    row.update(state='audit')
                elif row['state']=='audit':  # the next width try has moved the files of this one away
                    row.update(state='routing')
                    if not progress(folder):
                        for key in ('step','conflicts'):
                            row.pop(key,None)
            publish()
    if any(row['state'] in ('paused','queued') for row in rows):
        raise run_state.Paused()
    summary['finished']=True
    best=choose(rows,goal)
    if best:
        summary['winner']=best['seed']
        (root/'route-seed.json').write_text(json.dumps(dict(seed=best['seed'],attempt=rows.index(best)+1)))
    publish()
    if best:
        event('done',folder=best['folder'],pcb=best['pcb'])
    else:
        print('No qualifying result. See race.json',flush=True)
