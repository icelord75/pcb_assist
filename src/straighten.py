"""Local track simplification on a disposable board, in nm."""
from collections import Counter
from functools import lru_cache
import json
import math
from pathlib import Path
import subprocess
import sys

import pcbnew as k
import area
import class_widths
import contacts
import drc_key
import barriers
from assist import changed,view,snapshot
from decouple import supply
from detour import drc as full_drc
from freeze import verify
import net_classes
import spoke_guard
from optimize import (Space,alternatives,bends,teeth,length,shorts,chains,ends,uid,
                      mask_copper,bad_masks,same_fills,protected_items,check_key,
                      violations,metrics,copy_project,cells)


def score(path):
    return teeth(path),len(path)-1,shorts(path),length(path)


def better(new,old):
    return (new[:3]<old[:3] and all(a<=b for a,b in zip(new[:3],old[:3]))
            and new[3]<=old[3]+.01)


def proposals(old):
    yield from bends(old[0],old[-1],len(old)-1)
    # Allow the first or last bend to slide, preserving the original heading.
    if len(old)<4:
        return
    for pts in (old,old[::-1]):
        a,b=pts[:2]
        dx,dy=b[0]-a[0],b[1]-a[1]
        size=max(abs(dx),abs(dy))
        if not size or (dx and dy and abs(dx)!=abs(dy)):
            continue
        for shift in (-800000,-500000,-300000,-200000,-100000,-50000,
                       50000,100000,200000,300000,500000,800000):
            if size+shift<=150000:
                continue
            mid=(b[0]+dx*shift//size,b[1]+dy*shift//size)
            for tail in alternatives(mid,pts[-1]):
                path=[a]+tail
                yield path if pts is old else path[::-1]


def clean(path,clear):
    clear=lru_cache(None)(clear)
    path=list(path)
    for _ in range(3):
        changed=False
        for i in range(len(path)-2,-1,-1):
            for j in range(min(i+10,len(path)-1),i+1,-1):
                old=path[i:j+1]
                left,right=path[max(0,i-2):i],path[j+1:j+3]
                prev=score(left+old+right)
                if j-i==2:
                    choices=alternatives(old[0],old[-1])
                else:
                    choices=proposals(old)
                possible=[]
                for q in choices:
                    if len(q)>len(old) or q==old:
                        continue
                    local=left+q+right
                    if any((b[0]-a[0])*(c[0]-b[0])+(b[1]-a[1])*(c[1]-b[1])<=0
                           for a,b,c in zip(local,local[1:],local[2:]) if b in q):
                        continue
                    candidate=score(local)
                    if better(candidate,prev):
                        possible.append((candidate,q))
                for _,q in sorted(possible):
                    if all(clear(a,b) for a,b in zip(q,q[1:])):
                        path[i:j+1]=q
                        changed=True
                        break
                else:
                    continue
                break
        if not changed:
            break
    return path


def patches(board,space,held,skip,rect,net):
    for group,path,*_ in chains(board,skip,exact=True):
        t=group[0]
        name=t.GetNetname()
        if (net and name!=net) or len(group)<2 or len(set(path))!=len(path):
            continue
        layer=t.GetLayer()
        width=t.GetWidth()
        edge={frozenset(ends(obj)):obj for obj in group}
        if len(edge)!=len(group):
            continue
        def clear(a,b):
            if rect:
                l,y,r,z=rect
                if any(2*min(x-l,r-x,v-y,z-v)<=width for x,v in (a,b)):
                    return False
            return space.clear(t,layer,a,b,width)
        chunks=[]
        current=[]
        for a,b in zip(path,path[1:]):
            obj=edge[frozenset((a,b))]
            if uid(obj) in held or (rect and not area.inside(obj,rect)):
                current=[]
                continue
            if not current:
                current=[a]
                chunks.append(current)
            current.append(b)
        updated=list(path)
        for chunk in reversed(chunks):
            if len(chunk)<3:
                continue
            part=clean(chunk,clear)
            if teeth(part) or shorts(part):
                alt=clean(chunk[::-1],clear)[::-1]
                if score(alt)<score(part):
                    part=alt
            if part==chunk:
                continue
            i=path.index(chunk[0])
            updated[i:i+len(chunk)]=part
        if updated==path or not better(score(updated),score(path)):
            continue
        if len(set(updated))!=len(updated):
            continue
        add=[]
        old=dict(edge)
        for a,b in zip(updated,updated[1:]):
            if old.pop(frozenset((a,b)),None) is None:
                add.append((a,b))
        if not old or not add:
            continue
        # Reserve new geometry before evaluating other nets.
        for a,b in add:
            space.insert(t,layer,a,b,width//2)
        yield dict(net=name,layer=layer,width=width,remove=[uid(x) for x in old.values()],
                   add=add,before=score(path),after=score(updated))


def apply(board,changes):
    remove={i for p in changes for i in p['remove']}
    for t in list(board.GetTracks()):
        if uid(t) in remove:
            board.Delete(t)
    created={}
    for p in changes:
        for a,b in p['add']:
            t=k.PCB_TRACK(board)
            t.SetNet(board.FindNet(p['net']))
            t.SetLayer(p['layer'])
            t.SetWidth(p['width'])
            t.SetStart(k.VECTOR2I(*a))
            t.SetEnd(k.VECTOR2I(*b))
            board.Add(t)
            created[uid(t)]=p['net']
    return remove,created


def drc(src):
    if src.with_suffix('.kicad_sch').exists():
        return full_drc(src)
    dst=src.parent/'exhaustive.json'
    drc_key.run(['kicad-cli','pcb','drc','--refill-zones','--all-track-errors',
                 '--severity-all','--format','json','-o',dst,src],stdout=subprocess.DEVNULL)
    return drc_key.load(dst)


def fingerprint(report):
    return Counter(check_key(v) for v in violations(report))


def build_report(cmd,report):
    for attempt in range(2):
        status=subprocess.run(cmd).returncode
        if status in (0,2) and all((report/name).is_file() for name in ('metrics.json','index.html','drc.json')):
            return
        if attempt:
            raise ValueError(f'Missing audit (assist.py exit {status})')
        if report.exists():
            report.rename(report.with_name('incomplete-report'))
        print(f'Retrying incomplete audit (assist.py exit {status})',flush=True)


def run(src,out,selection,rules,profile,frozen,notify,board):
    from board_outline import Outline
    from grid2 import settings
    out.mkdir()
    rect=area.bounds(selection['rect']) if 'rect' in selection else None
    net=selection.get('net')
    if board.GetCopperLayerCount() not in (2,4):
        raise ValueError('Only 2 or 4 layers supported')
    if set(selection)-{'net','rect'} or ('net' in selection and
            (not isinstance(net,str) or not net or not board.FindNet(net))):
        raise ValueError('Invalid smoothing selection')
    cfg=settings(rules) if board.GetCopperLayerCount()==2 else dict(rules)
    if board.GetCopperLayerCount()==2:
        cfg=class_widths.on_board(board,rules,cfg)
    cfg.setdefault('origin',[math.floor(x*20)/20 for x in Outline(board).require().bounds[:2]])
    notify('optimize',stages=['baseline','smooth','final'])
    notify('optimization',stage='baseline')
    if frozen:
        verify(board,frozen)
    project=src.with_suffix('.kicad_pro')
    classes=net_classes.table(board,project)
    original=view(board,profile)
    baseline=drc(src)
    if original['issues'] or baseline['unconnected_items'] or baseline.get('schematic_parity'):
        raise ValueError('Resolve profile, connectivity and parity issues first')
    before=area.records(board)
    previous=metrics(board,{'Power'})
    outer=area.exterior(board,rect) if rect else None
    k.ZONE_FILLER(board).Fill(board.Zones())
    if rect and not same_fills(outer,area.exterior(board,rect)):
        raise ValueError('Refill and save the board before smoothing a region')
    masks=contacts.stored(board)
    masks.update(contacts.windows(board,cfg.get('contact_refs',[])))
    found=bad_masks(board,baseline)
    masks=found.join(masks if found.whole else {**masks,**found})
    mask_ids,fill=mask_copper(board,masks)
    held=set(mask_ids)
    held.update(protected_items(baseline))
    held.update(uid(t) for t in board.GetTracks() if t.GetClass()!='PCB_VIA' and t.HasSolderMask())  # New tracks have no opening.
    # Preserve the clearance halo around the boundary so a refill cannot
    # cut a new channel just outside the chosen rectangle.
    if rect:
        margin=max([cfg.get('gap_mm',0),.25]+[c.get('clearance',0) for c in classes.values()])
        m=k.FromMM(margin)
        x,y,u,v=rect
        inner=(x+m,y+m,u-m,v-m)
    else:
        inner=None
    skip=set(frozen.get('copper',{}))|set(profile.get('power_widths',{}))
    for key in ('power','sensitive','pair','partial'):
        skip.update(cfg.get(key,[]))
    skip.update(z.GetNetname() for z in board.Zones())
    for t in board.GetTracks():
        n=t.GetNetname()
        leaf=n.upper().split('/')[-1]
        if (net_classes.member(t.GetNetClassName(),{'Power'}) or supply(leaf) or leaf.startswith('+')
                or leaf in ('GND','VSS','VBUS','VOUT')):
            skip.add(n)
    space=Space(board,classes)
    space.floor=k.FromMM(cfg.get('gap_mm',0))
    space.edge_floor=k.FromMM(cfg.get('edge_mm',0))
    space.gap=max(space.gap,space.floor,space.edge_floor)
    for l,x,y,r,z in masks.values():
        a,b=(x-350000,y-350000),(r+350000,z+350000)
        for cell in cells(a,b,0):
            space.index[l,cell].append((None,a,b,0,0,True))
    # The same spokes as in optimize.py. KiCad does not report a pad that has lost all of them.
    spokes=spoke_guard.Guard(src,board)
    for ray in spokes.rays:
        space.spoke(*ray)
    notify('optimization',stage='smooth')
    plans=list(patches(board,space,held,skip,inner,net))
    log=dict(selection=selection,before=previous,candidates=len(plans),rejected=[])
    winner=src
    accepted=[]
    removed=set()
    expected=before

    def guard(b,deleted,records):
        if frozen:
            verify(b,frozen)
        actual=area.records(b)
        if actual!=records or any(actual.get(i)!=v for i,v in before.items() if i not in deleted):
            raise ValueError('Unexpected copper change')
        if rect:
            area.check(b,rect,before,deleted,outer)
        if masks:
            ids,fills=mask_copper(b,masks)
            if ids!=mask_ids or not same_fills(fill,fills):
                raise ValueError('Contact window changed')
        data=view(b,profile)
        if data['issues'] or changed(original,data,'parts','pad_shapes','contours'):
            raise ValueError('Profile or geometry changed')
        if barriers.worse(original,data) or barriers.intruders(src,b):
            raise ValueError('A wide gap between nets would shrink')
        current=metrics(b,{'Power'})
        if (current['vias']!=previous['vias'] or
                any(current[key]>previous[key] for key in ('length','short','teeth','tracks'))):
            raise ValueError('Routing metrics regressed')
        return current

    for trial in range(5):
        if not plans:
            break
        candidate=copy_project(src,out/f'trial-{trial}')
        scratch=out/f'source-{trial}'
        scratch.mkdir()
        b=k.LoadBoard(str(snapshot(src,scratch)))
        deleted,created=apply(b,plans)
        records=area.records(b)
        k.ZONE_FILLER(b).Fill(b.Zones())
        cut=spokes.worse(b)
        if cut:
            fresh=[t for t in b.GetTracks() if uid(t) in created]
            bad=set().union(*(spoke_guard.near(b,p,l,fresh) for p,l in cut))
            log['rejected'].append(dict(reason='thermal spokes',nets=sorted(bad)))
            keep=[p for p in plans if p['net'] not in bad]
            if len(keep)==len(plans):
                break
            plans=keep
            continue
        bad=set(barriers.intruders(src,b).values())
        if bad:
            log['rejected'].append(dict(reason='wide gap',nets=sorted(bad)))
            keep=[p for p in plans if p['net'] not in bad]
            if len(keep)==len(plans):
                break
            plans=keep
            continue
        k.SaveBoard(str(candidate),b,True)
        b=k.LoadBoard(str(candidate))
        audit=drc(candidate)
        extra=drc_key.extra(audit,baseline,fingerprint,masks)
        if extra:
            ids={item['uuid'] for v in violations(audit) if check_key(v) in extra for item in v['items']}
            bad={created[i] for i in ids if i in created}
            bad.update(p.GetNetname() for p in b.GetPads() if uid(p) in ids)
            log['rejected'].append(dict(reason='DRC',nets=sorted(bad)))
            keep=[p for p in plans if p['net'] not in bad]
            if len(keep)==len(plans):
                break
            plans=keep
            continue
        try:
            guard(b,deleted,records)
            k.ZONE_FILLER(b).Fill(b.Zones())
            guard(b,deleted,records)
        except ValueError as exc:
            log['rejected'].append(dict(reason=str(exc)))
            break
        winner,accepted,removed,expected=candidate,plans,deleted,records
        break
    notify('optimization',stage='final')
    report=out/'report'
    config=out/'profile.json'
    config.write_text(json.dumps(profile))
    cmd=[sys.executable,'-B',Path(__file__).with_name('assist.py'),winner,report,'--base',src,'--profile',config]
    build_report(cmd,report)
    final=report/src.name
    audit=drc(final)
    if drc_key.extra(audit,baseline,fingerprint,masks) if accepted else drc_key.new(audit,baseline,fingerprint):
        raise ValueError('New final DRC issues')
    saved=k.LoadBoard(str(final))
    if accepted:
        guard(saved,removed,expected)
    k.ZONE_FILLER(saved).Fill(saved.Zones())
    after=guard(saved,removed,expected)
    if cfg.get('contact_refs'):
        contacts.audit(saved,cfg,out/'contacts.json')
    log.update(after=after,accepted=len(accepted),changes=accepted,retained=len(before)-len(removed))
    (out/'summary.json').write_text(json.dumps(log,indent=2,ensure_ascii=False))
    notify('straightened',before=previous,after=after,count=len(accepted),declined=len(log['rejected']))
    return report,final
