"""Find capacitor-to-supply-pin candidates on a KiCad snapshot."""
from collections import Counter,defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import math
import re
import subprocess
import sys
import xml.etree.ElementTree as ET


def supply(name):
    role=re.sub(r'_\d+$','',name.strip().upper())
    return bool(re.fullmatch(r'(?:(?:[A-Z0-9]+_)*(?:[DA]?VDD|IOVDD|VDDIO|[DA]?VCC|VCCIO|VIN|VBAT|VDD[A-Z]?\d+)|V\+)',role))


def propose(options,hint,loose):
    if hint:
        for i,opt in enumerate(options):
            if opt['pair']==list(map(str,hint)):
                return i,'profile'
        return 0,'conflict'
    if len(options)>1 and (loose or options[1]['mm']-options[0]['mm']<.25):
        return 0,'ambiguous'
    if not loose and options[0]['mm']>5:
        return 0,'far'
    return 0,'unique' if len(options)==1 else 'nearest'


def schematic(path):
    out=path.parent/'decoupling.xml'
    subprocess.run(['kicad-cli','sch','export','netlist','--format','kicadxml','-o',out,
                    path.with_suffix('.kicad_sch')],stdout=subprocess.PIPE,check=True,timeout=90)
    pins={}
    for net in ET.parse(out).findall('./nets/net'):
        for node in net.findall('node'):
            key=node.get('ref'),node.get('pin')
            val=(net.get('name'),node.get('pinfunction',''))
            if key in pins and pins[key]!=val:
                val=(None,'')
            pins[key]=val
    return pins


def ground(name):
    return bool(re.fullmatch(r'(?:[ADP]?GND|VSS|0V)',name.lstrip('/').upper()))


def discover(board,pins):
    from place import xy
    from board_outline import Outline
    from paths import path_between
    from references import display_refs
    outline=Outline(board).require()
    targets=defaultdict(list)
    caps=[]
    cache={}
    for ref,fp in display_refs(board):
        if fp.IsDNP() or ref!=fp.GetReference():
            continue  # The schematic cannot tell which of several C1 this is.
        pads=list(fp.Pads())
        nums=Counter(p.GetNumber() for p in pads)
        def match(p):
            return pins.get((ref,p.GetNumber()),('', ''))[0]==p.GetNetname() and bool(p.GetNetname())
        if re.fullmatch(r'C\d+[A-Za-z]*',ref,re.I):
            if len(pads)!=2 or len(nums)!=2 or not all(map(match,pads)):
                continue
            hot=[p for p in pads if not ground(p.GetNetname())]
            if len(hot)==1:
                caps.append((fp,hot[0]))
        elif outline.preplaced(fp):
            for p in pads:
                if not match(p) or nums[p.GetNumber()]!=1 or not p.GetNumber():
                    continue
                fn=pins[ref,p.GetNumber()][1] or p.GetPinFunction()
                if supply(fn):
                    targets[p.GetNetname()].append((ref,p,fn))
    rows={}
    for fp,src in caps:
        opts=[]
        for ref,p,role in targets[src.GetNetname()]:
            opts.append(dict(pair=[src.GetNumber(),ref,p.GetNumber()],role=role,
                             mm=round(math.dist(xy(src),xy(p)),3),
                             path=path_between(board,src,p,cache)))
        if opts:
            opts.sort(key=lambda o:(o['mm'],o['pair']))
            rows[fp.GetReference()]=dict(pour=has_pour(board,src),value=fp.GetValue(),net=src.GetNetname(),
                loose=not outline.preplaced(fp),options=opts)
    return rows


def scan(path):
    from assist import snapshot
    import pcbnew as k
    with TemporaryDirectory(prefix='pcb-decouple-') as folder:
        pcb=snapshot(path.resolve(),Path(folder))
        return discover(k.LoadBoard(str(pcb)),schematic(pcb))


def choices(rows,profile):
    saved=profile.get('decoupling',{}).get('pairs',{})
    for ref,row in rows.items():
        hint=profile.get('place',{}).get(ref,{}).get('pair') or saved.get(ref)
        row['index'],row['reason']=propose(row['options'],hint,row['loose'])
    return rows



def recommendations(rows):
    # Two equal capacitors claiming a single target deserve review, not silent reassignment.
    def key(row):
        return row['value'],tuple(row['options'][row['index']]['pair'][1:])
    counts=Counter(key(row) for row in rows.values())
    for row in rows.values():
        if row['reason'] in ('nearest','unique'):
            if counts[key(row)]>1:
                row['reason']='duplicate'
            elif not re.fullmatch(r'(?:\d+(?:\.\d+)?n|0?\.\d+[uµμ])(?:[fF])?(?:\s+.*)?',row['value'],re.I):
                row['reason']='review'
    return rows


def prepare(board,cfg,placing):
    """Materialize only loose, approved capacitors into ordinary placement rules."""
    from place import k,pad,xy
    from board_outline import Outline,protected
    spec=cfg.get('decoupling',{})
    if not spec:
        return
    outline=Outline(board).require()
    pinned=protected(board,cfg,outline)
    radius=spec.get('radius_mm',4)
    limit=spec.get('track_mm',0)
    if not (type(radius) in (int,float) and type(limit) in (int,float)
            and 0<radius<=50 and 0<=limit<=1000):
        raise ValueError('Invalid decoupling limits')
    if placing:
        cfg.setdefault('step',.1)
        cfg.setdefault('gap',.15)
        cfg.setdefault('place',{})
    for ref,link in spec['pairs'].items():
        if not isinstance(link,list) or len(link)!=3:
            raise ValueError(f'{ref}: invalid decoupling link')
        pin,target,num=map(str,link)
        cap=board.FindFootprintByReference(ref)
        chip=board.FindFootprintByReference(target)
        if not cap or not chip or cap.IsDNP() or chip.IsDNP() or target not in pinned or ref==target:
            raise ValueError(f'{ref}: expected fitted capacitor and stationary target {target}')
        src,dst=pad(cap,pin),pad(chip,num)
        if not src.GetNetCode() or src.GetNetCode()!=dst.GetNetCode() or ground(src.GetNetname()) or (
                len(list(cap.Pads()))!=2 or not any(ground(p.GetNetname()) for p in cap.Pads())):
            raise ValueError(f'{ref}: invalid supply or return')
        rule=cfg.get('place',{}).get(ref)
        if rule and list(map(str,rule['pair']))!=[pin,target,num]:
            raise ValueError(f'{ref}: conflicting placement pair')
        if not placing or ref in pinned or rule:
            continue
        if any(p.GetAttribute()!=k.PAD_ATTRIB_SMD for p in cap.Pads()) or any(ref in g for g in cfg.get('groups',[])):
            raise ValueError(f'{ref}: expected loose SMD outside swap groups')
        x,y=xy(dst)
        cfg['place'][ref]=dict(pair=[pin,target,num],side='B' if cap.IsFlipped() else 'F',
                               area=[x-radius,y-radius,x+radius,y+radius],max_mm=radius)


def has_pour(board,pad):
    return any(not z.GetIsRuleArea() and z.GetNetCode()==pad.GetNetCode() for z in board.Zones())


def audit(board,cfg,issues,cache):
    from place import pad,xy
    from paths import path_between
    spec=cfg.get('decoupling',{})
    limit=spec.get('track_mm',0)
    result={}
    for ref,link in spec.get('pairs',{}).items():
        pin,target,num=map(str,link)
        src=pad(board.FindFootprintByReference(ref),pin)
        dst=pad(board.FindFootprintByReference(target),num)
        trace=[]
        path=path_between(board,src,dst,cache,trace)
        mm=round(math.dist(xy(src),xy(dst)),3)
        status='unknown' if path is None else 'measured'
        if limit and path:
            status='long' if path[0]>limit else 'ok'
            if status=='long':
                issues.append(f'{ref} → {target}.{num}: {path[0]} mm > {limit} mm')
        result[ref]=dict(pour=has_pour(board,src),pair=[pin,target,num],net=src.GetNetname(),mm=mm,path=path,
                         limit=limit,status=status,trace=trace,start=xy(src),end=xy(dst))
    return result


if __name__=='__main__':
    print(json.dumps(scan(Path(sys.argv[1]))))
