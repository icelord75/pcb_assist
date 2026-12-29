"""Compare local placement moves with the original layout using native negotiated routing."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

import drc_key
import placement_ml
from route_policy import latest_faults, prune
import placement_moves as profiles
import placement_context
import desktop_runtime
import grid
import grid2
import sides
from board_outline import Outline, owns_edges
from board_rules import resolve, keep_legacy_rules
from place import envelope, box, k, overlap, validate_part, xy
from placement_race import bus, family
from project_paths import NATIVE
from seed_race import corners


def dump(path, obj):
    with path.open('x', encoding='utf8') as stream:
        json.dump(obj, stream, ensure_ascii=False, indent=2)


def acceptable(base, test, new_errors, new_parity):
    def quality(m):
        return m['vias'], m['mm'], m['bends']
    return (not test['opens'] and not new_errors and not new_parity
            and test['errors'] <= base['errors'] and test['parity'] == base['parity']
            and (bool(base['opens']) or (test['mm'] <= base['mm']*1.02 and quality(test) < quality(base))))


def configuration(board, src):
    count=board.GetCopperLayerCount()
    if count not in (2,4):
        raise ValueError('Requires two layers or four with outer signals only')
    cfg={}
    if count==2:
        path=src.with_name('grid2.json')
        cfg=grid2.settings(json.loads(path.read_text()) if path.exists() else {})
        if cfg['contact_refs'] or cfg['offsets']:
            raise ValueError('Contact windows and offset anchors require dedicated profiles')
        cfg=sides.settle(board,cfg)
    else:
        cfg.update({key:[] for key in 'power digital sensitive pair partial mounts connected start'.split()})
        cfg['signal_layers']=['F.Cu','B.Cu']
        if any(t.GetClass()!='PCB_VIA' and t.GetLayer() not in (k.F_Cu,k.B_Cu)
               for t in board.GetTracks()):
            raise ValueError('Internal signals cannot be replaced by planes')
    cfg.update(resolve(board,cfg,count))
    return cfg


def export(board,cfg):
    stream=io.StringIO()
    (grid2 if board.GetCopperLayerCount()==2 else grid).export(board,cfg,stream)
    return stream.getvalue()


def route(binary, board, cfg, dest, seed, seconds, trial=False, *, passes=3, branch=False, smooth=False):
    if board.GetCopperLayerCount()!=2 and (branch or smooth or passes!=3):
        raise ValueError('Grid2 options require two layers')
    dest.mkdir()
    data=export(board,cfg)
    (dest/'input').write_text(data)
    dump(dest/'rules.json',cfg)
    args=[binary,'--trial' if trial else dest/'paths',str(seed)]
    if board.GetCopperLayerCount()==2:
        args += [str(round(cfg['width_mm']*1000)),*[str(cfg[x]) for x in
                ('gap_mm','via_mm','drill_mm','edge_mm')],str(min(cfg['passes'],passes) if trial else cfg['passes'])]
        if branch:args.append('--branch')
        if smooth and not trial:args.append('--smooth')
    start=time.monotonic()
    log=dest/'passes.log'
    with log.open('x') as err:
        try:
            env={key:value for key,value in os.environ.items() if not key.startswith('PCB_ASSIST_') and key not in ('PCB_LOAD','PCB_SAVE','PCB_PAUSE')}
            env['PCB_ASSIST_DIAG']='1'
            code=subprocess.run(args,input=data,text=True,stderr=err,timeout=seconds,env=env).returncode
        except subprocess.TimeoutExpired:
            code='timeout'
    lines=log.read_text(errors='replace').splitlines()
    if code!=0 and (dest/'paths').exists():
        (dest/'paths').rename(dest/'paths.partial')
    budget=min(passes,cfg.get('passes',3)) if trial else cfg.get('passes')
    passes=[list(map(int,line.split()[:3])) for line in lines if re.match(r'^\d+ \d+ \d+\b',line)]
    result=dict(code=code,seconds=round(time.monotonic()-start,2),passes=len(passes),
                conflicts=passes[-1][1] if passes else None,log=lines[-1:] if code else [])
    if (smooth and not trial and code=='timeout' and result['conflicts']==0
            and (dest/'paths.raw').is_file()):
        (dest/'paths.raw').rename(dest/'paths')
        result.update(code=0,recovered='timeout')
        code=0
    if code==0 and not trial:
        with (dest/'paths').open() as paths:
            if board.GetCopperLayerCount()==2:
                grid2.apply(board,cfg,paths)
            else:
                grid.apply(board,cfg['origin'],paths,cfg)
    result.update(budget=budget,branch=branch,smooth=smooth and not trial,
                  local_repairs=sum(line.startswith('@branch ') for line in lines),
                  last_conflicts=latest_faults(lines))
    dump(dest/'engine.json',result)
    return result


def bare(src):
    b=k.LoadBoard(str(src))
    configuration(b,src)
    if any(t.IsLocked() for t in b.GetTracks()):
        raise ValueError('Locked copper: full reroute refused')
    for t in list(b.GetTracks()):
        b.Delete(t)
    for z in b.Zones():
        z.UnFill()
    return b


def plane_connections(board,cfg,dest):
    """Only omit plated nets already joined after a real refill of the bare board."""
    if board.GetCopperLayerCount()!=4:
        return
    dest.mkdir()
    pcb=dest/'bare.kicad_pcb'
    original=Path(board.GetFileName())
    for ext in (".kicad_pro",".kicad_dru"):
        if original.with_suffix(ext).is_file():
            shutil.copy2(original.with_suffix(ext),pcb.with_suffix(ext))
    if original.is_file():keep_legacy_rules(original,pcb)
    k.SaveBoard(str(pcb),board,True)
    report=dest/'connectivity.json'
    subprocess.run(['kicad-cli','pcb','drc','--refill-zones','--format','json','-o',report,pcb],check=True,timeout=180)
    opened={i['uuid'] for row in json.loads(report.read_text())['unconnected_items']
            for i in row['items']}
    for z in board.Zones():
        if z.GetIsRuleArea() or not any(z.IsOnLayer(l) for l in (k.In1_Cu,k.In2_Cu)):
            continue
        pins=[p for p in board.GetPads() if p.GetNetname()==z.GetNetname()]
        if len(pins)>1 and all(p.GetAttribute()==k.PAD_ATTRIB_PTH and p.m_Uuid.AsString() not in opened
                               for p in pins):
            # A name that also belongs to another net would leave that pad without a track.
            name=lambda p:p.GetParentFootprint().GetReference()+'.'+p.GetNumber()
            others={name(p) for p in board.GetPads() if p.GetNetname() not in ('',z.GetNetname())}
            cfg['connected'].extend(n for n in map(name,pins) if n not in others)


def pose(fp):
    return [*xy(fp),fp.GetOrientationDegrees()]


def position(fp,x,y,angle):
    # FromMM truncates some binary floats just below an integer nanometre.
    fp.SetOrientationDegrees(angle)
    fp.SetPosition(k.VECTOR2I(round(x*1_000_000),round(y*1_000_000)))


@contextmanager
def moved(fp,target,unlock):
    locked=fp.IsLocked()
    if locked and not unlock:
        raise ValueError('Locked component')
    original=k.VECTOR2I(fp.GetPosition())
    orientation=fp.GetOrientation()
    try:
        fp.SetLocked(False)
        position(fp,*target)
        yield
    finally:
        fp.SetOrientation(orientation)
        fp.SetPosition(original)
        fp.SetLocked(locked)


def crosses(first,second):
    def side(a,b,p):
        return (b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0])
    a,b=first
    c,d=second
    return side(a,b,c)*side(a,b,d)<0 and side(c,d,a)*side(c,d,b)<0


def dip(fp):
    try:
        validate_part(fp,True)
    except ValueError:
        return False
    return (family(fp)=='DIP' and not owns_edges(fp) and not fp.GetParentGroup()
            and not list(fp.Zones()) and not any(p.IsLocked() and not fp.IsLocked() for p in fp.Pads())
            and not re.search('connector|switch|header|socket|jumper|select',fp.GetValue(),re.I))


def eligible(fp,profile):
    if profile not in profiles.PROFILES:raise ValueError('Unknown placement profile')
    return bool(profiles.package(fp)) if profile=='smd' else dip(fp)


def centre(fp):
    x,y,u,v=envelope(fp)
    return ((x+u)/2,(y+v)/2)


def targets(fp,others,step,expanded=False):
    x,y,a=pose(fp)
    cx,cy=centre(fp)
    if expanded:
        for n in (1,2):
            for dx in (-1,0,1):
                for dy in (-1,0,1):
                    if dx or dy:yield [round(x+n*dx*step,6),round(y+n*dy*step,6),a]
        for turn in (90,180,270):
            with moved(fp,[x,y,a+turn],True):
                u,v=centre(fp)
            yield [round(x+cx-u,6),round(y+cy-v,6),(a+turn)%360]
        return
    # Keep the dominant row, including when the footprint origin is pin 1.
    counts=[sum(abs(c[i]-p)<.05 for c in others) for i,p in enumerate((cx,cy))]
    for axis in range(2):
        if counts[axis]>counts[1-axis]:
            continue
        for n in (-2,-1,1,2):
            yield [round(x+step*n*(axis==0),6),round(y+step*n*(axis==1),6),a]
    with moved(fp,[x,y,a+180],True):
        u,v=centre(fp)
    yield [round(x+cx-u,6),round(y+cy-v,6),(a+180)%360]


def estimate(fp,external,weights):
    # Nearest external pin per signal. Count intersecting projections within a bus.
    paths=defaultdict(list)
    length=weighted=0
    count=0
    for p in fp.Pads():
        net=p.GetNetname()
        if not external.get(net):
            continue
        start=tuple(xy(p))
        end=min(external[net],key=lambda q:math.dist(start,q))
        distance=math.dist(start,end)
        length+=distance
        weighted+=distance*weights.get(net,1)
        group=bus(net)
        if group:
            line=(start,end)
            count+=sum(crosses(line,other) for other in paths[group])
            paths[group].append(line)
    return dict(score=round(weighted+5*count,4),span=round(length,4),crossings=count)


def shortlist(board,allowed,unlock,step,congestion=None,profile='dip'):
    if profile not in profiles.PROFILES or not 0<step<=5 or (profile=='smd' and unlock):
        raise ValueError('Invalid profile, step or SMD unlock')
    outline=Outline(board).require()
    fps=list(board.GetFootprints())
    byref=Counter(f.GetReference() for f in fps)
    parts={f.GetReference():f for f in fps if eligible(f,profile) and byref[f.GetReference()]==1
           and (not f.IsLocked() or f.GetReference() in unlock)}
    if allowed-parts.keys() or unlock-allowed:
        raise ValueError('Not an eligible component: '+str((allowed-parts.keys())|(unlock-allowed)))
    bodies=[(f.GetReference(),envelope(f)) for f in fps]
    zones=[box(z) for z in list(board.Zones())+[z for f in fps for z in f.Zones()]
           if z.GetIsRuleArea()]
    centres={r:centre(f) for r,f in parts.items()}
    pads=defaultdict(list)
    for p in board.GetPads():
        if p.GetNetname() and p.GetNetname() not in ('GND','VCC','VDD','VSS') and not p.GetNetname().startswith(('+','-')):
            pads[p.GetNetname()].append((p.GetParentFootprint().GetReference(),tuple(xy(p))))
    vias=Counter(t.GetNetname() for t in board.GetTracks() if t.GetClass()=='PCB_VIA')
    weights={n:1+min(vias[n],12)*.12+min((congestion or {}).get(n,0),10)*.25 for n in pads}
    moves=[]
    for ref in sorted(allowed):
        fp=parts[ref]
        external={n:[p for r,p in points if r!=ref] for n,points in pads.items()}
        before=estimate(fp,external,weights)
        old=pose(fp)
        for target in targets(fp,[c for r,c in centres.items() if r!=ref],step,profile!="dip"):
            with moved(fp,target,ref in unlock):
                shape=envelope(fp)
                if not outline.fits(shape,.2) or any(overlap(shape,b,.1) for r,b in bodies if r!=ref):
                    continue
                if any(overlap(shape,z,.1) for z in zones):
                    continue
                after=estimate(fp,external,weights)
                moves.append(dict(ref=ref,start=old,target=target,unlock=ref in unlock,
                                  before=before,after=after,gain=round(before['score']-after['score'],4)))
    if profile!='dip':
        for m in moves:
            m.update(profile=profile,step=step,package=profiles.package(parts[m['ref']]) if profile=='smd' else 'DIP')
    return sorted(moves,key=lambda move:-move['gain'])


def prepare(src,move,dest,profile='dip'):
    b=bare(src)
    original=geometry(b)
    cfg=configuration(b,src)
    if move:
        fp=b.FindFootprintByReference(move['ref'])
        if (not fp or move.get('profile','dip')!=profile or not eligible(fp,profile)
                or pose(fp)!=move['start'] or fp.IsLocked()!=move['unlock']):
            raise ValueError('Source component or profile changed')
        if profile!='dip':
            candidates=shortlist(b,{move['ref']},{move['ref']} if move['unlock'] else set(),move['step'],profile=profile)
            if not any(m['target']==move['target'] and m['package']==move['package'] for m in candidates):
                raise ValueError('Unverified placement target')
        fp.SetLocked(False)
        position(fp,*move['target'])
    verify_move(original,b,move)
    plane_connections(b,cfg,dest)
    return b,cfg


def search(src,out,allowed,unlock,binary,seed,seconds,step,limit,feedback=None,
           model=None,ml_python=sys.executable,keep_first=False,profile='dip',*,staged=False,branch=False,smooth=False,drc_model=None,drc_shortlist=False):
    out.mkdir()
    board=k.LoadBoard(str(src))
    opts={} if profile=='dip' else dict(profile=profile)
    moves=shortlist(board,allowed,unlock,step,None if model or drc_model else feedback,**opts)
    moves=placement_context.enrich(board,moves)
    ordered=placement_ml.rank(moves,model,ml_python,keep_first)
    if model:
        method='gain' if ordered is moves else ('hybrid' if keep_first or Path(model).is_dir() else 'catboost')
        dump(out/'ranking.json',dict(method=method,
                                     model=Path(model).name))
    if drc_model and drc_shortlist and ordered:
        from ml10 import live
        probabilities=live(drc_model,0,[placement_ml.features(m) for m in ordered],ml_python)
        ordered=[ordered[i] for i in sorted(range(len(ordered)),key=lambda i:-probabilities[i])]
        dump(out/'ranking.json',dict(method='drc',scores=sorted(probabilities,reverse=True)))
    moves=ordered
    dump(out/'moves.json',moves)
    active=list(range(min(limit,len(moves))))
    stages=(3,10,30) if staged else (3,)
    history=[]
    for budget in stages:
        ranked=[]
        inputs={}
        for i in active:
            move=moves[i]
            name=f'trial-{i}' if budget==3 else f'stage-{budget}-{i}'
            b,cfg=prepare(src,move,out/('planes-'+name),**opts)
            row=route(binary,b,cfg,out/name,seed,seconds,True,passes=budget,branch=branch)
            if budget!=3 and (out/name/'input').read_bytes()!=(out/f'trial-{i}'/'input').read_bytes():
                raise ValueError('Trial changed between stages')
            if row['code'] in (0,1) and row['conflicts'] is not None:
                if drc_model and drc_shortlist!="only":
                    from ml10 import signals
                    with (out/name/'passes.log').open(errors='replace') as stream:
                        prefix=signals(stream,budget)
                    if prefix is None:raise ValueError('Incomplete DRC trial prefix')
                    inputs[i]=dict(placement_ml.features(move),**prefix)
                ranked.append((row['conflicts'],-move['gain'],i))
            del b
        probabilities={}
        if inputs:
            from ml10 import live
            probabilities=dict(zip(inputs,live(drc_model,budget,list(inputs.values()),ml_python),strict=True))
            ranked=[(-probabilities[i],neg_gain,i) for _,neg_gain,i in ranked]
        survivors=prune(ranked,1 if budget==stages[-1] else (len(ranked)+1)//2)
        history.append(dict(budget=budget,attempts=active,survivors=survivors))
        if probabilities:history[-1]['drc_probabilities']=probabilities
        active=survivors
        if len(active)<2:break
    dump(out/'stages.json',history)
    if not active:return None
    winner=active[0]
    move=moves[winner]
    dump(out/'chosen.json',dict(move=move,trial=winner))
    b,cfg=prepare(src,move,out/'planes-best',**opts)
    result=route(binary,b,cfg,out/'candidate',seed,seconds,branch=branch,smooth=smooth)
    if (out/'candidate/input').read_bytes()!=(out/f'trial-{winner}/input').read_bytes():
        raise ValueError('Trial and full input differ')
    return result


def geometry(b):
    return sorted((fp.GetReference(),tuple(pose(fp)),fp.GetLayer(),fp.IsLocked(),
                   sorted((p.GetNumber(),p.GetNetname(),tuple(p.GetPosition()),tuple(p.GetDrillSize()))
                          for p in fp.Pads())) for fp in b.GetFootprints())


def verify_move(original,board,move):
    saved=geometry(board)
    if not move:
        if saved!=original:
            raise ValueError('Unexpected placement change')
        return
    ref=move['ref']
    def split(rows):
        others=[row for row in rows if row[0]!=ref]
        item,=[row for row in rows if row[0]==ref]
        return others,item
    fixed,old=split(original)
    current,new=split(saved)
    def pins(item):
        return sorted((n,net,drill) for n,net,_,drill in item[4])
    if (fixed!=current or new[3] or old[2]!=new[2] or pins(old)!=pins(new)
            or tuple(move['target'][:2])!=new[1][:2]
            or (move['target'][2]-new[1][2])%360):
        raise ValueError('Unapproved change to position, side, pins or locks')


def metrics(b):
    traces=[]
    vias=Counter()
    for t in b.GetTracks():
        if t.GetClass()=='PCB_VIA':
            vias[t.GetNetname()]+=1
        else:
            traces.append((t.GetNetname(),t.GetLayer(),*k.ToMM(t.GetStart()),
                           *k.ToMM(t.GetEnd()),t.GetWidth()))
    widths=defaultdict(list)
    for net,*_,width in traces:widths[net].append(width)
    return dict(width_range={n:[min(w),max(w)] for n,w in widths.items()},vias=sum(vias.values()),via_nets=dict(vias),bends=corners(traces),
                mm=round(sum(t.GetLength() for t in b.GetTracks() if t.GetClass()!='PCB_VIA')/1e6,3))


def audit(pcb):
    target=pcb.parent/'audit.json'
    parity=pcb.with_suffix('.kicad_sch').is_file()
    cmd=['kicad-cli','pcb','drc','--all-track-errors','--severity-all','--refill-zones',
         '--format','json','-o',target]
    drc_key.run(cmd+(['--schematic-parity'] if parity else [])+[pcb],timeout=180)
    data=json.loads(target.read_text())
    errors=[v for v in data['violations'] if v['severity']=='error']
    result=metrics(k.LoadBoard(str(pcb)))
    result.update(errors=len(errors),opens=len(data['unconnected_items']),
                  warnings=sum(v['severity']=='warning' for v in data['violations']),
                  parity=len(data['schematic_parity']) if parity else None,
                  types=dict(Counter(v['type'] for v in errors)))
    dump(pcb.parent/'metrics.json',result)
    return result


def markers(path,layered=True):
    """Errors, parity and warnings. layered=False gives the key of reports counted before 24 December 2026."""
    return kinds(drc_key.load(path),layered)


def kinds(data,layered=True):
    def signature(v):
        return drc_key.key(v,layered)
    return (Counter(signature(v) for v in data['violations'] if v['severity']=='error'),
            Counter(signature(v) for v in data.get('schematic_parity',[])),
            Counter(signature(v) for v in data['violations'] if v['severity']=='warning'))


def materialize(src,folder,move=None,profile='dip'):
    raw=folder/'paths.raw'
    if not raw.exists() or not (folder/'paths').exists():
        return _materialize(src,folder,move,profile)
    baseline=folder/'unsmoothed'
    baseline.mkdir()
    for name in ['engine.json','input','rules.json']:shutil.copy2(folder/name,baseline/name)
    shutil.copy2(raw,baseline/'paths')
    before=_materialize(src,baseline,move,profile)
    try:
        after=_materialize(src,folder,move,profile)
        reports=[drc_key.load(d/'routed/audit.json') for d in (folder,baseline)]
        delta=drc_key.extra(*reports,lambda r:Counter((n,key) for n,rows in enumerate(kinds(r)) for key in rows.elements()))
        keep=(not delta and not after['opens'] and after['parity']==before['parity']
              and after['mm']<=before['mm'] and after['vias']<=before['vias']
              and (after['mm'],after['bends'])<(before['mm'],before['bends']))
        dump(folder/'smooth.json',dict(before=before,after=after,kept=keep))
    except (ValueError,RuntimeError,OSError,subprocess.SubprocessError) as exc:
        keep=False
        dump(folder/'smooth.json',dict(before=before,kept=False,error=str(exc)))
    if keep:return after
    for name in ['paths','routed']:
        if (folder/name).exists():(folder/name).rename(folder/(name+time.strftime('.bak-%Y%m%d-smooth')))
        (baseline/name).rename(folder/name)
    return before


def _materialize(src,folder,move=None,profile='dip'):
    """Reconstruct exactly the engine input before applying any saved output."""
    from assist import snapshot
    b,cfg=prepare(src,move,folder/'verify-planes',profile)
    if export(b,cfg)!=(folder/'input').read_text():
        raise ValueError('Board or rules differ from router input')
    paths=folder/'paths'
    dest=folder/('routed' if paths.is_file() else 'placement')
    dest.mkdir()
    pcb=snapshot(src,dest)
    pcb.rename(str(pcb)+time.strftime('.bak-%Y%m%d-input'))
    if paths.is_file():
        if json.loads((folder/'engine.json').read_text())['code']!=0:
            raise ValueError('Incomplete path file')
        with paths.open() as stream:
            if b.GetCopperLayerCount()==2:
                grid2.apply(b,cfg,stream)
            else:
                grid.apply(b,cfg['origin'],stream,cfg)
        k.ZONE_FILLER(b).Fill(b.Zones())
    k.SaveBoard(str(pcb),b,True)
    saved=k.LoadBoard(str(pcb))
    if geometry(saved)!=geometry(b):
        raise ValueError('Placement, pad or lock changed when saving')
    if paths.is_file():
        return audit(pcb)
    return None


def copper_risk(orig,test):
    # Via intent is not encoded reliably. Require review even for a possible reduction.
    if Counter(orig.get('via_nets',{}))-Counter(test.get('via_nets',{})):return True
    for net,limits in orig.get('width_range',{}).items():
        new=test.get('width_range',{}).get(net)
        if not new or new[0]<limits[0] or new[1]<limits[1]:return True
    return False


def decide(original,control,candidate):
    if not candidate:return 'incomplete'
    orig=read_json(original/'metrics.json')
    test=read_json(candidate/'metrics.json')
    base=read_json(control/'metrics.json') if control else None
    if not orig or not test:return 'incomplete'
    old=markers(original/'audit.json')
    before=markers(control/'audit.json') if base else old
    after=markers(candidate/'audit.json')
    added=[(a-b)|(a-c) for a,b,c in zip(after,before,old)]
    if test['opens'] or added[0] or added[1] or test['errors']>orig['errors']:return 'rejected'
    if base and not acceptable(base,test,*added[:2]):return 'rejected'
    if copper_risk(orig,test) or added[2] or test['parity']!=0 or test['errors'] or orig['parity'] is None:return 'diagnostic'
    if not acceptable(orig,test,*added[:2]):return 'control_only'
    return 'rescued' if not base or base['opens'] else 'improved'


def read_json(file):
    return json.loads(file.read_text(encoding='utf8')) if file.is_file() else None


def report(out,result,baseline='control'):
    from placement_report import render
    searchdir=out/'search'
    result['original']=read_json(out/'original/metrics.json')
    choice=read_json(searchdir/'chosen.json')
    result['move']=choice['move'] if choice else None
    result['trials']=[]
    for i,move in enumerate(read_json(searchdir/'moves.json') or []):
        test=read_json(searchdir/f'trial-{i}/engine.json')
        if test:
            result['trials'].append(dict(move,**test))
    locations=[]
    for key,d in [('control',out/baseline),('candidate',searchdir/'candidate')]:
        result[key]=read_json(d/'engine.json')
        result[key+'_metrics']=read_json(d/'routed/metrics.json')
        locations.append(d/'routed' if result[key+'_metrics'] else None)
        log=d/'passes.log'
        result[key+'_curve']=[int(s.split()[1]) for s in log.read_text().splitlines()
                              if re.match(r'^\d+ \d+ \d+\b',s)] if log.exists() else []
    result['status']=decide(out/'original',*locations)
    result['best']='search/candidate/routed' if result['status'] in ('improved','rescued') else 'original'
    if result['candidate_metrics'] and not result['candidate_metrics']['opens']:
        result['connected_copy']='search/candidate/routed'
    if locations[0] and result['best']=='original' and decide(out/'original',None,locations[0])=='rescued':
        result['best']=baseline+'/routed'
    if all(locations):
        raw=[d.parent/'unsmoothed/routed' if (d.parent/'unsmoothed/routed').exists() else d for d in locations]
        result['raw_status']=decide(out/'original',*raw)
    result['stages']=read_json(searchdir/'stages.json')
    dump(out/'comparison.json',result)
    with (out/'index.html').open('x',encoding='utf8') as stream:
        stream.write(render({out.name:result}))
    return result


def compare(src,out,allowed,unlock,seed=7,seconds=900,step=1.27,limit=2,
            model=None,ml_python=sys.executable,keep_first=False,profile='dip',*,staged=False,branch=False,smooth=False,drc_model=None,drc_shortlist=False,zone_model=None,poses=20,plain_retry=False):
    from assist import snapshot
    if not allowed or not unlock<=allowed or not (0<step<=5 and 0<seconds and 1<=limit<=32):
        raise ValueError('Check component selection, unlock, step, timeout and trials')
    if plain_retry and not zone_model:raise ValueError('Use --plain-retry with --zone-model')
    if zone_model:
        if model or drc_model or staged or unlock or profile not in ('dip','smd') or limit!=2 or not 20<=poses<=50:
            raise ValueError('Zone mode needs 20–50 poses, two trials, unlocked DIP/SMD and no other model')
        if not (Path(zone_model)/profile/('plain.cbm' if plain_retry else 'zones.cbm')).is_file():raise ValueError('Missing zone classifier')
        branch=smooth=True
    if drc_shortlist and not drc_model:raise ValueError('DRC shortlist requires --drc-model')
    if drc_model:
        if model or not branch or not smooth or profile not in ('dip','smd'):
            raise ValueError('Use a DIP or SMD profile with --branch --smooth and no initial ranker')
        drc_model=Path(drc_model)/profile
        for step_id in (0,3,10,30):
            if not (drc_model/f'{step_id}.cbm').is_file():raise ValueError('Missing DRC model')
    if out.is_relative_to(src.parent):
        raise ValueError('Choose a new directory outside the project')
    if (staged or branch or smooth) and k.LoadBoard(str(src)).GetCopperLayerCount()!=2:
        raise ValueError('Grid2 options require two layers')
    out.mkdir(parents=True)
    digest=hashlib.sha256(src.read_bytes()).hexdigest()
    original=out/'original'
    original.mkdir()
    pcb=snapshot(src,original)
    if src.with_name('grid2.json').is_file():
        shutil.copy2(src.with_name('grid2.json'),original/'grid2.json')
    if k.LoadBoard(str(pcb)).GetCopperLayerCount()==2:
        sides.remember(k.LoadBoard(str(pcb)))
    b=bare(pcb)
    shortlist(b,allowed,unlock,step,profile=profile)
    cfg=configuration(b,pcb)
    if (drc_model or zone_model) and cfg['passes']!=350:raise ValueError('DRC model requires 350 full passes')
    plane_connections(b,cfg,out/'planes')
    binary=desktop_runtime.program(NATIVE/('grid2.cpp' if b.GetCopperLayerCount()==2 else 'grid.cpp'),out/'router')
    result=dict(seed=seed,seconds=seconds,step=step,limit=limit,sha256=digest,
                allowed=sorted(allowed),unlock=sorted(unlock))
    if profile!='dip':result['profile']=profile
    audit(pcb)
    base=out/'control'
    result.update(staged=staged,branch=branch,smooth=smooth)
    if drc_model:
        result.update(drc_shortlist=drc_shortlist,drc_models={str(i):placement_ml.digest(drc_model/f'{i}.cbm') for i in (0,3,10,30)})
    run=route(binary,b,cfg,base,seed,seconds,branch=branch,smooth=smooth)
    del b
    materialize(pcb,base)
    from adaptive import faults
    signals=Counter(run["last_conflicts"])
    for fault in faults((base/'passes.log').read_text(),cfg['origin']):
        net=fault['net']
        if net.startswith('@hex:'):
            net=bytes.fromhex(net[5:]).decode()
        signals[net]=max(1,signals[net])
    searchdir=out/'search'
    result['router']=placement_ml.digest(binary)
    if zone_model:
        from ml11 import live
        result['pose_budget']=poses
        result['attempts']=live(pcb,searchdir,allowed,binary,seed,seconds,profile,zone_model,ml_python,poses,plain_retry)
    elif search(pcb,searchdir,allowed,unlock,binary,seed,seconds,step,limit,signals,
              model,ml_python,keep_first,profile,staged=staged,branch=branch,smooth=smooth,drc_model=drc_model,drc_shortlist=drc_shortlist):
        choice=json.loads((searchdir/'chosen.json').read_text())
        materialize(pcb,searchdir/'candidate',choice['move'],profile)
    if digest!=hashlib.sha256(src.read_bytes()).hexdigest():
        raise ValueError('Input changed during run')
    summary=report(out,result)
    placement_ml.export([out],out/'placement.jsonl')
    return summary


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('board',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--profile',choices=profiles.PROFILES,default='dip')
    p.add_argument('--allow',nargs='+',required=True,help='Component reference designators')
    p.add_argument('--unlock',nargs='+',default=[],help='Subset allowed to unlock on the copy')
    p.add_argument('--seed',type=int,default=7)
    p.add_argument('--seconds',type=int,default=900,help='Per native routing process')
    p.add_argument('--step',type=float,default=1.27)
    p.add_argument('--trials',type=int,default=2)
    p.add_argument('--model',type=Path,help='CatBoost ranker (.cbm) or ML.7 hybrid model directory')
    p.add_argument('--keep-first',action='store_true',help='Keep the gain leader and use CatBoost for remaining trials')
    p.add_argument('--ml-python',default=sys.executable,help='Python in the CatBoost venv')
    p.add_argument('--staged',action='store_true',help='Grid2 successive halving at 3/10/30 passes')
    p.add_argument('--branch',action='store_true',help='Grid2 bounded local repair')
    p.add_argument('--smooth',action='store_true',help='Grid2 polish with raw DRC comparison')
    p.add_argument('--drc-model',type=Path,help='ML.10 directory with dip/ and smd/ stage classifiers')
    selection=p.add_mutually_exclusive_group()
    selection.add_argument('--drc-shortlist',action='store_true',help='Also preselect variants by predicted DRC success')
    selection.add_argument('--drc-shortlist-only',action='store_const',const='only',dest='drc_shortlist',
                           help='Use DRC for preselection and continue by conflict count')
    p.add_argument('--zone-model',type=Path,help='ML.11 thermal preselection, automatic branch/smooth and one DRC retry')
    p.add_argument('--plain-retry',action='store_true',help='Use the control classifier without early zone probes')
    p.add_argument('--poses',type=int,default=20,help='20–50 proposals for --zone-model')
    a=p.parse_args()
    if a.keep_first and (not a.model or a.trials < 2):
        p.error('--keep-first requires --model and at least two trials')
    data=compare(a.board.resolve(),a.output.resolve(),set(a.allow),set(a.unlock),
                 a.seed,a.seconds,a.step,a.trials,a.model,a.ml_python,a.keep_first,a.profile,staged=a.staged,branch=a.branch,smooth=a.smooth,drc_model=a.drc_model,drc_shortlist=a.drc_shortlist,zone_model=a.zone_model,poses=a.poses,plain_retry=a.plain_retry)
    print(data['status'],data['best'])


if __name__=='__main__':
    main()
