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
import drc_key
import barriers
from assist import changed, snapshot, view
from copper import segment_gap
from freeze import verify, geometry
import net_classes
from reroute4 import locked_signature, verify_locks
import spoke_guard
import spokes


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


def overlay(a,b,c,d):
    """Whether two segments lie on each other, not only end to end."""
    x,y=b[0]-a[0],b[1]-a[1]
    full=math.hypot(x,y)
    if not full or any(abs((p[0]-a[0])*y-(p[1]-a[1])*x)>1000*full for p in (c,d)):
        return False
    along=[((p[0]-a[0])*x+(p[1]-a[1])*y)/full for p in (c,d)]
    return max(along)>1000 and min(along)<full-1000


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


def borders(board):
    """Edges of the board and its cutouts with their inaccuracy: [(a, b, r)]."""
    try:
        outline=Outline(board)
    except ValueError:  # an open outline, KiCad reports it
        return [(*ends(t),0) for t in board.GetDrawings()
                if t.GetLayer()==k.Edge_Cuts and t.GetClass()=='PCB_SHAPE' and t.GetShape()==k.SHAPE_T_SEGMENT]
    rings=[[(k.FromMM(x),k.FromMM(y)) for x,y in ring] for ring in outline.rings]
    return [(a,b,k.FromMM(outline.error)) for ring in rings for a,b in zip(ring,ring[1:]+ring[:1])]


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
        for a,c,r in borders(b):
            for cell in cells(a,c,r):
                for l in self.layers:
                    self.index[l,cell].append((None,a,c,r,edge,False))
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

    def spoke(self,net,layer,a,b,r,gap):
        """A thermal spoke. Foreign copper nearer than the clearance of the pour would cut it."""
        self.gap=max(self.gap,gap)
        for cell in cells(a,b,r):
            self.index[layer,cell].append((net,a,b,r,gap,False))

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


def process(board,classes,skip,power,mode,masks=None,grid=None,planar=None,rays=(),held=(),least=None):
    """held: (net, layer, a, b) that must not get wider. least: {track: width that KiCad asks for and it does not have}."""
    space=Space(board,classes)
    for ray in rays:
        space.spoke(*ray)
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
            elif net_classes.member(cls,power) and cls in classes:
                target=k.FromMM(classes[cls]['track_width'])
            else:
                continue
            if target<=t.GetWidth():
                continue
            layer=t.GetLayer()
            fixed=[h[2:] for h in held if h[:2]==(t.GetNetname(),layer)]
            def allowed(a,b,x):
                return space.clear(t,layer,a,b,x) and not any(overlay(a,b,*h) for h in fixed)
            if mode=='width':
                width=target_width(t.GetWidth(),target,lambda w:allowed(*ends(t),w))
                runs=[(*ends(t),width)]
            else:
                runs=width_runs(*ends(t),t.GetWidth(),target,allowed)
                if len(runs)>1:
                    runs=split_junctions(runs,nodes[t.GetNetname(),layer])
                if sum(w<(least or {}).get(uid(t),0) for *_,w in runs)>1:
                    continue  # one error would become several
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
            if net_classes.member(t.GetNetClassName(),power) or n in taken:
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
        chosen=t.GetNetname() in power if isinstance(power,dict) else net_classes.member(t.GetNetClassName(),power)
        if chosen and not t.IsLocked():
            widths[str(k.ToMM(t.GetWidth()))]+=t.GetLength()
    turns=sum(teeth(path) for _,path,*_ in chains(b,set()))
    return dict(teeth=turns,tracks=len(tracks),vias=len(b.GetTracks())-len(tracks),
                length=round(sum(t.GetLength() for t in tracks)/1e6,2),
                short=sum(t.GetLength()<=150000 and not t.IsLocked() for t in tracks),
                power_mm={w:round(v/1e6,2) for w,v in widths.items()})


def drc(pcb,every=False):
    dst=pcb.parent/'check.json'
    args=['kicad-cli','pcb','drc','--refill-zones','--severity-all','--format','json','-o',dst]
    if every:
        args.append('--all-track-errors')
    if pcb.with_suffix('.kicad_sch').exists():
        args.append('--schematic-parity')
    try:
        drc_key.run([*args,pcb],stdout=subprocess.DEVNULL)
    except subprocess.CalledProcessError as exc:
        if exc.returncode>=0:
            raise
        print(f'KiCad DRC signal {-exc.returncode}, retrying once on a fresh copy',flush=True)
        retry=pcb.parent/'drc-retry'
        retry.mkdir()
        copied=snapshot(pcb,retry)
        dst=retry/'check.json'
        args[args.index('-o')+1]=dst
        drc_key.run([*args,copied],stdout=subprocess.DEVNULL)
    return drc_key.load(dst)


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


def probe_widths(current,out,classes,power,skip,fresh,key):
    """Try actual KiCad constraints where the conservative envelope was too wide. fresh counts the new findings of a report."""
    b=k.LoadBoard(str(current))
    eligible={uid(t):t for t in b.GetTracks() if t.GetClass()=='PCB_TRACK'
              and not t.IsLocked() and t.GetNetname() not in skip
              and net_classes.member(t.GetNetClassName(),power) and t.GetNetClassName() in classes}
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
            report=drc(pcb)
            remaining=fresh(report)
            new=[]
            for row in reversed(violations(report)):
                if remaining[key(row)]:
                    remaining[key(row)]-=1
                    new.insert(0,row)
            if +remaining:  # KiCad has cut a list, nobody knows which width is wrong.
                return accepted,blocked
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
            if t.IsLocked() or t.GetClass()!='PCB_TRACK' or not net_classes.member(cls,power) or cls not in classes:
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
            tuple(sorted(json.dumps(i,sort_keys=True) for i in drc_key.known(row))))


# What the box of an object on the mask is known to hold. For a table the program cannot even ask KiCad.
MEASURED=(k.PCB_SHAPE,k.PCB_TEXT,k.PCB_TEXTBOX,k.PCB_DIMENSION_BASE,k.ZONE,k.PAD)


def reach(item,layer,margin):
    """The layer and box of an opening with all copper that KiCad may find fault with."""
    box=item.GetBoundingBox()
    if isinstance(item,(k.PCB_SHAPE,k.PCB_TEXT,k.PCB_TEXTBOX)):
        shape=item.GetEffectiveShape().BBox()  # a text may be longer than its frame
        if shape.GetWidth()>0 and shape.GetHeight()>0:
            box.Merge(shape)
    if isinstance(item,k.PCB_SHAPE):
        margin+=max(0,item.GetSolderMaskExpansion())
    return layer,box.GetX()-margin,box.GetY()-margin,box.GetRight()+margin,box.GetBottom()+margin


def bad_masks(board,report):
    """The openings in the mask that KiCad has found fault with, of all if its list of them was full, as drc_key.Openings.

    In a full list the findings about openings are set aside, see drc_key.outside(). Objects may share an ID, so the next
    ones get a number behind it there. An ID that copper has as well, or that is empty, always gets one: no finding has such
    a name, and those with the bare ID stay.
    """
    result=drc_key.Openings()
    items=[*board.GetDrawings(),*board.Zones(),*board.GetPads(),
           *(g for fp in board.GetFootprints() for g in [*fp.GraphicalItems(),*fp.GetFields(),*fp.Zones()])]
    openings=[item for item in items if not item.IsOnCopperLayer() and (item.IsOnLayer(k.F_Mask) or item.IsOnLayer(k.B_Mask))]
    if 'solder_mask_bridge' in report.get('apart',()) and all(isinstance(item,MEASURED) for item in openings):
        result.whole=True
        taken={drc_key.EMPTY,*(uid(t) for t in board.GetTracks()),*(uid(i) for i in items if i.IsOnCopperLayer())}
        # An opening reaches copper from this distance on, and two that are nearer to each other become one.
        rules=board.GetDesignSettings()
        margin=50000+sum(max(0,v) for v in (rules.m_SolderMaskToCopperClearance,rules.m_SolderMaskMinWidth,rules.m_SolderMaskExpansion))
        for item in openings:
            for mask,layer in ((k.F_Mask,k.F_Cu),(k.B_Mask,k.B_Cu)):
                if item.IsOnLayer(mask):
                    name=uid(item)
                    result[result.free(name) if name in taken or name in result else name]=reach(item,layer,margin)
        return result
    bad={i['uuid'] for v in report['violations'] if v['type']=='solder_mask_bridge'
         for i in v['items']}
    for item in [*board.GetDrawings(),*(g for fp in board.GetFootprints() for g in fp.GraphicalItems())]:
        layer={k.F_Mask:k.F_Cu,k.B_Mask:k.B_Cu}.get(item.GetLayer())
        if layer is not None and uid(item) in bad:
            box=item.GetBoundingBox()
            name=uid(item)
            result[result.free(name) if name in result else name]=(layer,box.GetX(),box.GetY(),box.GetRight(),box.GetBottom())
    return result


def touches(t,box):
    """Whether a track reaches into this box. The box around a long diagonal reaches much farther."""
    rect=k.BOX2I(k.VECTOR2I(*box[:2]),k.VECTOR2I(box[2]-box[0],box[3]-box[1]))
    if t.GetClass()!='PCB_TRACK' or rect.Intersects(t.GetStart(),t.GetEnd()):
        return True
    x,y,r,d=box
    corners=((x,y),(r,y),(r,d),(x,d))
    track=(*ends(t),t.GetWidth()/2)
    return min(segment_gap(track,(a,b,0)) for a,b in zip(corners,corners[1:]+corners[:1]))<=0


def mask_copper(board,masks,via_margin=350000):
    # Take a conservative rectangle, including a halo for nearby zone clearances.
    # Extra halo guards tracks during smoothing. A via can only be
    # deleted, never moved. Preserve the full contact clearance.
    whole=getattr(masks,'whole',False)
    tracks=set()
    fills={}
    for layer in {row[0] for row in masks.values()}:
        rows={ref:row[1:] for ref,row in masks.items() if row[0]==layer}
        copper=[]
        for t in board.GetTracks():
            if t.IsOnLayer(layer):
                box=t.GetBoundingBox()
                copper.append((t,via_margin if t.GetClass()=='PCB_VIA' else 350000,box.GetX(),box.GetY(),box.GetRight(),box.GetBottom()))
        for x,y,r,d in rows.values():
            for t,m,a,b,c,e in copper:
                if a<=r+m and c>=x-m and b<=d+m and e>=y-m and uid(t) not in tracks:
                    if not whole or touches(t,(x-m,y-m,r+m,d+m)):
                        tracks.add(uid(t))
        clips={ref:contacts.rectangle(*row) for ref,row in rows.items()}
        for z in board.Zones():
            if z.IsOnLayer(layer) and not z.GetIsRuleArea():
                fill=k.SHAPE_POLY_SET(z.GetFilledPolysList(layer))
                if whole:  # many boxes: look only at the fill in them
                    near=k.SHAPE_POLY_SET()
                    for clip in clips.values():
                        near.Append(clip)
                    near.Simplify()
                    fill.BooleanIntersection(near)
                for ref,clip in clips.items():
                    shape=k.SHAPE_POLY_SET(fill)
                    shape.BooleanIntersection(clip)
                    name=ref,uid(z),z.GetNetname()
                    if name in fills:  # another zone with the same ID
                        shape.BooleanAdd(fills[name])
                    fills[name]=shape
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


def guarded_process(b,classes,skip,power,mode,protected,masks,grid,planar=None,rays=(),**options):
    held=[t for t in b.GetTracks() if uid(t) in protected and not t.IsLocked()]
    for t in held:
        t.SetLocked(True)
    try:
        process(b,classes,skip,power,mode,masks,grid,planar,rays,**options)
    finally:
        for t in held:
            t.SetLocked(False)


def past_width(t,tracks):
    """The width that this track had among the earlier tracks, 0 if there was none in its place."""
    return min((u.GetWidth() for u in tracks if u.GetClass()=='PCB_TRACK' and u.GetLayer()==t.GetLayer()
                and u.GetNetname()==t.GetNetname() and overlay(*ends(t),*ends(u))),default=0)


def stretch(t,shapes,before):
    """The parts of a widened track that came too close to these shapes. It was allowed there before by its old width."""
    a,b=ends(t)
    old=past_width(t,before.GetTracks())
    seg=lambda p,q:k.SEG(k.VECTOR2I(*p),k.VECTOR2I(*q))
    found=set()
    for s in shapes:
        low,high=0,20000000
        while high-low>1000:
            mid=(low+high)//2
            low,high=(low,mid) if s.Collide(seg(a,b),mid) else (mid,high)
        found.update(part for part in parts(t) if s.Collide(seg(*part),high+(t.GetWidth()-old)//2+1000))
    return found or {(a,b)}


def loosened(before,board,t,fresh):
    """(shape, tracks): widened tracks that may have left this track or via dangling at this shape of it.

    They touch the track, or they moved the pour off its end. A via also dangles when the pour leaves it on one layer only.
    """
    via=t.GetClass()=='PCB_VIA'
    layers=[l for l in board.GetEnabledLayers().CuStack() if t.IsOnLayer(l)] if via else [t.GetLayer()]
    result=[]
    for layer in layers:
        shape=t.GetEffectiveShape(layer)
        width=t.GetWidth(layer) if via else t.GetWidth()
        found=[] if via else [u for u in fresh if uid(u)!=uid(t) and u.GetLayer()==layer and u.GetNetname()==t.GetNetname()
                              and shape.Collide(u.GetEffectiveShape(layer),0)]
        def poured(b,at):
            return any(z.GetNetname()==t.GetNetname() and not z.GetIsRuleArea() and z.IsOnLayer(layer)
                       and z.GetFilledPolysList(layer).Collide(at,width//2) for z in b.Zones())
        others=[u for u in fresh if u.GetLayer()==layer and u.GetNetname()!=t.GetNetname()]
        for at in [t.GetPosition()] if via else [k.VECTOR2I(*p) for p in ends(t)]:
            if poured(before,at) and not poured(board,at):
                for reach in (300000,600000,1200000,2400000):
                    near=[u for u in others if u.GetEffectiveShape(layer).Collide(at,reach)]
                    if near:
                        found+=near
                        break
        result.append((shape,found))
    return result


def widened(before,board):
    """The tracks that have got wider."""
    old={(uid(t),t.GetWidth()) for t in before.GetTracks() if t.GetClass()!='PCB_VIA'}
    fresh=[t for t in board.GetTracks() if t.GetClass()=='PCB_TRACK' and (uid(t),t.GetWidth()) not in old]
    # A piece of a divided track has a new ID. Where it kept its width it is not the cause.
    nets={}
    for t in before.GetTracks():
        nets.setdefault(t.GetNetname(),[]).append(t)
    return [t for t in fresh if t.GetWidth()>past_width(t,nets.get(t.GetNetname(),()))]


def crowded(before,board,watch):
    """Where wider tracks leave too little of a wide gap (barriers.py): {(net, layer, a, b)}."""
    near,found=barriers.Near(board,watch),set()
    for t in widened(before,board):
        if near(t.GetNetname(),t.GetLayer(),*ends(t),t.GetWidth()):
            found.update((t.GetNetname(),t.GetLayer(),*part) for part in parts(t) if near(t.GetNetname(),t.GetLayer(),*part,t.GetWidth()))
    return found


def parts(t):
    """[(a, b)] of a quarter of a millimetre at most."""
    a,b=ends(t)
    n=max(1,math.ceil(math.dist(a,b)/250000))
    points=[(a[0]+(b[0]-a[0])*i//n,a[1]+(b[1]-a[1])*i//n) for i in range(n+1)]
    return list(zip(points,points[1:]))


def meets(piece,others):
    """Whether the piece of a pour touches one of these. SHAPE.Collide() alone takes minutes for two outlines of thousands of points."""
    near=[q for q in others if piece.BBox().Intersects(q.BBox())]
    for q in near:
        both=k.SHAPE_POLY_SET(piece)
        both.BooleanIntersection(q)
        if both.Area()>0:
            return True
    return any(piece.Collide(q,0) for q in near)


def blame(before,board,rows,held=()):
    """Where widened tracks caused new findings: {(net, layer, a, b)}. held: what this try already left alone.

    A finding about the pour names no track. Then it is the whole tracks around the new pieces of the pour.
    KiCad names the track or via that dangles, the cause is a wider track beside it.
    """
    fresh=widened(before,board)
    items=[*board.GetTracks(),*board.GetPads(),*board.GetDrawings(),*(g for f in board.GetFootprints() for g in f.GraphicalItems())]
    keepouts=[z for owner in (board,*board.GetFootprints()) for z in owner.Zones()
              if z.GetIsRuleArea() and z.GetDoNotAllowTracks()]
    def pieces(b,zone,layer,islands):
        z=next((z for z in b.Zones() if uid(z)==zone),None)
        parts=spokes.outlines(z,layer) if z and z.IsOnLayer(layer) else []
        return [p for n,(p,largest) in enumerate(parts) if (z.IsIsland(layer,n) if islands else not largest)]
    found,done=set(),set()
    for row in rows:
        ids={i['uuid'] for i in row['items']}
        named=[t for t in fresh if uid(t) in ids]
        places=set()
        for t in named:
            others=[i.GetEffectiveShape(t.GetLayer()) for i in items if uid(i) in ids-{uid(t)}]
            if row['type']=='items_not_allowed':  # KiCad names the track only
                own=t.GetEffectiveShape(t.GetLayer())
                others+=[z.Outline() for z in keepouts if z.IsOnLayer(t.GetLayer()) and z.Outline().Collide(own,0)]
            places.update((t.GetNetname(),t.GetLayer(),*part) for part in stretch(t,others,before))
        if row['type'] in ('track_dangling','via_dangling') and places<=set(held):
            for t in (t for t in board.GetTracks() if t.GetClass() in ('PCB_TRACK','PCB_VIA') and uid(t) in ids):
                for shape,causes in loosened(before,board,t,fresh):
                    parts={(u.GetNetname(),u.GetLayer(),*part) for u in causes for part in stretch(u,[shape],before)}
                    places|=parts if parts-set(held) else {(u.GetNetname(),u.GetLayer(),*ends(u)) for u in causes}
        found|=places
        for z in [] if named else [z for z in board.Zones() if uid(z) in ids]:
            key=(spokes.same(z),row['type']=='isolated_copper')
            if key in done:
                continue  # KiCad reports every piece of a pour on its own. The answer is for the whole pour.
            done.add(key)
            reach=(z.GetLocalClearance() or 0)+z.GetMinThickness()+100000
            for layer in z.GetLayerSet().CuStack():
                now,earlier=(pieces(b,uid(z),layer,row['type']=='isolated_copper') for b in (board,before))
                for p in [p for p in now if not meets(p,earlier)] or now:
                    found.update((t.GetNetname(),layer,*ends(t)) for t in fresh
                                 if t.GetLayer()==layer and p.Collide(t.GetEffectiveShape(layer),reach))
    return found


def pad_names(hurt):
    return sorted({f'{p.GetParentFootprint().GetReference()}.{p.GetNumber()}' for p,_ in hurt})


def shield(obstacles,pad,layer):
    box=pad.GetBoundingBox()
    obstacles[uid(pad),layer]=(layer,box.GetX(),box.GetY(),box.GetRight(),box.GetBottom())


def avoid(board,current,hurt,skip,obstacles,protected,why=None):
    """Choose what the next try must leave alone, so that these pads keep their spokes. False if nothing is left.

    why gets {net: names of the pads} of the nets given up, and net classes then count for the clearance.
    """
    before=k.LoadBoard(str(current))
    kept={(uid(t),t.GetWidth()) for t in before.GetTracks() if t.GetClass()!='PCB_VIA'}
    fresh=[t for t in board.GetTracks() if t.GetClass()!='PCB_VIA' and (uid(t),t.GetWidth()) not in kept]
    known,shields=len(skip),len(obstacles)
    for pad,layer in hurt:
        own=pad.GetNetname()
        nets=spoke_guard.near(board,pad,layer,fresh,why is not None)
        if nets-skip-{own} and (own not in nets or (uid(pad),layer) in obstacles):
            if why is not None:
                for net in nets-skip-{own}:
                    why[net].update(pad_names([(pad,layer)]))
            skip.update(nets-{own})
        else:
            shield(obstacles,pad,layer)  # its own track has moved
    if len(obstacles)>shields:
        protected.update(mask_copper(before,obstacles)[0])
    return len(obstacles)>shields or len(skip)>known


def spare(board,hurt,obstacles):
    """Keep room for the spokes of these pads only, their neighbours may widen elsewhere. Returns the new obstacles, none if that was tried."""
    known=set(obstacles)
    for pad,layer in hurt:
        if (uid(pad),layer) not in obstacles:
            box=pad.GetBoundingBox()
            for z in spokes.zones(board,pad,layer):
                box.Merge(spokes.window(pad,z,layer).BBox())
            obstacles[uid(pad),layer]=(layer,box.GetX(),box.GetY(),box.GetRight(),box.GetBottom())
    return obstacles.keys()-known


def necks(gone,pockets,rest):
    """The parts of the copper that is gone that joined each of these pockets with another piece of the rest, the narrowest way first."""
    found=[]
    for pocket in pockets:
        for reach in (100000,200000,400000,800000,1600000):
            near=k.SHAPE_POLY_SET(pocket)
            near.Inflate(reach,k.CORNER_STRATEGY_ROUND_ALL_CORNERS,5000)
            frame,others=k.SHAPE_POLY_SET(near),k.SHAPE_POLY_SET(rest)
            near.BooleanIntersection(gone)
            frame.Inflate(reach,k.CORNER_STRATEGY_ROUND_ALL_CORNERS,5000)
            others.BooleanSubtract(pocket)
            others.BooleanIntersection(frame)  # a ground plane is large
            others.Inflate(reach,k.CORNER_STRATEGY_ROUND_ALL_CORNERS,5000)
            near.BooleanIntersection(others)
            if near.Area():
                found.append(near)
                break
    return found


def dropped(gone,reach,layer):
    """Pieces of the pour that no track covers: KiCad has removed them, because they reached nothing any more. reach is [(track, nm around it)]."""
    bare,covered=k.SHAPE_POLY_SET(gone),k.SHAPE_POLY_SET()
    for t,far in reach:
        t.TransformShapeToPolygon(covered,layer,int(far),2000,k.ERROR_INSIDE)
    bare.BooleanSubtract(covered)
    return [p for p in spokes.islands(bare) if p.Area()>1e12]


def closers(before,board,hurt,held,steps=3,why=None):
    """{(net, layer, a, b)}: the parts of widened tracks to leave alone, so that the pour reaches these pads again. Empty if held has them all.

    The pour may be closed far from the pad, where it goes through between two tracks. These necks come first, then what stands at the pad
    itself, then everything around the pad and around the pockets behind it. steps tells how many of the three to try.
    why gets {net: names of the pads} of the parts returned.
    """
    wider,tries=widened(before,board),(defaultdict(set),defaultdict(set),defaultdict(set))  # {part: names of pads}
    same=lambda z:(z.GetNetname(),spokes.key(z))  # old boards have zones with equal IDs or with new ones at every load
    for pad,layer in hurt:
        earlier={same(z):z for z in before.Zones() if z.IsOnLayer(layer)}
        fresh=[t for t in wider if t.GetLayer()==layer]
        for z in spokes.zones(board,pad,layer):
            around=spokes.window(pad,z,layer)
            rest=k.SHAPE_POLY_SET(z.GetFilledPolysList(layer))
            gone=k.SHAPE_POLY_SET(earlier[same(z)].GetFilledPolysList(layer))
            gone.BooleanSubtract(rest)
            gone.Deflate(5000,k.CORNER_STRATEGY_CHAMFER_ALL_CORNERS,2000)
            rest.BooleanSubtract(spokes.shape(pad,layer,spokes.relief(pad,z,layer)[1]*.44))
            pockets=[p for p in sorted(spokes.islands(rest),key=lambda p:p.Area())[:-1] if p.Collide(around,0)]
            gaps=[(t,spoke_guard.gap(z,t,layer)) for t in fresh]
            for piece in dropped(gone,[(t,gap+z.GetMinThickness()) for t,gap in gaps],layer):
                rest.BooleanAdd(piece)
            here=k.SHAPE_POLY_SET(gone)
            here.BooleanIntersection(around)
            for found,lost,more in zip(tries,(necks(gone,pockets,rest),[here],[around,*pockets]),(0,0,z.GetMinThickness())):
                for t,gap in gaps:
                    far=gap+100000+more
                    near=[s for s in lost if s.Collide(t.GetEffectiveShape(layer),far)]
                    for part in parts(t) if near else ():
                        if any(s.Collide(k.SEG(*(k.VECTOR2I(*p) for p in part)),t.GetWidth()//2+far) for s in near):
                            found[t.GetNetname(),layer,*part].update(pad_names([(pad,layer)]))
    for found in tries[:steps]:
        if places:=found.keys()-held:
            if why is not None:
                for place in places:
                    why[place[0]].update(found[place])
            return places
    return set()


def crowded_out(board,rooms,power):
    """{net: names of pads}: the nets of power that are too narrow and that the room kept for these pads stops. rooms is {obstacle: names}."""
    found=defaultdict(set)
    for (layer,x,y,right,bottom),names in rooms.items():
        box=k.SHAPE_RECT(x-350000,y-350000,right-x+700000,bottom-y+700000)  # as in process()
        for t in board.GetTracks():
            wide=k.FromMM(power.get(t.GetNetname(),0))
            if t.GetClass()=='PCB_TRACK' and t.GetLayer()==layer and t.GetWidth()<wide and box.Collide(
                    k.SEG(t.GetStart(),t.GetEnd()),wide//2+t.GetOwnClearance(layer)):
                found[t.GetNetname()].update(names)
    return found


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
    only.add_argument('--class-widths',action='store_true',help='Widen every net to its net class, or to power_widths of the profile')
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
    args.width_only|=args.class_widths
    folder=out/'before'
    folder.mkdir()
    src=snapshot(args.board.resolve(),folder)
    if args.grid2 and read(args.grid2).get('wide_gaps') is False:
        barriers.remember({},src)
    b=k.LoadBoard(str(src))
    project=src.with_suffix('.kicad_pro')
    classes=net_classes.table(b,project)
    if b.GetCopperLayerCount()!=2 and not net_classes.written(project):
        raise ValueError('KiCad net classes required for power optimization')
    if args.class_widths:
        import class_widths
        power=class_widths.targets(b,cfg.get('power_widths',{}))
        if not power:
            (out/'summary.json').write_text('{}')
            print('All tracks have the width of their net class',flush=True)
            return
        cfg['power_widths']=power
    if args.width_only:
        missing=power.keys()-{t.GetNetname() for t in b.GetTracks() if t.GetClass()!='PCB_VIA'}
        if missing:
            raise ValueError(f'No tracks for {sorted(missing)}')
    verify(b,frozen)
    locks=locked_signature(b)
    initial=view(b,cfg)
    progress('baseline')
    base=drc(src,args.class_widths)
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
    # Wider tracks move no part: what the audit already found in the placement does not stop them.
    settled=set(initial['issues']) if args.class_widths else set()
    if not allow_input(base,set(initial['issues'])-settled,layers):
        raise ValueError('Resolve DRC, profile and connectivity issues before optimization')
    grid=None
    if layers==2 and args.grid2:
        from grid2 import settings
        rules=read(args.grid2)
        from board_rules import resolve
        from class_widths import on_board
        grid=on_board(b,rules,settings(rules))
        grid = {**grid, **resolve(b, grid, 2)}
    masks=bad_masks(b,base) if layers==2 or args.width_only else drc_key.Openings()
    if layers==2 or args.width_only:
        masks.join(contacts.stored(b))
    if grid and grid['contact_refs']:
        if 'origin' not in grid:
            grid['origin']=[math.floor(v*20)/20 for v in Outline(b).require().bounds[:2]]
        masks.join(contacts.windows(b,grid['contact_refs']))
    if masks:
        k.ZONE_FILLER(b).Fill(b.Zones())
    if grid and grid['contact_refs']:
        contacts.audit(b,grid,out/'contacts-before.json')
    via_margin=350000
    if grid and grid['contact_refs'] and not args.width_only and not bad_masks(b,base):
        via_margin=max(contacts.MARGIN,k.FromMM(grid['gap_mm']))
    mask_tracks,fills=mask_copper(b,masks,via_margin)
    # A track that is too narrow for a rule of the project is what widening is for.
    least={i['uuid']:class_widths.too_narrow(v) for v in violations(base) for i in v['items']
           if class_widths.too_narrow(v)} if args.class_widths else {}
    protected=protected_items(dict(base,violations=[v for v in base['violations'] if not least or not class_widths.too_narrow(v)])
                              )|mask_tracks if layers==2 or args.width_only else set()
    if args.width_only:
        protected.update(uid(t) for t in b.GetTracks()
                         if t.GetNetname() not in power or t.GetClass()!='PCB_TRACK')
    protected.update(uid(t) for t in b.GetTracks() if t.GetNetname() in reserved)
    # New tracks have no opening in the mask, so one with it stays. A wider one takes its opening along, up to the others.
    if masks.whole or layers==2 and not args.class_widths and not args.width_only:
        protected.update(uid(t) for t in b.GetTracks() if t.GetClass()!='PCB_VIA' and t.HasSolderMask())
    fixed={uid(t):(t.GetNetname(),geometry(b,t)) for t in b.GetTracks() if uid(t) in protected}
    def check_fixed(board):
        actual={uid(t):(t.GetNetname(),geometry(board,t)) for t in board.GetTracks() if uid(t) in fixed}
        if actual!=fixed:
            raise ValueError('Copper involved in baseline violations changed')
    def key(v):
        if least and class_widths.too_narrow(v):
            return v['type'],v['severity'],'too narrow'  # The text and the item name the present width and length.
        if layers==2 or args.width_only:
            return check_key(v,masks)
        return (v['type'],v['severity'],tuple(sorted(i['uuid'] for i in v['items'])))
    def fresh(report,compare=drc_key.extra):
        # KiCad measures the gap between a text and a pad anew in every run. No track can cause that or any other of these.
        pair=[dict(r,violations=[v for v in r['violations'] if v['type'] not in drc_key.FIXED]) for r in (report,base)]
        # Widening removes the tracks that are too narrow for a rule, so a full list of them hides nothing.
        if least and any(map(class_widths.narrow_list,pair)):
            pair=map(class_widths.without_narrow,pair)
        known=dict(guarded=masks) if compare is drc_key.extra else {}
        return compare(*pair,lambda r:Counter(map(key,violations(r))),**known)
    guard=spoke_guard.Guard(src,b)
    watch=barriers.trusted(src)
    stats={'before':metrics(b,power),'via_limit':cfg.get('via_limit')}
    current=src
    obstacles=dict(masks)
    modes=('straight','vias','bends','terminals','smooth') if layers==2 else (
        'straight','vias','finish','bends','terminals','smooth','width','necks','precise')
    if args.width_only:
        modes=('width','necks')
    if args.vias_only:
        modes=('vias',)
    rooms={}  # {obstacle of spare(): names of the pad}
    spared=defaultdict(set)  # {net: names of the pads that hold it narrow}
    for mode in modes:
        progress(mode)
        skip=set(frozen['copper']) | reserved
        held,emptied=set(),set()
        planar=None
        if mode=='vias':
            from decouple import supply
            skip.update(z.GetNetname() for z in b.Zones())
            skip.update(cfg.get('power_widths',{}))
            for t in b.GetTracks():
                name=t.GetNetname()
                leaf=name.upper().split('/')[-1]
                if (leaf.startswith('+') or supply(leaf) or leaf in ('GND','VSS','VBUS','VOUT')
                        or net_classes.member(t.GetNetClassName(),power)):
                    skip.add(name)
            if layers in (2,4):
                from via_search import Planar
                planar=Planar(out/'planar')
            protected=protected|protected_items(base)
            before_vias={uid(t):t.GetNetname() for t in b.GetTracks() if t.GetClass()=='PCB_VIA'}
        if mode=='precise':
            widths,blocked=probe_widths(current,out,classes,power,skip,fresh,key)
        for attempt in range(9 if args.class_widths else 5):
            # A cut spoke is found without the long DRC, so these repeats do not count as attempts.
            for n in range(20 if args.class_widths else 10):
                b=k.LoadBoard(str(current))
                if mode=='precise':
                    for t in b.GetTracks():
                        if uid(t) in widths and t.GetNetname() not in skip:
                            t.SetWidth(widths[uid(t)])
                else:
                    guarded_process(b,classes,skip,power,mode,protected,obstacles,grid,planar,guard.rays,held=held,least=least)
                idle=mode=='vias' and sum(t.GetClass()=='PCB_VIA' for t in b.GetTracks())>=len(before_vias)
                if idle:
                    break
                k.ZONE_FILLER(b).Fill(b.Zones())
                if watch and args.width_only and n<5:
                    close=crowded(k.LoadBoard(str(current)),b,watch)-held
                    held|=close
                elif watch and not args.width_only and n<9:
                    close=set(barriers.intruders(current,b).values())-skip
                    skip|=close
                else:
                    close=()
                if close:
                    continue
                hurt=guard.worse(b)
                if hurt and args.class_widths:
                    ahead=k.LoadBoard(str(current))
                    # Room at the pad comes first. Where it has not helped the pour is closed elsewhere, and the pad gives the room back.
                    again=[(pad,layer) for pad,layer in hurt if (uid(pad),layer) in emptied-obstacles.keys()]
                    places=closers(ahead,b,again,held,1,spared) if again and n<15 else ()
                    if not places and n<10 and (new:=spare(b,hurt,obstacles)):
                        rooms.update(((uid(pad),layer),pad_names([(pad,layer)])) for pad,layer in hurt if (uid(pad),layer) in new)
                        continue
                    places=places or n<15 and closers(ahead,b,hurt,held,1,spared)
                    if places and n<9:  # spare() can still return the room to a pad that does need it
                        for room in {(uid(pad),layer) for pad,layer in hurt}&rooms.keys()&obstacles.keys()-emptied:
                            del obstacles[room]
                            emptied.add(room)
                    if places:=places or n<15 and closers(ahead,b,hurt,held,why=spared):
                        held|=places
                        continue
                if not hurt or not avoid(b,current,hurt,skip,obstacles,protected,spared if args.class_widths else None):
                    break
            if idle:
                break
            if hurt:
                print(mode,'rejected: thermal spokes lost at',pad_names(hurt),flush=True)
                break
            pcb=copy_project(current,out/f'{mode}-{attempt}')
            k.SaveBoard(str(pcb),b,True)
            b=k.LoadBoard(str(pcb))
            verify(b,frozen)
            verify_locks(b,locks)
            check_fixed(b)
            after=view(b,cfg)
            if changed(initial,after,'parts','pad_shapes','contours'):
                raise ValueError('Board geometry changed')
            report=drc(pcb,args.class_widths)
            bad=fresh(report)
            if masks:
                tracks_now,fills_now=mask_copper(b,masks,via_margin)
                if tracks_now!=mask_tracks or not same_fills(fills,fills_now):
                    print(mode,'rejected: mask area changed',flush=True)
                    break
            shrunk={net for row in barriers.worse(initial,after) for net in row['nets']}|set(barriers.intruders(current,b).values())
            if not bad and not set(after['issues'])-settled and not shrunk:
                current=pcb
                guard.accept()
                break
            rows=[v for v in violations(report) if key(v) in bad]
            ids={item['uuid'] for v in rows for item in v['items']}
            if layers==2:
                thermal={i['uuid'] for v in rows if v['type']=='starved_thermal' for i in v['items']}
                old_count=len(obstacles)
                for f in b.GetFootprints():
                    for pad in f.Pads():
                        if uid(pad) in thermal:
                            for l in (k.F_Cu,k.B_Cu):
                                if pad.IsOnLayer(l):
                                    shield(obstacles,pad,l)
                if len(obstacles)>old_count:
                    prior=k.LoadBoard(str(current))
                    protected.update(mask_copper(prior,obstacles)[0])
                    continue
            rejected={t.GetNetname() for t in b.GetTracks() if uid(t) in ids}
            rejected.update(p.GetNetname() for f in b.GetFootprints() for p in f.Pads() if uid(p) in ids)
            rejected.update(shrunk)
            print(mode,'rejected',len(bad),sorted(rejected),*sorted({v['type'] for v in rows}),flush=True)
            if args.class_widths:
                # Leave out the tracks first. A net loses its width only when that does not help.
                limits={}
                for v in rows:
                    for i in v['items'] if class_widths.too_wide(v) else []:
                        for t in b.GetTracks():
                            if uid(t)==i['uuid']:
                                limits[t.GetNetname()]=min(limits.get(t.GetNetname(),math.inf),class_widths.too_wide(v)/1e6)
                lower={net:mm for net,mm in limits.items() if mm<power.get(net,0)}
                if lower:  # A rule of the project allows less than the class.
                    power.update(lower)
                    for net in lower:
                        spared.pop(net,None)
                    continue
                places=blame(k.LoadBoard(str(current)),b,rows,held)
                if attempt<4 and places-held:
                    held|=places
                    continue
                rejected.update(net for net,*_ in places)
            if not rejected-skip:
                break
            skip.update(rejected)
            for net in rejected:
                spared.pop(net,None)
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
    if spared or rooms:
        last=k.LoadBoard(str(current))
        wider={t.GetNetname() for t in widened(k.LoadBoard(str(src)),last)}
        for net,names in crowded_out(last,{obstacles[room]:names for room,names in rooms.items() if room in obstacles},power).items():
            spared[net].update(names)
        for net in sorted((spared.keys()&power.keys())-wider):
            print(f"{net} keeps its width, else the pour would lose {', '.join(sorted(spared[net]))}",flush=True)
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
    final=drc_key.load(out/'report/drc.json')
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
    if fresh(final,drc_key.extra if current!=src else drc_key.new) or final['unconnected_items']:
        raise ValueError('Final audit found new violations')
    if result.returncode:
        raise SystemExit(result.returncode)


if __name__=='__main__':
    main()
