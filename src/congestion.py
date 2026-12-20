"""Local routing demand estimate on a clipped, coarse sampling grid."""
from collections import defaultdict
import math
from PyQt6.QtCore import QPointF,Qt
from PyQt6.QtGui import QImage,QPainter,QPainterPath,QPolygonF
from wizard import outside_refs


def tree(points):
    # Deterministic Manhattan minimum spanning tree, with bounded work for large buses.
    pts=sorted(set(points))
    if len(pts)>512:
        yield from zip(pts,pts[1:])
        return
    if not pts:
        return
    start=pts[0]
    remaining={p:(math.inf,None) for p in pts[1:]}
    while remaining:
        for p in remaining:
            cost=abs(p[0]-start[0])+abs(p[1]-start[1])
            if cost<remaining[p][0]:
                remaining[p]=(cost,start)
        start=min(remaining,key=lambda p:remaining[p][0])
        yield remaining.pop(start)[1],start


def forecast(board,layers,grid,size=None):
    x0,y0,w,h=board['bounds']
    if not board['contours'] or min(w,h)<=0:
        raise ValueError('Edge.Cuts')
    step=size or max(1,math.ceil(max(w,h)/48*10)/10)
    nx,ny=math.ceil(w/step),math.ceil(h/step)
    samples=10
    scale=samples/step
    path=QPainterPath()
    for ring in board['contours']:
        path.addPolygon(QPolygonF([QPointF((x-x0)*scale,(y-y0)*scale) for x,y in ring]))
        path.closeSubpath()
    image=QImage(nx*samples,ny*samples,QImage.Format.Format_Grayscale8)
    image.fill(0)
    painter=QPainter(image)
    painter.fillPath(path,Qt.GlobalColor.white)
    painter.end()
    stride=image.bytesPerLine()
    data=image.constBits().asstring(image.sizeInBytes())
    inner=['In2.Cu'] if layers==4 else []
    if layers in (6,8):
        inner=grid['signal_layers'][1:-1]
    surfaces=['f','b',*inner]
    cells={}
    for j in range(ny):
        for i in range(nx):
            inside=0
            for r in range(samples):
                offset=(j*samples+r)*stride+i*samples
                for c in range(samples):
                    if data[offset+c]:
                        inside|=1<<(r*samples+c)
            if inside:
                cells[i,j]=dict(x=x0+i*step,y=y0+j*step,inside=inside,F=0,B=0,
                                **dict.fromkeys(surfaces,0),nets=defaultdict(float),parts=set())

    def span(a,b,origin,n):
        return range(max(0,math.floor((a-origin)/step)),min(n,math.floor((b-origin)/step)+1))

    def paint(box,keys,ref):
        x,y,u,v=box
        for j in span(y,v,y0,ny):
            for i in span(x,u,x0,nx):
                cell=cells.get((i,j))
                if not cell:
                    continue
                a,b=cell['x'],cell['y']
                left=max(0,round((x-a)*scale))
                right=min(samples,round((u-a)*scale))
                if right<=left:
                    continue
                row=(1<<right)-(1<<left)
                mask=sum(row<<(r*samples) for r in range(max(0,round((y-b)*scale)),
                                                          min(samples,round((v-b)*scale))))
                mask &= cell['inside']
                if mask:
                    for key in keys:
                        cell[key]|=mask
                    if ref:
                        cell['parts'].add(ref)

    excluded=set(outside_refs(board))
    nets=defaultdict(list)
    spacing=grid.get('gap_mm',.2) if layers==2 else .11
    pitch=spacing+(grid.get('width_mm',.1) if layers==2 else .10)
    for ref,p in board['parts'].items():
        if ref in excluded:
            continue
        side=p['side']
        if p['pads']:
            paint(p['box'],[side],ref)
        for pin,net,x,y,sx,sy,angle,drill in p['pads']:
            if net and not (layers==4 and net=='GND') and not net.startswith('unconnected-'):
                dx,dy=grid.get('offsets',{}).get(ref+'.'+str(pin),(0,0))
                nets[net].append((x+dx,y+dy))
            t=math.radians(angle)
            c,s=abs(math.cos(t)),abs(math.sin(t))
            dx=(sx*c+sy*s+spacing)/2
            dy=(sy*c+sx*s+spacing)/2
            paint((x-dx,y-dy,x+dx,y+dy),surfaces if drill else [side.lower()],ref)
    for ref in grid.get('contact_refs',[]):
        for layer,x,y,u,v in board.get('contact_windows',{}).get(ref,[]):
            paint((x,y,u,v),['f' if layer=='F.Cu' else 'b'],ref)
    for i in board.get('via_locks',[]):
        _,x,y=board['vias'][i]
        r=(board['via_sizes'][i][0]+spacing)/2
        paint((x-r,y-r,x+r,y+r),surfaces,None)
    for i in board.get('area_locks',[]):
        _,layer,x,y,u,v,width=board['traces'][i]
        side=layer if layer in inner else {'F.Cu':'f','B.Cu':'b'}.get(layer)
        if side:
            r=(width+spacing)/2
            steps=max(1,math.ceil(math.hypot(u-x,v-y)/max(r,1/scale)))
            for index in range(steps+1):
                a=x+(u-x)*index/steps
                b=y+(v-y)*index/steps
                paint((a-r,b-r,a+r,b+r),[side],None)
    for net,points in nets.items():
        for a,b in tree(points):
            x,u=sorted((a[0],b[0]))
            y,v=sorted((a[1],b[1]))
            # Distribute required length across the bounding rectangle (RUDY-style).
            bins=[cells[i,j] for j in span(y,v,y0,ny) for i in span(x,u,x0,nx) if (i,j) in cells]
            weight=.30 if layers>=4 and net in grid.get('power',[]) else pitch
            area=(u-x+v-y)*weight/max(1,sum(p["inside"].bit_count() for p in bins))
            for cell in bins:
                cell['nets'][net]+=area*cell['inside'].bit_count()
    for cell in cells.values():
        count=cell.pop('inside').bit_count()
        for side in 'FB':
            cell[side]=round(cell[side].bit_count()/count,4)
        free=sum(count-cell.pop(k).bit_count() for k in surfaces)
        cell['load']=round(sum(cell['nets'].values())*scale**2/max(1,free),4)
        cell['nets']=sorted(cell['nets'],key=cell['nets'].get,reverse=True)[:8]
        cell['parts']=sorted(cell['parts'])
    return dict(step=step,cells=list(cells.values()),outside=sorted(excluded),layers=layers)
