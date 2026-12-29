"""Read-only run summaries and geometry-based inspection candidates."""
from collections import defaultdict
import json
import math
from pathlib import Path
import re
import sys
import tempfile

from seed_race import corners


def read(path):
    return json.loads(path.read_text()) if path.is_file() else {}


def route_folder(root,report):
    # Do not mix retries, contenders or failed seeds into the selected chart.
    parts=report.relative_to(root).parts
    if parts[:1]==('trials',) and len(parts)>2 and parts[1].isdecimal():
        return root/'trials'/parts[1]/'route'
    return root/'route'


def pass_log(folder):
    log=folder/'passes.log'
    rows=[]
    if log.is_file():
        for line in log.read_text(errors='replace').splitlines():
            m=re.match(r'^(\d+) (\d+) (\d+)(?: |$)',line)
            if m:
                rows.append(tuple(map(int,m.groups())))
    return rows


def summary(data):
    drc=data.get('drc') or {}
    return dict(length=data['length'],vias=len(data['vias']),
                bends=None if data.get('has_arcs') else corners(data['traces']),
                **{key:drc.get(key) for key in ('opens','errors','warnings','parity')})


def outline(board):
    from PyQt6.QtCore import QPointF
    from PyQt6.QtGui import QPainterPath,QPolygonF
    path=QPainterPath()
    for ring in board.get('contours',[]):
        path.addPolygon(QPolygonF([QPointF(*p) for p in ring]))
        path.closeSubpath()
    return path


def congestion(board,gap):
    """Integrate trace length times routing pitch inside each cell, per layer."""
    from PyQt6.QtCore import QPointF
    mask=outline(board)
    if mask.isEmpty():
        return
    x0,y0,w,h=board['bounds']
    size=max(2,math.ceil(max(w,h)/50*10)/10)
    cells=defaultdict(lambda:[0.,set()])
    for net,layer,x,y,u,v,width in board['traces']:
        dx,dy=u-x,v-y
        length=math.hypot(dx,dy)
        cuts={0.,1.}
        for a,d,origin in ((x,dx,x0),(y,dy,y0)):
            if not d:
                continue
            lo,hi=sorted(((a-origin)/size,(a+d-origin)/size))
            for k in range(math.floor(lo)+1,math.ceil(hi)):
                cuts.add((origin+k*size-a)/d)
        cuts=sorted(cuts)
        for a,b in zip(cuts,cuts[1:]):
            mid=(a+b)/2
            i=math.floor((x+dx*mid-x0)/size)
            j=math.floor((y+dy*mid-y0)/size)
            cell=cells[layer,i,j]
            cell[0]+=length*(b-a)*(width+gap)
            cell[1].add(net)
    for (layer,i,j),(area,names) in cells.items():
        load=area/(size*size)
        x,y=x0+(i+.5)*size,y0+(j+.5)*size
        if load>=.65 and len(names)>=3 and mask.contains(QPointF(x,y)):
            yield dict(kind='busy',layer=layer,x=x,y=y,size=size,load=load,nets=sorted(names))


def analyze(board,targets=None,gap=.1):
    targets=targets or {}
    traces=board['traces']
    nodes=defaultdict(list)
    locked=set(board.get('area_locks',[]))
    for i,(net,layer,x,y,u,v,width) in enumerate(traces):
        nodes[net,x,y].append((i,layer,u,v))
        nodes[net,u,v].append((i,layer,x,y))
    widths=[]
    seen=set()
    via_points={tuple(v) for v in board['vias']}
    for i,(net,layer,x,y,u,v,width) in enumerate(traces):
        if not net or i in seen:
            continue
        # Merge equal-width steps along an unbranched path, never across a via or lock.
        target=targets.get(net)
        limit=target or 0.
        group=[]
        todo=[i]
        while todo:
            index=todo.pop()
            if index in seen:
                continue
            seen.add(index)
            x,y,u,v=traces[index][2:6]
            group.append([x,y,u,v])
            for point in ((net,x,y),(net,u,v)):
                if len(nodes[point])!=2 or point in via_points:
                    continue
                for j,l,_,_ in nodes[point]:
                    if l!=layer or j==index:
                        continue
                    if not target:
                        limit=max(limit,traces[j][-1])
                    if traces[j][-1]==width and (j in locked)==(i in locked):
                        todo.append(j)
        if width+1e-6<limit:
            def length(s):
                return math.dist(s[:2],s[2:])
            x,y,u,v=max(group,key=length)
            widths.append(dict(kind='width',net=net,layer=layer,x=(x+u)/2,y=(y+v)/2,
                               width=width,limit=limit,goal=bool(target),locked=i in locked,
                               mm=sum(map(length,group)),segments=group))
    vias=[]
    via_locks=set(board.get('via_locks',[]))
    via_index={tuple(v):i for i,v in enumerate(board['vias'])}
    protected=set(board.get('zone_nets',[]))
    pads=defaultdict(list)
    for part in board['parts'].values():
        for _,net,x,y,w,h,*_ in part['pads']:
            pads[net].append((x,y,math.hypot(w,h)/2))
    for (net,x,y),i in via_index.items():
        start=nodes[net,x,y]
        if (not net or net in protected or i in via_locks or len(start)!=2
                or start[0][1]==start[1][1] or net.upper().split('/')[-1] in ('GND','VCC','VDD','VSS')):
            continue
        for idx,layer,u,v in start:
            other=next(l for _,l,_,_ in start if l!=layer)
            a,b=x,y
            length=0.
            used=set()
            segments=[]
            while idx not in used and idx not in locked:
                used.add(idx)
                segments.append([a,b,u,v])
                length+=math.hypot(u-a,v-b)
                if length>5 or any(min(a,u)-r<=px<=max(a,u)+r and min(b,v)-r<=py<=max(b,v)+r
                                   for px,py,r in pads[net]):
                    break
                end=nodes[net,u,v]
                if len(end)!=2:
                    break
                nxt,out,c,d=next((e for e in end if e[0]!=idx), (idx,None,0,0))
                j=via_index.get((net,u,v))
                if j is not None:
                    if (i<j and j not in via_locks and out==other and nxt not in locked and
                            not any(k in locked for k,_,_,_ in start)):
                        vias.append(dict(kind='via',net=net,layer=layer,other=other,x=(x+u)/2,
                                         y=(y+v)/2,mm=length,segments=segments))
                    break
                if out!=layer:
                    break
                a,b,idx,u,v=u,v,nxt,c,d
    return (sorted(widths,key=lambda r:r['width']/r['limit'])+
            sorted(vias,key=lambda r:r['mm'])+
            sorted(congestion(board,gap),key=lambda r:-r['load']))


def diagnostics(report):
    for key in ('unconnected_items','violations'):
        for issue in report.get(key,[]):
            pos=next((item['pos'] for item in issue.get('items',[]) if 'pos' in item),None)
            if pos and (key=='unconnected_items' or issue.get('severity') in ('error','warning')):
                yield dict(kind='open' if key=='unconnected_items' else issue['severity'],
                           x=pos['x'],y=pos['y'],label=issue['type'],description=issue.get('description',''))


def checked_source(src,expected=None):
    from assist import snapshot,drc
    from gui_worker import preview_data
    import subprocess
    with tempfile.TemporaryDirectory(prefix='pcb-dashboard-') as folder:
        p=snapshot(src,Path(folder))
        data=preview_data(p)
        if expected and expected!=data['sha256']:
            raise ValueError('PCB changed since opening')
        try:
            data['drc']=drc(p,'dashboard')
        except (OSError,subprocess.CalledProcessError):
            return data,{}
        return data,read(Path(folder)/'dashboard.json')


def collect(request):
    from gui_worker import preview_data
    source=Path(request['board'])
    baseline=None
    stage='source'
    passes=[]
    seed=None
    targets=request.get('targets') or {}
    gap=request.get('gap')
    if request.get('report'):
        report=Path(request['report'])
        root=Path(request['root'])
        result=read(report/'metrics.json')
        active=result['active']
        checks=read(report/'drc.json')
        job=read(root/'job.json')
        original=root/('input' if 'replace' in job else 'source')/source.name
        if original.is_file():
            baseline,_=checked_source(original,job.get('sha256'))
        elif result.get('base'):
            baseline=result['base']
            stage='stage'
        pcb=report/source.name
        if pcb.is_file():
            saved=preview_data(pcb)
            if saved['length']!=active['length'] or saved['vias']!=active['vias']:
                raise ValueError('Report does not match saved board')
            saved['drc']=active['drc']
            saved['power']=active.get('power',{})
            active=saved
        route=route_folder(root,report)
        passes=pass_log(route)
        if passes:
            seed=int(route.parent.name) if route.parent.parent==root/'trials' else read(root/'route-seed.json').get('seed',job.get('seed'))
        targets=read(root/'profile.json').get('power_widths',{})
        gap=read(route/'routing-rules.json').get('effective',{}).get('gap_mm')
    else:
        active,checks=checked_source(source,request.get('sha256'))
    gap=gap or (.2 if active.get('layers')==2 else .11)
    targets={**{n:q['target'] for n,q in active.get('power',{}).items()},**targets}
    from power import validate
    if not isinstance(gap,(int,float)) or not 0<gap<=1:
        raise ValueError('Invalid gap')
    rows=analyze(active,validate(targets),gap)+list(diagnostics(checks))
    return dict(name=source.name,before=summary(baseline) if baseline else None,stage=stage,
                after=summary(active),passes=passes,seed=seed,rows=rows,board=active,gap=gap,
                result=bool(request.get('report')))


if __name__=='__main__':
    request=json.loads(sys.stdin.readline())
    print('@dashboard '+json.dumps(collect(request)))
