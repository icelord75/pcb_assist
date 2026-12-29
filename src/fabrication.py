"""Bare-board export on a private KiCad snapshot. No board writes outside the run."""
from project_paths import ASSETS
import dfm
import hashlib
import io
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import zipfile


def profiles():
    return json.loads((ASSETS/'fabricators.json').read_text())['profiles']


def require(ok, message):
    if not ok:
        raise ValueError(message)


def hole(x, y, dx, dy, angle):
    # Excellon coordinates, including the centreline of a rotated oblong.
    a = math.radians(angle + (90 if dy > dx else 0))
    r = abs(dx-dy)/2
    u, v = r*math.cos(a), r*math.sin(a)
    return min(dx,dy), x-u, -y-v, x+u, -y+v


def check_drill(data, kind, count, expected):
    plating = 'Plated' if kind == 'PTH' else 'NonPlated'
    lines = data.strip().splitlines()
    require(data.startswith('M48\n') and lines[-1]=='M30' and 'METRIC' in lines
            and 'G90' in lines and f'; #@! TF.FileFunction,{plating},1,{count},{kind}' in lines,
            f'Excellon header / EOF · {kind}')
    tools = {}
    pending = list(expected)
    tool = None
    number = r'(-?\d+(?:\.\d+)?)'
    point = 'X'+number+'Y'+number
    for line in lines:
        if line.startswith(';') or line in ('M48','FMAT,2','METRIC','%','G90','G05','M30'):
            continue
        if m := re.fullmatch(r'(T\d+)C'+number,line):
            tools[m[1]] = float(m[2])
            continue
        if line in tools:
            tool = tools[line]
            continue
        m = re.fullmatch(point+'(?:G85'+point+')?',line)
        require(m and tool, f'{kind} · {line}')
        x,y = float(m[1]),float(m[2])
        u,v = (float(m[3]),float(m[4])) if m[3] else (x,y)
        for i, h in enumerate(pending):
            if any(max(abs(a-b) for a,b in zip(h,coords)) <= .000501
                   for coords in ((tool,x,y,u,v),(tool,u,v,x,y))):
                pending.pop(i)
                break
        else:
            raise ValueError(f'{kind} XY / Ø · {line} · {tool}')
    require(not pending, f'{kind} missing · {len(pending)}')


def geometry(board, profile, report):
    import pcbnew as k
    from board_outline import Outline
    require(Outline(board).rings, 'Edge.Cuts')
    n = board.GetCopperLayerCount()
    report['layers'] = n
    require(n in profile['layers'], f'{n}L ∉ {profile["layers"]}')
    drills = {'PTH':[], 'NPTH':[]}
    values = {}

    def record(key, value):
        values[key] = min(values.get(key,value),value)

    settings = board.GetDesignSettings()
    record('project_clearance_mm', k.ToMM(settings.m_MinClearance))
    record('thickness_mm', k.ToMM(settings.GetBoardThickness()))
    for z in board.Zones():
        if not z.GetIsRuleArea() and z.IsOnCopperLayer():
            record('zone_gap_mm', k.ToMM(z.GetLocalClearance()))
    for t in board.GetTracks():
        if not isinstance(t,k.PCB_VIA):
            record('trace_mm', k.ToMM(t.GetWidth()))
            continue
        require(t.GetViaType()==k.VIATYPE_THROUGH, 'Blind / buried / microvia')
        d = k.ToMM(t.GetDrillValue())
        diameter = min(k.ToMM(t.GetWidth(l)) for l in board.GetEnabledLayers().CuStack())
        record('via_pad_mm',diameter)
        record('via_ring_mm',(diameter-d)/2)
        record('via_hole_mm',d)
        drills['PTH'].append(hole(*k.ToMM(t.GetPosition()),d,d,0))
    for pad in board.GetPads():
        dx,dy = k.ToMM(pad.GetDrillSize())
        if not dx or not dy:
            continue
        kind = 'NPTH' if pad.GetAttribute()==k.PAD_ATTRIB_NPTH else 'PTH'
        drills[kind].append(hole(*k.ToMM(pad.GetPosition()),dx,dy,pad.GetOrientationDegrees()))
    for kind, holes in drills.items():
        for h in holes:
            record('drill_mm',h[0])
            record('npth_mm' if kind=='NPTH' else 'finished_pth_mm',h[0])
    report['holes'] = {kind:len(v) for kind,v in drills.items()}
    report['slots'] = sum(h[1:3]!=h[3:] for v in drills.values() for h in v)
    report['measurements'] = values
    return drills


def layers(n):
    return (['F.Cu'] + [f'In{i}.Cu' for i in range(1,n-1)] +
            ['B.Cu','F.Mask','B.Mask','F.Silkscreen','B.Silkscreen','Edge.Cuts'])


def verify(folder, n, drills, warnings):
    jobs = list(folder.glob('*.gbrjob'))
    require(len(jobs)==1,'Gerber job')
    job = json.loads(jobs[0].read_text())
    functions = [f'Copper,L{i},'+('Top' if i==1 else 'Bot' if i==n else 'Inr')
                 for i in range(1,n+1)]
    functions += ['SolderMask,Top','SolderMask,Bot','Legend,Top','Legend,Bot','Profile']
    attrs = job['FilesAttributes']
    require(job['GeneralSpecs']['LayerNumber']==n and
            sorted(a['FileFunction'] for a in attrs)==sorted(functions),'Gerber layer set')
    files = {f.name:f for f in folder.glob('*.gbr')}
    require(len(files)==len(attrs) and set(files)=={a['Path'] for a in attrs},'Gerber paths')
    guid = job['GeneralSpecs']['ProjectId']['GUID']
    for a in attrs:
        name = a['Path']
        fn = a['FileFunction'].replace('SolderMask','Soldermask')
        data = files[name].read_text()
        expected = [fn] if fn!='Profile' else ['Profile,NP','Profile,P']
        tags = re.findall(r'%TF.FileFunction,([^*]+)\*%',data)
        require(len(tags)==1 and tags[0] in expected and data.rstrip().endswith('M02*')
                and '%MOMM*%' in data, name+' · X2')
        polarity = 'Negative' if fn.startswith('Soldermask') else 'Positive'
        require(a['FilePolarity']==polarity and
                (fn=='Profile' or f'%TF.FilePolarity,{polarity}*%' in data)
                and '%TF.SameCoordinates,Original*%' in data
                and any(guid in line for line in data.splitlines() if line.startswith('%TF.ProjectId,')),
                name+' · polarity / origin / project')
        if not re.search(r'^(?:G0[123])?[XY].*D0[13]\*',data,re.M):
            require(fn.startswith(('Legend','Soldermask')),name+' · empty')
            warnings.append(name+' · empty / пусто')
    for kind,holes in drills.items():
        paths = list(folder.glob(f'*-{kind}.drl'))
        if not paths and not holes:
            continue
        require(len(paths)==1,kind)
        check_drill(paths[0].read_text(),kind,n,holes)
        if holes:
            files[paths[0].name] = paths[0]
    require(all(p.name in files or p.name.endswith(('-PTH.drl','-NPTH.drl'))
                for p in folder.glob('*.drl')), 'Unexpected drill span')
    return files


def plot(pcb, folder, n):
    folder.mkdir()
    for args in (['gerbers','--layers',','.join(layers(n)),'--no-protel-ext'],
                 ['drill','--format','excellon','--excellon-separate-th',
                  '--excellon-oval-format','alternate','--excellon-units','mm']):
        subprocess.run(['kicad-cli','pcb','export',*args,'-o',str(folder)+'/',str(pcb)],check=True)


def pack(files, report):
    buf = io.BytesIO()
    report['sha256'] = {}
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        for name,path in sorted(files.items()):
            data = path.read_bytes()
            report['sha256'][name] = hashlib.sha256(data).hexdigest()
            z.writestr(name,data)
    with zipfile.ZipFile(buf) as z:
        require(z.testzip() is None and sorted(z.namelist())==sorted(files),'ZIP CRC')
    return buf.getvalue()


def export(src, root, pid, *, dfm_only=False):
    from assist import snapshot,k
    root.mkdir(parents=True,exist_ok=True)
    require(not any(root.iterdir()),'Output folder must be empty')
    report = dict(source=str(src),errors=[],warnings=[],findings=[],complete=False,dfm_only=dfm_only)
    try:
        profile = next(p for p in profiles() if p['id']==pid)
        report['profile'] = profile
        report['scope'] = 'Partial checks only. Verify stackup, copper, mask, slots and order options with vendor.'
        report['kicad'] = subprocess.check_output(['kicad-cli','version'],text=True).strip()
        work = root/'snapshot'
        work.mkdir()
        pcb = snapshot(src,work)
        report['source_sha256'] = hashlib.sha256(pcb.read_bytes()).hexdigest()
        require(pcb.with_suffix('.kicad_pro').exists(),'.kicad_pro')
        parity = pcb.with_suffix('.kicad_sch').is_file()
        if parity:
            parity = dfm.schematic(pcb,report)
        else:
            dfm.add(report,'DRC','schematic','Нет проверки схемы / No schematic check',warning=True)
        path = root/'drc.json'
        subprocess.run(['kicad-cli','pcb','drc','--refill-zones','--save-board',
                        '--severity-all','--format','json',
                        *(['--schematic-parity'] if parity else []),'-o',str(path),str(pcb)],check=True)
        drc = json.loads(path.read_text())
        dfm.drc_findings(report,drc)
        board = k.LoadBoard(str(pcb))
        drills = geometry(board,profile,report)
        dfm.coverage(report)
        dfm.inspect(board,report,pcb)
        report['custom_rules'] = dfm.custom_rules(board,pcb,root)
        if report['custom_rules']=='dropped':
            dfm.add(report,'DRC','custom_rules',dfm.DROPPED)
        dfm.process_drc(pcb,root,report,drc)
        report['complete'] = True
        if not dfm_only and not report['errors']:
            plots = work/'plots'
            plot(pcb,plots,report['layers'])
            notices = []
            files = verify(plots,report['layers'],drills,notices)
            for notice in notices:
                dfm.add(report,'CAM','empty',notice,warning=True)
            data = pack(files,report)
            name = pcb.stem+'-'+pid+'.zip'
            tmp = root/'archive.part'
            tmp.write_bytes(data)
            require(tmp.read_bytes()==data,'ZIP readback')
            tmp.rename(root/name)
            report['zip'] = name
    except Exception as e:
        dfm.add(report,'System',type(e).__name__,str(e))
    dfm.write_report(root,report)
    return report


if __name__=='__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('profile')
    parser.add_argument('--dfm-only',action='store_true')
    args=parser.parse_args()
    result=export(args.board.resolve(),args.out.resolve(),args.profile,dfm_only=args.dfm_only)
    sys.exit(0 if result['complete'] and not result['errors'] else 1)
