"""Try local routing changes before thermal overrides, only on fresh snapshots."""
import subprocess
from datetime import date
import json
import math
import shutil
import time

import pcbnew as k
import barriers
import desktop_runtime
import drc_key
from copper import point_distance
from finish_ground import thermal_text
import limited
import pour_ways
from project_paths import NATIVE
import sides
import spokes
from optimize import Space, uid, ends, replace, interior_nodes, bad_masks, mask_copper, same_fills


LAST = 1800  # seconds after which no further pad is taken to pour_ways.py
GAP = 'a wide gap between nets would shrink'
ROUNDS = dict(detour=2,link=4)  # tries for one error


def failed(report):
    return [v for v in report['violations'] if v['type']=='starved_thermal']


def targets(board, report, skip, locked=False):
    """[(pad, zone)] of the errors. locked: also pads of locked parts, for repairs that leave the part as it is."""
    pads = {uid(p):p for p in board.GetPads() if p.GetNetname() and p.GetNetname() not in skip
            and (locked or not p.IsLocked() and not p.GetParentFootprint().IsLocked())}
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


def vias_of(board):
    return sum(t.GetClass()=='PCB_VIA' for t in board.GetTracks())


def room(board, cfg):
    space = Space(board,{})
    space.floor = k.FromMM(cfg['gap_mm'])
    space.edge_floor = k.FromMM(cfg['edge_mm'])
    space.gap = max(space.gap,space.floor,space.edge_floor)
    return space


def bypass(board, pairs, cfg, skip, offset):
    space = room(board,cfg)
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


def stub(board, space, pad, zone, layer, floor):
    """A short track from the pad into the pour where KiCad draws no spoke, None if there is no room.

    KiCad counts such a track as a spoke. It has to be a connection of its own: in a pocket of the pour that leads nowhere
    it would only silence the error.
    """
    at = pad.GetPosition()
    full,gap = spokes.relief(pad,zone,layer)
    around = spokes.shape(pad,layer,max(gap,50000))
    middle = spokes.shape(pad,layer,max(gap,50000)//2)
    pour = [p for p,_ in spokes.outlines(zone,layer) if p.Collide(around,0)]
    if not pad.HitTest(at):
        return
    track = k.PCB_TRACK(board)
    track.SetLayer(layer)
    track.SetNet(pad.GetNet())
    track.SetStart(at)
    found = []
    for width in sorted({w for w in (full,400000,300000,floor) if floor<=w<=full},reverse=True):
        for step in range(72):
            x,y = math.cos(step*math.pi/36),math.sin(step*math.pi/36)
            line = [at+k.VECTOR2I(round(r*x),round(r*y)) for r in range(0,4000001,50000)]
            across = next((q for q in line if not middle.Collide(q,0)),None)
            line = [q for q in line if not around.Collide(q,0)][:30]
            end = next((q for q in line if any(p.Contains(q) and not p.CollideEdge(q,None,50000) for p in pour)),None)
            if end and space.clear(track,layer,(at.x,at.y),(end.x,end.y),width):
                free = next((d for d in range(0,width,25000) if any(p.Collide(across,d) for p in pour)),width)
                found.append((free<width//2+50000,-width,-free,step,end))
    for _,width,_,_,end in sorted(found,key=lambda row:row[:4])[:12]:
        track.SetEnd(end)
        track.SetWidth(-width)
        board.Add(track)
        if spokes.sound(board,pad,{(layer,spokes.key(zone))}):
            space.add(track)
            return track
        board.Remove(track)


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


def override(text, changes):
    for key,(width,angle,gap) in changes.items():
        text = thermal_text(text,[key],width,angle,gap)
    return text


def acceptable(old,new,checks=None,masks=()):
    if checks is None:
        from grid2 import diagnostics as checks
    return len(failed(new))<len(failed(old)) and not drc_key.extra(new,old,checks,masks)


def protect(pcb,cfg,skip=(),via_limit=None,floor=None):
    """Promote only independently verified improvements. Never change zone rules. floor: narrowest spoke, default width_mm."""
    initial = json.loads((pcb.parent/'refill.json').read_text())
    if not failed(initial):
        return
    reason = spokes.unmeasured(pcb)
    if reason:
        # Without the real relief a repair cannot be told from a hidden error. Leave it visible.
        print(f'Thermal repair skipped: {reason}',flush=True)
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
    def within(entry,function,*args,**options):
        """Zone fills of one variant in a child process. None if KiCad hangs or crashes there.

        A variant is a bonus. Whatever goes wrong in it must not cost the finished route.
        """
        try:
            return limited.run(function,*args,**options)
        except Exception as exc:
            entry['fill_error']=f'{type(exc).__name__}: {exc}'
            print(f"Thermal variant skipped: {entry['fill_error']}",flush=True)
    sites = []
    table = spokes.survey(original)
    cut = spokes.cut_off(original,table)
    need = spokes.required(original)
    attempted = set()
    exe,tried,late = None,None,set()
    def close(board,touched):
        """The pads of touched whose new copper comes too close to another group of nets."""
        ids = barriers.intruders(pcb,board)
        spots = [i.GetPosition() for i in board.GetTracks() if uid(i) in ids]
        at = {uid(p):p.GetPosition() for p in board.GetPads() if uid(p) in touched}
        if ids and not (spots and at):
            return set(touched)
        return {min(sorted(at),key=lambda key:math.dist(tuple(at[key]),tuple(s))) for s in spots}
    def trial(stage,offset=0,angle=45,nominal=.32,subset=None,job=None,again=()):
        """job and again: one error for detour and link, and what has been tried for it. The next again is left in tried, None if there is no more."""
        nonlocal current,report,table,exe,tried
        tried = None
        board = load(current)
        # Tracks and vias beside a locked part do not change it.
        pairs = [(p,z) for p,z in targets(board,report,skip,stage in ('route','stub','detour','link')) if subset is None or uid(p) in subset]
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
        elif stage in ('detour','link'):
            copy = clone(current,root/f'{len(history):02}-{stage}-search')
            untouched = copy.read_bytes()
            if stage=='detour':
                if exe is None:
                    exe = pcb.parent/'router'  # that of the route, if there is one
                    if not exe.is_file():
                        exe = desktop_runtime.program(NATIVE/'grid2.cpp',root/'router')
                ask = pour_ways.detour,copy,job,cfg,exe,skip,held,again
            else:
                stubs,refused = again or (False,())
                ask = pour_ways.link,copy,job,cfg,2 if via_limit is None else min(2,via_limit-vias_of(board)),k.FromMM(floor or cfg['width_mm']),stubs,refused
            entry.update(pad=job[0],layer=board.GetLayerName(job[1]))
            found = within(entry,*ask,reset=lambda:copy.write_bytes(untouched))
            if not found:
                return
            tried = found.pop('tried',None)
            entry.update(found)
            if stage=='link':
                tried = (stubs,(*refused,found['xy_mm'])) if 'why' not in found else (True,refused) if tried and not stubs else None
            if 'why' in found:
                return
            board,touched,added = load(copy),{job[0]},set(found.get('vias',()))
        elif stage=='stub':
            space,touched,made = room(board,cfg),set(),[]
            least = k.FromMM(floor or cfg['width_mm'])
            for p in {uid(p):p for p,_ in pairs}.values():
                for layer,name in sorted(spokes.marked(board,report)[uid(p)]):
                    if layer!=sides.LAYERS.get(cfg.get('side'),layer):
                        continue
                    z = next(z for z in spokes.zones(board,p,layer) if spokes.key(z)==name)
                    t = stub(board,space,p,z,layer,max(least,z.GetMinThickness()))
                    if t:
                        touched.add(uid(p))
                        made.append(dict(pad=uid(p),layer=board.GetLayerName(layer),end_nm=ends(t)[1],width_nm=t.GetWidth()))
            entry.update(stubs=made)
            if not made:
                return
        else:
            text = current.read_text()
            if stage=='rotate':
                wanted = {key:on for key,on in spokes.marked(board,report).items()
                          if key in {uid(p) for p,_ in pairs}}
                scratch = clone(current,root/f'{len(history):02}-angles')
                scratch.write_text(text)
                changes = within(entry,spokes.rotations,scratch,wanted,override,reset=lambda:scratch.write_text(text))
                if changes is None:
                    return
            else:
                changes = parameters(board,pairs,dict(cfg,width_mm=floor or cfg['width_mm']),angle,nominal)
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
        marks = spokes.marked(board,report)
        path = clone(current,root/f'{len(history):02}-{stage}')
        tag = date.today().strftime('.bak-%Y%m%d-thermal')
        shutil.copy2(path,str(path)+tag)
        if stage not in ('bridges','rotate'):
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
        saved = load(path)
        # Only now the pours have drawn back from the new copper.
        if stage not in ('bridges','rotate') and (near:=close(saved,touched)):
            entry['rejected']=GAP
            if touched-near:
                trial(stage,offset,angle,nominal,touched-near)
            return
        # KiCad does not report a pad that has lost every spoke. Count the copper.
        pads = {uid(p):p for p in saved.GetPads()}
        now = spokes.marked(saved,result)
        if job:  # The pad may starve in another place as well. That is an error of its own.
            still = {job[0]} if job[1:] in now.get(job[0],()) else set()
            if still and stage=='link' and not stubs:
                tried = True,refused  # the same place, with a short track
        empty = {key for key,on in marks.items() if (gone:=on-now.get(key,set())) and not spokes.sound(saved,pads[key],gone)}
        if empty:
            entry['unsound']=sorted(empty)
        still |= empty
        useful = touched-still
        if useful != touched:
            if useful and not job:
                trial(stage,offset,angle,nominal,useful)
            return
        if empty or not acceptable(report,result,checks,masks):
            return
        after = spokes.survey(saved)
        if spokes.cut_off(saved,after)-cut:
            entry['rejected']='pads cut off from their zone'
            return
        if spokes.steady(table,need)-spokes.steady(after,need):
            # A track over the last spoke keeps KiCad quiet about a neighbour.
            entry['rejected']='another pad lost its connections'
            return
        if locked_signature(saved)!=locks or records(saved)!=records(board):
            return
        if masks:
            ids,polys = mask_copper(saved,masks)
            if ids!=held or not same_fills(fills,polys):
                entry['rejected']='contact copper changed'
                return
        try:
            if stage in ('stitch','link'):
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
        if drc_key.new(result,reopened,checks) or drc_key.new(reopened,result,checks):
            return
        entry['accepted']=True
        current,report,table=path,reopened,after

    def starving():
        """{(pad UUID, layer, spokes.key() of the zone): net} of the errors that are left."""
        board = load(current)
        nets = {uid(p):p.GetNetname() for p in board.GetPads()}
        return {(key,*on):nets[key] for key,places in sorted(spokes.marked(board,report).items()) for on in sorted(places)}

    def remaining():
        """The pads that still starve and why, as far as it is known. Also printed."""
        jobs = list(starving())
        entry = dict(stage='bare',before=len(failed(report)),accepted=False)
        alone = within(entry,pour_ways.bare,current,[(*job,net) for job,net in starving().items()])
        if alone is None:
            history.append(entry)
        board = load(current)
        rows,seen = [],{(key,board.GetLayerName(l)) for key,l,_ in jobs}
        alone = {(key,board.GetLayerName(l)) for key,l,_ in alone or ()}
        # KiCad also reports pads that spokes.py finds outside the pour.
        seen |= {(i['uuid'],drc_key.layer(row)) for row in failed(report) for i in row['items']}
        pads = {}
        for p in board.GetPads():
            pads.setdefault(uid(p),[]).append(p)
        fixed = {t.GetNetname() for t in board.GetTracks() if t.IsLocked()}
        free = {(uid(p),board.GetLayerName(l)) for p,z in targets(board,report,skip,True) for l in z.GetLayerSet().CuStack()}
        for key,layer in sorted(seen,key=lambda s:(s[1],s[0])):
            if key not in pads:
                continue
            pad = min(pads[key],key=lambda p:spokes.count(board,p,board.GetLayerID(layer)) or (math.inf,)) if len(pads[key])>1 else pads[key][0]
            net,done = pad.GetNetname(),[h for h in history if (h.get('pad'),h.get('layer'))==(key,layer)]
            nets = sorted({n for h in done for n in h.get('nets',())})
            why = ('the board leaves it no room even without tracks' if (key,layer) in alone else
                   'closed by '+', '.join(nets[:4])+(f' and {len(nets)-4} more' if len(nets)>4 else '') if nets else
                   f'not tried, {net} has locked tracks' if net in fixed else
                   f'not tried, {net} is to stay as it is' if net in skip else
                   'not tried, its pour is locked' if (key,layer) not in free else
                   'not tried, the time is over' if (key,layer) in late and not done else 'no repair found')
            if done and (key,layer) not in alone:
                why += ''.join(f', {word}' for word in ('out of time',GAP)
                               if word=='out of time' and (key,layer) in late or any(word in (h.get('why'),h.get('rejected')) for h in done))
            rows.append(dict(pad=f'{pad.GetParentFootprint().GetReference()}.{pad.GetNumber()}',net=net,layer=layer,why=why))
        for row in rows:
            print('Thermal repair · {pad} ({net}, {layer}) still has too few spokes: {why}'.format(**row),flush=True)
        return rows

    # Turning the spokes keeps the zone's own width and gap. Try it before anything weaker.
    if failed(report):
        trial('rotate',angle=None)
    for offset in (300000,150000,500000):
        if failed(report):
            trial('route',offset)
    stitching = (original.GetCopperLayerCount()==2 and 'GND' not in skip
                 and not cfg.get('contact_refs') and cfg.get('side') not in sides.LAYERS)
    if failed(report) and stitching:
        limit = 8
        if via_limit is not None:
            limit = min(limit, max(0,via_limit-vias_of(original)))
        entry = dict(stage='sites',before=len(failed(report)),accepted=False)
        sites = within(entry,finish_ground.stored_sites,current,report,cfg,limit)
        if sites:
            trial('stitch')
        elif sites is None:
            history.append(entry)
    for nominal,angle in ((.32,45),(.32,0),(.26,45),(.26,0),(.4,45),(.32,22.5),(.32,67.5),(.16,0),(.12,0),(.10,0)):
        if failed(report):
            trial('bridges',angle=angle,nominal=nominal)
    # Keep the original gap and rotate minimum-width spokes independently.
    for angle in (0,45,15,75,30,60):
        if failed(report):
            trial('bridges',angle=angle,nominal=None)
    # A partial repair can free the remaining pads.
    if failed(report) and len(failed(report))<len(failed(initial)):
        trial('rotate',angle=None)
    if failed(report):
        trial('stub')
    if failed(report) and original.GetCopperLayerCount()==2:
        end = time.monotonic()+LAST
        for job,net in starving().items():
            for stage in ('detour','link') if stitching and net=='GND' else ('detour',):
                # KiCad may count otherwise than spokes.py. Then the next solution gets its turn, for a via the one with a short track.
                # A place that breaks another rule is left out the next time.
                again = ()
                for _ in range(ROUNDS[stage]):
                    if again is None or job not in starving():
                        break
                    if time.monotonic()>=end:
                        late.add((job[0],original.GetLayerName(job[1])))
                        break
                    trial(stage,subset={job[0]},job=job,again=again)
                    again = tried
    left = remaining() if failed(report) else []
    (root/'summary.json').write_text(json.dumps(dict(history=history,selected=current.parent.name,
        before=len(failed(initial)),after=len(failed(report)),left=left),indent=2))
    if root!=destination:
        run_workspace.publish(root,destination)
        current = destination/current.relative_to(root)
    if current.parent.name!='original':
        for target,src in ((pcb,current),(pcb.parent/'refill.json',current.parent/'drc.json')):
            shutil.copy2(target,str(target)+date.today().strftime('.bak-%Y%m%d-before-thermal'))
            shutil.copy2(src,target)
