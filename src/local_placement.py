"""Iterative placement on routed copies. Every accepted move has a KiCad audit."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager, ExitStack
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import time

import desktop_runtime
import drc_key
from assist import snapshot
from board_outline import Outline
from place import envelope, box, k, overlap, xy, position
from project_paths import NATIVE
from route_placement import (audit, configuration, dip, dump, estimate, geometry,
                             moved, pose, targets, centre, read_json)


def eligible(board,allow,unlock,groups):
    counts=Counter(f.GetReference() for f in board.GetFootprints())
    refs={f.GetReference():f for f in board.GetFootprints()
          if f.GetReference() in allow and counts[f.GetReference()]==1 and dip(f)
          and (not f.IsLocked() or f.GetReference() in unlock)}
    members=list(itertools.chain.from_iterable(groups))
    if (not allow or allow-refs.keys() or unlock-allow or set(members)-allow
            or len(members)!=len(set(members)) or any(len(g)<2 for g in groups)):
        raise ValueError('Check DIP selection, locks and non-overlapping groups')
    return refs


def footprint_key(fp):
    x,y=fp.GetPosition()
    return (str(fp.GetFPID().GetLibItemName()),fp.GetLayer(),fp.GetOrientationDegrees(),
            sorted((p.GetNumber(),p.GetPosition().x-x,p.GetPosition().y-y,
                    tuple(p.GetDrillSize()),tuple(p.GetSize()),p.GetShape(),p.GetOrientationDegrees())
                   for p in fp.Pads()))


def compatible(a,b):
    return a.GetReference()!=b.GetReference() and footprint_key(a)==footprint_key(b)


@contextmanager
def changed(board,plan):
    with ExitStack() as stack:
        for ref,change in plan['moves'].items():
            fp=board.FindFootprintByReference(ref)
            if pose(fp)!=change['start']:
                raise ValueError('Stale placement')
            stack.enter_context(moved(fp,change['target'],change['unlock']))
        yield


def proposals(board,allow,unlock,groups,step):
    from placement_patch import RouteIndex
    from board_rules import resolve
    tracks=RouteIndex(board)
    gap=resolve(board,{},board.GetCopperLayerCount())['gap_mm']
    refs=eligible(board,allow,unlock,groups)
    outline=Outline(board).require()
    bodies=[(fp.GetReference(),envelope(fp)) for fp in board.GetFootprints()]
    blocked=[box(z) for z in list(board.Zones())+[z for f in board.GetFootprints()
             for z in f.Zones()] if z.GetIsRuleArea() and z.GetDoNotAllowFootprints()]
    nets=defaultdict(list)
    for p in board.GetPads():
        n=p.GetNetname()
        if n and n not in ('GND','VCC','VDD','VSS') and not n.startswith(('+','-')):
            nets[n].append((p.GetParentFootprint().GetReference(),tuple(xy(p))))
    weight=Counter(t.GetNetname() for t in board.GetTracks() if t.GetClass()=='PCB_VIA')
    weights={n:1+.12*min(12,v) for n,v in weight.items()}
    bins=defaultdict(list)

    def add(kind,poses):
        moves={r:dict(start=pose(refs[r]),target=list(t),unlock=r in unlock)
               for r,t in poses.items()}
        plan=dict(kind=kind,moves=moves)
        outside={n:[p for r,p in pts if r not in moves] for n,pts in nets.items()}
        def score():
            return sum(estimate(refs[r],outside,weights)['score'] for r in moves)
        before=score()
        with changed(board,plan):
            for r in moves:
                shape=envelope(refs[r])
                if (not outline.fits(shape,.2) or any(overlap(shape,b,.1) for b in blocked)
                        or any(overlap(shape,b,.1) for key,b in bodies if key not in moves)):
                    return
            plan['gain']=round(before-score(),4)
        if kind!='swap':
            plan['obstacles'],plan['saving']=tracks.rank(refs,poses,gap)
        else:
            plan['distance']=round(math.dist(*[t[:2] for t in poses.values()]),3)
        bins[kind].append(plan)

    free=sorted(allow-set(itertools.chain.from_iterable(groups)))
    centres={r:centre(f) for r,f in refs.items()}
    for r in free:
        for t in targets(refs[r],[v for k0,v in centres.items() if k0!=r],step):
            add('single',{r:t})
    keys={r:footprint_key(refs[r]) for r in free}
    for a,b in itertools.combinations(free,2):
        if keys[a]==keys[b]:
            add('swap',{a:pose(refs[b]),b:pose(refs[a])})
    for group in groups:
        for x,y in [(step,0),(-step,0),(0,step),(0,-step)]:
            add('group',{r:[round(px+x,6),round(py+y,6),a]
                         for r in group for px,py,a in [pose(refs[r])]})
    def rank(p):
        if p['kind']=='swap':
            return p['distance']*.5-p['gain']
        turn=any(c['start'][2]!=c['target'][2] for c in p['moves'].values())
        return turn,p['obstacles'],-p['saving'],-p['gain']
    ordered=[sorted(bins[key],key=rank) for key in ('single','swap','group')]
    return [p for batch in itertools.zip_longest(*ordered) for p in batch if p]


def assess(original,base,test,added):
    key=lambda m:(m['vias'],m['mm'],m['bends'])
    return (not any(added) and not test['opens'] and test['mm']<=original['mm']*1.02
            and key(test)<key(base))


def compact(m):
    return {key:v for key,v in m.items() if key!='via_nets'}


def markers(path):
    """Library identity and schematic fields follow their UUID when a DIP moves."""
    data=drc_key.load(path)
    def signature(item,field=False):
        stable=field or item['type'] in ('lib_footprint_issues','lib_footprint_mismatch')
        objects=sorted((x.get('uuid',''),x.get('description',''),
                        '' if stable and x.get('uuid') else json.dumps(x.get('pos'),sort_keys=True))
                       for x in drc_key.known(item))
        return item['type'],item.get('description',''),tuple(objects)
    def issues(level):
        return Counter(signature(v) for v in data['violations'] if v['severity']==level)
    return issues('error'),Counter(signature(v,True) for v in data.get('schematic_parity',[])),issues('warning')


def project(src,dest):
    dest.mkdir()
    profile=src.with_name("grid2.json")
    if profile.is_file():
        shutil.copyfile(profile,dest/profile.name)
    return snapshot(src,dest)


def fill_delta(before,after):
    """KiCad polygon clipping can leave long one-nanometre rounding slivers."""
    if before.keys()!=after.keys():
        return None
    total=0
    for key,shape in before.items():
        other=after[key]
        if (shape.OutlineCount()!=other.OutlineCount() or
                any(shape.HoleCount(i)!=other.HoleCount(i) for i in range(shape.OutlineCount()))):
            return None
        diff=k.SHAPE_POLY_SET(shape)
        diff.BooleanXor(other)
        total+=diff.Area()
        if total>1_000_000:
            return None
        for i in range(diff.OutlineCount()):
            chain=diff.Outline(i)
            pts=[tuple(chain.CPoint(j)) for j in range(chain.PointCount())]
            if len(pts)<3:
                continue
            x,y=pts[0]
            u,v=max(pts,key=lambda pt:math.dist(pt,(x,y)))
            span=math.hypot(u-x,v-y)
            offsets=[(a-x)*(v-y)-(b-y)*(u-x) for a,b in pts]
            if max(offsets)-min(offsets)>2*span:
                return None
    return total


def attempt(src,plan,folder,exe,seed,margin,seconds,original,base,retry=False,details=None):
    import area
    from placement_patch import repair
    folder.mkdir()
    b=k.LoadBoard(str(src))
    cfg=configuration(b,src)
    original_pose=geometry(b)
    rect,retained,removed=repair(b,plan,folder,exe,cfg,seed,margin,seconds,retry,details)
    changed_refs=set(plan['moves'])
    def frozen(rows):
        return [row for row in rows if row[0] not in changed_refs]
    if frozen(original_pose)!=frozen(geometry(b)):
        raise ValueError('Protected component moved')
    pcb=project(src,folder/'check')
    pcb.rename(str(pcb)+time.strftime('.bak-%Y%m%d-local'))
    k.ZONE_FILLER(b).Fill(b.Zones())
    k.SaveBoard(str(pcb),b,True)
    saved=k.LoadBoard(str(pcb))
    if geometry(b)!=geometry(saved):
        raise ValueError('Saved geometry differs')
    a=k.LoadBoard(str(src))
    k.ZONE_FILLER(a).Fill(a.Zones())
    outer=area.exterior(a,rect)
    current=area.records(saved)
    if any(current.get(key)!=v for key,v in retained.items() if key not in removed):
        raise ValueError('Retained track changed')
    if any(area.uid(t) not in retained and not area.inside(t,rect) for t in saved.GetTracks()):
        raise ValueError('New copper outside window')
    k.ZONE_FILLER(saved).Fill(saved.Zones())
    delta=fill_delta(outer,area.exterior(saved,rect))
    same=delta is not None
    metrics=audit(pcb)
    prev=markers(src.parent/'audit.json')
    actual=markers(pcb.parent/'audit.json')
    new=[sum((a-b).values()) for a,b in zip(actual,prev)]
    # Parts have moved, so errors between pads count too. A full list may lack some of them.
    limited=drc_key.cut_errors(drc_key.load(pcb.parent/'audit.json'))
    accepted=same and not limited and assess(original,base,metrics,new)
    reason=('accepted' if accepted else 'zone' if not same else 'opens' if metrics['opens']
            else 'limited' if limited else 'violations' if any(new) else 'cost')
    return dict(metrics=compact(metrics),added=new,accepted=accepted,reason=reason,
                fill_delta_nm2=delta,retained=len(retained)-len(removed),removed=len(removed),area=rect),pcb


def run(src,out,allow,unlock,groups,rounds=2,step=.5,margin=5,seed=7,seconds=45,breadth=3):
    if (not 1<=rounds<=30 or not 1<=breadth<=30 or not 0<step<=5 or not 1<=margin<=25
            or not 1<=seconds<=900 or out.is_relative_to(src.parent)):
        raise ValueError('Check rounds, step, margin, timeout, breadth or destination')
    digest=hashlib.sha256(src.read_bytes()).hexdigest()
    board=k.LoadBoard(str(src))
    eligible(board,allow,unlock,groups)
    if not len(board.GetTracks()):
        raise ValueError('Local placement needs existing copper')
    configuration(board,src)
    out.mkdir(parents=True)
    binary=desktop_runtime.program(NATIVE/'grid2.cpp',out/'router')
    best=project(src,out/'original')
    original=base=compact(audit(best))
    history=[]
    def emit(event):
        print('@@'+json.dumps(event,ensure_ascii=True),flush=True)
        with (out/'events.jsonl').open('a',encoding='utf8') as stream:
            stream.write(json.dumps(event)+'\n')
    emit(dict(stage='original',metrics=original))
    tried=set()
    for iteration in range(rounds):
        if (out/'stop').exists():
            break
        b=k.LoadBoard(str(best))
        queue=proposals(b,allow,unlock,groups,step)
        attempts=0
        for plan in queue:
            if attempts>=breadth or (out/'stop').exists():
                break
            key=(str(best),json.dumps(plan['moves'],sort_keys=True))
            if key in tried:
                continue
            tried.add(key)
            attempts+=1
            index=len(history)+1
            folder=out/f'try-{index:03d}'
            row=dict(index=index,iteration=iteration+1,**plan)
            emit(dict(stage='attempt',**row))
            row['passes']=[]
            for retry,padding in enumerate((margin,min(25,margin*2))):
                target=folder if not retry else folder/'expanded'
                details=dict(margin=padding,released=[])
                row['passes'].append(details)
                try:
                    outcome,pcb=attempt(best,plan,target,binary,seed,padding,seconds,
                                        original,base,bool(retry),details)
                except (ValueError,subprocess.TimeoutExpired) as error:
                    outcome=dict(accepted=False,reason=str(error))
                details.update(outcome)
                if not retry or outcome['accepted'] or 'metrics' not in row:
                    row.update(outcome)
                    row['selected_pass']=retry
                if (outcome['accepted'] or (out/'stop').exists() or
                        outcome['reason'] in ('cost','Local window too large',
                            'Window intersects a cutout or the outline') or
                        (original['opens'] and outcome['reason']=='opens')):
                    break
            if row['accepted']:
                best=pcb
                base=row['metrics']
            row['best']=str(best.relative_to(out))
            row['score']=base
            emit(dict(stage='result',**row))
            history.append(row)
            if row['accepted']:
                break
        if not attempts:
            break
    if digest!=hashlib.sha256(src.read_bytes()).hexdigest():
        raise ValueError('Source changed during search')
    result=dict(best=str(best.relative_to(out)),original=original,metrics=base,history=history,
                seed=seed,step=step,margin=margin,rounds=rounds,breadth=breadth,seconds=seconds,
                allow=sorted(allow),unlock=sorted(unlock),groups=groups,sha256=digest,
                stopped=(out/'stop').exists())
    dump(out/'result.json',result)
    emit(dict(stage='finish',best=result['best'],stopped=result['stopped']))
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('board',type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--allow',nargs='+',required=True)
    p.add_argument('--unlock',nargs='+',default=[])
    p.add_argument('--group',action='append',nargs='+',default=[])
    for name,kind,value in [('rounds',int,2),('step',float,.5),('margin',float,5),
                            ('seed',int,7),('seconds',int,45),('breadth',int,3)]:
        p.add_argument('--'+name,type=kind,default=value)
    a=p.parse_args()
    run(a.board.resolve(),a.output.resolve(),set(a.allow),set(a.unlock),a.group,
        a.rounds,a.step,a.margin,a.seed,a.seconds,a.breadth)


if __name__=='__main__':
    main()
