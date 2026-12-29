"""Route both traces on a staged KiCad board or fail without publishing either."""
import json
import math
from pathlib import Path
import sys
import pcbnew as k
import drc_key
from optimize import Space,ends,uid,copy_project,mask_copper,same_fills
from pair_route import settings,solve
import barriers
from assist import changed,view,snapshot
from freeze import verify,capture
from stitch import window_rules
from straighten import drc,fingerprint,build_report,apply
from area import records
import contacts
import net_classes


def terminals(board,n,layer):
    from collections import defaultdict
    adj=defaultdict(list)
    pads=[p for p in board.GetPads() if p.IsOnLayer(layer) and p.GetNetname()==n]
    vias=set()
    for t in board.GetTracks():
        if t.GetNetname()!=n or not t.IsOnLayer(layer):
            continue
        if t.GetClass()=='PCB_VIA':
            vias.add(tuple(t.GetPosition()))
        else:
            a,b=ends(t)
            adj[a].append(b)
            adj[b].append(a)
    out={pos:links[0] for pos,links in adj.items() if len(links)==1 and pos not in vias
         and not any(p.HitTest(k.VECTOR2I(*pos)) for p in pads)}
    for pos in vias-set(adj):
        out[pos]=None
    for p in pads:
        if not any(t.GetNetname()==n and t.IsOnLayer(layer) and t.HitTest(p.GetPosition()) for t in board.GetTracks()) and not any(p.HitTest(k.VECTOR2I(*v)) for v in set(adj)|vias):
            out[tuple(p.GetPosition())]=None
    return out


def search(b,cfg,classes):
    from pair_route import diff,dot
    layer=b.GetLayerID(cfg['layer'])
    if layer not in b.GetEnabledLayers().CuStack():
        raise ValueError('Select an enabled copper layer')
    nets=[cfg['plus'],cfg['minus']]
    anchors=[terminals(b,n,layer) for n in nets]
    if any(len(a)!=2 for a in anchors):
        raise ValueError(f'Expected two free ends on each net on {cfg["layer"]}: '+str([len(a) for a in anchors]))
    (a,c),(p,q)=[sorted(pts,key=lambda t:t[::-1]) for pts in anchors]
    if math.dist(a,q)+math.dist(c,p)<math.dist(a,p)+math.dist(c,q):
        p,q=q,p
    space=Space(b,classes)
    items=[]
    for n in nets:
        t=k.PCB_TRACK(b)
        t.SetLayer(layer)
        t.SetNet(b.FindNet(n))
        items.append(t)
    width=k.FromMM(cfg['width_mm'])
    def clear(i,x,y):
        for v,w in ((x,y),(y,x)):
            neighbor=anchors[i].get(v)
            if neighbor and dot(diff(v,neighbor),diff(w,v))<=0:
                return False
        return space.clear(items[i],layer,x,y,width)
    return solve((a,p),(c,q),cfg,clear)


def openings(board,report,nets):
    names={uid(t):t.GetNetname() for t in [*board.GetTracks(),*board.GetPads()]}
    count={n:0 for n in nets}
    for row in report['unconnected_items']:
        affected={names.get(v['uuid']) for v in row['items']}
        for n in affected.intersection(nets):
            count[n]+=1
    return count


def run(src,out,raw,rules,profile,frozen,notify,board):
    cfg=settings(raw)
    nets=[cfg['plus'],cfg['minus']]
    if frozen:
        verify(board,frozen)
        if set(nets).intersection(frozen['copper']):
            raise ValueError('Pair is frozen in critical.json')
    out.mkdir()
    notify('audit')
    base=drc(src)
    if base.get('schematic_parity') or any(v!=1 for v in openings(board,base,nets).values()):
        raise ValueError('Each selected net needs exactly one open connection and a matching schematic if supplied')
    before=records(board)
    original=view(board,profile)
    masks=contacts.stored(board)
    masks.update(contacts.windows(board,rules.get('contact_refs',[])))
    k.ZONE_FILLER(board).Fill(board.Zones())
    old,fill=mask_copper(board,masks)
    pro=src.with_suffix('.kicad_pro')
    classes=net_classes.table(board,pro)
    rows=search(board,cfg,classes)
    layer=board.GetLayerID(cfg['layer'])
    width=k.FromMM(cfg['width_mm'])
    log=dict(settings=cfg,candidates=len(rows),rejected=[])
    def save():
        (out/'summary.json').write_text(json.dumps(log,indent=2,ensure_ascii=False))

    def guard(b,expected):
        if frozen:
            verify(b,frozen)
        current=records(b)
        if current!=expected or any(current.get(i)!=v for i,v in before.items()):
            raise ValueError('Existing copper changed')
        actual,polys=mask_copper(b,masks)
        if actual!=old or not same_fills(fill,polys):
            raise ValueError('Contact window changed')
        data=view(b,profile)
        if data['issues'] or changed(original,data,'parts','pad_shapes','contours'):
            raise ValueError('Profile or footprint changed: '+str(data['issues'][:2]))
        if barriers.worse(original,data) or barriers.intruders(src,b):
            raise ValueError('A wide gap between nets would shrink')

    def check(b,data):
        if drc_key.extra(data,base,fingerprint) or any(openings(b,data,nets).values()):
            raise ValueError('New DRC findings or open pair')
        if len(data['unconnected_items'])!=len(base['unconnected_items'])-2:
            raise ValueError('Unexpected change in connectivity')

    for trial,row in enumerate(rows):
        scratch=out/f'base-{trial}'
        scratch.mkdir()
        b=k.LoadBoard(str(snapshot(src,scratch)))
        changes=[dict(net=n,layer=layer,width=width,remove=[],add=list(zip(path,path[1:])))
                 for n,path in zip(nets,row['paths'])]
        _,created=apply(b,changes)
        for t in b.GetTracks():
            if uid(t) in created:
                t.SetLocked(True)
        expected=records(b)
        k.ZONE_FILLER(b).Fill(b.Zones())
        dest=copy_project(src,out/f'trial-{trial}')
        k.SaveBoard(str(dest),b,True)
        try:
            check(b,drc(dest))
            b=k.LoadBoard(str(dest))
            guard(b,expected)
            k.ZONE_FILLER(b).Fill(b.Zones())
            guard(b,expected)
        except ValueError as exc:
            log['rejected'].append(str(exc))
            continue
        break
    else:
        save()
        raise ValueError('No verified coupled route. Check endpoints, clearances, skew and coverage. '+str(log['rejected'][:1]))
    config=out/'profile.json'
    config.write_text(json.dumps(profile))
    report=out/'report'
    pair_result=out/'pair.json'
    pair_result.write_text(json.dumps(dict(settings=cfg,result=row)))
    build_report([sys.executable,'-B',Path(__file__).with_name('assist.py'),dest,report,
                  '--base',src,'--profile',config,'--pair-result',pair_result],report)
    final=report/src.name
    result=k.LoadBoard(str(final))
    check(result,drc(final))
    guard(result,expected)
    k.ZONE_FILLER(result).Fill(result.Zones())
    guard(result,expected)
    if rules.get('contact_refs'):
        contacts.audit(result,window_rules(board,rules),out/'contacts.json')
    locked=set(frozen.get('copper',{}))
    for net in nets:
        if all(t.IsLocked() for t in result.GetTracks() if t.GetNetname()==net):
            locked.add(net)
    if locked:
        snapshot_data=capture(result,sorted(locked),require_locks=True)
        verify(result,snapshot_data)
        (report/'critical.json').write_text(json.dumps(snapshot_data,indent=2,ensure_ascii=False))
    (report/'profile.json').write_text(json.dumps(profile,ensure_ascii=False,indent=2))
    if rules:
        filename='grid2.json' if board.GetCopperLayerCount()==2 else 'grid.json'
        updated=dict(rules)
        if filename=='grid.json':
            updated['partial']=[n for n in rules.get('partial',[]) if n not in locked]
        (report/filename).write_text(json.dumps(updated,ensure_ascii=False,indent=2))
    log.update(result=row,retained=len(before),added=len(created))
    save()
    notify('paired',**{key:v for key,v in row.items() if key!='paths'})
    return report,final
