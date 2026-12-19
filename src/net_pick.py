"""Hit testing in board coordinates. The desktop does not load pcbnew."""
import math
from PyQt6.QtCore import QPointF
from PyQt6.QtGui import QPainterPath


def pad_path(rings):
    path=QPainterPath()
    for ring in rings:
        if ring:
            path.moveTo(*ring[0])
            for pt in ring[1:]:
                path.lineTo(*pt)
            path.closeSubpath()
    return path


def candidates(data,layer,x,y,scale):
    hits={}
    tolerance=min(.15,3/scale)
    def add(net,label,distance):
        if net and distance<=tolerance:
            hits.setdefault(net,[]).append((max(0,distance),label))
    for net,l,a,b,c,d,width in data['traces']:
        if layer not in ('*',l):
            continue
        dx,dy=c-a,d-b
        t=max(0,min(1,((x-a)*dx+(y-b)*dy)/(dx*dx+dy*dy or 1)))
        add(net,l,math.hypot(x-a-t*dx,y-b-t*dy)-width/2)
    sizes=data.get('via_sizes',[])
    for i,(net,a,b) in enumerate(data['vias']):
        if layer!='*' and data.get('via_layers') and layer not in data['via_layers'][i]:
            continue
        diameter=sizes[i][0] if i<len(sizes) else .45
        add(net,'via',math.hypot(x-a,y-b)-diameter/2)
    for ref,part in data['parts'].items():
        shapes=data.get('pad_shapes',{}).get(ref,[])
        for i,(pin,net,a,b,w,h,angle,hole) in enumerate(part['pads']):
            if not net:
                continue
            if i<len(shapes):
                layers=shapes[i]['layers']
                for l,rings in layers.items():
                    if layer in ('*',l) and pad_path(rings).contains(QPointF(x,y)):
                        add(net,f'{ref}.{pin} · {l}',0)
                        break
            elif hole or layer in ('*',part['side']+'.Cu'):
                r=math.radians(angle)
                u,v=x-a,y-b
                if abs(u*math.cos(r)-v*math.sin(r))<=w/2 and abs(u*math.sin(r)+v*math.cos(r))<=h/2:
                    add(net,f'{ref}.{pin}',0)
    if not hits:
        return {}
    best=min(min(v)[0] for v in hits.values())
    return {net:min(items)[1] for net,items in sorted(hits.items()) if min(items)[0]<=best+1e-8}
