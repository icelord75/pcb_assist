"""Coupled octilinear routing between two pairs of open terminals, in nm."""
from functools import lru_cache
from itertools import product
import math

from copper import segment_gap

DIRS=((1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1))


def settings(raw):
    cfg=dict(plus='',minus='',layer='',width_mm=.15,gap_mm=.175,skew_mm=.5,min_percent=75)
    if not isinstance(raw,dict) or raw.keys()-cfg.keys():
        raise ValueError('Invalid pair settings')
    cfg.update(raw)
    if any(not isinstance(cfg[k],str) or not cfg[k] for k in ('plus','minus','layer')) or cfg['plus']==cfg['minus']:
        raise ValueError('Select two distinct nets and a layer')
    for key,lo,hi in [('width_mm',.01,5),('gap_mm',.01,5),('skew_mm',0,100),('min_percent',1,100)]:
        v=cfg[key]
        if type(v) not in (float,int) or not math.isfinite(v) or not lo<=v<=hi:
            raise ValueError('Invalid pair setting '+key)
    return cfg


def dot(a,b):
    return a[0]*b[0]+a[1]*b[1]


def cross(a,b):
    return a[0]*b[1]-a[1]*b[0]


def diff(a,b):
    return a[0]-b[0],a[1]-b[1]


def corner(d,e,h,g):
    det=cross(d,e)
    return ((h*e[0]-g*d[0])//det,(h*e[1]-g*d[1])//det)


def measure(paths,width,pitch):
    edges=[list(zip(p,p[1:])) for p in paths]
    lengths=[sum(math.dist(x,y) for x,y in line) for line in edges]
    common=0
    for (a,b),(c,d) in zip(*edges):
        u=diff(b,a)
        size=math.hypot(*u)
        sep=abs(cross(u,diff(c,a)))/size
        if abs(sep-pitch)<=1000:
            common+=max(0,min(size,dot(u,diff(d,a))/size)-max(0,dot(u,diff(c,a))/size))
    gap=min(segment_gap((a,b,width/2),(c,d,width/2)) for a,b in edges[0] for c,d in edges[1])
    return dict(length_mm=[v/1e6 for v in lengths],skew_mm=abs(lengths[0]-lengths[1])/1e6,
                coupled_mm=common/1e6,percent=100*common/max(lengths),gap_mm=gap/1e6)


def solve(start,end,cfg,clear):
    """Search shared headings and offset support lines. A corner is solved for both nets at once."""
    width=round(cfg['width_mm']*1e6)
    pitch=width+round(cfg['gap_mm']*1e6)
    travel=diff(end[0],start[0])
    span=max(math.dist(a,b) for a,b in zip(start,end))
    clear=lru_cache(100000)(clear)
    best=[]
    def accept(paths):
        row=measure(paths,width,pitch)
        if row['gap_mm']+1e-8<cfg['gap_mm'] or row['percent']+1e-7<cfg['min_percent'] or row['skew_mm']>cfg['skew_mm']+1e-8:
            return
        score=sum(row['length_mm'])+row['skew_mm']*2+len(paths[0])*.1-row['coupled_mm']*.25
        best.append((score,paths,row))
        if len(best)>40:
            best.sort(key=lambda i:i[:2])
            del best[20:]

    def free(d,a,b):
        for i,(x,y) in enumerate(zip(a,b)):
            if dot(d,diff(y,x))<=0 or cross(d,diff(y,x)) or not clear(i,x,y):
                return False
        return True

    def side(d,points):
        return cross(d,diff(points[1],points[0]))/math.hypot(*d)

    def fans(anchors,d,e,sign,reverse=False):
        # Move the first bend along its heading. Derive the other trace
        # from perpendicular distance, including the sqrt(2) diagonal factor.
        step=max(25000,math.ceil(span/1200))
        delta=sign*math.ceil(pitch*math.hypot(*e))
        h=cross(d,anchors[1])
        for dist in range(step,round(span)+1,step):
            length=-dist if reverse else dist
            pt=tuple(x+length*y for x,y in zip(anchors[0],d))
            g=cross(e,pt)
            q=corner(d,e,h,g+delta)
            pair=(pt,q)
            if dot(d,diff(q,anchors[1]))*length<=0:
                continue
            ok=free(d,pair,anchors) if reverse else free(d,anchors,pair)
            if not ok:
                break
            yield pair,(g,g+delta)

    def bounded(it):
        # Keep narrow corridors at full resolution, cap the Cartesian
        # product when both ends have large open areas.
        entries=list(it)
        if len(entries)<=100:
            return entries
        return [entries[round(i*(len(entries)-1)/99)] for i in range(100)]

    for count in range(1,5):
        for first,turns in product(range(8),product((-1,1),repeat=count-1)):
            dirs=[DIRS[first]]
            for turn in turns:
                first=(first+turn)%8
                dirs.append(DIRS[first])
            if any(dot(travel,d)<0 for d in dirs):
                continue
            u,v=dirs[0],dirs[-1]
            initial,last=side(u,start),side(v,end)
            if initial*last<=0 or min(abs(initial),abs(last))<pitch-1:
                continue
            sign=1 if initial>0 else -1
            def join(a,b,d,e,h,g):
                mid=tuple(corner(d,e,x,y) for x,y in zip(h,g))
                if free(d,a,mid) and free(e,mid,b):
                    return mid
            if count==1:
                if free(u,start,end):
                    accept(tuple(zip(start,end)))
            elif count==2:
                mid=join(start,end,u,v,[cross(u,x) for x in start],[cross(v,x) for x in end])
                if mid:
                    accept(tuple(zip(start,mid,end)))
            elif count==3:
                for left,h in fans(start,u,dirs[1],sign):
                    mid=join(left,end,dirs[1],v,h,[cross(v,x) for x in end])
                    if mid:
                        accept(tuple(zip(start,left,mid,end)))
            else:
                right=bounded(fans(end,v,dirs[2],sign,True))
                if not right:
                    continue
                for left,h in bounded(fans(start,u,dirs[1],sign)):
                    for tail,g in right:
                        mid=join(left,tail,dirs[1],dirs[2],h,g)
                        if mid:
                            accept(tuple(zip(start,left,mid,tail,end)))
        if best and count==1:
            break
    return [dict(row,paths=paths) for _,paths,row in sorted(best,key=lambda i:i[:2])[:12]]
