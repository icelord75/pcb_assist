"""Post-process a disposable grid result. Coordinates are integer nanometres."""
import argparse
import os
from datetime import date
from collections import defaultdict, Counter
import json
import math
from pathlib import Path
import subprocess
import sys

import pcbnew as k
from board_outline import Outline
import contacts
from assist import snapshot, view
from copper import segment_gap
from freeze import verify, geometry
from reroute4 import locked_signature, verify_locks


def alternatives(a,b):
    dx,dy=b[0]-a[0],b[1]-a[1]
    d=min(abs(dx),abs(dy))
    if not d or abs(dx)==abs(dy):
        if a!=b:
            yield [a,b]
        return
    x,y=(d if dx>0 else -d),(d if dy>0 else -d)
    yield [a,(a[0]+x,a[1]+y),b]
    yield [a,(b[0]-x,b[1]-y),b]


def length(path):
    return sum(math.dist(a,b) for a,b in zip(path,path[1:]))


def simplify(path,clear):
    path=list(path)
    for i in range(len(path)-2,-1,-1):
        for j in range(len(path)-1,i+1,-1):
            replacement=next((p for p in alternatives(path[i],path[j])
                              if len(p)<j-i+1 and length(p)<=length(path[i:j+1])+0.01
                              and all(clear(a,b) for a,b in zip(p,p[1:]))),None)
            if replacement:
                path[i:j+1]=replacement
                break
    return path


def target_width(old,target,allowed):
    for width in range(target,old,-50000):
        if allowed(width):
            return width
    return old


def shorts(path):
    return sum(math.dist(a,b)<=150000 for a,b in zip(path,path[1:]))


def bends(a,b,segments):
    yield from alternatives(a,b)
    if segments<3:
        return
    # Slide a chamfer between perpendicular legs, including diagonal legs.
    for ux,uy in ((1,0),(1,1)):
        scale=ux*ux+uy*uy
        dx,dy=b[0]-a[0],b[1]-a[1]
        h,v=dx*ux+dy*uy,dy*ux-dx*uy
        if not h or not v or h%scale or v%scale:
            continue
        h,v=h//scale,v//scale
        for s in (150000,200000,250000,300000,400000,500000,
                  min(abs(h),abs(v))-200000,min(abs(h),abs(v))//100000*50000):
            if s<=0 or s>=min(abs(h),abs(v)):
                continue
            x,y=h-(s if h>0 else -s),v-(s if v>0 else -s)
            for i,j in ((x*ux,x*uy),(-y*uy,y*ux)):
                yield [a,(a[0]+i,a[1]+j),(b[0]-x*ux+y*uy+i,b[1]-x*uy-y*ux+j),b]
    # First or last leg may slide along either direction of a shortest path.
    for x,y in ((a,b),(b,a)):
        for route in alternatives(x,y):
            u,v=route[1]
            count=max(abs(u-x[0]),abs(v-x[1]))//50000
            dx,dy=(u>x[0])-(u<x[0]),(v>x[1])-(v<x[1])
            for steps in sorted({3,4,5,6,8,10,12,16,20,count//2,count-4,count-3}):
                if not 0<steps<count:
                    continue
                mid=x[0]+dx*steps*50000,x[1]+dy*steps*50000
                for tail in alternatives(mid,y):
                    if (tail[1][0]-mid[0])*dy==(tail[1][1]-mid[1])*dx:
                        continue
                    q=[x]+tail
                    yield q if x==a else q[::-1]


def teeth(path):
    """Opposite consecutive turns separated by at most 0.8 mm."""
    turns=[]
    for a,b,c in zip(path,path[1:],path[2:]):
        cross=(b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0])
        if cross:
            turns.append((b,cross))
    return sum(u*v<0 and math.dist(a,b)<=800000
               for (a,u),(b,v) in zip(turns,turns[1:]))


def smooth(path,clear):
    """Rebuild short runs including both neighbouring turns, even on long tracks."""
    from functools import lru_cache
    clear=lru_cache(None)(clear)
    path=list(path)
    for _ in range(2):
        changed=False
        for i in range(len(path)-2,-1,-1):
            for j in range(min(i+8,len(path)-1),i+1,-1):
                old=path[i:j+1]
                left,right=path[max(0,i-2):i],path[j+1:j+3]
                score=teeth(left+old+right)
                if not score:
                    continue
                dist=length(old)
                count=shorts(old)
                choices=[]
                for q in bends(old[0],old[-1],j-i):
                    if len(q)>len(old) or length(q)>dist+.01 or shorts(q)>count:
                        continue
                    local=left+q+right
                    now=teeth(local)
                    if now>=score:
                        continue
                    if any((b[0]-a[0])*(c[0]-b[0])+(b[1]-a[1])*(c[1]-b[1])<0
                           for a,b,c in zip(local,local[1:],local[2:])):
                        continue
                    choices.append((now,len(q),length(q),q))
                for _,_,_,q in sorted(choices):
                    if all(clear(a,b) for a,b in zip(q,q[1:])):
                        path[i:j+1]=q
                        changed=True
                        break
                else:
                    continue
                break
        if not changed:
            break
    merged=[]
    for c in path:
        while len(merged)>=2:
            a,b=merged[-2:]
            u,v=b[0]-a[0],b[1]-a[1]
            x,y=c[0]-b[0],c[1]-b[1]
            if u*y!=v*x or u*x+v*y<=0 or not clear(a,c):
                break
            merged.pop()
        merged.append(c)
    return merged


def progress(stage):
    if os.environ.get('PCB_ASSIST_EVENTS')=='1':
        print('@pcb '+json.dumps(dict(event='optimization',stage=stage)),flush=True)


def refine_path(path,clear):
    from functools import lru_cache
    allowed=lru_cache(None)(clear)
    path=list(path)
    for _ in range(3):
        changed=False
        for i in range(len(path)-2,-1,-1):
            if i+2>=len(path):
                continue
            for j in range(min(i+6,len(path)-1),i+1,-1):
                old=path[i:j+1]
                count=shorts(old)
                if not count:
                    continue
                dist=length(old)
                choices=[q for q in bends(old[0],old[-1],j-i)
                         if shorts(q)<count and length(q)<=dist+.01]
                for q in sorted(choices,key=lambda r:(shorts(r),len(r),length(r))):
                    local=path[max(0,i-1):i]+q+path[j+1:j+2]
                    if any((v[0]-u[0])*(w[0]-v[0])+(v[1]-u[1])*(w[1]-v[1])<0
                           for u,v,w in zip(local,local[1:],local[2:])):
                        continue
                    if all(allowed(x,y) for x,y in zip(q,q[1:])):
                        path[i:j+1]=q
                        changed=True
                        break
                else:
                    continue
                break
        if not changed:
            break
    return path


def split_junctions(runs,nodes):
    """Expose T junctions to KiCad without introducing any short segments."""
    result=[]
    for a,b,w in runs:
        dx,dy=b[0]-a[0],b[1]-a[1]
        inside=[p for p in nodes if (p[0]-a[0])*dy==(p[1]-a[1])*dx
                and 0<(p[0]-a[0])*dx+(p[1]-a[1])*dy<dx*dx+dy*dy]
        start=a
        for p in sorted(inside,key=lambda q:math.dist(a,q)):
            if min(math.dist(start,p),math.dist(p,b))>150000:
                result.append((start,p,w))
                start=p
        result.append((start,b,w))
    return result


def width_runs(a,b,old,target,clear):
    # Keep all boundaries on the track centreline. No new micro-segments.
    full=target_width(old,target,lambda w:clear(a,b,w))
    n=math.gcd(abs(a[0]-b[0]),abs(a[1]-b[1]))
    if full>=target or n<500000 or n%50000:
        return [(a,b,full)]
    steps=n//50000
    count=steps//5
    points=[(a[0]+(b[0]-a[0])*(i*steps//count)//steps,
             a[1]+(b[1]-a[1])*(i*steps//count)//steps) for i in range(count+1)]
    runs=[]
    for x,y in zip(points,points[1:]):
        width=target_width(full,target,lambda w:clear(x,y,w))
        if runs and runs[-1][2]==width:
            runs[-1]=(runs[-1][0],y,width)
        else:
            runs.append((x,y,width))
    return runs


def point(p):
    return p.x,p.y


def ends(t):
    return point(t.GetStart()),point(t.GetEnd())


def uid(t):
    return t.m_Uuid.AsString()


def cells(a,b,margin):
    for x in range((min(a[0],b[0])-margin)//1000000,(max(a[0],b[0])+margin)//1000000+1):
        for y in range((min(a[1],b[1])-margin)//1000000,(max(a[1],b[1])+margin)//1000000+1):
            yield x,y


class Space:
    """Conservative spatial filter. KiCad checks zones, custom rules and connectivity."""
    def __init__(self,b,classes):
        self.classes=classes
        self.floor=self.edge_floor=0
        self.index=defaultdict(list)
        self.layers=list(b.GetEnabledLayers().CuStack())
        self.gap=max([0]+[k.FromMM(c['clearance']) for c in classes.values()])
        edge=max(0,b.GetDesignSettings().m_CopperEdgeClearance)
        self.gap=max(self.gap,edge)
        for item in b.GetDrawings():
            if item.GetLayer()==k.Edge_Cuts and item.GetClass()=='PCB_SHAPE' and item.GetShape()==k.SHAPE_T_SEGMENT:
                a,c=ends(item)
                for cell in cells(a,c,0):
                    for l in self.layers:
                        self.index[l,cell].append((None,a,c,0,edge,False))
        for t in b.GetTracks():
            self.add(t)
        for f in b.GetFootprints():
            for p in f.Pads():
                box=p.GetBoundingBox()
                a=(box.GetX(),box.GetY())
                c=(box.GetRight(),box.GetBottom())
                for layer in self.layers:
                    if p.IsOnLayer(layer):
                        self.insert(p,layer,a,c,0,True)

    def insert(self,t,layer,a,b,r,pad=False):
        gap=k.FromMM(self.classes.get(t.GetNetClassName(),{}).get('clearance',0))
        entry=(t.GetNetname(),a,b,r,gap,pad)
        for cell in cells(a,b,r):
            self.index[layer,cell].append(entry)

    def add(self,t):
        for l in self.layers:
            if t.IsOnLayer(l):
                w=t.GetWidth(l) if t.GetClass()=='PCB_VIA' else t.GetWidth()
                self.insert(t,l,*ends(t),w//2)

    def clear(self,t,layer,a,b,w):
        name=t.GetNetname()
        gap=k.FromMM(self.classes.get(t.GetNetClassName(),{}).get('clearance',0))
        seen=set()
        for cell in cells(a,b,w//2+self.gap):
            for e in self.index[layer,cell]:
                if e[0]==name or e in seen:
                    continue
                seen.add(e)
                _,c,d,r,g,pad=e
                limit=w/2+r+max(gap,g,self.edge_floor if e[0] is None else self.floor)
                if (min(a[0],b[0])-max(c[0],d[0])>=limit or min(c[0],d[0])-max(a[0],b[0])>=limit
                    or min(a[1],b[1])-max(c[1],d[1])>=limit or min(c[1],d[1])-max(a[1],b[1])>=limit):
                    continue
                if pad:
                    x,y=(c[0],d[1]),(d[0],c[1])
                    if any(c[0]<=p[0]<=d[0] and c[1]<=p[1]<=d[1] for p in (a,b)):
                        return False
                    edges=((c,x),(x,d),(d,y),(y,c))
                else:
                    edges=((c,d),)
                if any(segment_gap((a,b,0),(i,j,0))<limit-.01 for i,j in edges):
                    return False
        return True


def interior_nodes(board):
    # Include off-grid junctions (especially those left by previous smoothing).
    nodes=defaultdict(set)
    tracks=[]
    for t in board.GetTracks():
        n=t.GetNetname()
        if t.GetClass()=='PCB_TRACK':
            tracks.append((n,t.GetLayer(),*ends(t)))
            nodes[n,t.GetLayer()].update(ends(t))
        elif t.GetClass()=='PCB_VIA':
            nodes[n,None].add(ends(t)[0])
    for p in board.GetPads():
        nodes[p.GetNetname(),None].add(point(p.GetPosition()))
    for n,l,a,b in tracks:
        dx,dy=b[0]-a[0],b[1]-a[1]
        for x,y in nodes[n,l]|nodes[n,None]:
            if (x-a[0])*dy==(y-a[1])*dx and (x-a[0])*(x-b[0])+(y-a[1])*(y-b[1])<0:
                yield n,(x,y)
                yield n,a
                yield n,b


def chains(board,skip,exact=False):
    adj=defaultdict(list)
    vias={}
    anchors=set()
    for f in board.GetFootprints():
        for p in f.Pads():
            anchors.add((p.GetNetname(),point(p.GetPosition())))
    tracks=[]
    for t in board.GetTracks():
        n=t.GetNetname()
        if t.GetClass()=='PCB_VIA':
            vias[n,ends(t)[0]]=t
        elif t.GetClass()=='PCB_TRACK':
            tracks.append(t)
            for a in ends(t):
                adj[n,t.GetLayer(),a].append(t)
        else:
            raise ValueError('Only grid tracks and through vias are supported')
    # Grid trees can terminate on the interior of a longer straight track.
    # Preserve that branch and the supporting track during shortcuts.
    for t in tracks:
        n,l=t.GetNetname(),t.GetLayer()
        a,b=ends(t)
        steps=math.gcd(abs(a[0]-b[0]),abs(a[1]-b[1]))
        if not steps or steps%50000:
            continue
        count=steps//50000
        for j in range(1,count):
            p=(a[0]+(b[0]-a[0])*j//count,a[1]+(b[1]-a[1])*j//count)
            if (n,l,p) in adj or (n,p) in vias or (n,p) in anchors:
                anchors.update(((n,a),(n,p),(n,b)))
    if exact:
        anchors.update(interior_nodes(board))
    seen=set()
    for t in tracks:
        n,l,w=t.GetNetname(),t.GetLayer(),t.GetWidth()
        if not n or n in skip or t.IsLocked() or uid(t) in seen:
            continue
        a,b=ends(t)
        path=[a,b]
        group=[t]
        seen.add(uid(t))
        for _ in range(2):
            while True:
                p=path[-1]
                links=adj[n,l,p]
                if (n,p) in anchors or (n,p) in vias or len(links)!=2:
                    break
                u=next((s for s in links if uid(s) not in seen),None)
                if not u or u.IsLocked() or u.GetWidth()!=w:
                    break
                seen.add(uid(u))
                group.append(u)
                x,y=ends(u)
                path.append(y if x==p else x)
            path.reverse()
        yield group,path,vias,adj,anchors


def replace(board,space,group,path,layer):
    t=group[0]
    for a,b in zip(path,path[1:]):
        track=k.PCB_TRACK(board)
        track.SetNet(t.GetNet())
        track.SetLayer(layer)
        track.SetWidth(t.GetWidth())
        track.SetStart(k.VECTOR2I(*a))
        track.SetEnd(k.VECTOR2I(*b))
        board.Add(track)
        space.add(track)
    for old in group:
        board.Delete(old)


def terminal(path,radius,clear):
    """Shorten only inside the inscribed landing disk, keeping endpoints on copper."""
    if len(path)<3 or radius<=0:
        return path
    a=path[0]
    for j in range(min(5,len(path)-1),1,-1):
        old=path[:j+1]
        if not shorts(old):
            continue
        b=path[j]
        candidates=[path[1]]
        for dx,dy in ((0,1),(1,0),(1,1),(1,-1)):
            d=((a[0]-b[0])*dx+(a[1]-b[1])*dy)//(dx*dx+dy*dy)
            candidates.append((b[0]+dx*d,b[1]+dy*d))
        for p in candidates:
            if math.dist(p,a)>radius or math.dist(p,b)<=150000:
                continue
            dx,dy=abs(p[0]-b[0]),abs(p[1]-b[1])
            if dx and dy and dx!=dy:
                continue
            if j+1<len(path):
                c=path[j+1]
                if (b[0]-p[0])*(c[0]-b[0])+(b[1]-p[1])*(c[1]-b[1])<0:
                    continue
            if math.dist(p,b)<=length(old) and clear(p,b):
                return [p]+path[j:]
    return path


def process(board,classes,skip,power,mode,masks=None,grid=None,planar=None):
    space=Space(board,classes)
    if grid:
        space.gap=max(space.gap,k.FromMM(grid['gap_mm']),k.FromMM(grid['edge_mm']))
        space.floor=k.FromMM(grid['gap_mm'])
        space.edge_floor=k.FromMM(grid['edge_mm'])
    for l,x,y,r,d in (masks or {}).values():
        a,c=(x-350000,y-350000),(r+350000,d+350000)
        for cell in cells(a,c,0):
            # During replacement, a mask barrier uses copper spacing.
            # Edge.Cuts retains the separate board edge clearance.
            space.index[l,cell].append(('' if mode=='vias' else None,a,c,0,0,True))
    if mode in ('width','necks'):
        nodes=defaultdict(set)
        if mode=='necks':
            for t in board.GetTracks():
                if t.GetClass()=='PCB_TRACK':
                    nodes[t.GetNetname(),t.GetLayer()].update(ends(t))
        for t in list(board.GetTracks()):
            if t.IsLocked() or t.GetClass()!='PCB_TRACK' or t.GetNetname() in skip:
                continue
            cls=t.GetNetClassName()
            if isinstance(power,dict):
                if t.GetNetname() not in power:
                    continue
                target=k.FromMM(power[t.GetNetname()])
            elif cls in power and cls in classes:
                target=k.FromMM(classes[cls]['track_width'])
            else:
                continue
            if target<=t.GetWidth():
                continue
            layer=t.GetLayer()
            def allowed(a,b,x):
                return space.clear(t,layer,a,b,x)
            if mode=='width':
                width=target_width(t.GetWidth(),target,lambda w:allowed(*ends(t),w))
                runs=[(*ends(t),width)]
            else:
                runs=width_runs(*ends(t),t.GetWidth(),target,allowed)
                if len(runs)>1:
                    runs=split_junctions(runs,nodes[t.GetNetname(),layer])
            if len(runs)==1:
                if runs[0][2]>t.GetWidth():
                    t.SetWidth(runs[0][2])
                    space.add(t)
                continue
            for a,b,width in runs:
                track=k.PCB_TRACK(board)
                track.SetNet(t.GetNet())
                track.SetLayer(layer)
                track.SetWidth(width)
                track.SetStart(k.VECTOR2I(*a))
                track.SetEnd(k.VECTOR2I(*b))
                board.Add(track)
                space.add(track)
            board.Delete(t)
        return
    # Collect first. Changes to the SWIG board invalidate iterators.
    lands={}
    if mode=='terminals':
        for f in board.GetFootprints():
            for pad in f.Pads():
                if pad.GetShape() in (k.PAD_SHAPE_CIRCLE,k.PAD_SHAPE_OVAL,k.PAD_SHAPE_RECT,k.PAD_SHAPE_ROUNDRECT):
                    size=pad.GetSize()
                    for layer in space.layers:
                        if pad.IsOnLayer(layer):
                            lands[pad.GetNetname(),layer,point(pad.GetPosition())]=min(size.x,size.y)//2
    through=set()
    if mode=='vias':
        through={(p.GetNetname(),point(p.GetPosition())) for p in board.GetPads()
                 if p.GetAttribute()==k.PAD_ATTRIB_PTH}
    edits=[]
    taken=set()
    for group,path,vias,adj,anchors in chains(board,skip,exact=mode=='vias'):
        t=group[0]
        n,l,w=t.GetNetname(),t.GetLayer(),t.GetWidth()
        if mode=='terminals':
            new=list(path)
            for _ in range(2):
                p=new[0]
                via=vias.get((n,p))
                r=lands.get((n,l,p),0)
                if via and not via.IsLocked():
                    r=via.GetWidth(l)//2
                if len(adj[n,l,p])==1 and not (via and via.IsLocked()):
                    new=terminal(new,min(150000,r-w//2-10000),lambda a,b:space.clear(t,l,a,b,w))
                new.reverse()
            if new!=path:
                edits.append((group,new,l,[]))
        elif mode=='vias':
            if t.GetNetClassName() in power or n in taken:
                continue
            if any((n,p) in anchors for p in path[1:-1]):
                continue
            # A plated through pad can already reach the destination layer.
            points=(path[0],path[-1])
            pair=[vias.get((n,p)) for p in points]
            outer=[]
            for p,v in zip(points,pair):
                if not v and (n,p) in through:
                    outer.append(None)
                    continue
                sides=[z for z in space.layers for _ in adj[n,z,p]]
                if (not v or v.IsLocked() or (n,p) in anchors
                        or len(sides)!=2 or sides.count(l)!=1):
                    break
                outer.append(next(z for z in sides if z!=l))
            if len(outer)!=2 or not any(pair) or points[0]==points[1]:
                continue
            # Pull the ends back along the neighbouring tracks, stopping at branches.
            def tails(p,z):
                result=[(p,[],0)]
                used=set()
                while len(result)<=10:
                    links=[u for u in adj[n,z,p] if uid(u) not in used]
                    if len(links)!=1:
                        break
                    u=links[0]
                    if u.IsLocked() or u.GetWidth()!=w:
                        break
                    used.add(uid(u))
                    a,b=ends(u)
                    p=b if p==a else a
                    result.append((p,result[-1][1]+[u],result[-1][2]+math.dist(a,b)))
                    if (n,p) in vias or (n,p) in anchors:
                        break
                return result
            options=[]
            for other in sorted(set(outer)-{None}):
                remove=[v for v,z in zip(pair,outer) if z==other]
                left,right=[tails(p,z) if z==other else [(p,[],0)]
                            for p,z in zip((path[0],path[-1]),outer)]
                for a,first,la in left:
                    for b,last,lb in right:
                        if {uid(x) for x in first}.intersection(uid(x) for x in last):
                            continue
                        for q in alternatives(a,b):
                            delta=length(q)-length(path)-la-lb
                            if delta<=.01:
                                options.append((delta,q,other,remove,first+last))
                if planar:
                    a,first,la=left[-1]
                    b,last,lb=right[-1]
                    if a!=b and not {uid(x) for x in first}.intersection(uid(x) for x in last):
                        q=planar(space,t,other,a,b)
                        if q and length(q)<=length(path)+la+lb+.01:
                            options.append((length(q)-length(path)-la-lb,q,other,remove,first+last))
            for _,q,other,remove,extra in sorted(options,key=lambda o:(-len(o[3]),o[0],len(o[1]))):
                if all(space.clear(t,other,a,b,w) for a,b in zip(q,q[1:])):
                    taken.add(n)
                    edits.append((group+extra,q,other,remove))
                    break
        else:
            method={'bends':refine_path,'smooth':smooth}.get(mode,simplify)
            new=method(path,lambda a,b:space.clear(t,l,a,b,w))
            if new!=path:
                edits.append((group,new,l,[]))
    for group,new,l,pair in edits:
        kept={frozenset(ends(t)) for t in group} if mode=='smooth' else set()
        if all(frozenset((a,b)) in kept or space.clear(group[0],l,a,b,group[0].GetWidth())
               for a,b in zip(new,new[1:])):
            replace(board,space,group,new,l)
            for v in pair:
                board.Delete(v)


def read(path):
    return json.loads(path.read_text())


def metrics(b,power):
    tracks=[t for t in b.GetTracks() if t.GetClass()=='PCB_TRACK']
    widths=Counter()
    for t in tracks:
        if not t.IsLocked() and (t.GetNetname() if isinstance(power,dict) else t.GetNetClassName()) in power:
            widths[str(k.ToMM(t.GetWidth()))]+=t.GetLength()
    turns=sum(teeth(path) for _,path,*_ in chains(b,set()))
    return dict(teeth=turns,tracks=len(tracks),vias=len(b.GetTracks())-len(tracks),
                length=round(sum(t.GetLength() for t in tracks)/1e6,2),
                short=sum(t.GetLength()<=150000 and not t.IsLocked() for t in tracks),
                power_mm={w:round(v/1e6,2) for w,v in widths.items()})


def drc(pcb):
    dst=pcb.parent/'check.json'
    args=['kicad-cli','pcb','drc','--refill-zones','--severity-all','--format','json','-o',dst]
    if pcb.with_suffix('.kicad_sch').exists():
        args.append('--schematic-parity')
    try:
        subprocess.run([*args,pcb],check=True,stdout=subprocess.DEVNULL)
    except subprocess.CalledProcessError as exc:
        if exc.returncode>=0:
            raise
        print(f'KiCad DRC signal {-exc.returncode}, retrying once on a fresh copy',flush=True)
        retry=pcb.parent/'drc-retry'
        retry.mkdir()
        copied=snapshot(pcb,retry)
        dst=retry/'check.json'
        args[args.index('-o')+1]=dst
        subprocess.run([*args,copied],check=True,stdout=subprocess.DEVNULL)
    return read(dst)


def violations(report):
    return report['violations']+report['unconnected_items']+report.get('schematic_parity',[])


def copy_project(src,folder):
    folder.mkdir()
    pcb=snapshot(src,folder)
    pcb.rename(pcb.with_name(pcb.name+'.bak-'+date.today().strftime('%Y%m%d')+'-optimize'))
    return pcb


def rejected_widths(rows,changed):
    rejected=defaultdict(list)
    for row in rows:
        ids={p['uuid'] for p in row['items']} & changed
        if not ids:
            return None
        for key in ids:
            neighbours=[i['description'] for i in row['items'] if i['uuid']!=key]
            rejected[key].extend(neighbours or [row['type']])
    return dict(rejected)


def probe_widths(current,out,classes,power,skip,known,key):
    """Try actual KiCad constraints where the conservative envelope was too wide."""
    b=k.LoadBoard(str(current))
    eligible={uid(t):t for t in b.GetTracks() if t.GetClass()=='PCB_TRACK'
              and not t.IsLocked() and t.GetNetname() not in skip
              and t.GetNetClassName() in power and t.GetNetClassName() in classes}
    blocked={}
    targets={i:k.FromMM(classes[t.GetNetClassName()]['track_width']) for i,t in eligible.items()}
    accepted={i:t.GetWidth() for i,t in eligible.items()}
    index=0
    # KiCad can report only one of several simultaneous clearance conflicts.
    # Retest the same increment until the remaining subset is independently clean.
    for step in range(8):
        pending={i for i,w in accepted.items() if i not in blocked and w<targets[i]}
        if not pending:
            break
        for i in pending:
            eligible[i].SetWidth(min(accepted[i]+50000,targets[i]))
        for _ in range(8):
            pcb=copy_project(current,out/f'probe-{index}')
            index+=1
            k.SaveBoard(str(pcb),b,True)
            rows=violations(drc(pcb))
            remaining=known.copy()
            new=[]
            for row in rows:
                if remaining[key(row)]:
                    remaining[key(row)]-=1
                else:
                    new.append(row)
            if not new:
                accepted.update({i:eligible[i].GetWidth() for i in pending})
                break
            failed=rejected_widths(new,pending)
            if not failed:
                return accepted,blocked
            for i in failed:
                eligible[i].SetWidth(accepted[i])
            blocked.update(failed)
            pending.difference_update(failed)
            if not pending:
                return accepted,blocked
        else:
            break
    return accepted,blocked


def power_report(board,classes,power,blocked,out):
    import csv
    with (out/'power.csv').open('x',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f,delimiter=';')
        writer.writerow(['Net','Layer','X1 mm','Y1 mm','X2 mm','Y2 mm','Length mm',
                         'Width mm','Target mm','Probe obstacles'])
        for t in board.GetTracks():
            cls=t.GetNetClassName()
            if t.IsLocked() or t.GetClass()!='PCB_TRACK' or cls not in power or cls not in classes:
                continue
            target=classes[cls]['track_width']
            if t.GetWidth()<k.FromMM(target):
                writer.writerow([t.GetNetname(),board.GetLayerName(t.GetLayer()),
                                 *k.ToMM(t.GetStart()),*k.ToMM(t.GetEnd()),round(t.GetLength()/1e6,4),
                                 k.ToMM(t.GetWidth()),target,' | '.join(blocked.get(uid(t),[]))])


def allow_input(report,issues,layers):
    if issues or report['unconnected_items']:
        return False
    return layers==2 or (not report.get('schematic_parity')
                         and not any(v['severity']=='error' for v in violations(report)))


def protected_items(report):
    return {item['uuid'] for row in violations(report) for item in row['items']}


def check_key(row,mask_ids=()):
    # KiCad may select different representatives for a multi-net aperture.
    # Aggregate only after independently protecting every affected aperture.
    if row['type']=='solder_mask_bridge' and any(i['uuid'] in mask_ids for i in row['items']):
        return row['type'],row['severity'],'guarded'
    return (row['type'],row['severity'],row.get('description',''),
            tuple(sorted(json.dumps(i,sort_keys=True) for i in row['items'])))


def bad_masks(board,report):
    bad={i['uuid'] for v in report['violations'] if v['type']=='solder_mask_bridge'
         for i in v['items']}
    result={}
    for fp in board.GetFootprints():
        for item in fp.GraphicalItems():
            layer={k.F_Mask:k.F_Cu,k.B_Mask:k.B_Cu}.get(item.GetLayer())
            if layer is not None and uid(item) in bad:
                box=item.GetBoundingBox()
                result[uid(item)]=(layer,box.GetX(),box.GetY(),box.GetRight(),box.GetBottom())
    return result


def mask_copper(board,masks,via_margin=350000):
    # Take a conservative rectangle, including a halo for nearby zone clearances.
    tracks=set()
    fills={}
    for ref,(l,x,y,r,d) in masks.items():
        rect=k.BOX2I(k.VECTOR2I(x,y),k.VECTOR2I(r-x,d-y))
        rect.Inflate(350000)
        # Extra halo guards tracks during smoothing. A via can only be
        # deleted, never moved. Preserve the full contact clearance.
        via_rect=k.BOX2I(k.VECTOR2I(x,y),k.VECTOR2I(r-x,d-y))
        via_rect.Inflate(via_margin)
        for t in board.GetTracks():
            guard=via_rect if t.GetClass()=='PCB_VIA' else rect
            if t.IsOnLayer(l) and guard.Intersects(t.GetBoundingBox()):
                tracks.add(uid(t))
        clip=k.SHAPE_POLY_SET()
        clip.NewOutline()
        for a,b in ((x,y),(r,y),(r,d),(x,d)):
            clip.Append(a,b)
        for z in board.Zones():
            if z.IsOnLayer(l) and not z.GetIsRuleArea():
                shape=k.SHAPE_POLY_SET(z.GetFilledPolysList(l))
                shape.BooleanIntersection(clip)
                fills[ref,uid(z)]=shape
    return tracks,fills


def same_fills(before,after):
    if before.keys()!=after.keys():
        return False
    for key,shape in before.items():
        diff=k.SHAPE_POLY_SET(shape)
        diff.BooleanXor(after[key])
        if diff.Area()!=0:
            return False
    return True


def guarded_process(b,classes,skip,power,mode,protected,masks,grid,planar=None):
    held=[t for t in b.GetTracks() if uid(t) in protected and not t.IsLocked()]
    for t in held:
        t.SetLocked(True)
    try:
        process(b,classes,skip,power,mode,masks,grid,planar)
    finally:
        for t in held:
            t.SetLocked(False)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--profile',type=Path,required=True)
    parser.add_argument('--frozen',type=Path,required=True)
    parser.add_argument('--grid2',type=Path)
    parser.add_argument('--grid',type=Path)
    only=parser.add_mutually_exclusive_group()
    only.add_argument('--width-only',action='store_true')
    only.add_argument('--vias-only',action='store_true')
    parser.add_argument('--power-class',action='append')
    args=parser.parse_args()
    out=args.out.resolve()
    out.mkdir(parents=True)
    power=set(args.power_class or ['Power'])
    frozen=read(args.frozen)
    cfg=read(args.profile)
    if args.width_only:
        from power import validate
        power=validate(cfg.get('power_widths'))
        if not power:
            raise ValueError('Select power nets')
    folder=out/'before'
    folder.mkdir()
    src=snapshot(args.board.resolve(),folder)
    b=k.LoadBoard(str(src))
    project=src.with_suffix('.kicad_pro')
    classes={c['name']:c for c in read(project)['net_settings']['classes']} if project.exists() else {}
    if not classes and b.GetCopperLayerCount()!=2:
        raise ValueError('KiCad net classes required for power optimization')
    if args.width_only:
        missing=power.keys()-{t.GetNetname() for t in b.GetTracks() if t.GetClass()!='PCB_VIA'}
        if missing:
            raise ValueError(f'No tracks for {sorted(missing)}')
    verify(b,frozen)
    locks=locked_signature(b)
    initial=view(b,cfg)
    progress('baseline')
    base=drc(src)
    layers=b.GetCopperLayerCount()
    reserved=set()
    if layers in (6,8):
        import multilayer
        multilayer.check_vias(b)
        path=args.grid or args.board.with_name('grid.json')
        rules=read(path) if args.grid or path.exists() else {}
        signals=multilayer.layer_map(b,rules)
        reserved={t.GetNetname() for t in b.GetTracks()
                  if t.GetClass()!='PCB_VIA' and t.GetLayer() not in signals}
    if not allow_input(base,initial['issues'],layers):
        raise ValueError('Resolve DRC, profile and connectivity issues before optimization')
    grid=None
    if layers==2 and args.grid2:
        from grid2 import settings
        grid=settings(read(args.grid2))
        from board_rules import resolve
        grid = {**grid, **resolve(b, grid, 2)}
    masks=bad_masks(b,base) if layers==2 or args.width_only else {}
    if layers==2 or args.width_only:
        masks.update(contacts.stored(b))
    if grid and grid['contact_refs']:
        if 'origin' not in grid:
            grid['origin']=[math.floor(v*20)/20 for v in Outline(b).require().bounds[:2]]
        masks.update(contacts.windows(b,grid['contact_refs']))
    if masks:
        k.ZONE_FILLER(b).Fill(b.Zones())
    if grid and grid['contact_refs']:
        contacts.audit(b,grid,out/'contacts-before.json')
    via_margin=350000
    if grid and grid['contact_refs'] and not args.width_only and not bad_masks(b,base):
        via_margin=max(contacts.MARGIN,k.FromMM(grid['gap_mm']))
    mask_tracks,fills=mask_copper(b,masks,via_margin)
    protected=protected_items(base)|mask_tracks if layers==2 or args.width_only else set()
    if args.width_only:
        protected.update(uid(t) for t in b.GetTracks()
                         if t.GetNetname() not in power or t.GetClass()!='PCB_TRACK')
    protected.update(uid(t) for t in b.GetTracks() if t.GetNetname() in reserved)
    fixed={uid(t):(t.GetNetname(),geometry(b,t)) for t in b.GetTracks() if uid(t) in protected}
    def check_fixed(board):
        actual={uid(t):(t.GetNetname(),geometry(board,t)) for t in board.GetTracks() if uid(t) in fixed}
        if actual!=fixed:
            raise ValueError('Copper involved in baseline violations changed')
    def key(v):
        if layers==2 or args.width_only:
            return check_key(v,masks)
        return (v['type'],v['severity'],tuple(sorted(i['uuid'] for i in v['items'])))
    known=Counter(map(key,violations(base)))
    stats={'before':metrics(b,power),'via_limit':cfg.get('via_limit')}
    current=src
    obstacles=dict(masks)
    modes=('straight','vias','bends','terminals','smooth') if layers==2 else (
        'straight','vias','finish','bends','terminals','smooth','width','necks','precise')
    if args.width_only:
        modes=('width','necks')
    if args.vias_only:
        modes=('vias',)
    for mode in modes:
        progress(mode)
        skip=set(frozen['copper']) | reserved
        planar=None
        if mode=='vias':
            from decouple import supply
            skip.update(z.GetNetname() for z in b.Zones())
            skip.update(cfg.get('power_widths',{}))
            for t in b.GetTracks():
                name=t.GetNetname()
                leaf=name.upper().split('/')[-1]
                if (leaf.startswith('+') or supply(leaf) or leaf in ('GND','VSS','VBUS','VOUT')
                        or t.GetNetClassName() in power):
                    skip.add(name)
            if layers in (2,4):
                from via_search import Planar
                planar=Planar(out/'planar')
            protected=protected|protected_items(base)
            before_vias={uid(t):t.GetNetname() for t in b.GetTracks() if t.GetClass()=='PCB_VIA'}
        if mode=='precise':
            widths,blocked=probe_widths(current,out,classes,power,skip,known,key)
        for attempt in range(5):
            b=k.LoadBoard(str(current))
            if mode=='precise':
                for t in b.GetTracks():
                    if uid(t) in widths and t.GetNetname() not in skip:
                        t.SetWidth(widths[uid(t)])
            else:
                guarded_process(b,classes,skip,power,mode,protected,obstacles,grid,planar)
            if mode=='vias' and sum(t.GetClass()=='PCB_VIA' for t in b.GetTracks())>=len(before_vias):
                break
            k.ZONE_FILLER(b).Fill(b.Zones())
            pcb=copy_project(current,out/f'{mode}-{attempt}')
            k.SaveBoard(str(pcb),b,True)
            b=k.LoadBoard(str(pcb))
            verify(b,frozen)
            verify_locks(b,locks)
            check_fixed(b)
            after=view(b,cfg)
            if any(initial[k]!=after[k] for k in ('parts','pad_shapes','contours')):
                raise ValueError('Board geometry changed')
            report=drc(pcb)
            bad=Counter(map(key,violations(report)))-known
            if masks:
                tracks_now,fills_now=mask_copper(b,masks,via_margin)
                if tracks_now!=mask_tracks or not same_fills(fills,fills_now):
                    print(mode,'rejected: mask area changed',flush=True)
                    break
            if not bad and not after['issues']:
                current=pcb
                break
            rows=[v for v in violations(report) if key(v) in bad]
            ids={item['uuid'] for v in rows for item in v['items']}
            if layers==2:
                thermal={i['uuid'] for v in rows if v['type']=='starved_thermal' for i in v['items']}
                old_count=len(obstacles)
                for f in b.GetFootprints():
                    for pad in f.Pads():
                        if uid(pad) in thermal:
                            box=pad.GetBoundingBox()
                            for l in (k.F_Cu,k.B_Cu):
                                if pad.IsOnLayer(l):
                                    obstacles[uid(pad),l]=(l,box.GetX(),box.GetY(),box.GetRight(),box.GetBottom())
                if len(obstacles)>old_count:
                    prior=k.LoadBoard(str(current))
                    protected.update(mask_copper(prior,obstacles)[0])
                    continue
            rejected={t.GetNetname() for t in b.GetTracks() if uid(t) in ids}
            rejected.update(p.GetNetname() for f in b.GetFootprints() for p in f.Pads() if uid(p) in ids)
            print(mode,'rejected',len(bad),sorted(rejected),flush=True)
            if not rejected-skip:
                break
            skip.update(rejected)
        b=k.LoadBoard(str(current))
        stats[mode]=dict(metrics(b,power),accepted=current.parent.name)
        if mode=='vias':
            retained={uid(t) for t in b.GetTracks() if t.GetClass()=='PCB_VIA'}
            stats[mode]['removed']=dict(Counter(n for i,n in before_vias.items() if i not in retained))
        if os.environ.get('PCB_ASSIST_EVENTS')=='1':
            data=view(b,{})
            copper={k:data[k] for k in ('length','traces','vias','via_sizes')}
            print('@pcb '+json.dumps(dict(event='accepted',copper=copper)),flush=True)
        print(mode,stats[mode],flush=True)
    progress('final')
    if 'precise' in modes:
        power_report(b,classes,power,blocked if current.parent.name=='precise-0' else {},out)
    if stats[modes[-1]]['vias']>stats['before']['vias']:
        raise ValueError('Optimizer added vias')
    (out/'summary.json').write_text(json.dumps(stats,indent=2))
    result=subprocess.run([sys.executable,'-B',Path(__file__).with_name('assist.py'),current,out/'report',
                    '--base',src,'--profile',args.profile,'--frozen',args.frozen])
    if result.returncode not in ((0,2) if layers==2 else (0,)):
        raise RuntimeError('Final audit failed')
    final=read(out/'report/drc.json')
    if layers in (2,6,8) or args.width_only:
        saved=k.LoadBoard(str(out/'report'/src.name))
        verify_locks(saved,locks)
        check_fixed(saved)
        if layers in (6,8):
            multilayer.check_vias(saved)
            if saved.GetCopperLayerCount()!=layers or any(
                    t.GetClass()!='PCB_VIA' and t.GetLayer() not in signals and uid(t) not in fixed
                    for t in saved.GetTracks()):
                raise ValueError('Reserved layer changed')
        if masks:
            k.ZONE_FILLER(saved).Fill(saved.Zones())
            if grid and grid['contact_refs']:
                contacts.audit(saved,grid,out/'contacts.json')
            final_tracks,final_fills=mask_copper(saved,masks,via_margin)
            if mask_tracks!=final_tracks or not same_fills(fills,final_fills):
                raise ValueError('Final mask area changed')
    if Counter(map(key,violations(final)))-known or final['unconnected_items']:
        raise ValueError('Final audit found new violations')
    if result.returncode:
        raise SystemExit(result.returncode)


if __name__=='__main__':
    main()
