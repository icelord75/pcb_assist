"""Schematic-led crystal and switching-loop screening on disposable snapshots."""
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import tempfile
from decouple import ground
from signal_check import proximity

CAPS={'cap','load','bypass'}
RES={'resistor','feedback'}
OSC={'XIN','XOUT','OSC_IN','OSC_OUT','OSCIN','OSCOUT','XTAL_IN','XTAL_OUT','XTAL1','XTAL2'}
SW={'SW','PH','LX'}
# Review hints in mm, not manufacturer limits.
DISTANCE={'load':3,'input':3,'bootstrap':3,'boot_sw':3,'switch':5,'drive':6,'series':6,'feedback':5}


def flags(kind,direct,length,vias):
    reasons=[]
    if direct>DISTANCE.get(kind,math.inf):
        reasons.append('spacing')
    if length is None:
        return reasons+['unknown']
    if vias:
        reasons.append('via')
    if length>direct*1.6 and length-direct>1:
        reasons.append('detour')
    return reasons


def discover(rows):
    valid={ref:r for ref,r in rows.items() if not r['status']}
    def pins(ref):
        return [(ref+'.'+num,net,re.sub(r'_\d+$','',fn.upper()))
                for num,(net,fn) in valid[ref]['pins'].items()
                if net and not net.startswith('unconnected-')]
    def passives(roles,net):
        for name,r in valid.items():
            if r['role'] in roles:
                pair=pins(name)
                if len(pair)==2:
                    for p,q in (pair,pair[::-1]):
                        if p[1]==net and q[1]!=net:
                            yield p,q
    def drivers(net):
        return [p for name,r in valid.items() if r['role'] not in CAPS|RES|{'crystal'}
                for p in pins(name) if p[1]==net and p[2] in OSC]
    groups=[]
    for ref,r in valid.items():
        pp=pins(ref)
        role=r['role']
        if role not in ('crystal','buck'):
            continue
        pairs=[]
        missing=[]
        groups.append(dict(ref=ref,role=role,pairs=pairs,missing=missing))
        def link(kind,a,b):
            pairs.append((kind,a[0],b[0]))
        if role=='crystal':
            legs=[p for p in pp if not ground(p[1])]
            if len(legs)!=2 or legs[0][1]==legs[1][1]:
                missing.append('drive')
                continue
            owners=[]
            for leg in legs:
                options=[(driver,None,None) for driver in drivers(leg[1])]
                for a,b in passives(RES,leg[1]):
                    if not ground(b[1]):
                        options.extend((driver,b,a) for driver in drivers(b[1]))
                if len(options)==1:
                    driver,start,end=options[0]
                    owners.append(driver[0].rsplit('.',1)[0])
                    link('drive',driver,start or leg)
                    if end:
                        link('series',end,leg)
                else:
                    missing.append('drive')
                caps=[a for a,b in passives(CAPS,leg[1]) if ground(b[1])]
                if len(caps)!=1:
                    missing.append('load')
                for cap in caps:
                    link('load',leg,cap)
            if len(set(owners))>1:
                missing.append('driver')
            continue
        def one(names):
            found=[p for p in pp if p[2] in names]
            return found[0] if len(found)==1 else None
        vin=one({'VIN','IN','PVIN'})
        gnd=one({'GND','PGND','VSS'})
        sw=one(SW)
        boot=one({'CB','BOOT','BST','VBOOT'})
        fb=one({'FB','VFB'})
        if vin and gnd:
            for a,b in passives(CAPS,vin[1]):
                if b[1]==gnd[1]:
                    link('input',vin,a)
                    link('return',b,gnd)
        if sw:
            for a,b in passives({'inductor'},sw[1]):
                link('switch',sw,a)
            if boot:
                for a,b in passives(CAPS,boot[1]):
                    if b[1]==sw[1]:
                        link('bootstrap',boot,a)
                        link('boot_sw',sw,b)
        if fb:
            for a,b in passives(RES,fb[1]):
                link('feedback',fb,a)
        for kind in ['input','switch','feedback']+(['bootstrap'] if boot else []):
            count=sum(k==kind for k,*_ in pairs)
            if not count or (kind in ('switch','bootstrap') and count>1):
                missing.append(kind)
    return groups


def measure(board,rows):
    from place import k,xy
    from paths import path_between
    pads={}
    for f in board.GetFootprints():
        for p in f.Pads():
            key=f.GetReference()+'.'+p.GetNumber()
            pads[key]=p if key not in pads else None
    cache={}
    groups=discover(rows)
    tracks=[]
    for tr in board.GetTracks():
        if tr.GetClass()=='PCB_TRACK' and tr.GetLength():
            tracks.append([tr.GetNetname(),board.GetLayerName(tr.GetLayer()),
                           list(k.ToMM(tr.GetStart())),list(k.ToMM(tr.GetEnd())),k.ToMM(tr.GetWidth())])
    noisy={net for row in rows.values() if not row['status'] for net,fn in row['pins'].values()
           if re.sub(r'_\d+$','',fn.upper()) in SW or
           re.search(r'(?:^|[/_])(SCK|CLK|SW|LX|PH|PWM\d*)$',net,re.I)}
    for group in groups:
        sensitive=set()
        entries=[]
        for kind,a,b in group.pop('pairs'):
            src,dst=pads.get(a),pads.get(b)
            if src is None or dst is None or not src.GetNetCode() or src.GetNetCode()!=dst.GetNetCode():
                group['missing'].append(kind)
                continue
            net=src.GetNetname()
            if kind in ('drive','series','feedback','load'):
                sensitive.add(net)
            trace=[]
            direct=math.dist(xy(src),xy(dst))
            length,vias=path_between(board,src,dst,cache,trace) or (None,None)
            entries.append(dict(kind=kind,a=a,b=b,net=net,start=list(xy(src)),end=list(xy(dst)),
                                direct=round(direct,3),mm=length,vias=vias,trace=trace,
                                flags=flags(kind,direct,length,vias)))
        group['paths']=entries
        group['branches']=[]
        for i,row in enumerate(entries):
            if row['kind'] not in ('input','bootstrap'):
                continue
            other='return' if row['kind']=='input' else 'boot_sw'
            ref=row['b'].rsplit('.',1)[0]
            matching=[j for j,q in enumerate(entries) if q['kind']==other and
                      ref in (q['a'].rsplit('.',1)[0],q['b'].rsplit('.',1)[0])]
            if len(matching)!=1:
                group['missing'].append(other)
                continue
            j=matching[0]
            q=entries[j]
            known=row['mm'] is not None and q['mm'] is not None
            group['branches'].append(dict(ref=ref,kind=row['kind'],indices=[i,j],
                mm=round(row['mm']+q['mm'],3) if known else None,
                vias=row['vias']+q['vias'] if known else None))
        group['missing']=sorted(set(group['missing']))
        group['near']=proximity(tracks,dict(analog=sensitive,digital=noisy-sensitive,gap_mm=.5))
    return dict(groups=groups,skipped=[ref for ref,r in rows.items() if r['status'] in ('mismatch','board')
                                     and r['role'] in ('crystal','buck')])


def audit(src,folder,expected=None):
    from assist import snapshot,k
    from roles import scan
    from circuits_report import write
    with tempfile.TemporaryDirectory(prefix='pcb-circuits-') as tmp:
        pcb=snapshot(src,Path(tmp))
        digest=hashlib.sha256(pcb.read_bytes()).hexdigest()
        if expected and digest!=expected:
            raise ValueError('Плата изменилась / Board changed')
        rows=scan(pcb)['parts']
        data=measure(k.LoadBoard(str(pcb)),rows)
    data.update(board=src.name,sha256=digest,thresholds=DISTANCE)
    count=sum(len(g['missing'])+len(g['near'])+sum(bool(p['flags']) for p in g['paths'])
              for g in data['groups'])+len(data['skipped'])
    data['review']=count
    folder.mkdir(parents=True,exist_ok=False)
    (folder/'circuits.json').write_text(json.dumps(data,ensure_ascii=False,indent=2))
    write(folder,data)
    return dict(groups=len(data['groups']),review=count)


if __name__=='__main__':
    print(json.dumps(audit(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])))
