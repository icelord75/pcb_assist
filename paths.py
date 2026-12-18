"""Copper path estimates, excluding pours. Missing path is unknown, not a DRC verdict."""
import heapq
import math
from collections import defaultdict
import pcbnew as k


def graph(board, net):
    adj = defaultdict(list)
    points = {}
    def node(layer, p):
        key = layer,p.x,p.y
        points[key] = p
        return key
    def link(a,b,length,via=0):
        adj[a].append((b,length,via))
        adj[b].append((a,length,via))
    lines = []
    vias = []
    for t in board.GetTracks():
        if t.GetNetCode()!=net:
            continue
        if t.GetClass()=='PCB_VIA':
            vias.append(t)
            continue
        endpoints=node(t.GetLayer(),t.GetStart()),node(t.GetLayer(),t.GetEnd())
        if t.GetClass()=='PCB_ARC':
            link(*endpoints,t.GetLength()/1e6)
        else:
            lines.append(endpoints)
    layers=list(k.LSET.AllCuMask(board.GetCopperLayerCount()).Seq())
    for via in vias:
        for layer in layers:
            if via.IsOnLayer(layer):
                node(layer,via.GetPosition())
    # T junctions frequently end on the middle of a continuous segment.
    for a,b in lines:
        layer,x,y=a
        dx,dy=b[1]-x,b[2]-y
        if dx==dy==0:
            continue
        branch=[(0,a),(dx*dx+dy*dy,b)]
        for key in points:
            if key[0]!=layer:
                continue
            u,v=key[1]-x,key[2]-y
            proj=u*dx+v*dy
            if 0 < proj < dx*dx+dy*dy and u*dy==v*dx:
                branch.append((proj,key))
        branch.sort()
        for (_,p),(_,q) in zip(branch,branch[1:]):
            link(p,q,math.dist(p[1:],q[1:])/1e6)
    for v in vias:
        pos=v.GetPosition()
        keys=[key for key in points if key[1:]==(pos.x,pos.y) and v.IsOnLayer(key[0])]
        for i,a in enumerate(keys):
            for b in keys[i+1:]:
                link(a,b,0,1)
    return points,adj


def path_between(board, src, dst, cache=None, trace=None):
    net=src.GetNetCode()
    if not net or net!=dst.GetNetCode():
        return None
    if cache is None:
        cache={}
    if net not in cache:
        cache[net]=graph(board,net)
    points,adj=cache[net]
    # Terminal edges belong only to this query, never to the cached graph.
    ends=defaultdict(list)
    for terminal,pad in [((-1,0,0),src),((-2,0,0),dst)]:
        for key,p in points.items():
            if pad.IsOnLayer(key[0]) and pad.HitTest(p):
                weight=math.dist(k.ToMM(pad.GetPosition()),k.ToMM(p))
                ends[terminal].append((key,weight,0))
                ends[key].append((terminal,weight,0))
    queue=[(0,0,(-1,0,0),None)]
    seen={}
    while queue:
        dist,count,key,previous=heapq.heappop(queue)
        if key in seen:
            continue
        if key==(-2,0,0):
            if trace is not None:
                chain=[]
                while previous[0]>=0:
                    layer,x,y=previous
                    chain.append([board.GetLayerName(layer),x/1e6,y/1e6])
                    previous=seen[previous]
                trace.extend(reversed(chain))
            return [round(dist,3),count]
        seen[key]=previous
        for target,weight,via in adj.get(key,[])+ends.get(key,[]):
            if target not in seen:
                heapq.heappush(queue,(dist+weight,count+via,target,key))
    return None
