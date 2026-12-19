"""Compare straight copper as unions of collinear intervals in integer nm."""
from collections import defaultdict,Counter
import math


def nm(x):
    return round(x*1e6)


def bounds(d):
    points=[p for ring in d.get('contours',[]) for p in ring]
    if not points:
        return d['bounds']
    xs,ys=zip(*points)
    return min(xs),min(ys),max(xs)-min(xs),max(ys)-min(ys)


def alignment(a,b,align):
    left,top,w,h=bounds(a)
    x,y,u,v=bounds(b)
    dx,dy=(x-left,y-top) if align else (0.,0.)
    x-=dx
    y-=dy
    lo,hi=min(x,left),min(y,top)
    return (dx,dy),(lo,hi,max(x+u,left+w)-lo,max(y+v,top+h)-hi)


def compare(a,b,offset=(0,0)):
    lines=defaultdict(lambda:defaultdict(lambda:[0,0]))
    vias=[{},{}]
    result=[dict(traces=[],vias=set(),length=0.,nets=Counter()) for _ in range(2)]
    offsets=[(0,0),tuple(map(nm,offset))]
    for i,d in enumerate((a,b)):
        ox,oy=offsets[i]
        for net,layer,x,y,u,v,w in d['traces']:
            p,q=sorted(((nm(x)-ox,nm(y)-oy),(nm(u)-ox,nm(v)-oy)))
            dx,dy=q[0]-p[0],q[1]-p[1]
            g=math.gcd(dx,dy)
            if not g:
                continue
            dx,dy=dx//g,dy//g
            events=lines[net,layer,nm(w),dx,dy,dx*p[1]-dy*p[0]]
            events[p][i]+=1
            events[q][i]-=1
        for j,(net,x,y) in enumerate(d['vias']):
            size=d['via_sizes'][j]
            layers=d['via_layers'][j] if d.get('via_layers') else d.get('stack',[])
            vias[i].setdefault((net,nm(x)-ox,nm(y)-oy,*map(nm,size),tuple(layers)),[]).append(j)
    for (net,layer,w,*_),events in lines.items():
        prev=None
        counts=[0,0]
        for p,delta in sorted(events.items()):
            if prev is not None and bool(counts[0])!=bool(counts[1]):
                i=int(bool(counts[1]))
                ox,oy=offsets[i]
                item=result[i]
                item['traces'].append([net,layer,(prev[0]+ox)/1e6,(prev[1]+oy)/1e6,
                                        (p[0]+ox)/1e6,(p[1]+oy)/1e6,w/1e6])
                item['length']+=math.dist(prev,p)/1e6
                item['nets'][net]+=1
            counts[0]+=delta[0]
            counts[1]+=delta[1]
            prev=p
    for i,index in enumerate(vias):
        for key,ids in index.items():
            unique=ids[len(vias[1-i].get(key,[])):]
            if unique:
                result[i]['vias'].update(unique)
                result[i]['nets'][key[0]]+=len(unique)
    return result


def arc_points(start,mid,end,center):
    """Canonical circular polyline with <= 0.001 mm chord error."""
    reverse=start>end
    if reverse:
        start,end=end,start
    cx,cy=center
    a,m,b=(math.atan2(y-cy,x-cx) for x,y in (start,mid,end))
    sweep=(b-a)%math.tau
    if (m-a)%math.tau>sweep:
        sweep-=math.tau
    radius=math.dist(start,center)
    if not radius:
        return [start,end]
    step=2*math.acos(max(0,1-.001/radius))
    count=max(2,math.ceil(abs(sweep)/step))
    points=[start]
    for i in range(1,count):
        angle=a+sweep*i/count
        points.append((cx+radius*math.cos(angle),cy+radius*math.sin(angle)))
    points.append(end)
    return points[::-1] if reverse else points
