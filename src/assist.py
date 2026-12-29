#!/usr/bin/env python3
"""KiCad placement and routing assistant. Input projects are never saved."""
from project_paths import ASSETS
import argparse
import collections
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from board_outline import Outline, protected
from board_rules import keep_legacy_rules
from copper import audit
import barriers
from route_note import one_side
import drc_key
from mechanics import inspect, via_keepouts
from pad_view import pad_geometry
from references import check_refs, display_refs, repeats
from place import k, xy, box, pad, optimize
from refine import refine
from router import route
from freeze import verify, check_connections
from paths import path_between


SKIPPED = 'skipped-sheets.json'


def sheet_refs(sheet):
    """Files of the sub-sheets, as written in the schematic. KiCad 6 called the field "Sheet file"."""
    import re
    refs,owner = [],None
    for item,ref in re.findall(r'\((sheet|symbol)\s|\(property\s+"Sheet ?file"\s+"((?:[^"\\]|\\.)*)"',
                               sheet.read_text(encoding='utf-8',errors='replace'),re.I):
        if item:
            owner = item
        elif owner!='symbol':  # A part may have a field with the same name.
            refs.append(re.sub(r'\\+','/',ref.replace('\\"','"')))
    return refs


def top_sheets(pcb):
    """Names of the top sheets. KiCad 10 lists them in the project, but ignores a list of one."""
    first = pcb.with_suffix('.kicad_sch').name
    try:
        project = json.loads(pcb.with_suffix('.kicad_pro').read_text(encoding='utf-8'))
        names = [str(row['filename']) for row in project['schematic']['top_level_sheets']]
    except (OSError,ValueError,KeyError,TypeError):
        names = []
    return [first,*(name for name in dict.fromkeys(names) if name!=first)] if len(names)>1 else [first]


def skipped_sheets(folder):
    """Sheets that exist in the original project but were not copied: name in this copy -> original file."""
    try:
        data = json.loads((folder/SKIPPED).read_text(encoding='utf-8'))
    except (OSError,ValueError):
        return {}
    return data if isinstance(data,dict) else {}


def copy_sheets(src, out):
    """Copy only referenced KiCad sheets inside the source project. Remember the others."""
    root = src.parent.resolve()
    known = skipped_sheets(root)
    tops = top_sheets(src)
    pending = [(Path(os.path.normpath(name)),()) for name in tops]
    seen,skipped = set(),{}
    while pending:
        # The copy keeps the names from the schematic, so a linked sheet stays readable.
        name,above = pending.pop()
        sheet = root/name
        real = sheet.resolve()
        if name in seen or real in above or name.is_absolute():
            continue
        seen.add(name)
        inside = real.is_relative_to(root) or str(name)==tops[0]  # The snapshot always has the main sheet.
        if name.parts[:1]==('..',) or not inside or not sheet.is_file():
            origin = str(sheet) if sheet.is_file() else known.get(str(name))
            if origin:
                skipped[str(name)] = origin
            continue
        dest = out/name
        if not dest.exists():
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(sheet,dest)
        pending += [(Path(os.path.normpath(name.parent/ref)),(*above,real)) for ref in sheet_refs(sheet)]
    if skipped:
        (out/SKIPPED).write_text(json.dumps(skipped,ensure_ascii=False,indent=2),encoding='utf-8')


def snapshot(src, out):
    if src.suffix != '.kicad_pcb' or not src.is_file():
        raise ValueError('Expected a KiCad board')
    for suffix in ('.kicad_pcb','.kicad_pro','.kicad_sch','.kicad_dru','.kicad_sym','.drawn-widths.json','.drawn-side.json','.drawn-gaps.json'):
        file = src.with_suffix(suffix)
        if file.is_file():
            shutil.copyfile(file, out / file.name)
    keep_legacy_rules(src,out/src.name)
    copy_sheets(src,out)
    for pattern in ('*.kicad_sym','*.kicad_wks'):
        for file in src.parent.glob(pattern):
            if file.is_file() and not (out/file.name).exists():
                shutil.copy2(file,out/file.name)
    for name in ('fp-lib-table','sym-lib-table','routed-width.json'):
        file = src.parent/name
        if file.is_file():
            shutil.copyfile(file, out/name)
    for lib in src.parent.glob('*.pretty'):
        if lib.is_dir() and not lib.is_symlink():
            shutil.copytree(lib,out/lib.name,symlinks=True)
    return out/src.name


def drc(pcb, name):
    path = pcb.parent/(name+'.json')
    args = ['kicad-cli','pcb','drc','--severity-all','--format','json','-o',str(path)]
    parity = pcb.with_suffix('.kicad_sch').is_file()
    if parity:
        args.append('--schematic-parity')
    drc_key.run(args+[str(pcb)],timeout=900)
    data = json.loads(path.read_text())
    errors = sum(i['severity']=='error' for i in data['violations'])
    result = dict(errors=errors, warnings=len(data['violations'])-errors,
                  opens=len(data['unconnected_items']),
                  parity=len(data['schematic_parity']) if parity else None)
    limited = drc_key.limited(data)
    return dict(result,limited=limited) if limited else result


def sorted_pads(pads, shapes):
    """Preserve duplicate pad numbers and the matching drill/layer outlines."""
    pairs = sorted(zip(pads,shapes,strict=True), key=lambda pair: (pair[0],json.dumps(pair[1],sort_keys=True)))
    return [p for p,_ in pairs], [g for _,g in pairs]


def changed(old, new, *keys):
    """Which of `keys` differ between two results of view(), as far as the board is concerned.

    The box of a part is only its drawing: KiCad gives lines without a width another one when it saves an old board.
    Tracks and vias without IDs come back from a saved board in another order, and pads of turned parts 1 nm away.
    """
    def same(a, b):
        if isinstance(a,(list,tuple)) and isinstance(b,(list,tuple)):
            return len(a)==len(b) and all(map(same,a,b))
        if isinstance(a,dict) and isinstance(b,dict):
            return a.keys()==b.keys() and all(same(a[key],b[key]) for key in a)
        if isinstance(a,float) and isinstance(b,(int,float)) or isinstance(b,float) and isinstance(a,int):
            return abs(a-b)<2.5e-6  # mm
        return a==b
    def plain(data, key):
        if key=='parts':
            return {ref:{name:value for name,value in row.items() if name!='box'} for ref,row in data[key].items()}
        if key in ('vias','via_sizes'):
            return sorted(zip(data['vias'],data['via_sizes'],strict=True))
        return sorted(data[key]) if key=='traces' else data[key]
    return [key for key in keys if not same(plain(old,key),plain(new,key))]


def with_ids(pcb, folder):
    """The project of `pcb` in `folder`, saved by this KiCad, if an older one than KiCad 6 has written the board. Else `pcb`.

    Such files hold no IDs. KiCad makes up new ones each time it loads them, so nothing on the board can be found again.
    """
    version = re.search(r'\(kicad_pcb\s+\(version\s+(\d+)',pcb.read_text(encoding='utf-8',errors='replace')[:400])
    if not version or int(version[1])>=20200000:
        return pcb
    old = k.LoadBoard(str(pcb))
    before = view(old,{})
    shutil.copytree(pcb.parent,folder,ignore=shutil.ignore_patterns(pcb.name),symlinks=True)
    if not k.SaveBoard(str(folder/pcb.name),old,True):
        raise ValueError('KiCad could not convert the old board')
    if wrong := changed(before,view(k.LoadBoard(str(folder/pcb.name)),{}),'parts','pad_shapes','contours','traces','vias','via_sizes'):
        raise ValueError('KiCad has changed the old board while converting it: '+', '.join(wrong))
    return folder/pcb.name


def view(board, cfg):
    check_refs(board,cfg)
    bb = board.GetBoardEdgesBoundingBox()
    try:
        outline = Outline(board)
    except ValueError:
        # Still allow inspecting a malformed original in a comparison.
        outline = None
    pad_shapes,via_sizes={},[]
    parts, nets, traces, vias = {}, collections.defaultdict(lambda:[0,0]), [], []
    for ref,f in display_refs(board):
        pads = []
        pad_shapes[ref]=[]
        for p in f.Pads():
            pad_shapes[ref].append(pad_geometry(p,board))
            pads.append([p.GetNumber(),p.GetNetname(),*xy(p),*k.ToMM(p.GetSize()),
                         p.GetOrientationDegrees(),k.ToMM(p.GetDrillSize().x)])
        # KiCad may reorder pads on save. Keep geometry paired, including duplicate numbers.
        pads, pad_shapes[ref] = sorted_pads(pads,pad_shapes[ref])
        parts[ref] = dict(xy=xy(f),side='B' if f.IsFlipped() else 'F',
                          value=f.GetValue(),angle=round(f.GetOrientationDegrees()%360,3),
                          box=box(f),pads=pads,fp=str(f.GetFPID().GetLibItemName()))
    for t in board.GetTracks():
        net = t.GetNetname()
        if t.GetClass()=='PCB_VIA':
            nets[net][1]+=1
            vias.append([net,*xy(t)])
            via_sizes.append([k.ToMM(t.GetWidth(k.F_Cu)),k.ToMM(t.GetDrillValue())])
        else:
            nets[net][0]+=k.ToMM(t.GetLength())
            traces.append([net,k.LayerName(t.GetLayer()),*k.ToMM(t.GetStart()),
                           *k.ToMM(t.GetEnd()),k.ToMM(t.GetWidth())])
    pairs = {}
    cache = {}
    issues = inspect(board,cfg)
    copper = audit(board,cfg)
    issues.extend(copper["errors"])
    for ref, rule in cfg.get('place',{}).items():
        pin, target, number = rule['pair']
        src = pad(board.FindFootprintByReference(ref),pin)
        dst = pad(board.FindFootprintByReference(target),number)
        distance = math.dist(xy(src),xy(dst))
        pairs[ref] = dict(pair=rule['pair'],mm=round(distance,3),limit=rule['max_mm'],
                          net=src.GetNetname(),start=xy(src),end=xy(dst),path=path_between(board,src,dst,cache))
        if not src.GetNetname() or src.GetNetname()!=dst.GetNetname():
            issues.append(f'{ref}.{pin} и {target}.{number} в разных цепях')
        if distance > rule['max_mm'] or parts[ref]['side'] != rule['side']:
            issues.append(f'{ref}: расстояние или сторона')
        if parts[ref]['angle'] not in [a%360 for a in rule.get('angles',[0,90,180,270])]:
            issues.append(f'{ref}: поворот')
    from decouple import audit as check_decoupling
    decoupling=check_decoupling(board,cfg,issues,cache)
    from power import audit as widths
    # The source has the same repeats, so they are a warning and no issue of the result.
    shared=repeats(board)
    # A board may have to lose a wide gap, so that is a warning too. The steps after the router compare it with barriers.worse().
    gaps=barriers.report(board)
    return dict(dict(repeats=shared) if shared else {},**(dict(gaps=gaps) if gaps else {}),
                power=widths(board,cfg.get('power_widths',{})),decoupling=decoupling,contours=outline.rings if outline else [],
                preplaced=sorted(protected(board,cfg,outline)) if outline else [],
                bounds=[k.ToMM(v) for v in (bb.GetX(),bb.GetY(),bb.GetWidth(),bb.GetHeight())],
                pad_shapes=pad_shapes,via_sizes=via_sizes,
                parts=parts,pairs=pairs,issues=issues,copper=copper,
                length=round(sum(v[0] for v in nets.values()),2),vias=vias,traces=traces,
                nets={n:[round(v[0],3),v[1]] for n,v in nets.items()})


def read(file):
    return json.loads(file.read_text()) if file else {}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('board',type=Path)
    p.add_argument('out',type=Path,help='New output directory')
    for name in ('profile','base','angles','routing','frozen'):
        p.add_argument('--'+name,type=Path)
    p.add_argument('--pair-result',type=Path,help=argparse.SUPPRESS)
    p.add_argument('--jar',type=Path,default=Path.home()/'.local/share/freerouting/freerouting-2.6.0.jar')
    p.add_argument('--trial-settings',type=Path)
    p.add_argument('--strategy')
    p.add_argument('--placement-only',action='store_true',help='Expect unrouted connections')
    p.add_argument('--place',action='store_true',help='Move configured SMD or explicitly enabled THT parts on an unrouted board')
    p.add_argument('--route',action='store_true',help='Run Freerouting on a copy')
    args=p.parse_args()
    out=args.out.resolve()
    cfg=read(args.profile)
    if args.place and not cfg:
        p.error('--place needs --profile')
    if args.route and args.placement_only:
        p.error('--route conflicts with --placement-only')
    out.mkdir(parents=True,exist_ok=False)
    pcb=snapshot(args.board.resolve(),out)
    board=k.LoadBoard(str(pcb))
    from decouple import prepare
    check_refs(board,cfg)
    prepare(board,cfg,args.place)
    source=view(board,cfg)
    base=before=None
    import class_widths
    if args.base:
        archive=out/'base'
        archive.mkdir()
        old=snapshot(args.base.resolve(),archive)
        before=k.LoadBoard(str(old))
        base=view(before,cfg)
        base['widths']=class_widths.audit(before,archive)
        base['drc']=drc(old,'drc')
    elif args.place or args.route:
        base=source
    angles=read(args.angles)
    moves=[]
    if args.place:
        Outline(board).require()
        if len(board.GetTracks()) and not args.trial_settings:
            p.error('Placement requires an unrouted board without vias')
        if args.trial_settings:
            from adaptive import eligible,reassess
            options=read(args.trial_settings)
            eligible(board,cfg,source,options['grid'])
            if len(board.GetTracks()):
                from adaptive import guard_copper
                from reroute4 import verify_locks
                locks=guard_copper(board,cfg,options)
        angles=optimize(board,cfg)
        moves=refine(board,cfg)
        if args.trial_settings:
            reassess(board,cfg,source,options,out)
        via_keepouts(board,cfg)
        k.ZONE_FILLER(board).Fill(board.Zones())
        k.SaveBoard(str(pcb),board)
        if args.trial_settings and len(board.GetTracks()):
            verify_locks(k.LoadBoard(str(pcb)),locks)
    initial=view(board,cfg)
    snapshot_data=read(args.frozen)
    routing=read(args.routing)
    if cfg.get("no_smd_drill"):
        routing["no_smd_drill"]=True
    if snapshot_data:
        verify(board,snapshot_data)
        routing['frozen_nets']=list(snapshot_data['copper'])
    protected=routing.get('frozen_nets', [])
    if args.route:
        check=drc(pcb,'preflight')
        if check['errors'] or check['parity'] or initial['issues']:
            raise ValueError((check,initial['issues']))
        if protected:
            check_connections(board,protected,read(out/'preflight.json'))
        route(pcb,routing,args.jar.resolve(),args.strategy)
    saved=k.LoadBoard(str(pcb))
    result=view(saved,cfg)
    result['drc']=drc(pcb,'drc')
    result['widths']=class_widths.audit(saved,out)
    if args.pair_result:
        result['diff_pair']=read(args.pair_result)
    overlay={}
    if 'signal_check' in cfg:
        from signal_check import audit as check_signals
        result['signals']=check_signals(saved,cfg['signal_check'],overlay)
        (out/'signals.json').write_text(json.dumps(result['signals'],indent=2,ensure_ascii=False))
    if snapshot_data:
        verify(saved,snapshot_data)
        check_connections(saved,protected,read(out/'drc.json'))
        result['verified']=len(protected)
    if 'via_limit' in cfg:
        result['via_limit']=cfg['via_limit']
    result['stage']=bool(args.placement_only or (args.place and not args.route))
    if args.place:
        if cfg.get('auto_sides'):
            result['side_choices']=cfg.get('side_choices',{})
            (out/'sides.json').write_text(json.dumps(result['side_choices'],indent=2))
            for ref,choice in result['side_choices'].items():
                after=result['parts'][ref]
                if (after['side']!=choice['selected'] or
                        any(initial['parts'][ref][key]!=after[key] for key in ('xy','angle','pads')) or
                        sorted(p[:2] for p in source['parts'][ref]['pads'])!=sorted(p[:2] for p in after['pads'])):
                    raise ValueError(f'{ref}: side or net mismatch after saving')
        result['preplaced'] = source['preplaced']
        for ref in result['preplaced']:
            if ref not in result['parts'] or changed(dict(parts={ref:source['parts'][ref]}),dict(parts={ref:result['parts'][ref]}),'parts'):
                result['issues'].append(f'{ref}: предустановленная деталь изменилась')
    if args.route:
        for ref,old in initial['parts'].items():
            cur=result['parts'][ref]
            if any(old[key]!=cur[key] for key in ('xy','side','angle','pads')):
                result['issues'].append(f'{ref}: посадочное место изменилось при трассировке')
    from access import corridor
    for frame in (base,result):
        if frame is None or not cfg.get('access'):
            continue
        frame['zones']=cfg['access'].get('zones',[])
        frame['cables']={}
        for ref,spec in cfg['access'].get('ports',{}).items():
            part=frame['parts'].get(ref)
            if part:
                frame['cables'][ref]=corridor(part['box'],part['angle'],spec)
    bundle=dict(title=cfg.get('title',pcb.stem),active=result,base=base,
                highlights=cfg.get('highlights',{}),watch=cfg.get('watch',[]),fixed=cfg.get('fixed',{}),angles=angles,moves=moves)
    if cfg.get('no_smd_drill') or cfg.get('separation'):
        (out/'copper.json').write_text(json.dumps(result['copper'], ensure_ascii=False, indent=2))
    asked=cfg.get('important_nets')
    if asked:
        import net_report
        for frame,routed in ((result,saved),(base,before)):
            if frame is not None and routed is not None:
                try:
                    frame['asked']=net_report.audit(routed,asked)
                except ValueError as error:  # a damaged profile must not stop the check of a board
                    print(error,flush=True)
        if result.get('asked'):
            (out/'asked.json').write_text(json.dumps(result['asked'],indent=2,ensure_ascii=False))
    if result['power']:
        (out/'power.json').write_text(json.dumps(dict(before=base['power'] if base else {},
            after=result['power']),indent=2,ensure_ascii=False))
    if result['widths']:
        (out/'widths.json').write_text(json.dumps(result['widths'],indent=2,ensure_ascii=False))
    if result['decoupling']:
        (out/'decoupling.json').write_text(json.dumps(result['decoupling'],indent=2,ensure_ascii=False))
    data=json.dumps(bundle,ensure_ascii=False,allow_nan=False)
    (out/'metrics.json').write_text(data)
    if overlay:
        bundle['signal_planes']=overlay
        data=json.dumps(bundle,ensure_ascii=False,allow_nan=False)
    html=(ASSETS/'report.html').read_text().replace('/*BOARD*/',data.replace('<','\\u003c'))
    if result.get('repeats'):
        from html_ui import repeats_note
        html=repeats_note(html)
    if result.get('gaps'):
        from html_ui import gaps_note
        html=gaps_note(html)
    pours=(result['widths'].get('router') or {}).get('pours') or {}
    if pours.get('left') or pours.get('failed') or any(tie['narrow'] for tie in pours.get('tied',())):
        from html_ui import pours_note
        html=pours_note(html)
    if one_side(result):
        from html_ui import side_note
        html=side_note(html)
    limited=result['drc'].get('limited')
    if limited:
        from html_ui import limit_note
        html=limit_note(html)
    (out/'index.html').write_text(html)
    print(out/'index.html', result['drc'], result['issues'])
    for row in result.get('repeats',()):
        print(f"Repeated reference {row['ref'] or '(empty)'}: {', '.join(row['parts'])}")
    for row in result.get('gaps',()):
        print('Wide gap lost: '+barriers.words(row))
    if limited:
        print('KiCad listing may be capped: '+', '.join(limited['types'])+
              ('. Errors of tracks may be hidden as well' if limited['hidden'] else ''))
    checks=result['drc']
    return 2 if (result['issues'] or checks['errors'] or checks['parity'] or
                 (checks['opens'] and (args.route or not (args.place or args.placement_only)))) else 0


if __name__=='__main__':
    sys.exit(main())
