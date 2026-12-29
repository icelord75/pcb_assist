#!/usr/bin/env python3
"""Route a two-layer KiCad board on a 0.05 mm grid in a new directory."""
from project_paths import NATIVE
import argparse
from collections import Counter, defaultdict
from datetime import date
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import desktop_runtime
import sys
import time

from board_outline import Outline
from board_rules import emit_drill, resolve, rule_gap
import class_widths
import contacts
import drc_key
from assist import changed, snapshot
from place import k, box, xy
from references import check_refs
import run_state

import spoke_plan
import exact_pads
import netless
import barriers
import net_answers
import power
import sides
from multilayer import emit_graphics, openings
import grid_rules
from grid_rules import DEFAULTS, STEP, number, pair, settings

LAYERS = {0: k.F_Cu, 2: k.B_Cu}


def export(board, cfg, stream, *, pending=(), wide=None):
    from grid import net_token
    from pad_clearance import emit_clearances
    if board.GetCopperLayerCount() != 2:
        raise ValueError('grid2 requires exactly two copper layers')
    if len(netless.loose(board))<len(board.GetTracks()):
        raise ValueError('Expected an unrouted board')
    zones = list(board.Zones())
    for fp in board.GetFootprints():
        zones.extend(fp.Zones())
    masks = contacts.windows(board,cfg.get('contact_refs',[]))
    if any(z.GetIsRuleArea() and (z.GetDoNotAllowVias() or z.GetDoNotAllowTracks())
           and not contacts.generated(z,masks)
           for z in zones):
        raise ValueError('Track/via keepouts are unsupported by grid2')
    outline = Outline(board).require()
    poly, bounds = outline.poly, outline.bounds
    origin = cfg.setdefault('origin', [math.floor(v*20)/20 for v in bounds[:2]])
    limits = [round(v-origin[i%2], 6) for i, v in enumerate(bounds)]

    def ticks(pt):
        return [(v-o)*20 for v, o in zip(pt, origin)]

    rows = []

    def emit(*fields):
        rows.append(fields)
        print(*fields, file=stream)

    emit(limits[0], limits[2], limits[1], limits[3])
    from grid_rules import priorities
    ranks=priorities(cfg)
    outline.emit(origin, emit)
    for low_x,low_y,high_x,high_y in contacts.edge_boxes(board,outline):
        emit('novia',*ticks([low_x/1e6,low_y/1e6]),*ticks([high_x/1e6,high_y/1e6]))
    if cfg.get('contact_retry'):
        emit('contact_retry')
    contacts.emit_windows(board,cfg,emit,ticks)
    index = {layer: i for i,layer in LAYERS.items()}
    side = index.get(sides.LAYERS.get(cfg.get('side')))
    if side is not None:
        emit('side',side)
    emit_graphics(board,index,cfg['gap_mm'],cfg['width_mm']/2,ticks,emit,pending)
    exact = cfg.get('exact_pads',False)
    crossed = {int(p.this) for row in exact_pads.overlaps(board,pending) for p in row} if exact else set()
    others = {}
    nets = defaultdict(list)
    used = set()
    for fp in board.GetFootprints():
        if fp.GetReference() in pending:
            continue
        for pad in fp.Pads():
            name = pad.GetNetname()
            ref = fp.GetReference()+'.'+pad.GetNumber()
            # Stencil and mask openings hold no copper, even when they carry a net.
            if not any(pad.GetDrillSize()) and not (pad.IsOnLayer(k.F_Cu) or pad.IsOnLayer(k.B_Cu)):
                for net,face,low,high in openings(board,pad):
                    emit('s',net,0,index[face],*ticks(low),*ticks(high),0,1,0)
                continue
            if any(c.isspace() for c in ref):
                raise ValueError(f'Whitespace in pad: {ref}')
            if pad.GetAttribute() == k.PAD_ATTRIB_PTH:
                layer = 3
            elif pad.GetAttribute() == k.PAD_ATTRIB_NPTH:
                layer = 3
                if name:
                    raise ValueError(f'NPTH with a net: {ref}')
            elif pad.IsOnLayer(k.F_Cu) != pad.IsOnLayer(k.B_Cu):
                layer = 0 if pad.IsOnLayer(k.F_Cu) else 2
            else:
                raise ValueError(f'Unsupported pad layers: {ref}')
            if pad.GetDrillSize().x:
                emit_drill(board,pad,emit,ticks)
            # A round NPTH with no copper has no rectangular corners.
            if (pad.GetAttribute()==k.PAD_ATTRIB_NPTH and pad.GetShape()==k.PAD_SHAPE_CIRCLE
                    and pad.GetSize()==pad.GetDrillSize() and not any(pad.GetOffset())):
                emit('s',-1,0,layer,*ticks(xy(pad)),*ticks(xy(pad)),k.ToMM(pad.GetSize().x)/2,0,0)
                continue
            if exact:
                exact_pads.emit_pad(pad,layer,ticks,emit)
            else:
                rect = box(pad)
                emit('s', pad.GetNetCode() or -1, 0, layer, *ticks(rect[:2]),
                     *ticks(rect[2:]), 0, 1, 0)
            if not name:
                continue
            if ref in cfg['offsets']:
                if ref in used:
                    raise ValueError(f'Ambiguous pad offset: {ref}')
                used.add(ref)
            delta = cfg['offsets'].get(ref, (0, 0))
            i, j = map(round, ticks([v+d for v, d in zip(xy(pad), delta)]))
            pt = point(origin, i, j)
            if not (pad.HitTest(pt) and poly.Contains(pt)):
                raise ValueError(f'Anchor outside pad or board: {ref}. Check offsets and origin')
            nets[name].append((pad.GetNetCode(), i, j, layer, ref))
            if exact:
                nodes = [] if ref in cfg['offsets'] or fp.GetReference() in cfg['contact_refs'] else [
                    at for at in exact_pads.nodes(pad,origin,(i,j)) if poly.Contains(point(origin,*at))]
                others[len(nets[name]),name] = nodes,int(pad.this) in crossed
    netless.emit(board,index,ticks,emit)
    if not barriers.emit(board,barriers.trusted(board.GetFileName()),emit,ticks):
        print('Grid 2 · too many groups of nets with wide gaps, the router cannot keep them',flush=True)
    unused = cfg['offsets'].keys() - used
    if unused and not pending:
        raise ValueError(f'Unknown pad offsets: {sorted(unused)}')
    emit_clearances([pad for fp in board.GetFootprints() if fp.GetReference() not in pending for pad in fp.Pads()],
                    [(net,0,x,y,z) for pads in nets.values() if len(pads)>1 for net,x,y,z,_ in pads],
                    rows,outline,cfg['edge_mm'],index,[cfg['gap_mm']],cfg['width_mm'],ticks,emit,strict=exact)
    away = [ref for pads in nets.values() if len(pads)>1 for *_,z,ref in pads if side is not None and z not in (side,3)]
    if away:
        raise ValueError(f"Tracks may only lie on the {cfg['side']}, but these pads are on the other side: {', '.join(sorted(away)[:8])}. "
                         'Set "side" to "both" in grid2.json')
    for name, pads in sorted(nets.items()):
        if len(pads) > 1:
            emit('n', pads[0][0], 0, net_token(name))
            if name in ranks:
                emit('priority',ranks[name])
            if name in (wide or {}):
                emit('wide',wide[name])
            for n, (_, x, y, z, ref) in enumerate(pads,1):
                emit('p', x, y, z, ref)
                nodes,touched = others.get((n,name),((),False))
                if nodes:
                    emit('alt', len(nodes), *(v for at in nodes for v in at))
                if touched:
                    emit('crossed')


def point(origin, x, y):
    return k.VECTOR2I(round(origin[0]*1e6)+50000*x, round(origin[1]*1e6)+50000*y)


def net_name(token):
    return bytes.fromhex(token[5:]).decode() if token.startswith('@hex:') else token


def apply(board, cfg, lines):
    for row in lines:
        net, width, *coords = row.split()
        net = net_name(net)
        if len(coords) % 3 or not board.FindNet(net):
            raise ValueError('Malformed grid2 path')
        prev = None
        for i in range(0, len(coords), 3):
            x, y, z = map(int, coords[i:i+3])
            pos = point(cfg['origin'], x, y)
            if z == 3:
                obj = k.PCB_VIA(board)
                obj.SetPosition(pos)
                obj.SetLayerPair(k.F_Cu, k.B_Cu)
                obj.SetWidth(k.FromMM(cfg['via_mm']))
                obj.SetDrill(k.FromMM(cfg['drill_mm']))
                prev = None
            else:
                layer = LAYERS[z]
                if prev is None:
                    prev = (layer, pos)
                    continue
                if layer != prev[0]:
                    raise ValueError('Layer change without via')
                obj = k.PCB_TRACK(board)
                obj.SetLayer(layer)
                obj.SetStart(prev[1])
                obj.SetEnd(pos)
                obj.SetWidth(round(float(width)*1000))
                prev = (layer, pos)
            obj.SetNet(board.FindNet(net))
            board.Add(obj)


def diagnostics(report):
    """Independent imports get new track UUIDs. Match each reported item by position and description."""
    return Counter((row['type'],row['severity'],row.get('description',''),
                    tuple(sorted((i.get('description',''),json.dumps(i.get('pos'),sort_keys=True))
                                 for i in drc_key.known(row))))
                   for group in ('violations','unconnected_items','schematic_parity')
                   for row in report.get(group,[]))


def refill(pcb, board, cfg, src):
    tag = '.bak-'+date.today().strftime('%Y%m%d')
    shutil.copy2(pcb, str(pcb)+tag+'-grid2')
    pro = pcb.with_suffix('.kicad_pro')
    if pro.exists():
        shutil.copy2(pro, str(pro)+tag+'-grid2')
    contacts.protect_fills(board,cfg)
    k.SaveBoard(str(pcb), board)
    if src.with_suffix('.kicad_pro').exists():
        shutil.copy2(src.with_suffix('.kicad_pro'), pro)
    shutil.copy2(pcb, str(pcb)+tag+'-refill')
    report=pcb.parent/'refill.json'
    drc_key.run(['kicad-cli','pcb','drc','--refill-zones','--save-board',
                 '--severity-all','--all-track-errors','--format','json','-o',report,pcb], timeout=900)
    return drc_key.load(report)


def select_paths(src, out, pcb, board, cfg):
    raw=out/'paths.raw'
    paths=out/'paths'
    if raw.exists():
        folder=out/'unsmoothed'
        folder.mkdir()
        reference=snapshot(src,folder)
        original=bare(k.LoadBoard(str(reference)),True)
        with raw.open() as stream:
            apply(original,cfg,stream)
        before=refill(reference,original,cfg,src)
    with paths.open() as stream:
        apply(board,cfg,stream)
    after=refill(pcb,board,cfg,src)
    if raw.exists():
        extra=drc_key.extra(after,before,diagnostics)
        if extra:
            paths.rename(out/'paths.rejected')
            shutil.copy2(raw,paths)
            for file in [pcb,pcb.with_suffix('.kicad_pro'),out/'refill.json']:
                if (folder/file.name).exists():
                    if file.exists():
                        file.rename(folder/('candidate-'+file.name))
                    shutil.copy2(folder/file.name,file)
            print('Grid 2 · smoothing rejected by DRC ·',sum(extra.values()),flush=True)
        (out/'smoothing.json').write_text(json.dumps(dict(accepted=not extra,
            new_checks=sorted({key[0] for key in extra})),indent=2)+'\n')


def search(args, out, pcb, board, cfg, wide, binary, limits):
    """Run the router on the bare board. What went wrong as (exit code, key, text), or None."""
    with (out/'input').open('x') as stream:
        export(board, cfg, stream, wide=wide)
    (out/'seed.txt').write_text(str(args.seed)+'\n')
    # A side that the program has seen on the board is no wish of the user. Later steps see it there again.
    kept = {key:value for key,value in cfg.items() if key!='side' or not getattr(args,'side_found',False)}
    (out/'grid2.json').write_text(json.dumps(kept, indent=2, ensure_ascii=False)+'\n')
    with spoke_plan.Plan(pcb,cfg,out) as plan:
        if not binary:
            binary.append(desktop_runtime.program(NATIVE/'grid2.cpp',out/'router'))
        keep=plan.variables()
    passes,seconds,watch=limits
    command = [binary[0], out/'paths', str(args.seed), str(round(cfg['width_mm']*1000)),
               *[str(cfg[key]) for key in ('gap_mm','via_mm','drill_mm','edge_mm')], str(min(cfg['passes'],passes))]
    if getattr(args,'smooth',False):
        command.append('--smooth')
    result=run_state.engine(command,out,seconds,watch=watch,**keep)
    failed=None
    if keep and result.returncode not in (0,1,2):
        # The spokes must never cost the route.
        failed=f'router exit {result.returncode}, routed again without them'
        move(out/'passes.log',out/'passes.spokes.log')
        result=run_state.engine(command,out,seconds,watch=watch)
    plan.report(failed)
    if result.returncode:
        lines=said(out,('@unreachable ','unreachable ','Blocked pad anchor ')) if result.returncode==2 else []
        return result.returncode,*{1:('passes','conflicts left after the last pass'),
                                   2:('unreachable',' '.join(lines[:1]) or 'a pad cannot be reached')}.get(
            result.returncode,('error',f'router exit {result.returncode}'))


def said(out, starts):
    """Lines of the router that begin like this. A run that goes on after a pause adds to the log and repeats them."""
    with (out/'passes.log').open(errors='replace') as log:
        return list(dict.fromkeys(line.strip() for line in log if line.startswith(starts)))


def move(file, dest):
    """rename(). On Windows the window may be reading the file at this moment."""
    for wait in (.02,.05,.1,.2,.5,1):
        try:
            return file.rename(dest)
        except PermissionError:
            time.sleep(wait)
    return file.rename(dest)


def aside(out, names, dest):
    """Move the files of a try to its own folder, or back."""
    dest.mkdir(exist_ok=True)
    for name in names:
        move(out/name,dest/name)


def further(board, cfg, history, own_gap):
    """What to change in the settings after every width has failed because a track cannot leave a pad, None if nothing.

    First the real outlines of the pads and other nodes inside them, then the clearance of the board instead of the
    default one. A board that is routed without this never gets here, so its tracks stay as they were.
    """
    if any('failed' not in row for row in history) or history[-1]['failed']!='unreachable':
        return None
    exact = dict(exact_pads=True)
    if not (cfg.get('exact_pads') or history[-1].get('exact_pads')):
        return exact
    gap = rule_gap(board)
    if own_gap or 'gap_mm' in history[-1] or not 0<gap<cfg['gap_mm']:
        return None
    return dict(exact,gap_mm=gap)


def event(name, **data):
    if os.environ.get('PCB_ASSIST_EVENTS')=='1':
        print('@pcb '+json.dumps(dict(event=name,**data)),flush=True)


def either_side(args, src, out, pcb, board, cfg, *more):
    """route_widths(). When all copper of the board is on one side and no route is found there, both sides are used.

    The settings that gave the board in out, and what became of the single side: None if both were free from the start.
    """
    from route_note import ONE_SIDE, given_up
    # A paused run, or one with another seed, that had already gone over to both sides.
    failed = given_up(os.environ.get('PCB_PREVIOUS')) or given_up(getattr(args,'after',None))
    if not failed:
        project = {p.name for p in out.iterdir()}  # with the folders for sheets and libraries
        clean = {file:file.read_bytes() for file in out.iterdir() if file.is_file()}
        event('one_side',side=cfg['side'],minutes=sides.TIME//60)
        try:
            return route_widths(args,src,out,pcb,board,cfg,*more,within=sides.TIME),None
        except run_state.Mismatch:
            raise
        except (ValueError,subprocess.SubprocessError) as error:
            failed = dict(side=cfg['side'],reason=re.sub(r'\. (?:Tracks may only|See ).*','',str(error)))
        os.environ.pop('PCB_PREVIOUS',None)
        aside(out,[p.name for p in list(out.iterdir()) if p.name not in project],out/ONE_SIDE)
        for file,data in clean.items():
            file.write_bytes(data)
        board = bare(k.LoadBoard(str(pcb)),args.reroute)
    print(f"Grid 2 · no route on the {failed['side']} alone · both sides are used now",flush=True)
    event('both_sides',**failed)
    args.one_side = failed
    return route_widths(args,src,out,pcb,board,{key:value for key,value in cfg.items() if key!='side'},*more),failed


def route_widths(args, src, out, pcb, board, cfg, explicit, narrow, own_gap=True, chosen=None, within=None):
    """Route at the width of the net classes and fall back to the narrow one. The settings that gave the board in out.

    `within`: seconds for all tries together, when there is another way after them.
    """
    tries=class_widths.plans(board,cfg,explicit,narrow,chosen) if cfg.get('class_widths') else [
        dict(width_mm=cfg['width_mm'],source='settings' if explicit else 'default',wide={})]
    base=list(tries)
    def extend(rows):
        change=further(board,cfg,rows,own_gap)
        if change:
            tries.extend(dict(plan,change=change) for plan in base)
        return change
    only=f". Tracks may only lie on the {cfg['side']}, --both-sides may help" if cfg.get('side') in sides.LAYERS else ''
    clean={file:file.read_bytes() for file in (pcb,pcb.with_suffix('.kicad_pro')) if file.is_file()}
    others={p.name for p in out.iterdir()}-{p.name for p in clean}
    binary,history,best=[],[],None
    first=spent=0
    previous=os.environ.get('PCB_PREVIOUS')
    if previous:
        # Go on with the try that was paused. Runs of older versions knew only the last one.
        note=Path(previous)/class_widths.NOTE
        saved=json.loads(note.read_text()) if note.is_file() else {}
        history,spent=saved.get('tries',[]),saved.get('paused',0)
        while len(history)>=len(tries) and extend(history[:len(tries)]):
            pass
        first=min(len(history),len(tries)-1) if note.is_file() else len(tries)-1
        for folder in Path(previous).glob('width-try-*'):
            shutil.copytree(folder,out/folder.name)
            others.add(folder.name)
        done=[(row['problems'],n) for n,row in enumerate(history) if 'problems' in row]
        if done:
            count,n=min(done)
            best=n,count,json.loads((out/f'width-try-{n+1}/grid2.json').read_text())
    def note(**more):
        chosen=history[best[0]] if best else row
        # What the user has not asked for, so that the next route of this board starts without it.
        settled=best[2] if best else trial
        used={}
        if chosen.get('exact_pads') and not cfg.get('exact_pads'):
            used['exact_pads']=True
        if not own_gap:
            used['gap_mm']=settled['gap_mm']
        (out/class_widths.NOTE).write_text(json.dumps(dict(width_mm=chosen['width_mm'],source=chosen['source'],
            reserved=chosen['reserved'],**(dict(chosen=used) if used else {}),tries=history,
            **(dict(one_side=args.one_side) if getattr(args,'one_side',None) else {}),**more),indent=2,ensure_ascii=False)+'\n')
    for n,plan in enumerate(tries):  # extend() adds to the list
        if n<first:
            continue
        last=n+1==len(tries)
        if n>first:
            os.environ.pop('PCB_PREVIOUS',None)
            for file,data in clean.items():
                file.write_bytes(data)
            board=bare(k.LoadBoard(str(pcb)),True)
        row=dict(width_mm=plan['width_mm'],source=plan['source'],reserved=len(plan['wide']))
        if plan.get('extra'):
            row['extra']=True
        change=plan.get('change',{})
        row.update(change)
        if not last and any(x.get('failed')=='slow' and not class_widths.extra(x) for x in history):
            # The time left for this try would not do at this pace. The last one has more.
            row.update(failed='slow',reason='not tried, the passes of an earlier try were too slow')
            print(f"Grid 2 · track width {row['width_mm']:g} mm · {row['reason']}",flush=True)
            history.append(row)
            continue
        trial={**cfg,'width_mm':plan['width_mm'],**change}
        # A paused try goes on with the time it had left.
        # The tries with the widths of the board and of the profile come on top. They must take nothing from the one with the class widths.
        limit=max(1,class_widths.LEAST-spent) if class_widths.extra(plan) else class_widths.share(
            class_widths.SECONDS-sum(x.get('seconds',0) for x in history if not class_widths.extra(x))-spent)
        longest = 7200
        if within:
            longest = max(1,within-sum(x.get('seconds',0) for x in history)-spent)
            limit = min(limit,longest)
        fault,began,spent=None,time.monotonic()-spent,0
        try:
            trial.update(resolve(board,trial,2,out,plan['source']))
            row['width_mm']=trial['width_mm']
            note()
            if cfg.get('class_widths'):
                print(f"Grid 2 · track width {trial['width_mm']:g} mm · {plan['source']}"+
                      (f" · room kept for {len(plan['wide'])} wider nets" if plan['wide'] else ''),flush=True)
            if change:
                print('Grid 2 · real pad outlines'+(f", clearance {trial['gap_mm']:g} mm from the board rules"
                                                    if 'gap_mm' in change else ''),flush=True)
                for text in exact_pads.describe(board):
                    print('Grid 2 · '+text,flush=True)
            fault=search(args,out,pcb,board,trial,plan['wide'],binary,
                         (trial['passes'],longest,None) if last else
                         (class_widths.PASSES,limit,class_widths.watch))
            if not fault:
                select_paths(src,out,pcb,board,trial)
                close=class_widths.too_close(pcb,out/'refill.json') if change else 0
                if close:
                    fault='clearance','clearance',f'KiCad finds {close} errors for tracks too close to other copper'
            if not fault:
                skipped=[line.split()[1:] for line in said(out,'@skipped ')]
                if skipped:
                    row['skipped']=[f'{pad} ({net_name(net)})' for net,pad,*_ in skipped]
                    print('Grid 2 · left without a track, copper of another net lies on them: '+
                          ', '.join(row['skipped']),flush=True)
        except subprocess.TimeoutExpired:
            if last and not best:
                if only:
                    raise ValueError('No route within the time limit'+only) from None
                raise
            fault='timeout','time','no route within the time limit'
        except run_state.GivenUp as error:
            fault=error.args[0],error.args[0],{'stalled':'the number of conflicts stopped falling',
                'late':'too little time is left for the conflicts to end',
                'slow':'the passes are too slow for the conflicts to end within the time limit'}[error.args[0]]
        except SystemExit:
            note(paused=round(time.monotonic()-began))
            raise
        except run_state.Mismatch:
            raise
        except (ValueError,subprocess.CalledProcessError) as error:
            if last and not best:
                raise
            fault='error','error',str(error)
        row['seconds']=round(time.monotonic()-began)
        if fault and last and not best and extend([*history,dict(row,failed=fault[1])]):
            last=False
        if fault:
            if last and not best:
                with (out/'passes.log').open(errors='replace') as log:
                    print(''.join(log.readlines()[:3]).strip(), file=sys.stderr)
                raise ValueError(f'Routing failed ({fault[0]}). {fault[2]}{only}. See {out/"passes.log"}')
            row.update(failed=fault[1],reason=fault[2])
        elif cfg.get('class_widths') and (best or not last):
            row['problems']=class_widths.problems(pcb,out/'refill.json',True,
                                                  [(pad,point(trial['origin'],int(x),int(y)),{v:k for k,v in LAYERS.items()}[int(z)]) for _,pad,x,y,z in skipped])
        history.append(row)
        if not fault and (best is None or row['problems']<best[1]):
            best=len(history)-1,row.get('problems',0),trial
        if best and not best[1]:
            break
        if not last:
            print(f"Grid 2 · track width {row['width_mm']:g} mm · "+(row.get('reason') or
                  f"KiCad reports {row['problems']} errors on tracks")+' · trying again',flush=True)
        if not last or best and best[0]!=len(history)-1:
            aside(out,{p.name for p in out.iterdir()}-others-{'router'},out/f'width-try-{len(history)}')
            others.add(f'width-try-{len(history)}')
    if best[0]!=len(history)-1:
        kept=out/f'width-try-{best[0]+1}'
        aside(kept,[p.name for p in kept.iterdir()],out)
    note()
    if cfg.get('class_widths'):
        print(f"Grid 2 · routed with {best[2]['width_mm']:g} mm · {history[best[0]]['source']}",flush=True)
    return best[2]


def widen(args, src, out, pcb, cfg, profile):
    """Give nets the width of their classes where there is room. The board stays as routed if KiCad finds anything new."""
    from freeze import capture
    if not class_widths.targets(k.LoadBoard(str(pcb)),profile.get('power_widths',{})):
        return
    folder=out/'widening'
    folder.mkdir()
    for name,data in [('protected.json',capture(k.LoadBoard(str(src)),[])),('profile.json',{**profile,'no_smd_drill':True})]:
        (folder/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    report=class_widths.widen(pcb,folder/'run',out/'grid2.json',folder/'profile.json',folder/'protected.json',
                              dict(os.environ,PCB_ASSIST_EVENTS='0'))
    if not report:
        return
    refilled=out/'refill.json'
    before=class_widths.problems(pcb,refilled)
    saved=[(file,Path(str(file)+date.today().strftime('.bak-%Y%m%d-before-widths'))) for file in (pcb,refilled)]
    for file,copy in saved:
        shutil.copy2(file,copy)
    shutil.copy2(report/pcb.name,pcb)
    try:
        drc_key.refill(pcb,refilled)
        good=class_widths.problems(pcb,refilled)<=before and not class_widths.hidden(json.loads(refilled.read_text()))
    except (subprocess.SubprocessError,OSError,ValueError) as error:
        print(f'Grid 2 · KiCad has not checked the wider tracks: {error}',flush=True)
        good=False
    if not good:
        for file,copy in saved:
            shutil.copy2(copy,file)
        print('Grid 2 · widening rejected by DRC',flush=True)


def reconnect(src, out, pcb, cfg, chosen, via_limit):
    """Join the pieces of copper areas that the tracks have cut off, and note for the report what became of them."""
    import pour_ties
    seconds = pour_ties.SECONDS
    if end := os.environ.get('PCB_END'):  # when place_compare.py stops the whole run. The vias and the report need time too
        seconds = min(seconds,float(end)-time.monotonic()-90)
    found = pour_ties.join(pcb,src,cfg,chosen,via_limit,seconds)
    note = out/class_widths.NOTE
    if found and note.is_file():
        note.write_text(json.dumps(dict(json.loads(note.read_text()),pours=found),indent=2,ensure_ascii=False)+'\n')


def count_vias(out, pcb):
    """Note all vias beside routed_vias, so that those added for the current can be told from the ones the user adds later."""
    note = out/class_widths.NOTE
    vias = sum(t.GetClass()=='PCB_VIA' for t in k.LoadBoard(str(pcb)).GetTracks())
    note.write_text(json.dumps(dict(json.loads(note.read_text()),vias=vias),indent=2,ensure_ascii=False)+'\n')


def strengthen(out, pcb, cfg, profile):
    """Vias on wide tracks get as much copper as the tracks. Any trouble leaves the board as it is."""
    import power_vias
    note = out/class_widths.NOTE
    routed = sum(t.GetClass()=='PCB_VIA' for t in k.LoadBoard(str(pcb)).GetTracks())  # place_compare.py judges the places by these
    note.write_text(json.dumps(dict(json.loads(note.read_text()),routed_vias=routed),indent=2,ensure_ascii=False)+'\n')
    try:
        found = power_vias.strengthen(pcb,out/'refill.json',cfg['gap_mm'],profile.get('via_limit'),
                                      copper=net_answers.copper_mm(profile,power_vias.COPPER))
    except (subprocess.SubprocessError,OSError,ValueError) as error:
        print(f'Grid 2 · vias on wide tracks keep their size: {error}',flush=True)
        return
    power_vias.tell(found)


def bare(board, reroute):
    """The board without its tracks and their teardrops. Tracks that join pins without a net stay: a new route could not tell that they are missing."""
    tracks = list(board.GetTracks())
    if tracks and not reroute:
        raise ValueError('Existing copper. Use --reroute for a full reroute on a copy')
    if any(t.IsLocked() for t in tracks):
        raise ValueError('Locked copper cannot be rerouted')
    kept = {t.m_Uuid.AsString() for row in netless.joints(board) for t in row['tracks']}
    for track in tracks:
        if track.GetNetCode()>0 or track.m_Uuid.AsString() not in kept:
            board.Delete(track)
    if reroute:
        for drop in [z for z in board.Zones() if z.IsTeardropArea()]:
            board.Delete(drop)
    return board


def route(args):
    src = args.board.resolve()
    rules = args.config or src.with_name('grid2.json')
    raw = json.loads(rules.read_text()) if args.config or rules.exists() else {}
    cfg = settings(raw)
    use_classes = grid_rules.class_widths(raw)
    raw = class_widths.typed(src,raw,bool(args.config))
    cfg = settings(raw)
    if use_classes:
        cfg['class_widths'] = True
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    pcb = snapshot(src, out)
    for ext in ('*.kicad_sym', '*.kicad_wks'):
        for f in src.parent.glob(ext):
            if not (out/f.name).exists():
                shutil.copy2(f, out/f.name)
    board = k.LoadBoard(str(pcb))
    if board.GetCopperLayerCount() != 2:
        raise ValueError('grid2 requires exactly two copper layers')
    profile = json.loads(args.profile.read_text()) if args.profile else {}
    chosen = power.validate(profile.get('power_widths',{}))
    net_answers.validate(profile.get('important_nets',{}))
    if unknown := sorted(name for name in chosen if not board.FindNet(name)):
        print(f"Grid 2 · power_widths names nets that this board does not have: {', '.join(unknown)}",flush=True)
    if chosen and not use_classes:
        print('Grid 2 · power_widths are only checked, not used: class_widths is off, or width_mm is set without it',flush=True)
    if found := class_widths.remember(board,raw,chosen):
        print(f'Grid 2 · {len(found)} nets keep the track width of the board, it is wider than their class asks for',flush=True)
    (out/class_widths.NOTE).unlink(missing_ok=True)
    check_refs(board,cfg,profile)
    if getattr(args,'both_sides',False):
        raw = dict(raw,side='both')
    cfg = sides.settle(board,dict(cfg,side=raw.get('side','auto')))
    args.side_found = raw.get('side','auto')=='auto'
    if side := cfg.get('side') if cfg.get('side') in sides.LAYERS else None:
        print(f'Grid 2 · tracks only on the {side}'+(', as on the board' if args.side_found else ''),flush=True)
    watch = {}
    if cfg.get('wide_gaps',True):
        try:
            watch = barriers.settle(pcb)
            if watch:
                print('Grid 2 · '+barriers.told(watch),flush=True)
        except ValueError as error:
            print(f'Grid 2 · gaps between nets cannot be compared: {error}. Check the insulation of high voltage yourself',flush=True)
    barriers.remember(watch,pcb)
    narrow = resolve(board,cfg,2)['width_mm']
    joints = netless.joints(board) if args.reroute else []
    if joints:
        print(f'Grid 2 · {len(joints)} connections of pins without a net keep their tracks: {netless.describe(joints)}',flush=True)
    joined = netless.pins(joints)
    rest = 'width_mm' in raw,narrow,'gap_mm' in raw,chosen
    if side and args.side_found and not getattr(args,'keep_side',False):
        cfg,failed = either_side(args,src,out,pcb,bare(board,args.reroute),cfg,*rest)
        side = None if failed else side
    else:
        cfg = route_widths(args,src,out,pcb,bare(board,args.reroute),cfg,*rest)
    if side:
        cfg['side'] = side
    from thermal_guard import protect
    protect(pcb,cfg,via_limit=profile.get('via_limit'),floor=narrow)
    if use_classes:
        # What later steps aim at, so that the next route of this board does not take it for a wish of the user.
        note = out/class_widths.NOTE
        note.write_text(json.dumps(dict(json.loads(note.read_text()),widths={**class_widths.classes(board),**chosen}),
                                   indent=2,ensure_ascii=False)+'\n')
    last = use_classes and not getattr(args,'keep_width',False)
    if last:
        widen(args,src,out,pcb,cfg,profile)
    if cfg.get('pour_ties',True):
        reconnect(src,out,pcb,cfg,chosen,profile.get('via_limit'))
    if last and not cfg['contact_refs']:
        strengthen(out,pcb,cfg,profile)
        count_vias(out,pcb)
    if cfg['contact_refs']:
        contacts.audit(k.LoadBoard(str(pcb)),cfg,out/'contacts.json')
    if joined != netless.pins(netless.joints(k.LoadBoard(str(pcb)))):
        raise ValueError('Connections of pins without a net have changed')
    if side and sides.crossed(k.LoadBoard(str(pcb)),cfg):
        raise ValueError(f'Tracks have left the {side}')
    routed = k.LoadBoard(str(pcb))
    if why := barriers.lost(routed,watch):
        print(f'Grid 2 · a wide gap is lost: {why}',flush=True)
    barriers.remember(barriers.result(routed,watch) if watch else {},pcb)
    profile['no_smd_drill'] = True
    (out/'profile.json').write_text(json.dumps(profile, indent=2, ensure_ascii=False)+'\n')
    check = subprocess.run([sys.executable,'-B',Path(__file__).with_name('assist.py'),
                            pcb,out/'report','--base',src,'--profile',out/'profile.json'])
    report = out/'report'/'metrics.json'
    if not report.exists():
        raise ValueError('Audit failed, no metrics')
    metrics = json.loads(report.read_text())
    active = metrics['active']
    if changed(metrics['base'],active,'parts','pad_shapes'):
        raise ValueError('Footprint or pad changed')
    print('grid2:',active['drc'], 'seed', args.seed, 'report', out/'report'/'index.html')
    return check.returncode


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('board', type=Path)
    p.add_argument('out', type=Path)
    p.add_argument('--config', type=Path, help='Default: grid2.json next to the board')
    p.add_argument('--profile', type=Path, help='Additional checks in the final audit')
    p.add_argument('--seed', type=int, default=7)
    p.add_argument('--reroute', action='store_true', help='Replace unlocked tracks and vias on the copy')
    p.add_argument('--both-sides', action='store_true', help='Use both sides although all copper of the board is on one')
    p.add_argument('--keep-side', action='store_true', help='Fail instead of using both sides when all copper of the board is on one and no route is found there')
    p.add_argument('--after', type=Path, help='Folder of an earlier run of this board. Start with both sides if it found no route on one')
    p.add_argument('--smooth', action='store_true', help='Straighten solved paths before import, retain paths.raw')
    p.add_argument('--keep-width', action='store_true', help='Leave widening to the net class widths, and the vias on wide tracks, for a later step')
    args = p.parse_args()
    if not 0 <= args.seed <= 4294967295:
        p.error('seed must be an unsigned 32-bit integer')
    try:
        return route(args)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        p.exit(1, f'grid2: {error}\n')


if __name__ == '__main__':
    sys.exit(main())
