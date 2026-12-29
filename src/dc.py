"""DC analysis of a single named net on a snapshot. Units: mm, A, V, ohm."""
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
import pcbnew as k
from dc_solver import solve,copper,barrel
from references import display_refs
from stackup import Board


def stack_info(path):
    stack=Board(path.read_text())
    return dict(explicit=stack.explicit,rows=stack.rows,board_um=stack.nominal)


def geometry(stack,options):
    depth={}
    thick={}
    z=0
    for row in stack['rows']:
        name=row['name']
        if name.endswith('.Cu'):
            t=options.get('copper_um',{}).get(name,row['um'])
            if not math.isfinite(t) or not 1<=t<=500:
                raise ValueError('Толщина меди / Copper thickness')
            thick[name]=t/1000
            depth[name]=(z+row['um']/2)/1000
        z+=row['um']
    return depth,thick


def position(p):
    return tuple(p.GetPosition())


def mm(pt):
    return [v/1e6 for v in pt]


def raster(board,layer,zones,tracks,contacts,step):
    from PyQt6.QtCore import QPointF,Qt
    from PyQt6.QtGui import QColor,QImage,QPainter,QPainterPath,QPolygonF
    box=board.GetBoardEdgesBoundingBox()
    x0,y0=box.GetX()/1e6-step,box.GetY()/1e6-step
    w,h=[int(math.ceil(v/(step*1e6)))+3 for v in (box.GetWidth(),box.GetHeight())]
    if w*h>1800000:
        raise ValueError('Слишком мелкая сетка. Увеличьте шаг / Increase mesh spacing')
    img=QImage(w,h,QImage.Format.Format_RGB32)
    img.fill(0)
    painter=QPainter(img)
    def draw(poly,num):
        for i in range(poly.OutlineCount()):
            path=QPainterPath()
            for ring in [poly.Outline(i)]+[poly.Hole(i,j) for j in range(poly.HoleCount(i))]:
                pts=[ring.CPoint(j) for j in range(ring.PointCount())]
                path.addPolygon(QPolygonF([QPointF((p.x/1e6-x0)/step,(p.y/1e6-y0)/step) for p in pts]))
                path.closeSubpath()
            painter.fillPath(path,QColor.fromRgb(num))
    try:
        for zone in zones:
            if not zone.IsFilled():
                raise ValueError('Обновите заливки / Refill zones')
            draw(zone.GetFilledPolysList(layer),1)
        for obj,code in [(t,1) for t in tracks]+[(o,n+2) for o,n in contacts]:
            poly=k.SHAPE_POLY_SET()
            obj.TransformShapeToPolygon(poly,layer,0,2000,k.ERROR_INSIDE)
            draw(poly,code)
    finally:
        painter.end()
    pixels=np.frombuffer(img.constBits().asstring(img.sizeInBytes()),dtype=np.uint32).reshape(h,w)
    return (pixels&0xffffff).astype(np.int32),dict(origin=[x0,y0],step=step,width=w,height=h)


def mesh_edges(nodes):
    for axis in (0,1):
        left,right=(nodes[:-1,:],nodes[1:,:]) if axis==0 else (nodes[:,:-1],nodes[:,1:])
        use=(left>=0)&(right>=0)&(left!=right)
        yield left[use],right[use],np.flatnonzero(use),axis


def network(board,stack,options):
    name=options['net']
    layers=list(board.GetEnabledLayers().CuStack())
    depth,thick=geometry(stack,options)
    face={z:board.GetLayerName(z) for z in layers}
    if list(face.values())!=list(depth):
        raise ValueError('Stack mismatch')
    rho=copper(options['temp_c'])
    plating=options['wall_um']
    if not -50<=options['temp_c']<=150 or not 1<=plating<=150:
        raise ValueError('Температура или металлизация / Temperature or plating')
    parent=[]
    nodes={}
    terminals=defaultdict(list)
    contacts=defaultdict(list)
    edges=[]
    def new():
        parent.append(len(parent))
        return len(parent)-1
    def find(n):
        while parent[n]!=n:
            parent[n]=parent[parent[n]]
            n=parent[n]
        return n
    def join(a,b):
        parent[find(b)]=find(a)
    def node(z,pt):
        if (z,pt) not in nodes:
            nodes[z,pt]=new()
        return nodes[z,pt]
    def edge(a,b,z,end,p,q,length,area,width,kind):
        if area<=0 or length<=0:
            raise ValueError('Недопустимое сечение / Invalid section')
        edges.append(dict(a=a,b=b,layer=face[z],to=face[end],start=mm(p),end=mm(q),
                          length=length,area=area,width=width,kind=kind,ohm=rho*length/area))
    def contact(obj,span,drill,slot=0):
        pos=position(obj)
        if not span:
            raise ValueError('Pad outside copper stack')
        for z in span:
            contacts[z].append((obj,node(z,pos)))
        for z,end in zip(span,span[1:]):
            length=abs(depth[face[z]]-depth[face[end]])
            edge(node(z,pos),node(end,pos),z,end,pos,pos,length,barrel(drill,plating)+2*slot*plating/1000,drill,'via')
    for ref,f in display_refs(board):
        for p in f.Pads():
            if p.GetNetname()!=name:
                continue
            span=[z for z in layers if p.IsOnLayer(z)]
            drill=p.GetDrillSize()
            if len(span)>1 and not min(drill.x,drill.y):
                raise ValueError('Нужен круглый металлизированный ствол / Round plated hole required')
            contact(p,span,min(drill.x,drill.y)/1e6,abs(drill.x-drill.y)/1e6)
            side=span[-1] if f.IsFlipped() else span[0]
            terminals[ref+'.'+p.GetNumber()].append(node(side,position(p)))
    tracks=defaultdict(list)
    for t in board.GetTracks():
        if t.GetNetname()!=name:
            continue
        if t.GetClass()=='PCB_VIA':
            contact(t,[z for z in layers if t.IsOnLayer(z)],t.GetDrillValue()/1e6)
        else:
            z=t.GetLayer()
            tracks[z].append(t)
            for pt in (t.GetStart(),t.GetEnd()):
                node(z,tuple(pt))
    zones=defaultdict(list)
    for zone in list(board.Zones())+[q for f in board.GetFootprints() for q in f.Zones()]:
        if not zone.GetIsRuleArea() and zone.GetNetname()==name:
            for z in layers:
                if zone.IsOnLayer(z):
                    zones[z].append(zone)
    for z in layers:
        pts=[p for layer,p in nodes if layer==z]
        for pt in pts:
            v=k.VECTOR2I(*pt)
            for obj,n in contacts[z]:
                if obj.HitTest(v):
                    join(n,node(z,pt))
        if zones.get(z):
            continue
        for tr in tracks[z]:
            p,q=tuple(tr.GetStart()),tuple(tr.GetEnd())
            width=tr.GetWidth()/1e6
            area=width*thick[face[z]]
            if tr.GetClass()=='PCB_ARC':
                if any(r not in (p,q) and tr.HitTest(k.VECTOR2I(*r)) for r in pts):
                    raise ValueError('Ответвление на дуге / Branch on arc')
                edge(node(z,p),node(z,q),z,z,p,q,tr.GetLength()/1e6,area,width,'arc')
                continue
            dx,dy=q[0]-p[0],q[1]-p[1]
            cuts=[(0,p),(dx*dx+dy*dy,q)]
            for r in pts:
                u,v=r[0]-p[0],r[1]-p[1]
                dot=u*dx+v*dy
                if 0<dot<dx*dx+dy*dy and abs(u*dy-v*dx)<=math.hypot(dx,dy):
                    cuts.append((dot,r))
            cuts.sort()
            for (_,a),(_,b) in zip(cuts,cuts[1:]):
                if a!=b:
                    edge(node(z,a),node(z,b),z,z,a,b,math.dist(a,b)/1e6,area,width,'track')
    def terminal(key):
        if len(terminals[key])!=1:
            raise ValueError(f'{key} · неоднозначный или отсутствующий вывод / ambiguous or missing pad')
        return find(terminals[key][0])
    source=terminal(options['source'])
    loads=defaultdict(float)
    for ref,value in options['loads'].items():
        if ref==options['source'] or not math.isfinite(value) or value<=0:
            raise ValueError('Проверьте ток нагрузки / Check load current')
        loads[terminal(ref)]+=value
    for e in edges:
        e['a'],e['b']=find(e['a']),find(e['b'])
    aa=[[e['a'] for e in edges]]
    bb=[[e['b'] for e in edges]]
    rr=[[e['ohm'] for e in edges]]
    planes=[]
    cursor=len(parent)
    offset=len(edges)
    for z,polys in zones.items():
        step=options['step_mm']
        if not .01<=step<=1:
            raise ValueError('Mesh step')
        mask,meta=raster(board,z,polys,tracks[z],contacts[z],step)
        layer=face[z]
        sheet=mask==1
        count=int(sheet.sum())
        if not count:
            raise ValueError('Нет ячеек заливки / Empty fill mesh')
        if cursor+count>1600000:
            raise ValueError('Слишком много узлов / Too many mesh nodes')
        idx=np.full(mask.shape,-1,np.int32)
        idx[sheet]=np.arange(cursor,cursor+count,dtype=np.int32)
        cursor+=count
        active=mask>=2
        idx[active]=np.array([find(i) for i in range(len(parent))],np.int32)[mask[active]-2]
        meta.update(layer=layer,cells=count,thickness=thick[layer],offset=offset)
        for a,b,_,_ in mesh_edges(idx):
            aa.append(a)
            bb.append(b)
            rr.append(np.full(len(a),rho/thick[layer]))
            offset+=len(a)
        planes.append((meta,idx))
    drops,amps,loss=solve(np.concatenate(aa),np.concatenate(bb),np.concatenate(rr),source,loads)
    for e,i in zip(edges,amps):
        e.update(amps=float(i),density=float(abs(i)/e['area']),mv=float(abs(i)*e['ohm']*1000))
    if options.get('return_path'):
        for e in edges:
            e['amps']=-e['amps']
    result=[]
    for ref,i in options['loads'].items():
        drop=float(drops[terminal(ref)])
        result.append(dict(ref=ref,amps=i,mv=1000*drop,volts=options['volts']+(drop if options.get('return_path') else -drop)))
    return dict(loads=result,loss_mw=1000*loss,amps=sum(loads.values()),edges=edges,
                rho=rho,copper_mm=thick,planes=[m for m,_ in planes]),planes,amps


def field(meta,idx,amps):
    """Centered current per cell face averaged across opposing faces, in A/mm²."""
    sq=np.zeros(idx.size)
    pos=meta['offset']
    for a,_,where,axis in mesh_edges(idx):
        val=amps[pos:pos+len(a)]
        pos+=len(a)
        stride=idx.shape[1]
        if axis:
            where=where+where//(stride-1)
        comp=np.zeros(idx.size)
        comp[where]=val
        comp[where+(1 if axis else stride)]+=val
        sq+=comp**2
    return np.sqrt(sq).reshape(idx.shape)/(2*meta['step']*meta['thickness'])


def run(pcb,options,folder):
    from assist import snapshot
    from dc_report import write
    if not math.isfinite(options['volts']) or not 0<=options['volts']<=1000:
        raise ValueError('Voltage')
    with TemporaryDirectory(prefix='pcb-dc-') as tmp:
        path=snapshot(pcb,Path(tmp))
        sha=hashlib.sha256(path.read_bytes()).hexdigest()
        if options.get('sha256',sha)!=sha:
            raise ValueError('Переоткройте плату / Board changed')
        stack=stack_info(path)
        board=k.LoadBoard(str(path))
        if any(z.GetNetname()==options['net'] and not z.GetIsRuleArea() for z in board.Zones()):
            if not k.ZONE_FILLER(board).Fill(board.Zones()):
                raise ValueError('Не удалось обновить заливки / Zone refill failed')
        result,planes,current=network(board,stack,options)
        result.update(options=options,stack=stack,sha256=sha,board=pcb.name)
        if planes and options.get('compare',True):
            coarse=dict(options,step_mm=options['step_mm']*2)
            try:
                other=network(board,stack,coarse)[0]
                result['coarse']=dict(step=coarse['step_mm'],loads=other['loads'],loss_mw=other['loss_mw'])
                for p,q in zip(result['loads'],other['loads']):
                    p['change_pct']=100*abs(p['mv']-q['mv'])/max(1e-9,p['mv'])
            except (RuntimeError,ValueError) as exc:
                result['coarse_error']=str(exc)
        from signal_check import Plane
        outline=k.SHAPE_POLY_SET()
        if not board.GetBoardPolygonOutlines(outline,False):
            raise ValueError('Edge.Cuts')
        rings=Plane([outline]).rings
        from visuals import track_flow,sheet_flow
        threshold=max(1e-12,result['amps']*1e-6)
        result['flow']=track_flow(result['edges'],threshold)
        for meta,idx in planes:
            result['flow'][meta['layer']]=sheet_flow(meta,idx,current,mesh_edges,
                                                     options.get('return_path',False),threshold)
        pictures={m['layer']:(m,idx>=0,field(m,idx,current)) for m,idx in planes}
        for m,mask,values in pictures.values():
            m['peak_density']=float(values.max())
        folder.mkdir(parents=True,exist_ok=False)
        write(folder,result,rings,pictures)
        (folder/'dc.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
        return result


if __name__=='__main__':
    options=json.loads(Path(sys.argv[2]).read_text())
    run(Path(sys.argv[1]),options,Path(sys.argv[3]))
