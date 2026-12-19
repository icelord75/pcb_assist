"""Route bounded chains on an isolated snapshot and audit the saved copper."""
from project_paths import NATIVE
from board_rules import emit_drill
from collections import defaultdict
from io import StringIO
import json
import math
from pathlib import Path
import subprocess
import sys

import pcbnew as k
import contacts
import grid
import grid2
from assist import snapshot,view
from detour import pin,ticks,signature,drc,overlap
from freeze import geometry,verify
from optimize import uid,ends,mask_copper,same_fills,copy_project,chains,bad_masks

HOME=Path(__file__).resolve().parent


def bounds(rect):
    if (not isinstance(rect,list) or len(rect)!=4 or
            any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>2100 for v in rect)):
        raise ValueError('Expected four finite area coordinates in mm')
    l,t,r,b=[round(v*1e6) for v in rect]
    if r-l<100000 or b-t<100000:
        raise ValueError('Empty selection')
    return l,t,r,b


def inside(track,rect):
    l,t,r,b=rect
    via=track.GetClass()=='PCB_VIA'
    w=track.GetWidth(k.F_Cu) if via else track.GetWidth()
    return all(2*min(x-l,r-x,y-t,b-y)>w for x,y in ends(track))


def records(board):
    return {uid(t):(t.GetNetname(),t.IsLocked(),geometry(board,t)) for t in board.GetTracks()}


def exterior(board,rect):
    clip=contacts.rectangle(*rect)
    result={}
    for zone in board.Zones():
        if zone.GetIsRuleArea():
            continue
        for layer in zone.GetLayerSet().Seq():
            shape=k.SHAPE_POLY_SET(zone.GetFilledPolysList(layer))
            shape.BooleanSubtract(clip)
            result[uid(zone),layer]=shape
    return result


def check(board,rect,before,removed,outer):
    current=records(board)
    for key,value in before.items():
        if key not in removed and current.get(key)!=value:
            raise ValueError('Retained copper changed: '+key)
    for obj in board.GetTracks():
        if uid(obj) not in before and not inside(obj,rect):
            raise ValueError('New copper touches the selection boundary')
    if not same_fills(outer,exterior(board,rect)):
        raise ValueError('Zone fill outside the selection changed')


def kind(cfg,net):
    return 1 if net in cfg.get('power',[]) else 2 if net in cfg.get('digital',[]) else 0


def plans(board,rect,cfg,held,skip):
    """Cut only contiguous interior runs. Retain branch vertices and pad taps."""
    four=board.GetCopperLayerCount()==4
    runs=[]
    links=defaultdict(list)
    vias={}
    pads=defaultdict(list)
    for p in board.GetPads():
        pads[p.GetNetname()].append(p)
    for obj in board.GetTracks():
        net=obj.GetNetname()
        if obj.GetClass()=='PCB_VIA':
            vias[net,ends(obj)[0]]=obj
        else:
            for point in ends(obj):
                links[net,point].append(obj)
    def allowed(obj):
        return not obj.IsLocked() and uid(obj) not in held and inside(obj,rect)
    for group,path,_,_,anchors in chains(board,skip):
        first=group[0]
        net=first.GetNetname()
        layer=first.GetLayer()
        width=round(cfg.get('width_mm',.1)*1e6)
        if four and kind(cfg,net)==1:
            width=max(width,150000)
        if first.GetWidth()!=width or layer not in grid.LAYERS:
            continue
        edge={frozenset(ends(t)):t for t in group}
        if len(edge)!=len(group):
            continue
        cut=[]
        for a,b in zip(path,path[1:]):
            t=edge[frozenset((a,b))]
            if not allowed(t):
                cut=[]
                continue
            if not cut:
                runs.append(dict(net=net,cut=cut))
            cut.append((t,a,b))
            if any(p.IsOnLayer(layer) and p.HitTest(k.VECTOR2I(*b)) for p in pads[net]):
                cut=[]
    # Join runs through a simple two-sided via only. Keep junctions and zone vias.
    ports=defaultdict(list)
    for i,run in enumerate(runs):
        cut=run['cut']
        for end,pt in enumerate((cut[0][1],cut[-1][2])):
            ports[run['net'],pt].append((i,end))
    joins={}
    pours={z.GetNetname() for z in board.Zones() if not z.GetIsRuleArea()}
    for key,v in vias.items():
        net,pt=key
        if (net in pours or not allowed(v) or len(links[key])!=2 or len(ports[key])!=2
                or any(p.HitTest(v.GetPosition()) for p in pads[net])):
            continue
        a,b=ports[key]
        if a[0]!=b[0] and links[key][0].GetLayer()!=links[key][1].GetLayer():
            joins[a]=(b,v)
            joins[b]=(a,v)
    seen=set()
    for i,run in enumerate(runs):
        if i in seen or ((i,0) in joins and (i,1) in joins):
            continue
        net=run['net']
        start=int((i,0) in joins)
        objects=[]
        pts=[]
        while i not in seen:
            seen.add(i)
            cut=runs[i]['cut']
            seq=cut if not start else [(t,b,a) for t,a,b in reversed(cut)]
            if not pts:
                pts.append((seq[0][1],seq[0][0].GetLayer()))
            objects.extend(t for t,a,b in seq)
            joint=joins.get((i,1-start))
            if not joint:
                pts.append((seq[-1][2],seq[-1][0].GetLayer()))
                break
            (i,start),via=joint
            objects.append(via)
        if len(pts)!=2 or len(objects)<2 or pts[0]==pts[1]:
            continue
        if any(p.IsOnLayer(t.GetLayer()) and t.GetClass()=='PCB_TRACK'
               and t.HitTest(p.GetBoundingBox(),False)
               and not any(p.IsOnLayer(l) and p.HitTest(k.VECTOR2I(*a)) for a,l in pts)
               for p in pads[net] for t in objects):
            continue
        try:
            pins=[pin(cfg,a,grid.LAYERS.index(l)) for a,l in pts]
        except ValueError:
            continue
        yield dict(net=net,pins=pins,remove=[uid(t) for t in objects])


def header(src,cfg,rect,four):
    b=k.LoadBoard(str(src))
    for t in list(b.GetTracks()):
        b.Delete(t)
    data=StringIO()
    if four:
        grid.export(b,dict(cfg,partial=[],connected=[]),data,pending=())
    else:
        grid2.export(b,cfg,data)
    pre=data.getvalue().split('\nn ',1)[0].rstrip()+'\n'
    pre=''.join(line for line in pre.splitlines(True) if not line.startswith('plane '))
    return pre+'area '+' '.join(map(str,(*ticks(cfg,rect[:2]),*ticks(cfg,rect[2:]))))+'\n'


def search(board,exe,base,cfg,four,plan,folder,seed):
    data=StringIO()
    data.write(base)
    skip=set(plan['remove'])
    for t in board.GetTracks():
        if uid(t) in skip:
            continue
        net=t.GetNetname()
        via=t.GetClass()=='PCB_VIA'
        if via:
            emit_drill(board,t,lambda *args: print(*args,file=data),
                       lambda xy: ticks(cfg,tuple(k.FromMM(v) for v in xy)))
        layer=3 if via else grid.LAYERS.index(t.GetLayer())
        width=t.GetWidth(k.F_Cu) if via else t.GetWidth()
        a,b=ends(t)
        special=1 if net in cfg.get('sensitive',[]) else 2 if net in cfg.get('pair',[]) else 0
        print('s',t.GetNetCode() or -1,kind(cfg,net),layer,*ticks(cfg,a),*ticks(cfg,b),
              width/2e6,0,special,file=data)
    net=plan['net']
    print('n',board.FindNet(net).GetNetCode(),kind(cfg,net),grid.net_token(net) if four else net,file=data)
    for i,port in enumerate(plan['pins']):
        print('p',*port,'terminal'+str(i),file=data)
    dest=folder/'paths'
    args=[] if four else [str(round(cfg['width_mm']*1000)),
                          *[str(cfg[key]) for key in ('gap_mm','via_mm','drill_mm','edge_mm')],'1']
    run=subprocess.run([exe,dest,str(seed),*args],input=data.getvalue(),text=True,
                       capture_output=True,timeout=120)
    if run.returncode==2:
        return []
    if run.returncode:
        raise RuntimeError(run.stderr[-500:])
    return dest.read_text().splitlines()


def apply(board,cfg,four,paths):
    if four:
        grid.apply(board,cfg['origin'],paths,cfg)
    else:
        grid2.apply(board,cfg,paths)


def cost(items):
    vias=sum(t.GetClass()=='PCB_VIA' for t in items)
    return vias,sum(t.GetLength() for t in items if t.GetClass()=='PCB_TRACK'),len(items)


def attempt(board,plan,paths,cfg,four,rect):
    old=[t for t in board.GetTracks() if uid(t) in plan['remove']]
    test=k.BOARD()
    net=k.NETINFO_ITEM(test,plan['net'])
    test.Add(net)
    apply(test,cfg,four,paths)
    new=list(test.GetTracks())
    if not new or any(not inside(t,rect) for t in new):
        return 'boundary'
    if cost(new)>=cost(old):
        return 'no improvement'
    rest=[t for t in board.GetTracks() if t.GetNetname()==plan['net'] and uid(t) not in plan['remove']]
    if any(overlap(t,u) for t in new for u in rest):
        return 'overlap'
    for t in old:
        board.Delete(t)
    apply(board,cfg,four,paths)
    return 'changed'


def replay(src,changes,cfg,four):
    board=k.LoadBoard(str(src))
    remove={key for plan,_ in changes for key in plan['remove']}
    for t in list(board.GetTracks()):
        if uid(t) in remove:
            board.Delete(t)
    for _,paths in changes:
        apply(board,cfg,four,paths)
    return board


def run(src,out,selection,rules,profile,frozen,seed,notify,board=None):
    from board_outline import Outline
    out.mkdir()
    rect=bounds(selection)
    if board is None:
        board=k.LoadBoard(str(src))
    four=board.GetCopperLayerCount()==4
    if board.GetCopperLayerCount() not in (2,4) or not src.with_suffix('.kicad_sch').is_file():
        raise ValueError('Area routing requires Grid 2/4 and a matching schematic')
    cfg=dict(rules) if four else grid2.settings(rules)
    from board_rules import resolve
    cfg = {**cfg, **resolve(board, cfg, board.GetCopperLayerCount())}
    if four:
        for key in 'power digital sensitive pair partial mounts connected start'.split():
            cfg.setdefault(key,[])
    cfg.setdefault('origin',[math.floor(v*20)/20 for v in Outline(board).require().bounds[:2]])
    if frozen:
        verify(board,frozen)
    original=view(board,profile)
    before=records(board)
    outer=exterior(board,rect)
    k.ZONE_FILLER(board).Fill(board.Zones())
    if not same_fills(outer,exterior(board,rect)):
        raise ValueError('Refill changes external zones. Refill and save the input first.')
    initial=drc(src)
    if initial['unconnected_items'] or initial.get('schematic_parity'):
        raise ValueError('Area routing requires full connectivity and schematic parity')
    masks=contacts.windows(board,cfg.get('contact_refs',[]))
    masks.update(contacts.stored(board))
    masks.update(bad_masks(board,initial))
    held,maskfills=mask_copper(board,masks)
    skip=set(frozen.get('copper',{}))|set(cfg.get('pair',[]))|set(cfg.get('sensitive',[]))
    if four:
        skip.update(['GND',*cfg['partial']])
    items=list(plans(board,rect,cfg,held,skip))
    from grid_rules import priorities
    ranks=priorities(cfg)
    items.sort(key=lambda p:ranks.get(p["net"],0))
    log=dict(area_mm=selection,trials=items,accepted=False)
    def save():
        (out/'area.json').write_text(json.dumps(log,indent=2,ensure_ascii=False))
    save()
    if not items:
        notify('area_skip')
        raise ValueError('No eligible on-grid chains. Enlarge the selection or check the grid origin.')
    # KiCad owns project settings by path. Loading a second instance of the
    # same path can invalidate the first board's zone filler.
    def separate(name):
        folder=out/name
        folder.mkdir()
        return snapshot(src,folder)
    base=header(separate('obstacles'),cfg,rect,four)
    exe=out/'router'
    subprocess.run(['g++','-O3','-std=c++17',NATIVE/('grid.cpp' if four else 'grid2.cpp'),'-o',exe],check=True)
    changes=[]
    for i,plan in enumerate(items):
        notify('area',step=i+1,total=len(items),net=plan['net'])
        folder=out/str(i)
        folder.mkdir()
        paths=search(board,exe,base,cfg,four,plan,folder,seed)
        plan['status']=attempt(board,plan,paths,cfg,four,rect) if paths else 'unreachable'
        if plan['status']=='changed':
            k.ZONE_FILLER(board).Fill(board.Zones())
            current,filled=mask_copper(board,masks)
            if not same_fills(outer,exterior(board,rect)):
                plan['status']='external fill'
            elif current!=held or not same_fills(maskfills,filled):
                plan['status']='contact window'
            if plan['status']!='changed':
                board=replay(separate(f'restore-{i}'),changes,cfg,four)
        if plan['status']=='changed':
            changes.append((plan,paths))
    save()
    if not changes:
        notify('area_skip')
        raise ValueError('No safe improvement in selection. Source preserved.')
    def validate(b,removed):
        check(b,rect,before,removed,outer)
        if frozen:
            verify(b,frozen)
        current,filled=mask_copper(b,masks)
        if current!=held or not same_fills(maskfills,filled):
            raise ValueError('Contact copper changed')
        state=view(b,profile)
        if state['parts']!=original['parts'] or state['issues']:
            raise ValueError('Placement or profile changed')
    removed={key for plan,_ in changes for key in plan['remove']}
    k.ZONE_FILLER(board).Fill(board.Zones())
    validate(board,removed)
    candidate=copy_project(src,out/'candidate')
    k.SaveBoard(str(candidate),board,True)
    report=out/'report'
    config=out/'profile.json'
    config.write_text(json.dumps(profile))
    status=subprocess.run([sys.executable,'-B',HOME/'assist.py',candidate,report,
                           '--base',src,'--profile',config]).returncode
    final=report/src.name
    if status not in (0,2) or not (report/'metrics.json').is_file():
        raise RuntimeError('Area audit failed')
    result=drc(final)
    if result['unconnected_items'] or result.get('schematic_parity') or signature(result)-signature(initial):
        raise ValueError('Area result failed DRC or connectivity check')
    saved=k.LoadBoard(str(final))
    validate(saved,removed)
    k.ZONE_FILLER(saved).Fill(saved.Zones())
    validate(saved,removed)
    if cfg.get('contact_refs'):
        contacts.audit(saved,cfg,report/'contacts.json')
    log.update(accepted=True,changed=len(changes),retained=len(before)-len(removed))
    save()
    notify('area_summary',changed=log['changed'],retained=log['retained'])
    (report/('grid.json' if four else 'grid2.json')).write_text(json.dumps(cfg,indent=2))
    (report/'profile.json').write_text(json.dumps(profile,indent=2,ensure_ascii=False))
    if frozen:
        (report/'critical.json').write_text(json.dumps(frozen,indent=2))
    return report,final
