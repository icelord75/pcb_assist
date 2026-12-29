"""Local Grid 2 repairs for KiCad hole/track clearance errors on routed copies."""
from project_paths import NATIVE
from board_rules import emit_drill
import argparse
from collections import Counter
from io import StringIO
import json
from pathlib import Path
import subprocess
import desktop_runtime
import sys
import shutil

import pcbnew as k
import class_widths
import contacts
import drc_key
import grid2
import sides
from multilayer import via_width
import barriers
from assist import changed,snapshot,view
from freeze import geometry,verify
from optimize import chains,copy_project,ends,mask_copper,uid,violations,metrics,bad_masks
from reroute4 import locked_signature,verify_locks

LAYERS={k.F_Cu:0,k.B_Cu:2}
TICK=50000


def ticks(cfg,p):
    return tuple((v-round(o*1e6))/TICK for v,o in zip(p,cfg['origin']))


def pin(cfg,pt,layer):
    a=ticks(cfg,pt)
    if any(abs(x-round(x))>1e-6 for x in a):
        raise ValueError('Endpoint off routing grid')
    return (round(a[0]),round(a[1]),layer)


def faults(report):
    return {i['uuid'] for v in report['violations']
            if v['severity']=='error' and v['type'] in ('hole_clearance','clearance')
            for i in v['items']}


def candidates(board,report,cfg):
    bad=faults(report)
    masks=contacts.windows(board,cfg['contact_refs'])
    masks.update(contacts.stored(board))
    masks.update(bad_masks(board,report))
    protected,_=mask_copper(board,masks)
    for group,path,vias,adj,anchors in chains(board,set()):
        t=group[0]
        name=t.GetNetname()
        side=LAYERS[t.GetLayer()]
        own={}
        if t.GetWidth()!=round(cfg['width_mm']*1e6):
            # A track widened to its net class is routed anew at the width it has.
            if not cfg.get('class_widths') or not class_widths.rules_for(board,cfg,t.GetWidth()):
                continue
            own=dict(width_mm=t.GetWidth()/1e6)
        edges={frozenset(ends(u)):u for u in group}
        for index,(a,b) in enumerate(zip(path,path[1:])):
            fault=edges[frozenset((a,b))]
            if uid(fault) not in bad:
                continue
            # Try the smallest possible change, then extend to a via or junction.
            spans=[(index,index+1),(0,index+1),(index,len(group)),(0,len(group))]
            if index>0:
                spans.append((index-1,len(group)))
            if index+2<=len(group):
                spans.append((0,index+2))
            for lo,hi in dict.fromkeys(spans):
                cut=[edges[frozenset((path[j],path[j+1]))] for j in range(lo,hi)]
                if any(u.IsLocked() or uid(u) in protected for u in cut):
                    continue
                pts=[path[lo],path[hi]]
                try:
                    pins=[pin(cfg,p,3 if (name,p) in vias else side) for p in pts]
                except ValueError:
                    continue
                # A pad can contact a track along its length, not just at a vertex.
                for pad in board.GetPads():
                    if pad.GetNetname()!=name or not pad.IsOnLayer(t.GetLayer()):
                        continue
                    if not any(u.HitTest(pad.GetBoundingBox(),False) for u in cut):
                        continue
                    if any(pad.HitTest(k.VECTOR2I(*p)) for p in pts):
                        continue
                    center=pad.GetPosition()
                    x,y=map(round,ticks(cfg,(center.x,center.y)))
                    if not pad.HitTest(grid2.point(cfg['origin'],x,y)):
                        break
                    pins.insert(1,(x,y,side))
                else:
                    yield dict(net=name,remove=[uid(u) for u in cut],pins=pins,
                               fault=uid(fault),span=[lo,hi],**own)


def obstacles(board,cfg,plan):
    lines=StringIO()
    skip=set(plan['remove'])
    hole=max(0,board.GetDesignSettings().m_HoleClearance/1e6-cfg['gap_mm'])
    for p in board.GetPads():
        if p.GetAttribute()!=k.PAD_ATTRIB_NPTH:
            continue
        a=p.GetBoundingBox()
        print('s',-1,0,3,*ticks(cfg,(a.GetX(),a.GetY())),
              *ticks(cfg,(a.GetRight(),a.GetBottom())),hole,1,0,file=lines)
    for t in list(board.GetTracks()):
        if uid(t) not in skip:
            via=t.GetClass()=='PCB_VIA'
            if via:
                emit_drill(board,t,lambda *args: print(*args,file=lines),
                           lambda xy: ticks(cfg,tuple(k.FromMM(v) for v in xy)))
            layer=3 if via else LAYERS[t.GetLayer()]
            width=via_width(board,t) if via else t.GetWidth()
            a,b=ends(t)
            print('s',t.GetNetCode() or -1,0,layer,*ticks(cfg,a),*ticks(cfg,b),
                  width/2e6,int(via),0,file=lines)
        board.Delete(t)
    base=StringIO()
    grid2.export(board,cfg,base)
    return base.getvalue().split('\nn ',1)[0]+'\n'+lines.getvalue()


def probe(src,cfg,plan,exe,folder,planar):
    b=k.LoadBoard(str(src))
    code=b.FindNet(plan['net']).GetNetCode()
    if 'width_mm' in plan:
        cfg=class_widths.rules_for(b,cfg,round(plan['width_mm']*1e6))
    data=obstacles(b,cfg,plan)
    if planar:
        data+='planar\n'
    data+=f"n {code} 0 {plan['net']}\n"
    for j,(x,y,l) in enumerate(plan['pins']):
        data+=f'p {x} {y} {l} terminal{j}\n'
    (folder/'input').write_text(data)
    dest=folder/'paths'
    run=subprocess.run([exe,dest,'0',str(round(cfg['width_mm']*1000)),
                        *[str(cfg[key]) for key in ('gap_mm','via_mm','drill_mm','edge_mm')],'1'],
                        text=True,input=data,capture_output=True,timeout=90)
    (folder/'search.log').write_text(run.stderr)
    if run.returncode==2:
        return []
    run.check_returncode()
    paths=dest.read_text().splitlines()
    return class_widths.exact(paths,round(plan['width_mm']*1e6)) if 'width_mm' in plan else paths


def via_count(paths):
    return sum(v=='3' for line in paths for v in line.split()[4::3])


def drc(src):
    dst=src.parent/'exhaustive.json'
    drc_key.run(['kicad-cli','pcb','drc','--refill-zones','--all-track-errors',
                 '--schematic-parity','--severity-all','--format','json','-o',dst,src],
                stdout=subprocess.DEVNULL)
    return drc_key.load(dst)


def signature(report):
    return Counter((v['type'],v['severity'],tuple(sorted(t['uuid'] for t in v['items'])))
                   for v in violations(report))


def window_state(board,cfg):
    masks=contacts.windows(board,cfg['contact_refs'])
    areas=contacts.stored(board)
    if set(areas)!=set(masks):
        raise ValueError('Contact configuration does not match saved areas')
    zlist=[z for z in board.Zones() if z.GetIsRuleArea()]
    if len(zlist)!=len(masks) or not all(contacts.generated(z,masks) for z in zlist):
        raise ValueError('Unknown or changed keepout')
    k.ZONE_FILLER(board).Fill(board.Zones())
    if any(r['foreign_tracks'] or r['vias'] or r['fill_mm2'] for r in contacts.inspect(board,cfg)):
        raise ValueError('Contact window violated')
    # Exact identity of every trace and via near the masks, even on the same net.
    ids,_=mask_copper(board,masks)
    return masks,areas,{uid(t):(t.GetNetname(),geometry(board,t))
                        for t in board.GetTracks() if uid(t) in ids}


def overlap(a,b):
    if a.GetClass()!='PCB_TRACK' or b.GetClass()!='PCB_TRACK':
        return False
    if a.GetNetname()!=b.GetNetname() or a.GetLayer()!=b.GetLayer():
        return False
    x,y=ends(a)
    u,v=ends(b)
    dx,dy=y[0]-x[0],y[1]-x[1]
    if any((p[0]-x[0])*dy!=(p[1]-x[1])*dx for p in (u,v)):
        return False
    axis=0 if dx else 1
    i,j=sorted((x[axis],y[axis]))
    r,s=sorted((u[axis],v[axis]))
    return max(i,r)<min(j,s)


def valid(report,old,allowed):
    if report['unconnected_items'] or report.get('schematic_parity'):
        return False
    return (bool(drc_key.new(old,report,signature)) and not drc_key.extra(report,old,signature)
            and not drc_key.extra(report,allowed,signature))


def repair(src,out,base,cfg,profile,frozen,limit):
    before=out/'before'
    before.mkdir()
    pcb=snapshot(src,before)
    if not pcb.with_suffix('.kicad_sch').exists():
        raise ValueError('Schematic required for parity verification')
    old=drc(pcb)
    if old['unconnected_items'] or old.get('schematic_parity'):
        raise ValueError('Repair requires full connectivity and schematic parity')
    ref=out/'baseline'
    ref.mkdir()
    allowed=drc(snapshot(base,ref))
    b=k.LoadBoard(str(pcb))
    if b.GetCopperLayerCount()!=2:
        raise ValueError('Only Grid 2 boards are supported')
    from board_rules import resolve
    cfg = {**cfg, **resolve(b, cfg, 2)}
    verify(b,frozen)
    locks=locked_signature(b)
    original=window_state(b,cfg)
    initial=view(b,profile)
    start=metrics(b,set())
    if start['vias']>limit:
        raise ValueError('Input already exceeds via limit')
    log={'before':start,'limit':limit,'attempts':[]}
    def record():
        (out/'attempts.json').write_text(json.dumps(log,ensure_ascii=False,indent=2))
    def verify_board(board):
        verify(board,frozen)
        verify_locks(board,locks)
        data=view(board,profile)
        if data['issues'] or changed(initial,data,'parts','pad_shapes','contours'):
            raise ValueError('Layout or project constraint violated')
        if barriers.worse(initial,data) or barriers.intruders(pcb,board):
            raise ValueError('A wide gap between nets would shrink')
        if window_state(board,cfg)!=original:
            raise ValueError('Protected copper changed')
        stat=metrics(board,set())
        if stat['vias']>min(start['vias']+1,limit):
            raise ValueError('Via budget exceeded')
        return stat
    winner=None
    if not drc_key.new(old,allowed,signature):
        verify_board(b)
        winner=pcb
    else:
        exe=out/'local-router'
        exe=desktop_runtime.program(NATIVE/'grid2.cpp',exe)
        plans=list(candidates(b,old,cfg))
        for planar in (True,False):
            if not planar and start['vias']>=limit:
                break
            accepted=[]
            for plan in plans:
                if not planar and not any(z==3 for _,_,z in plan['pins']):
                    continue
                folder=out/f"try-{len(log['attempts'])+1:02}"
                folder.mkdir()
                row=dict(plan,planar=planar,folder=folder.name)
                log['attempts'].append(row)
                paths=probe(pcb,cfg,plan,exe,folder,planar)
                if not paths or via_count(paths)>int(not planar):
                    row['status']='no_path_within_budget'
                    continue
                trial=k.LoadBoard(str(pcb))
                for t in list(trial.GetTracks()):
                    if uid(t) in plan['remove']:
                        trial.Delete(t)
                kept={uid(t) for t in trial.GetTracks()}
                grid2.apply(trial,cfg,paths)
                items=list(trial.GetTracks())
                if any(overlap(a,b) for a in items if uid(a) not in kept for b in items if uid(a)!=uid(b)):
                    row['status']='overlap'
                    continue
                dest=copy_project(pcb,folder/'board')
                k.ZONE_FILLER(trial).Fill(trial.Zones())
                k.SaveBoard(str(dest),trial,True)
                report=drc(dest)
                if not valid(report,old,allowed):
                    row['status']='drc'
                    continue
                try:
                    stat=verify_board(k.LoadBoard(str(dest)))
                except ValueError as exc:
                    row['status']=str(exc)
                    continue
                row.update(status='accepted',metrics=stat)
                accepted.append(((stat['vias'],stat['length'],stat['tracks']),dest))
            if accepted:
                winner=min(accepted)[1]
                break
    if winner is None:
        record()
        raise ValueError('No safe local repair. Input left unchanged.')
    log['selected']=str(winner.relative_to(out))
    result=out/'report'
    run=subprocess.run([sys.executable,'-B',Path(__file__).with_name('assist.py'),winner,
                        result,'--base',pcb,'--profile',out/'profile.json','--frozen',out/'protected.json'])
    if run.returncode not in (0,2) or not (result/'metrics.json').exists():
        raise RuntimeError('Final audit failed')
    final=result/pcb.name
    report=drc(final)
    if (drc_key.new if winner==pcb else drc_key.extra)(report,allowed,signature) or report['unconnected_items'] or report.get('schematic_parity'):
        raise ValueError('Final DRC regression')
    saved=k.LoadBoard(str(final))
    log['after']=verify_board(saved)
    contacts.audit(saved,cfg,result/'contacts.json')
    for name in ('profile.json','protected.json','grid2.json'):
        shutil.copy2(out/name,result/name)
    record()
    print('Verified',log['selected'],log['after'],flush=True)


def pipeline(board,root,seed,config,profile,frozen):
    """Route and smooth from scratch. Exit 2 is valid only with an audited board."""
    route=root/'route'
    smooth=root/'smooth'
    for name,dest,args in [
        ('grid2.py',route,[board,route,'--config',config,'--seed',str(seed),'--reroute','--profile',profile,'--keep-width']),
        ('optimize.py',smooth,[route/board.name,smooth,'--grid2',route/'grid2.json',
                               '--frozen',frozen,'--profile',profile])]:
        run=subprocess.run([sys.executable,'-B',Path(__file__).with_name(name),*args])
        metrics_path=dest/'report'/'metrics.json'
        if run.returncode not in (0,2) or not metrics_path.exists():
            raise RuntimeError(f'{name} failed')
        data=json.loads(metrics_path.read_text())['active']
        if data['issues'] or data['drc']['opens'] or data['drc']['parity']!=0:
            raise ValueError(f'{name} produced an invalid board')
    return smooth/'report'/board.name,route/'grid2.json'


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('board',type=Path)
    p.add_argument('out',type=Path)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--base',type=Path,help='Original PCB for DRC comparison when repairing an already smoothed copy')
    mode.add_argument('--reroute',action='store_true',help='Run Grid 2 and optimization before local repair')
    p.add_argument('--seed',type=int,default=7)
    for key in ['grid2','profile','frozen']:
        p.add_argument('--'+key,type=Path,required=True)
    p.add_argument('--via-limit',type=int,required=True)
    a=p.parse_args()
    out=a.out.resolve()
    out.mkdir(parents=True)
    board=a.board.resolve()
    if a.reroute:
        base=board
        board,a.grid2=pipeline(board,out,a.seed,a.grid2,a.profile,a.frozen)
    else:
        base=a.base.resolve()
    cfg=grid2.settings(json.loads(a.grid2.read_text()))
    if 'origin' not in cfg:
        raise ValueError('Use the resolved grid2.json from the routing run')
    cfg=sides.settle(k.LoadBoard(str(board)),cfg)
    files={'grid2.json':a.grid2,'profile.json':a.profile,'protected.json':a.frozen}
    for name,path in files.items():
        (out/name).write_bytes(path.read_bytes())
    repair(board,out,base,cfg,json.loads(a.profile.read_text()),
           json.loads(a.frozen.read_text()),a.via_limit)
    if a.reroute and cfg.get('class_widths'):
        report=class_widths.finish(out/'report'/a.board.name,out/'widths',out/'grid2.json',out/'profile.json',out/'protected.json',most=a.via_limit,
                                   routed=out/'route'/a.board.name)
        if report:
            (out/'report').rename(out/'report-before-widths')
            shutil.copytree(report,out/'report')
            for name in ('contacts.json','profile.json','protected.json','grid2.json'):
                shutil.copy2(out/'report-before-widths'/name,out/'report'/name)


if __name__=='__main__':
    main()
