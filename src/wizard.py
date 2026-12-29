"""Routing wizard policies and isolated baseline DRC worker."""
from pathlib import Path
import hashlib
import math
import json
import subprocess
import sys
import tempfile

from seed_race import corners


def outside_refs(board):
    """Detect parked components without excluding edge connectors."""
    x,y,width,height=board['bounds']
    def inside(point):
        return x<=point[0]<=x+width and y<=point[1]<=y+height
    return sorted(ref for ref,p in board['parts'].items() if p['pads'] and
                  not inside(p['xy']) and not any(inside(pad[2:4]) for pad in p['pads']))


def misplaced(parts,rules):
    def pin(ref,number):
        for pad in parts[ref]['pads']:
            if str(pad[0])==str(number):
                return pad
        raise ValueError(f'{ref}.{number}')
    result=[]
    for ref,rule in rules.items():
        number,other,target=rule['pair']
        a,b=pin(ref,number),pin(other,target)
        if not a[1] or a[1]!=b[1]:
            raise ValueError(f'{ref}.{number} ≠ {other}.{target}')
        item=parts[ref]
        if (math.dist(a[2:4],b[2:4])>rule['max_mm'] or item['side']!=rule['side']
                or item['angle'] not in [x%360 for x in rule.get('angles',[0,90,180,270])]):
            result.append(ref)
    return result


def tasks(layers,total,locked,placement):
    if layers not in (2,4,6,8) or (layers==2 and locked):
        return []
    if total>locked:
        return ['reroute']
    return ['finish','place'] if placement else ['finish']


def race_settings(goal,seed,schematic):
    if goal=='fast':
        return None
    if not schematic:
        raise ValueError('Для соревнования нужна схема / Seed race requires a schematic')
    return dict(goal=goal,seeds=f'{seed}, {42 if seed!=42 else 7}',workers=0)


def verify_inputs(paths,expected=None):
    result={}
    for path in paths:
        p=Path(path)
        raw=p.read_bytes()
        if p.suffix=='.json' and not isinstance(json.loads(raw),dict):
            raise ValueError(p.name)
        result[str(p)]=hashlib.sha256(raw).hexdigest()
    if expected is not None and result!=expected:
        raise ValueError('Файлы изменились. Откройте плату снова / Files changed. Reopen board')
    return result


def inputs(w):
    return [w.src,*[w.src.with_suffix(ext) for ext in ('.kicad_pro','.kicad_sch','.kicad_dru')
                    if w.src.with_suffix(ext).is_file()],*[p for p in w.files.values() if p]]


def metrics(data):
    return dict(length=round(data['length'],2),vias=len(data['vias']),bends=corners(data['traces']))


def baseline(src):
    from assist import snapshot
    with tempfile.TemporaryDirectory(prefix='pcb-assist-wizard-') as folder:
        pcb=snapshot(src,Path(folder))
        parity=pcb.with_suffix('.kicad_sch').is_file()
        path=Path(folder)/'drc.json'
        subprocess.run(['kicad-cli','pcb','drc','--format','json','--refill-zones',
                        *(['--schematic-parity'] if parity else []),'-o',path,pcb],
                       check=True,stdout=subprocess.DEVNULL)
        report=json.loads(path.read_text())
        roles=None
        if parity:
            import xml.etree.ElementTree as ET
            from roles import scan
            try:
                roles=scan(pcb)
            except (ValueError,OSError,subprocess.SubprocessError,RuntimeError,ET.ParseError) as exc:
                roles={'error':str(exc)}
        return dict(roles=roles,errors=sum(v['severity']=='error' for v in report['violations']),
                    warnings=sum(v['severity']=='warning' for v in report['violations']),
                    opens=len(report['unconnected_items']),
                    parity=len(report['schematic_parity']) if parity else None)


def review(root):
    """Verify saved output independently of the on-screen preview."""
    from assist import k,snapshot
    from references import display_refs
    from reroute4 import locked_signature,verify_locks
    from freeze import verify
    import contacts
    import fabrication
    import power
    import signal_check
    ctx=json.loads((root/'wizard.json').read_text())
    job=json.loads((root/'job.json').read_text())
    result=Path(ctx['result'])
    verify_inputs(ctx['inputs'],ctx['inputs'])
    with tempfile.TemporaryDirectory(prefix='pcb-assist-review-') as temp:
        folder=Path(temp)
        (folder/'before').mkdir()
        (folder/'after').mkdir()
        original=k.LoadBoard(str(snapshot(Path(job['board']),folder/'before')))
        board=k.LoadBoard(str(snapshot(result,folder/'after')))
        locks=locked_signature(original)
        verify_locks(board,locks)
        if job.get('critical'):
            verify(board,json.loads(Path(job['critical']).read_text()))
        parts=dict(display_refs(board))
        for ref,position in ctx.get('protected',{}).items():
            fp=parts.get(ref)
            if (not fp or math.dist(k.ToMM(fp.GetPosition()),position['xy'])>.000002
                    or abs(math.remainder(fp.GetOrientationDegrees()-position['angle'],360))>.00001
                    or fp.IsFlipped()!=(position['side']=='B')):
                raise ValueError('Placement changed · '+ref)
        grid_path=root/('grid2.json' if job['layers']==2 else 'grid.json')
        if job.get('auto_grid'):
            actual=sorted(root.glob('forecast-*/'+grid_path.name))
            if actual:
                grid_path=actual[-1]
        grid=json.loads(grid_path.read_text())
        info=dict(locked=len(locks),contacts=0)
        if grid.get('contact_refs'):
            import grid_rules
            from board_outline import Outline
            import class_widths
            grid=class_widths.on_board(board,grid,grid_rules.settings(grid)) if job['layers']==2 else grid_rules.settings(grid)
            if 'origin' not in grid:
                grid['origin']=[math.floor(x*20)/20 for x in Outline(board).require().bounds[:2]]
            k.ZONE_FILLER(board).Fill(board.Zones())
            rows=contacts.inspect(board,grid)
            info['contacts']=len(rows)
            if not rows or any(x['vias'] or x['foreign_tracks'] or x['fill_mm2'] for x in rows):
                raise ValueError('Contact protection failed')
        if ctx['preset'] in (1,4,5) or ctx['widths']:
            targets=ctx['widths']
            info['power']=power.audit(board,targets)
        if ctx['preset'] in (2,3,4,5) and ctx.get('signals'):
            audit=signal_check.audit(board,ctx['signals'])
            info['signals']=audit
        if result.with_suffix('.kicad_sch').is_file():
            from circuits import audit
            import xml.etree.ElementTree as ET
            try:
                info['circuits']=audit(result,root/'circuits')
            except (ValueError,OSError,RuntimeError,subprocess.SubprocessError,ET.ParseError) as exc:
                info['circuits']={'error':str(exc)}
        if ctx['fab']:
            report=fabrication.export(result,root/'wizard-dfm',ctx['fab'],dfm_only=True)
            info['dfm']=dict(errors=len(report['errors']),warnings=len(report['warnings']),
                             complete=report['complete'],missing=report.get('missing',[]))
    (root/'wizard-review.json').write_text(json.dumps(info,ensure_ascii=False,indent=2))


def tht_preview(src,mode='compact',grid=None):
    from placement_race import compare
    if mode=='race':
        return compare(src,grid or {})
    entry=compare(src,grid or {},modes=(mode,),probe=False)['entries'][0]
    if 'error' in entry:
        raise ValueError(entry['error'])
    return entry


if __name__=='__main__':
    if sys.argv[1]=='--tht':
        options=json.load(sys.stdin) if len(sys.argv)>3 else {}
        print(json.dumps(tht_preview(Path(sys.argv[2]),**options)))
    elif sys.argv[1]=='--review':
        review(Path(sys.argv[2]))
    else:
        print(json.dumps(baseline(Path(sys.argv[1]))))
