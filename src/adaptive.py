"""Negotiate real paths before freezing placement. Never apply trial copper."""
from project_paths import NATIVE
from pathlib import Path
from io import StringIO
import json
import math
import os
import re
import subprocess
import desktop_runtime
from board_outline import Outline
from place import publish_pose, k, box, pad, position, xy, overlap


def faults(log,origin):
    result=[]
    from route_policy import latest_points
    lines=log.splitlines()
    if not any(line.startswith('@fault ') for line in lines):
        lines=['@fault congestion '+' '.join(point)+' -' for point in latest_points(lines)]
    for line in lines:
        if line.startswith('@fault ') and len(line.split())==8:
            _,kind,net,x,y,z,score,pin=line.split()
            result.append(dict(kind=kind,net=net,layer=int(z),pin=pin,
                               xy=[round(c+int(i)*.05,6) for c,i in zip(origin,(x,y))]))
    return result


def event(**data):
    if os.getenv('PCB_ASSIST_EVENTS')=='1':
        print('@pcb '+json.dumps(dict(event='adaptive',**data)),flush=True)


def guard_copper(board,cfg,options):
    from reroute4 import locked_signature
    if board.GetCopperLayerCount() not in (4,6,8) or cfg.get('escape'):
        raise ValueError('Staged locked copper requires Grid 4/6/8 adaptive placement only')
    locks=locked_signature(board)
    if len(locks)!=len(board.GetTracks()):
        raise ValueError('Unlocked copper in placement input')
    rules=options['grid']
    frozen={t.GetNetname() for t in board.GetTracks()}-set(rules.get('partial',[]))
    outline=Outline(board).require()
    for ref in cfg['place']:
        fp=board.FindFootprintByReference(ref)
        if fp and not outline.preplaced(fp):
            if any(p.GetNetname() in frozen or ref+'.'+p.GetNumber() in rules.get('connected',[])
                   for p in fp.Pads()):
                raise ValueError(f'{ref}: connected copper')
    for side,layer in [('F',k.F_Cu),('B',k.B_Cu)]:
        obstacles=cfg.setdefault('keepout',{}).setdefault(side,[])
        for track in board.GetTracks():
            if track.IsOnLayer(layer):
                x,y,r,b=box(track)
                obstacles.append([x-.15,y-.15,r+.15,b+.15])
    return locks


def eligible(board,cfg,source,rules):
    protected=set(source['preplaced'])
    group_refs={ref for group in cfg.get('groups',[]) for ref in group}
    if group_refs-protected-set(cfg['place']):
        raise ValueError('Adaptive placement requires a placement rule for each loose group member')
    result={}
    for ref in cfg.get('place',{}):
        fp=board.FindFootprintByReference(ref)
        if ref in protected:
            continue
        if not fp:
            raise ValueError(f'Missing component {ref}')
        if ref in rules.get('contact_refs',[]):
            raise ValueError(f'{ref}: preplace contact footprints before adaptive placement')
        library=str(fp.GetFPID().GetLibNickname()).lower()
        if (re.match(r'^(J|CN|CON|P)(?:[$_]?\d|$)',ref.upper()) or 'connector' in library
                or any(p.GetAttribute()!=k.PAD_ATTRIB_SMD for p in fp.Pads())):
            raise ValueError(f'{ref}: fix connectors and non-SMD parts before adaptive placement')
        result[ref]=fp
    return result


def pose(fp):
    return [*xy(fp),fp.GetOrientationDegrees()%360]


def legal(board,cfg,outline,fp):
    ref=fp.GetReference()
    rule=cfg['place'][ref]
    rect=box(fp)
    x,y,r,b=rect
    l,t,u,v=rule['area']
    gap=cfg['gap']
    side=rule['side']
    if cfg.get('enclosure') and ref in cfg.get('side_choices',{}):
        from collision import fits
        if not fits(cfg['enclosure'],side,rect,cfg['side_choices'][ref]['height']):
            return False
    if not (l<=x and t<=y and r<=u and b<=v and outline.fits(rect,gap)):
        return False
    if pose(fp)[2] not in [a%360 for a in rule.get('angles',[0,90,180,270])]:
        return False
    for name,other in cfg['place'].items():
        pin,target,num=other['pair']
        if ref in (name,target):
            a=pad(board.FindFootprintByReference(name),pin)
            z=pad(board.FindFootprintByReference(target),num)
            if math.dist(xy(a),xy(z))>other['max_mm']:
                return False
    obstacles=list(cfg.get('keepout',{}).get(side,[]))
    from mechanics import obstacles as access_obstacles
    obstacles.extend(rect for _,rect in access_obstacles(board,cfg,side,ref))
    obstacles.extend(item['cable'] for item in cfg.get('fixed',{}).values()
                     if 'cable' in item and item['side']==side)
    for other in board.GetFootprints():
        name=other.GetReference()
        if name==ref:
            continue
        pads_only=name in cfg.get('pads_only',[])
        if not pads_only and other.IsFlipped()==fp.IsFlipped():
            obstacles.append(box(other))
        obstacles.extend(box(p) for p in other.Pads() if p.GetDrillSize().x or
                         (pads_only and p.IsOnLayer(k.F_Cu if side=='F' else k.B_Cu)))
    return not any(overlap(rect,o,gap) for o in obstacles)


def candidates(board,cfg,outline,fp,point):
    original=pose(fp)
    x,y,a=original
    step=cfg['step']
    angles=cfg['place'][fp.GetReference()].get('angles',[0,90,180,270])
    offsets=[(1,0),(-1,0),(0,1),(0,-1)]
    offsets.sort(key=lambda q:q[0]*(point[0]-x)+q[1]*(point[1]-y))
    choices=[[x,y,b] for b in angles if b%360!=a]
    for n in sorted({1,max(2,round(.5/step)),max(3,round(1/step))}):
        choices.extend([x+i*step*n,y+j*step*n,a] for i,j in offsets)
    valid=[]
    try:
        for coords in choices:
            position(fp,*coords)
            if legal(board,cfg,outline,fp):
                valid.append(pose(fp))
    finally:
        position(fp,*original)
    return valid


def engine(board,raw,out,seed,escape=None):
    from grid_rules import escape_rules
    layers=board.GetCopperLayerCount()
    rules=dict(raw) if len(board.GetTracks()) else escape_rules(raw,layers)
    rules.update({key:raw[key] for key in ("first_nets","last_nets") if key in raw})
    if layers==2:
        from grid2 import export,settings
        rules=settings(rules)
        from board_rules import resolve
        import sides
        rules = sides.settle(board, {**rules, **resolve(board, rules, 2)})
        if escape is not None:
            escape=sides.settle(board,{**escape,**resolve(board,escape,2)})
        args=[str(round(rules['width_mm']*1000)),
              *[str(rules[k]) for k in ('gap_mm','via_mm','drill_mm','edge_mm')],
              str(min(3,rules['passes']))]
    else:
        from grid import export
        for key in 'power digital sensitive pair partial mounts connected start'.split():
            rules.setdefault(key,[])
        if rules['connected'] and not len(board.GetTracks()):
            raise ValueError('Adaptive placement requires all pads, no pre-connected roots')
        args=[]
    exe=out/'trial-router'
    src=NATIVE/('grid2.cpp' if layers==2 else 'grid.cpp')
    exe=desktop_runtime.program(src,exe)

    def probe():
        stream=StringIO()
        export(board,rules,stream,pending=())
        run=subprocess.run([exe,'--trial',str(seed),*args],input=stream.getvalue(),
                           capture_output=True,text=True,timeout=180)
        found=faults(run.stderr,rules['origin'])
        if escape is not None and run.returncode in (0,1):
            check=StringIO()
            export(board,escape,check,pending=())
            check_args=args
            if layers==2:
                check_args=[str(round(escape['width_mm']*1000)),
                            *[str(escape[key]) for key in ('gap_mm','via_mm','drill_mm','edge_mm')],'1']
            checked=subprocess.run([exe,'--escape',str(seed),*check_args],input=check.getvalue(),
                                   text=True,capture_output=True,check=True,timeout=180)
            if checked.stdout.strip():
                return dict(score=[2,1,1],faults=[],blocked=checked.stdout.strip())
        if run.returncode==0:
            return dict(score=[0,0,0],faults=[])
        if not found or run.returncode not in (1,2):
            raise RuntimeError('Trial router: '+run.stderr[-400:])
        if run.returncode==2:
            score=[1,1,1]
        else:
            _,points,count,*rest=run.stderr.splitlines()[-1].split()
            score=[0,int(count),int(points)]
        return dict(score=score,faults=found)
    return probe


def violations(board,out,name):
    from collections import Counter
    dest=out/name
    dest.mkdir()
    pcb=next(out.glob('*.kicad_pcb'))
    project=pcb.with_suffix('.kicad_pro')
    for suffix in ('.kicad_pro','.kicad_dru'):
        src=project.with_suffix(suffix)
        if src.exists():
            (dest/src.name).write_bytes(src.read_bytes())
    k.SaveBoard(str(dest/pcb.name),board,True)
    log=dest/'drc.json'
    subprocess.run(['kicad-cli','pcb','drc','--refill-zones','--format','json',
                    '-o',log,dest/pcb.name],stdout=subprocess.DEVNULL,check=True)
    return Counter((r['type'],r['severity'],tuple(sorted(i['uuid'] for i in r['items'])))
                   for r in json.loads(log.read_text())['violations'])


def reassess(board,cfg,source,options,out):
    rules=options['grid']
    movable=eligible(board,cfg,source,rules)
    outline=Outline(board).require()
    history=options.get('history',[])
    for move in history:
        fp=movable[move['ref']]
        if pose(fp)!=move['before']:
            raise ValueError('Initial placement changed between attempts')
        position(fp,*move['after'])
        if not legal(board,cfg,outline,fp):
            raise ValueError('Previous move no longer legal')
    seed=options['seed']
    event(round=len(history)+1,seed=seed)
    escape=None
    if 'escape' in cfg:
        if board.GetCopperLayerCount()==2:
            from grid_rules import settings
            escape=settings(cfg['escape'])
        else:
            escape={k:[] for k in 'power digital sensitive pair partial mounts connected start'.split()}
            escape.update(cfg['escape'])
    probe=engine(board,rules,out,seed,escape)
    initial=probe()
    if initial.get('blocked'):
        raise ValueError(initial['blocked'])
    report=dict(seed=seed,initial=initial,history=list(history),tests=[],movable=sorted(movable),
                feedback=options.get('faults',[]))
    allowed=violations(board,out,"reference") if initial["faults"] and movable else None
    current=initial
    focus=options.get('faults') or current['faults']
    while focus and current['faults'] and len(report['history'])<3:
        ranked=[]
        for ref,fp in movable.items():
            pins=list(fp.Pads())
            if not pins:
                continue
            def proximity(f):
                return min(math.dist(xy(p),f['xy']) for p in pins)
            nearest=min(focus,key=proximity)
            distance=proximity(nearest)
            related=[f for f in focus if any(p.GetNetname()==f['net'] for p in pins)]
            if distance<=5 or related:
                reason=nearest if distance<=5 else min(related,key=proximity)
                ranked.append((distance,ref,reason,nearest['xy']))
        best=current
        winner=None
        for distance,ref,reason,point in sorted(ranked)[:2]:
            fp=movable[ref]
            before=pose(fp)
            choices=candidates(board,cfg,outline,fp,point)
            # Sample the first nearby alternatives and one larger displacement.
            for after in (choices if len(choices)<=6 else choices[:5]+choices[-1:]):
                if any(m['ref']==ref and m['before']==after for m in report['history']):
                    continue
                position(fp,*after)
                try:
                    event(round=len(report['history'])+1,seed=seed,testing=ref,number=len(report['tests'])+1)
                    result=probe()
                    if result.get('blocked'):
                        report['tests'].append(dict(ref=ref,after=after,rejected='escape'))
                        continue
                    if (result['score']<best['score'] and
                            violations(board,out,'check-'+str(len(report['tests'])))-allowed):
                        report['tests'].append(dict(ref=ref,after=after,rejected='DRC'))
                        continue
                finally:
                    position(fp,*before)
                move=dict(ref=ref,before=before,after=after,reason=reason,score=result['score'])
                report['tests'].append(move)
                if result['score']<best['score']:
                    best,winner=result,move
                if not best['faults']:
                    break
            if not best['faults']:
                break
        if not winner:
            break
        position(movable[winner['ref']],*winner['after'])
        publish_pose(board,movable[winner['ref']])
        report['history'].append(winner)
        event(round=len(report['history']),seed=seed,move=winner)
        current=best
        focus=current['faults']
        if options.get('routing'):
            break  # Reserve remaining rounds for failures of the full router.
    event(round=max(1,len(report['history'])),seed=seed,
          scores=[initial['score'],current['score']],tested=len(report['tests']))
    report['final']=current
    (out/'adaptive.json').write_text(json.dumps(report,indent=2))
    return report


def feedback(root,seed,layers):
    """Only retry a geometric failure. Never reinterpret a failed audit as congestion."""
    race=root/'race.json'
    if race.is_file():
        rows=json.loads(race.read_text())['rows']
        if not rows or any(r['state']!='failed' for r in rows):
            return None
        runs=[(r['seed'],root/'trials'/str(r['seed'])/'route') for r in rows]
    else:
        runs=[(seed,root/'route')]
    for number,folder in runs:
        log=folder/'passes.log'
        grid=folder/('grid2.json' if layers==2 else 'grid.json')
        if log.exists() and grid.exists() and not (folder/'paths').exists():
            found=faults(log.read_text(),json.loads(grid.read_text())['origin'])
            if found:
                return dict(seed=number,faults=found)
    return None
