"""Isolate KiCad and child commands from the Qt event loop. Run only on snapshots."""
import run_state
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import sys

import pcbnew as k
import desktop_runtime
import net_classes
from assist import changed, snapshot, view, with_ids
from references import check_refs, display_refs
from grid_rules import escape_rules
from outline_repair import inspect_edges, corrected_copy, places

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(Path(path).read_text()) if path else {}


def save(path,data):
    with path.open('x') as f:
        json.dump(data,f,ensure_ascii=False,indent=2)


ANSWERS='power_widths','important_nets'


def keep_answers(pcb, cfg):
    """The answers about important nets beside a result. Whoever opens it later to widen or reroute it need not give them again."""
    path=pcb.with_name('profile.json')
    if cfg.get('important_nets') and not path.exists():
        save(path,{key:cfg[key] for key in ANSWERS if key in cfg})


def event(name, **data):
    print('@pcb '+json.dumps(dict(event=name,**data)),flush=True)


def load(pcb):
    b=k.LoadBoard(str(pcb))
    if not b:
        raise ValueError('KiCad: invalid board')
    return b


def preview(src):
    event('preview',data=preview_data(src))


def preview_data(src):
    # Even project sidecars produced by KiCad must stay off the user's project.
    with TemporaryDirectory(prefix='pcb-assist-read-') as temp:
        copy=Path(temp)/src.name
        for ext in ('.kicad_pcb','.kicad_pro','.kicad_dru'):
            f=src.with_suffix(ext)
            if f.is_file():
                shutil.copyfile(f,copy.with_suffix(ext))
        b=load(copy)
        data=view(b,{})
        data['stack']=[k.LayerName(l) for l in b.GetEnabledLayers().CuStack()]
        if b.GetCopperLayerCount() in (6,8):
            import multilayer
            data['multilayer']=multilayer.inspect(b)
        from layout_diff import arc_points
        paths=[]
        locked=[]
        spans=[]
        data['has_arcs']=False
        for t in b.GetTracks():
            if t.GetClass()=='PCB_VIA':
                spans.append([k.LayerName(l) for l in b.GetEnabledLayers().CuStack() if t.IsOnLayer(l)])
                continue
            points=[tuple(k.ToMM(t.GetStart())),tuple(k.ToMM(t.GetEnd()))]
            if t.GetClass()=='PCB_ARC':
                data['has_arcs']=True
                points=arc_points(points[0],tuple(k.ToMM(t.GetMid())),points[1],tuple(k.ToMM(t.GetCenter())))
            for a,c in zip(points,points[1:]):
                if t.IsLocked():
                    locked.append(len(paths))
                paths.append([t.GetNetname(),k.LayerName(t.GetLayer()),*a,*c,k.ToMM(t.GetWidth())])
        data['traces']=paths
        if any(span!=data['stack'] for span in spans):
            data['via_layers']=spans
        data['zone_nets']=sorted({z.GetNetname() for z in b.Zones()
                                  if not z.GetIsRuleArea() and z.GetNetname()})
        data['net_classes']={t.GetNetname():str(t.GetNetClassName()) for t in b.GetTracks()
                             if t.GetClass()=='PCB_TRACK' and t.GetNetname()}
        project=copy.with_suffix('.kicad_pro')
        if project.exists():
            data['class_widths']={name:c['track_width'] for name,c in net_classes.table(b,project).items()}
        data['area_locks']=locked
        data['via_locks']=[i for i,t in enumerate(
            t for t in b.GetTracks() if t.GetClass()=='PCB_VIA') if t.IsLocked()]
        if b.GetCopperLayerCount()==2:
            import contacts
            boxes=data['contact_windows']={}
            for fp in b.GetFootprints():
                if not any(m.GetLayer() in contacts.LAYERS for m in fp.GraphicalItems()):
                    continue
                ref=fp.GetReference()
                try:
                    boxes[ref]=[[k.LayerName(layer),x/1e6,y/1e6,r/1e6,d/1e6]
                                for layer,x,y,r,d in contacts.windows(b,[ref]).values()]
                except ValueError:
                    continue  # The worker rejects unsupported windows when selected.
        from board_outline import owns_edges
        data['protected_refs']=[ref for ref,f in display_refs(b)
                                if ref!=f.GetReference() or f.IsLocked() or owns_edges(f)]
        data['repeated_refs']=[ref for ref,f in display_refs(b) if ref!=f.GetReference()]
        data['ground_planes']=sum(not z.GetIsRuleArea() and z.IsOnLayer(k.In1_Cu)
                                   and z.GetNetname()=='GND' for z in b.Zones())
        data['sha256']=hashlib.sha256(copy.read_bytes()).hexdigest()
        data['edges']=inspect_edges(b)
    data['layers']=b.GetCopperLayerCount()
    data['locked']=sum(t.IsLocked() for t in b.GetTracks())
    data['net_count']=len({p[1] for v in data['parts'].values() for p in v['pads'] if p[1]})
    return data


def via_limit(rules,count,reroute):
    limit=rules.get('via_limit',count if count and reroute else None)
    if limit is not None and (type(limit) is not int or limit<0):
        raise ValueError('via_limit must be a non-negative integer')
    return limit


def seed_order(first,layers):
    pool=(42,7,62) if layers in (4,6,8) else (7,42,61)
    return list(dict.fromkeys((first,*pool)))[:3]


def exhausted(folder,limit):
    log=folder/'passes.log'
    if not log.is_file() or (folder/'paths').exists():
        return False
    lines=log.read_text(errors='replace').splitlines()
    row=lines[-1].split() if lines else []
    return (len(row)>=3 and row[0]==str(limit-1) and
            all(x.isdecimal() and int(x)>0 for x in row[1:3]))


def apply_manual(root, pcb, board, cfg, edits):
    """Validate a complete draft on the snapshot and write a separate KiCad project."""
    import math
    from board_outline import Outline, owns_edges
    from place import box, overlap, position, xy
    from reroute4 import locked_signature, verify_locks
    fps = dict(display_refs(board))
    locks = locked_signature(board)
    fixed = cfg.setdefault('fixed', {})
    moved = set()
    for ref, edit in edits.items():
        fp = fps.get(ref)
        if not fp or ref!=fp.GetReference() or ref in fixed or fp.IsLocked() or owns_edges(fp):
            raise ValueError(f'{ref}: protected or missing footprint')
        x, y = edit['xy']
        turns = edit['turns']
        if (not all(math.isfinite(v) and abs(v)<2100 for v in (x,y))
                or type(turns) is not int or turns not in range(4)
                or type(edit['lock']) is not bool):
            raise ValueError(f'{ref}: invalid edit')
        if turns or math.dist(xy(fp), (x,y)) > .0000005:
            if len(board.GetTracks()):
                raise ValueError(f'{ref}: moving parts requires an unrouted board')
            position(fp, x, y, fp.GetOrientationDegrees()+90*turns)
            moved.add(ref)
        if edit['lock']:
            fp.SetLocked(True)
        fixed[ref] = dict(xy=list(xy(fp)), angle=fp.GetOrientationDegrees()%360,
                          side='B' if fp.IsFlipped() else 'F')
    if moved:
        outline = Outline(board)
        outline.require()
        for ref in moved:
            fp = fps[ref]
            rect = box(fp)
            if not outline.fits(rect, 0):
                raise ValueError(f'{ref}: outside Edge.Cuts or across cutout')
            for other, obj in fps.items():
                if (other!=ref and obj.IsFlipped()==fp.IsFlipped()
                        and overlap(rect,box(obj),0)):
                    raise ValueError(f'{ref}: overlaps {other}')
            side = fixed[ref]['side']
            from mechanics import obstacles
            for name,area in obstacles(board,cfg,side,ref):
                if overlap(rect,area,0):
                    raise ValueError(f"{ref}: placement conflict {name}")
            for area in cfg.get('keepout',{}).get(side,[]):
                if overlap(rect,area,0):
                    raise ValueError(f'{ref}: placement keepout')
            for name, rule in fixed.items():
                if (name!=ref and 'cable' in rule and rule['side']==side
                        and overlap(rect,rule['cable'],0)):
                    raise ValueError(f'{ref}: cable clearance {name}')
        for zone in board.Zones():
            zone.UnFill()
        k.ZONE_FILLER(board).Fill(board.Zones())
    # Keep place constraints for the final audit. fixed takes priority in both placers.
    groups = [[r for r in g if r not in edits] for g in cfg.get('groups', [])]
    cfg['groups'] = [g for g in groups if len(g)>1]
    folder = root/'edited'
    shutil.copytree(pcb.parent,folder,ignore=shutil.ignore_patterns(pcb.name),symlinks=True)
    path = folder/pcb.name
    k.SaveBoard(str(path),board,True)
    loaded = load(path)
    verify_locks(loaded,locks)
    verify_manual(loaded, cfg, edits)
    return path, loaded


def verify_manual(board, cfg, edits):
    import math
    from place import xy
    for ref, edit in edits.items():
        fp = board.FindFootprintByReference(ref)
        expected = cfg['fixed'][ref]
        if (not fp or fp.IsLocked()!=edit['lock']
                or fp.IsFlipped()!=(expected['side']=='B')
                or math.dist(xy(fp),expected['xy'])>.000001
                or abs(math.remainder(fp.GetOrientationDegrees()-expected['angle'],360))>.00001):
            raise ValueError(f'{ref}: manual placement changed')


def execute(root):
    spec=read(root/'job.json')
    if 'replace' in spec:
        import replace_run
        if any(spec.get(key) for key in ('place','route','reroute','repair','adaptive','race','area','optimize','detour','power_mode',
                                         'signal_check','stitch','diff_pair')) or 'straighten' in spec:
            raise ValueError('New places require a separate run')
        replace_run.run(root,spec)
        return
    resumable=spec.get('route') and 'area' not in spec
    resume_root=run_state.prepare(root,spec) if resumable else None
    saved_round=read(resume_root/'round.json') if resume_root else {}
    first_round=saved_round.get('iteration',0)
    optimize=spec.get('optimize',False)
    source=Path(spec['board'])
    inputs=root/'input'
    inputs.mkdir()
    pcb=snapshot(source,inputs)
    if spec.get('sha256') and hashlib.sha256(pcb.read_bytes()).hexdigest()!=spec['sha256']:
        raise ValueError('Board changed since preview. Reopen the project.')
    for pattern in ('*.kicad_sym','*.kicad_wks'):
        for f in source.parent.glob(pattern):
            if not (inputs/f.name).exists():
                shutil.copy2(f,inputs/f.name)
    if 'area' in spec or not spec.get('route') and (optimize or any(key in spec for key in ('straighten','stitch','diff_pair'))):
        pcb=with_ids(pcb,root/'converted')  # These steps look for the same copper again. A new route starts from the file itself.
    b=load(pcb)
    scan=inspect_edges(b)
    scan['applied']=False
    if spec.get('repair') and scan['status']=='ready':
        if places(spec.get('fixes') or [])!=places(scan['fixes']):
            raise ValueError('Edge.Cuts changed. Reopen the board.')
        previous=view(b,{})
        folder=root/'corrected'
        shutil.copytree(inputs,folder,ignore=shutil.ignore_patterns(pcb.name),symlinks=True)
        pcb=folder/pcb.name
        b=corrected_copy(b,scan,pcb)
        after=view(b,{})
        if wrong:=changed(previous,after,'parts','traces','vias','via_sizes','pad_shapes'):
            raise ValueError('KiCad round trip changed '+', '.join(wrong))
        scan['applied']=True
        event('corrected',rings=after['contours'],count=len(scan['fixes']))
    save(root/'outline.json',scan)
    if not scan['applied'] and scan['status']!='ok' and (spec['place'] or spec['route'] or optimize):
        raise ValueError('Edge.Cuts: check the open ends or enable repair on a copy')
    layers=b.GetCopperLayerCount()
    if 'settings' in spec:
        cfg=spec['settings']['profile']
        rules=spec['settings']['grid']
    else:
        cfg=read(spec['profile'])
        rules={}
        if layers==2 or spec['route'] or spec['escape'] or spec.get('adaptive') or optimize or 'straighten' in spec or 'stitch' in spec or 'diff_pair' in spec:
            rules=read(spec['grid']) if spec['grid'] else cfg.get('escape',{})
    if not isinstance(cfg,dict) or not isinstance(rules,dict):
        raise ValueError('Expected JSON objects for profile and grid')
    if 'signal_check' in spec:
        if any(spec.get(k) for k in ('repair','edits','place','route','adaptive','race','area','optimize','power_mode')):
            raise ValueError('Signal audit requires an unchanged source copy')
        cfg['signal_check']=spec['signal_check']
    answers={key:cfg[key] for key in ANSWERS if key in cfg}
    power_mode=spec.get('power_mode')
    if power_mode:
        from power import validate
        if (power_mode not in ('audit','widen') or optimize!=(power_mode=='widen')
                or any(spec.get(key) for key in ('edits','place','route','adaptive','race','area','detour'))
                or not validate(spec['power_widths'])):
            raise ValueError('Power analysis requires a separate run with selected nets')
        cfg['power_widths']=spec['power_widths']  # targets of this run, not for the next one
    if 'decoupling' in spec:
        cfg['decoupling']=spec['decoupling']
    check_refs(b,cfg,rules,dict(access=spec.get('access') or {}))
    if cfg.get('decoupling',{}).get('pairs'):
        from decouple import prepare, discover, schematic
        prepare(b,cfg,spec['place'])
        verified=discover(b,schematic(pcb))
        for ref,pair in cfg['decoupling']['pairs'].items():
            if not any(o['pair']==list(map(str,pair)) for o in verified.get(ref,{}).get('options',[])):
                raise ValueError(f'{ref}: schematic supply pin not confirmed')
    if "access" in spec:
        cfg["access"]=spec["access"]
    if cfg.get("access"):
        from access import validate
        validate(cfg["access"])
        if layers==2 and rules.get('contact_refs'):
            cfg['contact_refs']=rules['contact_refs']
        if spec["place"]:
            cfg["access"]["rotate"]=spec["rotate"]
        if cfg["access"].get("ports"):
            cfg.setdefault("place",{})
            cfg.setdefault("gap",.1)
            cfg.setdefault("step",.1)
    if layers!=spec['layers']:
        raise ValueError('Board changed. Reopen the project.')
    if 'diff_pair' in spec:
        import diffpair
        if (scan['status']!='ok' or layers not in (2,4) or
                any(key in spec for key in ('area','race','signal_check','straighten','stitch','power_mode')) or
                any(spec.get(key) for key in ('edits','reroute','route','place','adaptive','optimize','detour','repair'))):
            raise ValueError('Pair routing requires an independent run on a closed board')
        report,final=diffpair.run(pcb,root/'pair',spec['diff_pair'],rules,cfg,read(spec.get('critical')),event,b)
        event('done',folder=str(report.relative_to(root)),pcb=str(final.relative_to(root)))
        return
    if 'stitch' in spec:
        import stitch
        if ('signal_check' not in spec or scan['status']!='ok' or layers not in (2,4)
                or 'straighten' in spec or spec.get('reroute') or spec.get('detour')):
            raise ValueError('Stitching requires an independent signal check on a routed copy')
        save(root/('grid2.json' if layers==2 else 'grid.json'),rules)
        report,final=stitch.run(pcb,root/'stitch',spec['stitch'],rules,cfg,read(spec.get('critical')),event,b)
        keep_answers(final,answers)
        event('done',folder=str(report.relative_to(root)),pcb=str(final.relative_to(root)))
        return
    if 'straighten' in spec:
        import straighten
        if (scan['status']!='ok' or not isinstance(spec['straighten'],dict)
                or any(spec.get(key) for key in ('area','edits','race','place','route','reroute',
                                                 'power_mode','adaptive','detour','repair','optimize'))):
            raise ValueError('Straightening requires a separate run and closed outline')
        save(root/'profile.json',cfg)
        save(root/('grid2.json' if layers==2 else 'grid.json'),rules)
        report,final=straighten.run(pcb,root/'smoothed',spec['straighten'],rules,cfg,
                                    read(spec.get('critical')),event,b)
        keep_answers(final,answers)
        event('done',folder=str(report.relative_to(root)),pcb=str(final.relative_to(root)))
        return
    if 'area' in spec:
        if layers in (6,8):
            raise ValueError('Local rerouting requires Grid 2/4')
        import area
        if (spec.get('edits') or spec.get('race') or scan['status']!='ok' or not spec['route']
                or any(spec.get(key) for key in ('reroute','place','optimize','detour','adaptive','repair'))):
            raise ValueError('Area routing requires a separate run with an intact outline')
        save(root/'profile.json',cfg)
        save(root/('grid2.json' if layers==2 else 'grid.json'),rules)
        event('audit')
        report,final=area.run(pcb,root/'area',spec['area'],rules,cfg,
                              read(spec.get('critical')),spec['seed'],event,board=b)
        event('done',folder=str(report.relative_to(root)),pcb=str(final.relative_to(root)))
        return
    edits = spec.get('edits', {})
    if edits:
        pcb,b = apply_manual(root,pcb,b,cfg,edits)
        if spec.get('critical'):
            from freeze import verify
            verify(b,read(spec['critical']))
    adaptive=spec.get('adaptive',False)
    if layers in (6,8) and (spec['route'] or spec['place'] or optimize):
        import multilayer
        multilayer.check_vias(b)
        if 'signal_layers' in spec:
            rules['signal_layers']=spec['signal_layers']
        multilayer.layer_map(b,rules)
    if adaptive and (not spec['place'] or layers not in (2,4,6,8) or cfg.get('no_vias')):
        raise ValueError('Adaptive placement requires Grid 2/4/6/8 placement without no_vias')
    if spec['place'] and spec['route'] and cfg.get('no_vias'):
        raise ValueError('Grid does not support no_vias keepouts')
    if spec['place']:
        cfg['auto_sides']=bool(spec.get('auto_sides',False))
        cfg.pop('side_choices',None)
        if cfg['auto_sides']:
            if len(b.GetTracks()):
                raise ValueError('Automatic side selection requires a board without copper tracks or vias')
            if layers==2 and rules.get('contact_refs'):
                cfg['contact_refs']=rules['contact_refs']
            cfg['enclosure']=spec.get('enclosure')
            cfg['heights']=spec.get('heights',{})
        if 'place' not in cfg:
            raise ValueError('profile.json: missing place')
        if not spec['rotate']:
            for ref,rule in cfg['place'].items():
                fp=b.FindFootprintByReference(ref)
                if not fp:
                    raise ValueError('Missing footprint '+ref)
                angle=fp.GetOrientationDegrees()%360
                if angle not in [a%360 for a in rule.get('angles',[0,90,180,270])]:
                    raise ValueError(f'{ref}: current angle forbidden by profile')
                rule['angles']=[angle]
            cfg['groups']=[]
        if spec['escape']:
            if 'escape' not in cfg or spec.get('settings',{}).get('link'):
                cfg['escape']=escape_rules(rules,layers)
            if layers in (6,8):
                cfg['escape']['signal_layers']=rules['signal_layers']
        else:
            cfg.pop('escape',None)
    if layers in (4,6,8) and (spec['route'] or optimize or adaptive):
        count=sum(t.GetClass()=='PCB_VIA' for t in b.GetTracks())
        limit=via_limit(rules,count,spec.get('reroute',False))
        if limit is not None:
            cfg['via_limit']=limit
    if spec.get('detour'):
        if layers!=2 or not spec['route'] or not optimize or not pcb.with_suffix('.kicad_sch').is_file():
            raise ValueError('Detour requires Grid 2 routing, optimization and a schematic')
        limit=spec.get('via_limit')
        if limit is None:
            limit=via_limit(cfg,sum(t.GetClass()=='PCB_VIA' for t in b.GetTracks()),spec.get('reroute'))
        if limit is not None:
            cfg['via_limit']=via_limit(dict(via_limit=limit),0,False)
    if layers==2 and optimize:
        cfg['no_smd_drill']=True
    profile=root/'profile.json'
    save(profile,cfg)
    grid=root/('grid2.json' if layers==2 else 'grid.json')
    if (spec['route'] or adaptive) and layers in (4,6,8):
        from freeze import capture,verify
        from grid import export
        from io import StringIO
        for key in 'power digital sensitive pair partial mounts connected start'.split():
            rules.setdefault(key,[])
        frozen=read(spec['critical']) if spec['critical'] else capture(b,[])
        from reroute4 import prepare, verify_locks, existing_pour
        reroute=spec.get('reroute',False)
        if reroute and spec['place']:
            raise ValueError('Rerouting requires fixed placement')
        locks=prepare(b,rules,frozen,reroute)
        routing=read(spec['routing'])
        reuse='pour' in routing and existing_pour(b,routing['pour'])
        if reroute:
            before=view(b,{})
            folder=root/'stage'
            shutil.copytree(pcb.parent,folder,ignore=shutil.ignore_patterns(pcb.name),symlinks=True)
            pcb=folder/pcb.name
            for zone in b.Zones():
                zone.UnFill()
            k.SaveBoard(str(pcb),b,True)
            b=load(pcb)
            verify(b,frozen)
            verify_locks(b,locks)
            after=view(b,{})
            if changed(before,after,'parts','pad_shapes'):
                raise ValueError('Footprints changed on stage copy')
            save(root/'locked.json',locks)
            event('retained',count=len(locks),reuse=reuse,
                  copper={key:after[key] for key in ('traces','vias','via_sizes','length')})
    save(grid,rules)
    env=dict(os.environ,PYTHONUNBUFFERED='1',PCB_ASSIST_EVENTS='1')
    env.pop('PCB_ASSIST_FRAME',None)
    if adaptive:
        scratch=root/'adaptive-tmp'
        scratch.mkdir()
        env.update(TMPDIR=str(scratch),TMP=str(scratch),TEMP=str(scratch))

    def command(script,args,report,limit=None):
        result=subprocess.run([sys.executable,'-u','-B',HERE/script,*args],env=env,
                              stderr=subprocess.PIPE if limit else None)
        status=result.returncode
        if status==run_state.PAUSED:
            raise run_state.Paused()
        if limit and result.stderr:
            message=result.stderr.decode(errors='replace')
            if (status==1 and 'Routing failed (1)' in message
                    and exhausted(report.parent,limit)):
                (report.parent/'failure.log').write_text(message)
                return None
            print(message,file=sys.stderr,flush=True)
        if not (report/'metrics.json').exists():
            raise RuntimeError(f'{script} exit {status}, no audit')
        m=read(report/'metrics.json')['active']
        if status not in (0,2):
            raise RuntimeError(f'{script} exit {status}')
        return m

    original=pcb
    if adaptive:
        from seed_race import parse_seeds
        from adaptive import feedback
        env['PCB_ASSIST_DIAG']='1'
        trial=dict(grid=rules,seed=parse_seeds(spec['race']['seeds'])[0] if spec.get('race') else spec['seed'],
                   routing=spec['route'])
    def place_copy(folder):
        args=[original,folder,'--profile',root/'profile.json']+(['--place'] if spec['place'] else [])
        if adaptive:
            request=root/(folder.name+'-trial.json')
            save(request,trial)
            args+=['--trial-settings',request]
        return command('assist.py',args,folder)

    if spec['place'] or not (spec['route'] or optimize):
        out=root/'placement'
        event('place' if spec['place'] else 'audit')
        if resume_root and spec['place']:
            shutil.copytree(resume_root/'placement-state',out)
            data=read(out/'metrics.json')['active']
        else:
            data=place_copy(out)
        pcb=out/pcb.name
        if spec.get('auto_sides') and spec['place']:
            for ref,choice in data.get('side_choices',{}).items():
                cfg['place'][ref]['side']=choice['selected']
            profile=root/'placed-profile.json'
            save(profile,cfg)
        if adaptive and layers in (4,6,8):
            placed=load(pcb)
            verify(placed,frozen)
            verify_locks(placed,locks)
        for f in inputs.glob('*.kicad_sym'):
            if not (out/f.name).exists():
                shutil.copy2(f,out/f.name)
        event('snapshot',folder='placement')
        if spec['route'] and data['issues']:
            raise ValueError('Placement: '+str(data['issues'][:4]))
        report=out
    def widened(report,data):
        """The last step that moves tracks is over: give nets the width of their classes, and their vias enough copper."""
        rules2=root/'route'/'grid2.json'
        if layers!=2 or not spec['route'] or not read(rules2).get('class_widths'):
            return report,data
        from class_widths import finish
        from freeze import capture
        protected=root/'protected.json'
        if not protected.exists():
            save(protected,read(spec['critical']) if spec['critical'] else capture(b,[]))
        event('optimize',stages=['baseline','width','necks','final'],folder=str(report.relative_to(root)))
        wider=finish(report/pcb.name,root/'widths',rules2,profile,protected,env,routed=root/'route'/pcb.name)
        return (wider,read(wider/'metrics.json')['active']) if wider else (report,data)

    def route_once(pcb):
        nonlocal attempt_seed
        out=root/'route'
        report=out/'report'
        args=[pcb,out,'--seed',str(spec['seed'])]
        if layers==2:
            script='grid2.py'
            if optimize:
                args+=['--smooth']
            args+=['--profile',profile,'--config',grid]
            if optimize:
                args+=['--keep-width']  # After the last step that moves tracks.
            if spec['reroute']:
                args+=['--reroute']
        elif layers in (4,6,8):
            script='grid.py'
            export(load(pcb),rules,StringIO())
            for key,value in [('grid',rules),('profile',cfg),('critical',frozen),('routing',routing)]:
                save(pcb.parent/(key+'.json'),value)
            if layers!=4 or reuse or 'pour' not in routing:
                args+=['--no-pour']
        else:
            raise ValueError('Expected 2, 4, 6 or 8 layers')
        limit=rules.get('passes',350) if layers==2 else 550
        env['PCB_PAUSE']=str(root/'pause.request')
        restart=resume_root if iteration==first_round else None
        if spec.get('race'):
            from seed_race import compete
            return compete(root,spec,pcb,script,args,cfg,env,event,limit,restart)
        seeds=seed_order(spec['seed'],layers)
        for attempt,seed in enumerate(seeds,1):
            env.pop('PCB_PREVIOUS',None)
            if restart:
                if seed!=saved_round['seed']:
                    continue
                env['PCB_PREVIOUS']=str(restart/'route')
                restart=None
            attempt_seed=seed
            args[3]=str(seed)
            env['PCB_ASSIST_FRAME']=str(root/'live.paths')
            event('route',limit=limit,seed=seed,attempt=attempt,total=len(seeds))
            data=command(script,args,report,limit)
            if data is not None:
                save(root/'route-seed.json',dict(seed=seed,attempt=attempt))
                break
            if attempt==len(seeds):
                raise ValueError(f'Pass limit reached for seeds {seeds}. See route/passes.log')
            failed=root/f'failed-{attempt}-seed-{seed}'
            out.rename(failed)
            if layers==2 and '--after' not in args:
                args+=['--after',failed]  # One side has had its chance.
            for live in (root/'live.paths',root/'live.paths.heat'):
                if live.exists():
                    live.rename(failed/live.name)
        return out/pcb.name,report,data

    if spec['route']:
        attempt_seed=spec['seed']
        initial_rules=dict(rules)
        for iteration in range(first_round,4):
            base=pcb
            if spec.get('auto_grid'):
                from grid_tune import tune
                rules=dict(initial_rules)
                try:
                    result=tune(load(base),rules,spec['seed'],spec.get('reroute',False))
                except (ValueError,RuntimeError,OSError,subprocess.SubprocessError) as exc:
                    result=dict(changed=False,reason='probe-error',error=str(exc))
                folder=root/f'forecast-{iteration+1}'
                folder.mkdir()
                save(folder/'tuning.json',result)
                if result['changed']:
                    rules['origin']=result['selected']
                print('Grid ·',result['reason'],result.get('selected',''),flush=True)
                grid=folder/grid.name
                save(grid,rules)
            failure=None
            try:
                routed=route_once(base)
            except run_state.Paused:
                run_state.suspend(root,base,iteration,attempt_seed)
            except (RuntimeError,ValueError) as exc:
                if not adaptive:
                    raise
                failure=exc
                routed=None
            if routed is not None:
                pcb,report,data=routed
                break
            retry=feedback(root,attempt_seed,layers) if adaptive else None
            if retry:
                previous=read(base.parent/'adaptive.json')['history']
                if len(previous)<3 and iteration<3:
                    trial.update(retry,history=previous)
                    dest=root/f'placement-{iteration+2}'
                    result=place_copy(dest)
                    if layers in (4,6,8):
                        placed=load(dest/base.name)
                        verify(placed,frozen)
                        verify_locks(placed,locks)
                    if (not result['issues'] and
                            len(read(dest/'adaptive.json')['history'])>len(previous)):
                        archive=root/f'round-{iteration+1}'
                        archive.mkdir()
                        for name in ('route','trials','race.json','race-frozen.json','live.paths','live.paths.heat'):
                            if (root/name).exists():
                                (root/name).rename(archive/name)
                        for i,seed in enumerate(seed_order(spec['seed'],layers),1):
                            failed=root/f'failed-{i}-seed-{seed}'
                            if failed.exists():
                                failed.rename(archive/failed.name)
                        pcb=dest/base.name
                        event('retry',folder=dest.name)
                        continue
            if failure:
                raise failure
            return
    if optimize and spec['route'] and (data['issues'] or data['drc']['opens'] or
            (layers in (4,6,8) and (data['drc']['errors'] or data['drc']['parity']))):
        report,data=widened(report,data)
        pcb=report/pcb.name
        if edits:
            verify_manual(load(pcb),cfg,edits)
        keep_answers(pcb,answers)
        event('done',folder=str(report.relative_to(root)),pcb=str(pcb.relative_to(root)))
        return
    if optimize:
        if layers not in (2,4,6,8):
            raise ValueError('Optimization requires 2/4/6/8 layers')
        from freeze import capture
        protected=root/'protected.json'
        save(protected,frozen if spec['route'] and layers in (4,6,8) else
             (read(spec['critical']) if spec['critical'] else capture(b,[])))
        out=root/'optimized'
        report=out/'report'
        args=[pcb,out,'--profile',profile,'--frozen',protected]
        if layers==2:
            args+=['--grid2',root/'route'/'grid2.json' if spec['route'] else grid]
        if layers in (6,8):
            args+=['--grid',grid]
        if power_mode:
            args+=['--width-only']
            event('optimize',stages=['baseline','width','necks','final'])
        elif layers==2:
            event('optimize',stages=['baseline','straight','vias','bends','terminals','smooth','final'])
        else:
            event('optimize')
        data=command('optimize.py',args,report)
        if spec.get('detour'):
            from seed_race import repair_result
            event('detour')
            report,data=repair_result(root,base,data,profile,protected,cfg.get('via_limit'),env)
            event('verified',selected=read(root/'detour'/'attempts.json')['selected'])
        report,data=widened(report,data)
        pcb=report/pcb.name
    if layers==2 and rules.get('contact_refs'):
        import contacts
        from stitch import window_rules
        saved=load(pcb)
        resolved=window_rules(b,read(root/'route'/'grid2.json') if spec['route'] else rules)
        if not (spec['route'] or optimize):
            k.ZONE_FILLER(saved).Fill(saved.Zones())
        contacts.audit(saved,resolved,root/'contacts.json')
        event('windows',count=len(read(root/'contacts.json')))
    if edits:
        verify_manual(load(pcb),cfg,edits)
    keep_answers(pcb,answers)
    event('done',folder=str(report.relative_to(root)),pcb=str(pcb.relative_to(root)))


if __name__=='__main__':
    if sys.argv[1]=='preview':
        preview(Path(sys.argv[2]))
    elif sys.argv[1]=='run':
        desktop_runtime.end_with_parent()
        execute(Path(sys.argv[2]))
