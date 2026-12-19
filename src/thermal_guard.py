"""Try local routing changes before thermal overrides, only on fresh snapshots."""
import subprocess
from datetime import date
import json
import math
import shutil

import pcbnew as k
from copper import point_distance
from finish_ground import thermal_text
from optimize import Space, uid, ends, replace, interior_nodes, bad_masks, mask_copper, same_fills


def failed(report):
    return [v for v in report['violations'] if v['type']=='starved_thermal']


def targets(board, report, skip):
    pads = {uid(p):p for p in board.GetPads() if p.GetNetname() and
            p.GetNetname() not in skip and not p.IsLocked() and not p.GetParentFootprint().IsLocked()}
    zones = {uid(z):z for z in board.Zones() if not z.GetIsRuleArea() and not z.IsLocked()}
    for row in failed(report):
        items = {i['uuid'] for i in row['items']}
        if len(items & pads.keys()) != 1 or len(items & zones.keys()) != 1:
            continue
        p = pads[next(iter(items & pads.keys()))]
        z = zones[next(iter(items & zones.keys()))]
        if p.GetNetname()==z.GetNetname():
            yield p,z


def dogleg(a,b,center,offset):
    """Move just the obstructing portion of an axial track; retain its endpoints."""
    if a[0]!=b[0] and a[1]!=b[1]:
        return
    axis = int(a[0]==b[0])
    along,normal = axis,1-axis
    if a[along]>b[along]:
        a,b=b,a
    shift = offset if center[normal]<=a[normal] else -offset
    lo = max(a[along], center[along]-1200000-offset)
    hi = min(b[along], center[along]+1200000+offset)
    if hi-lo<2*offset+150000:
        return
    def pt(x,y):
        return (y,x) if axis else (x,y)
    y = a[normal]
    path = [a,pt(lo,y),pt(lo+offset,y+shift),pt(hi-offset,y+shift),pt(hi,y),b]
    return [v for i,v in enumerate(path) if not i or path[i-1]!=v]


def bypass(board, pairs, cfg, skip, offset):
    space = Space(board,{})
    space.floor = k.FromMM(cfg['gap_mm'])
    space.edge_floor = k.FromMM(cfg['edge_mm'])
    space.gap = max(space.gap,space.floor,space.edge_floor)
    nodes = set(interior_nodes(board))
    tracks = {uid(t):t for t in board.GetTracks() if t.GetClass()=='PCB_TRACK'
              and not t.IsLocked() and t.GetNetname() not in skip
              and not any((t.GetNetname(),a) in nodes for a in ends(t))}
    edits = []
    for pad,zone in pairs:
        center = tuple(pad.GetPosition())
        reach = max(pad.GetSize())/2 + zone.GetThermalReliefGap() + zone.GetThermalReliefSpokeWidth()
        candidates = []
        for key,t in tracks.items():
            layer = t.GetLayer()
            if not zone.IsOnLayer(layer) or not pad.IsOnLayer(layer) or t.GetNetname()==pad.GetNetname():
                continue
            a,b = ends(t)
            distance = point_distance(center,a,b)
            if distance > reach+t.GetWidth()/2:
                continue
            path = dogleg(a,b,center,offset)
            if not path or min(point_distance(center,u,v) for u,v in zip(path,path[1:]))<=distance:
                continue
            if all(space.clear(t,layer,u,v,t.GetWidth()) for u,v in zip(path,path[1:])):
                candidates.append((distance, a, b, key, path))
        if candidates:
            _,_,_,key,path = min(candidates)
            t = tracks.pop(key)
            edits.append(dict(pad=uid(pad),track=key,path_nm=path))
            replace(board,space,[t],path,t.GetLayer())
    return edits


def parameters(board, pairs, cfg, angle, nominal):
    floor = max(cfg['width_mm'], k.ToMM(board.GetDesignSettings().m_TrackMinWidth))
    changes = {}
    for pad,zone in pairs:
        minimum = max(floor,k.ToMM(zone.GetMinThickness()))
        width = min(minimum if nominal is None else nominal,k.ToMM(zone.GetThermalReliefSpokeWidth()))
        gap = k.ToMM(zone.GetThermalReliefGap())
        if nominal is not None:
            gap = min(max(nominal,cfg['gap_mm']),gap)
        if width<minimum or gap<cfg['gap_mm']:
            continue
        changes.setdefault(uid(pad),set()).add((width,angle,gap))
    return {key:next(iter(values)) for key,values in changes.items() if len(values)==1}


def acceptable(old,new,checks=None):
    if checks is None:
        from grid2 import diagnostics as checks
    return len(failed(new))<len(failed(old)) and not (checks(new)-checks(old))


def protect(pcb,cfg,skip=(),via_limit=None):
    """Promote only independently verified improvements. Never change zone rules."""
    initial = json.loads((pcb.parent/'refill.json').read_text())
    if not failed(initial):
        return
    from finish import audit, clone, load
    from area import records
    from reroute4 import locked_signature
    from grid2 import diagnostics
    import contacts, stitch, finish_ground
    import run_workspace
    from pathlib import Path
    destination = pcb.parent/'thermal'
    if any(path in destination.resolve().parents for path in (Path('/tmp'),Path.home()/'tmp')):
        root = destination
        root.mkdir()
    else:
        root = run_workspace.start(destination)
        print('Thermal trials ·',root,flush=True)
    current = clone(pcb,root/'original')
    report = audit(current,False)
    original = load(current)
    locks = locked_signature(original)
    masks = bad_masks(original,report)
    masks.update(contacts.stored(original))
    masks.update(contacts.windows(original,cfg.get('contact_refs',[])))
    held,fills = mask_copper(original,masks) if masks else (set(),{})
    def checks(data):
        if not masks:
            return diagnostics(data)
        from finish import signature
        return signature(data,masks)

    skip = set(skip) | {t.GetNetname() for t in original.GetTracks() if t.IsLocked()}
    if cfg.get('contact_refs'):
        skip.update(t.GetNetname() for t in original.GetPads()
                    if t.GetParentFootprint().GetReference() in cfg['contact_refs'])
    history = []
    sites = []
    attempted = set()
    def trial(stage,offset=0,angle=45,nominal=.32,subset=None):
        nonlocal current,report
        board = load(current)
        pairs = [(p,z) for p,z in targets(board,report,skip) if subset is None or uid(p) in subset]
        if not pairs:
            return
        entry = dict(stage=stage,before=len(failed(report)),accepted=False)
        history.append(entry)
        if stage=='stitch':
            chosen = [s for s in sites if subset is None or s['pad'] in subset]
            touched = {s['pad'] for s in chosen}
            entry.update(sites=chosen)
            added = stitch.insert(board,'GND',cfg,[s['xy'] for s in chosen])
        elif stage=='route':
            edits = bypass(board,pairs,cfg,skip,offset)
            touched = {e['pad'] for e in edits}
            entry.update(edits=edits,offset_nm=offset)
            if not edits:
                return
        else:
            text = current.read_text()
            changes = parameters(board,pairs,cfg,angle,nominal)
            touched = set()
            for key,(w,a,g) in changes.items():
                updated = thermal_text(text,[key],w,a,g)
                if updated!=text:
                    touched.add(key)
                    text = updated
            entry.update(pads={key:val for key,val in changes.items() if key in touched})
            import hashlib
            digest = hashlib.sha256(text.encode()).digest()
            if digest in attempted or text==current.read_text():
                return
            attempted.add(digest)
            if not touched:
                return
        path = clone(current,root/f'{len(history):02}-{stage}')
        tag = date.today().strftime('.bak-%Y%m%d-thermal')
        shutil.copy2(path,str(path)+tag)
        if stage!='bridges':
            k.SaveBoard(str(path),board,True)
        else:
            path.write_text(text)
        try:
            result = audit(path)
        except (subprocess.SubprocessError, json.JSONDecodeError) as exc:
            entry['audit_error']=str(exc)
            return
        entry['after'] = len(failed(result))
        # Unhelpful changes must not piggyback on a successful trial.
        still = {i['uuid'] for row in failed(result) for i in row['items']}
        useful = touched-still
        if useful != touched:
            if useful:
                trial(stage,offset,angle,nominal,useful)
            return
        if not acceptable(report,result,checks):
            return
        saved = load(path)
        if locked_signature(saved)!=locks or records(saved)!=records(board):
            return
        if masks:
            ids,polys = mask_copper(saved,masks)
            if ids!=held or not same_fills(fills,polys):
                entry['rejected']='contact copper changed'
                return
        try:
            if stage=='stitch':
                stitch.verify_bridges(saved,'GND',added)
            if cfg.get('contact_refs'):
                contacts.audit(saved,cfg,path.parent/'contacts.json')
        except ValueError as exc:
            entry['rejected']=str(exc)
            return
        try:
            reopened = audit(path,False)
        except (subprocess.SubprocessError,json.JSONDecodeError) as exc:
            entry['audit_error']=str(exc)
            return
        if checks(result)!=checks(reopened):
            return
        entry['accepted']=True
        current,report=path,reopened

    for offset in (300000,150000,500000):
        if failed(report):
            trial('route',offset)
    if (failed(report) and original.GetCopperLayerCount()==2 and 'GND' not in skip
            and not cfg.get('contact_refs')):
        limit = 8
        if via_limit is not None:
            limit = min(limit, max(0,via_limit-sum(t.GetClass()=='PCB_VIA' for t in original.GetTracks())))
        sites = finish_ground.via_sites(load(current),report,cfg,limit)
        if sites:
            trial('stitch')
    for nominal,angle in ((.32,45),(.32,0),(.26,45),(.26,0),(.4,45),(.32,22.5),(.32,67.5),(.16,0),(.12,0),(.10,0)):
        if failed(report):
            trial('bridges',angle=angle,nominal=nominal)
    # Keep the original gap and rotate minimum-width spokes independently.
    for angle in (0,45,15,75,30,60):
        if failed(report):
            trial('bridges',angle=angle,nominal=None)
    (root/'summary.json').write_text(json.dumps(dict(history=history,selected=current.parent.name,
        before=len(failed(initial)),after=len(failed(report))),indent=2))
    if root!=destination:
        run_workspace.publish(root,destination)
        current = destination/current.relative_to(root)
    if current.parent.name!='original':
        for target,src in ((pcb,current),(pcb.parent/'refill.json',current.parent/'drc.json')):
            shutil.copy2(target,str(target)+date.today().strftime('.bak-%Y%m%d-before-thermal'))
            shutil.copy2(src,target)
