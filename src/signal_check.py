"""Geometric screening of routed segments. All public lengths are in mm."""
from collections import defaultdict
import math
import re

import net_classes


def suggest(classes,grid):
    sensitive=set(grid.get('sensitive',[]))
    digital=set(grid.get('digital',[]))|set(grid.get('pair',[]))
    result=dict(analog=[],digital=[],ground=[],gap_mm=.5,min_mm=.5,parallel_mm=.5,return_mm=2.5)
    for n,cls in sorted(classes.items()):
        leaf=n.split('/')[-1].upper()
        if leaf in ('GND','AGND','DGND'):
            result['ground'].append(n)
        elif n in sensitive or net_classes.member(cls.lower(),('analog','analogue')) or leaf.endswith('_ADC'):
            result['analog'].append(n)
        elif (n in digital or net_classes.member(cls.lower(),('digital','bus')) or
              re.fullmatch(r'(?:(?:QSPI|SPI|SD|I2C|UART|USB|RP|ECU)_)?(?:SCLK|CLK|SCK|SCL|SDA|MISO|MOSI|TX|RX|DM|DP|SWCLK|SWDIO|SD[0-3]|DAT[0-3]|CS|SS)',leaf)):
            result['digital'].append(n)
    return result


def validate(cfg):
    if not isinstance(cfg,dict) or set(cfg)-{'analog','digital','ground','gap_mm','min_mm','parallel_mm','return_mm'}:
        raise ValueError('Invalid signal_check options')
    out=dict(analog=[],digital=[],ground=['GND'],gap_mm=.5,min_mm=.5,parallel_mm=.5,return_mm=2.5)
    out.update(cfg)
    used=set()
    for key in ('analog','digital','ground'):
        names=out[key]
        if (not isinstance(names,list) or any(not isinstance(n,str) or not n for n in names)
                or len(set(names))!=len(names) or used.intersection(names)):
            raise ValueError('Invalid or overlapping signal_check nets: '+key)
        used.update(names)
    for key in ('gap_mm','min_mm','parallel_mm','return_mm'):
        x=out[key]
        if type(x) not in (float,int) or not math.isfinite(x) or x<0 or (key in ('gap_mm','return_mm') and x==0):
            raise ValueError('Invalid signal_check '+key)
    return out


def mix(a,b,t):
    return tuple(x+(y-x)*t for x,y in zip(a,b))


def project(p,a,b):
    den=sum((x-y)**2 for x,y in zip(a,b))
    return max(0,min(1,sum((v-x)*(y-x) for v,x,y in zip(p,a,b))/den)) if den else 0


def cross(a,b,c,d):
    x,y=b[0]-a[0],b[1]-a[1]
    u,v=d[0]-c[0],d[1]-c[1]
    r,s=c[0]-a[0],c[1]-a[1]
    det=x*v-y*u
    if det:
        t=(r*v-s*u)/det
        if 0<=t<=1 and 0<=(r*y-s*x)/det<=1:
            return t
    return None


def exposure(a,b,c,d,radius):
    """Interval of AB inside the capsule around CD, including rounded tips."""
    def dist(t):
        p=mix(a,b,t)
        return math.dist(p,mix(c,d,project(p,c,d)))
    hit=cross(a,b,c,d)
    t=hit if hit is not None else min((0,1,project(c,a,b),project(d,a,b)),key=dist)
    if dist(t)>=radius-1e-10:
        return
    def bound(stop):
        if dist(stop)<=radius:
            return stop
        lo,hi=t,stop
        for _ in range(36):
            mid=(lo+hi)/2
            if dist(mid)<=radius:
                lo=mid
            else:
                hi=mid
        return lo
    return bound(0),bound(1),dist(t)


def merge(intervals):
    result=[]
    for lo,hi in sorted(intervals):
        if result and lo<=result[-1][1]+1e-9:
            result[-1][1]=max(result[-1][1],hi)
        else:
            result.append([lo,hi])
    return result


def parallel(tracks,cfg):
    """Merge contiguous collinear runs before measuring common projections."""
    groups=defaultdict(lambda:defaultdict(list))
    analog=set(cfg['analog'])
    digital=set(cfg['digital'])
    for name,layer,a,b,width in tracks:
        if name not in analog and name not in digital:
            continue
        # Canonical integer direction makes opposite and split segments identical.
        x,y,u,v=(round(t*1e6) for t in (*a,*b))
        dx,dy=u-x,v-y
        divisor=math.gcd(dx,dy)
        if not divisor:
            continue
        if dx<0 or (dx==0 and dy<0):
            divisor=-divisor
        dx,dy=dx//divisor,dy//divisor
        scale=math.hypot(dx,dy)*1e6
        offset=dx*y-dy*x
        ends=sorted(((x*dx+y*dy)/scale,(u*dx+v*dy)/scale))
        groups[layer,dx,dy][name,offset,width].append(ends)

    rows=[]
    for (layer,dx,dy),runs in groups.items():
        norm=math.hypot(dx,dy)
        ux,uy=dx/norm,dy/norm
        def line(lo,hi,h):
            return [[ux*t-uy*h,uy*t+ux*h] for t in (lo,hi)]
        halves=[[],[]]
        for (name,offset,width),spans in runs.items():
            halves[name in digital].append((name,offset/(norm*1e6),width,merge(spans)))
        for name,h,w,first in halves[0]:
            for other,k,v,second in halves[1]:
                gap=abs(k-h)-(w+v)/2
                if gap>=cfg['gap_mm']-1e-9:
                    continue
                for a,b in first:
                    for c,d in second:
                        lo,hi=max(a,c),min(b,d)
                        mm=hi-lo
                        if mm<=1e-9 or mm+1e-9<cfg['parallel_mm']:
                            continue
                        focus=line(lo,hi,h)
                        neighbor=line(lo,hi,k)
                        rows.append(dict(net=name,other=other,layer=layer,mm=mm,gap=gap,
                                         ratio=mm/max(.001,gap),lines=[focus],neighbor=neighbor,
                                         focus=focus+neighbor))
    return sorted(rows,key=lambda r:(-r['ratio'],r['net'],r['other'],r['layer'],r['focus']))


def proximity(tracks,cfg):
    by_layer=defaultdict(list)
    for n,l,a,b,w in tracks:
        if n in cfg['digital']:
            by_layer[l].append((n,a,b,w))
    rows={}
    for n,l,a,b,w in tracks:
        if n not in cfg['analog']:
            continue
        spans=defaultdict(list)
        for other,c,d,v in by_layer[l]:
            r=(w+v)/2
            limit=cfg['gap_mm']+r
            if any(max(min(x,y),min(u,z))-min(max(x,y),max(u,z))>=limit for x,y,u,z in zip(a,b,c,d)):
                continue
            hit=exposure(a,b,c,d,limit)
            if hit is None:
                continue
            lo,hi,dist=hit
            spans[other].append((lo,hi))
            key=n,other,l
            if key not in rows or rows[key]['gap']>dist-r:
                row=rows.setdefault(key,dict(net=n,other=other,layer=l,mm=0,lines=[]))
                row.update(gap=dist-r,neighbor=[c,d],focus=[mix(a,b,lo),mix(a,b,hi)])
        for other,intervals in spans.items():
            row=rows[n,other,l]
            for lo,hi in merge(intervals):
                row['mm']+=math.dist(a,b)*(hi-lo)
                row['lines'].append([mix(a,b,lo),mix(a,b,hi)])
    return sorted(rows.values(),key=lambda r:(r['gap'],-r['mm']))


class Plane:
    """Split at all contour crossings, then test the union between cuts."""
    def __init__(self,polys):
        self.polys=polys
        self.edges=[]
        self.rings=[]
        for poly in polys:
            for i in range(poly.OutlineCount()):
                self.rings.append([])
                self.ring(poly.Outline(i))
                for j in range(poly.HoleCount(i)):
                    self.ring(poly.Hole(i,j))

    def ring(self,ring):
        points=[tuple(ring.CPoint(i)) for i in range(ring.PointCount())]
        self.rings[-1].append([[x/1e6,y/1e6] for x,y in points])
        for a,b in zip(points,points[1:]+points[:1]):
            self.edges.append((min(a[0],b[0]),max(a[0],b[0]),min(a[1],b[1]),max(a[1],b[1]),a,b))

    def gaps(self,start,end):
        import pcbnew as k
        a,b=[tuple(round(x*1e6) for x in p) for p in (start,end)]
        x,u=sorted((a[0],b[0]))
        y,v=sorted((a[1],b[1]))
        cuts={0,1}
        for left,right,top,bottom,c,d in self.edges:
            if left>u or right<x or top>v or bottom<y:
                continue
            t=cross(a,b,c,d)
            if t is not None:
                cuts.add(t)
        values=sorted(cuts)
        for lo,hi in zip(values,values[1:]):
            if hi-lo<1e-10:
                continue
            p=k.VECTOR2I(*map(round,mix(a,b,(lo+hi)/2)))
            if not any(poly.Contains(p) for poly in self.polys):
                yield [mix(start,end,lo),mix(start,end,hi)]


def joined(lines):
    # Join uncovered sections across bends, never across layers or nets.
    def key(p):
        return tuple(round(v*1e6) for v in p)
    nodes=defaultdict(list)
    for i,line in enumerate(lines):
        for p in line:
            nodes[key(p)].append(i)
    seen=set()
    for i in range(len(lines)):
        if i in seen:
            continue
        stack=[i]
        group=[]
        while stack:
            j=stack.pop()
            if j in seen:
                continue
            seen.add(j)
            group.append(lines[j])
            for p in lines[j]:
                stack.extend(nodes.pop(key(p),[]))
        yield group


def audit(board,options,overlay=None):
    import pcbnew as k
    cfg=validate(options)
    selected=set(cfg['analog']+cfg['digital'])
    tracks=[]
    vias=set()
    for t in board.GetTracks():
        n=t.GetNetname()
        if n not in selected:
            continue
        if t.GetClass()=='PCB_VIA':
            vias.add((n,tuple(t.GetPosition())))
        elif t.GetClass()=='PCB_TRACK':
            if t.GetLength():
                tracks.append((n,board.GetLayerName(t.GetLayer()),tuple(k.ToMM(t.GetStart())),
                               tuple(k.ToMM(t.GetEnd())),k.ToMM(t.GetWidth())))
        else:
            raise ValueError(f'{n}: signal_check requires straight segments')
    names={t[0] for t in tracks}
    out=dict(config=cfg,missing=sorted(selected-names),near=proximity(tracks,cfg),parallel=parallel(tracks,cfg),
             gaps=[],layers={},unreferenced={},checked_mm=0,uncovered_mm=0,
             comparable=bool(names.intersection(cfg['analog']) and names.intersection(cfg['digital'])))
    stack=list(board.GetEnabledLayers().CuStack())
    zones=[z for z in board.Zones() if not z.GetIsRuleArea() and z.GetNetname() in cfg['ground']]
    if zones:
        k.ZONE_FILLER(board).Fill(board.Zones())
    planes={}
    for layer in stack:
        polys=[z.GetFilledPolysList(layer) for z in zones if z.IsOnLayer(layer)]
        if any(p.OutlineCount() for p in polys):
            planes[board.GetLayerName(layer)]=Plane(polys)
    if overlay is not None:
        overlay.update({key:plane.rings for key,plane in planes.items()})
    for i,layer in enumerate(stack):
        name=board.GetLayerName(layer)
        out['layers'][name]=[board.GetLayerName(l) for j,l in enumerate(stack)
                             if abs(j-i)==1 and board.GetLayerName(l) in planes]
    uncovered=defaultdict(list)
    for n,l,a,b,w in tracks:
        refs=out['layers'][l]
        if not refs:
            out['unreferenced'][l]=out['unreferenced'].get(l,0)+math.dist(a,b)
            continue
        for ref in refs:
            out['checked_mm']+=math.dist(a,b)
            uncovered[n,l,ref].extend(planes[ref].gaps(a,b))
    for (n,l,ref),lines in uncovered.items():
        for group in joined(lines):
            mm=sum(math.dist(*line) for line in group)
            out['uncovered_mm']+=mm
            if mm+1e-9<cfg['min_mm']:
                continue
            via=any((n,tuple(round(x*1e6) for x in p)) in vias for line in group for p in line)
            out['gaps'].append(dict(net=n,layer=l,ref=ref,mm=mm,via=via,lines=group))
    out['gaps'].sort(key=lambda r:-r['mm'])
    from ground import examine
    out.update(examine(board,cfg))
    return out
