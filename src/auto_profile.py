"""Propose an ordered placement profile for parked SMDs on a bare board."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path

import numpy as np
from board_outline import Outline, protected
from place import box, k, position, xy


def propose(board, step=.5, gap=.65):
    """Read a loaded working copy, restoring parked footprints on exit."""
    if not (.1 <= step <= 2 and .1 <= gap <= 5):
        raise ValueError('Check placement pitch and spacing')
    if len(board.GetTracks()) or any(z.GetIsRuleArea() for z in board.Zones()):
        raise ValueError('Requires an unrouted project without rule areas')
    outline = Outline(board).require()
    x0,y0,x1,y1 = outline.bounds
    if (x1-x0)*(y1-y0)/step**2 > 1000000:
        raise ValueError('Increase placement pitch')
    pinned = protected(board, {}, outline)
    fps = {f.GetReference(): f for f in board.GetFootprints()}
    if len(fps) != len(list(board.GetFootprints())):
        raise ValueError('Duplicate references')
    pending = set(fps)-pinned
    for ref in pending:
        fp = fps[ref]
        if ref.startswith(("J", "SW", "USB")):
            raise ValueError(f"Position ports and switches first: {ref}")
        if not list(fp.Pads()) or any(p.GetDrillSize().x for p in fp.Pads()):
            raise ValueError(f'Place through-hole and mechanical parts first: {ref}')
    for ref in pinned:
        if not outline.preplaced(fps[ref]):
            raise ValueError(f'Locked outside board: {ref}')
    if not pending:
        raise ValueError('No parked SMDs')
    original = {r:(fps[r].GetPosition(),fps[r].GetOrientation()) for r in pending}
    try:
        return _generate(fps, pending, outline, step, gap)
    finally:
        for ref,(pt,angle) in original.items():
            fps[ref].SetOrientation(angle)
            fps[ref].SetPosition(pt)


def _generate(fps, pending, outline, step, gap):
    # A pair must be unambiguous when reloaded by the standard placer.
    pins = {}
    degree = Counter()
    for ref, fp in fps.items():
        counts = Counter(p.GetNumber() for p in fp.Pads())
        pins[ref] = {p.GetNumber():p for p in fp.Pads()
                     if p.GetNetname() and p.GetNumber() and counts[p.GetNumber()]==1}
        degree.update(p.GetNetname() for p in fp.Pads() if p.GetNetname())
    anchors = defaultdict(list)
    obstacles = []

    def register(ref):
        obstacles.append(box(fps[ref]))
        for n,p in sorted(pins[ref].items()):
            anchors[p.GetNetname()].append((ref,n,*xy(p)))

    for ref in sorted(set(fps)-pending):
        register(ref)
    l,t,r,b = outline.bounds
    X = np.arange(math.ceil(l/step), math.floor(r/step)+1)*step
    Y = np.arange(math.ceil(t/step), math.floor(b/step)+1)*step
    rules = {}
    while pending:
        candidates = []
        for ref in sorted(pending):
            links = [(n,p.GetNetname()) for n,p in pins[ref].items() if anchors.get(p.GetNetname())]
            if links:
                score = sum(1/degree[net] for _,net in links)
                candidates.append((-len(pins[ref]),-score,ref,links))
        if not candidates:
            raise ValueError('No placed net anchor for '+', '.join(sorted(pending)))
        _,_,ref,links = min(candidates)
        fp = fps[ref]
        best = None
        for angle in range(0,360,90):
            position(fp,0,0,angle)
            a,c,d,e = box(fp)
            # Reserve a fan-out channel around high pin count parts.
            margin = max(gap,1.4) if len(pins[ref]) >= 8 else gap
            free = np.outer((Y+c>=t+margin)&(Y+e<=b-margin),
                            (X+a>=l+margin)&(X+d<=r-margin))
            for u,v,w,h in obstacles:
                ix = np.searchsorted(X,[u-d-margin,w-a+margin])
                iy = np.searchsorted(Y,[v-e-margin,h-c+margin])
                free[iy[0]:iy[1],ix[0]:ix[1]] = False
            rows,cols = np.nonzero(free)
            xs,ys = X[cols],Y[rows]
            cost = np.hypot(xs-(l+r)/2,ys-(t+b)/2)*(.8 if not rules else .025)
            for n,net in links:
                dx,dy = xy(pins[ref][n])
                # Limit large plane fan-outs. Prefer active devices over chains of bypass caps.
                dist = np.full(xs.shape,np.inf)
                for target,num,tx,ty in anchors[net][:12]:
                    penalty = 2 if len(pins[target]) <= 2 else 0
                    np.minimum(dist, np.hypot(xs+dx-tx,ys+dy-ty)+penalty, out=dist)
                cost += dist/degree[net]
            while cost.size:
                i = cost.argmin()
                if not np.isfinite(cost[i]) or best and cost[i]>=best[0]:
                    break
                x,y = float(xs[i]),float(ys[i])
                rect = [x+a,y+c,x+d,y+e]
                if outline.fits(rect,margin):
                    best = (cost[i],x,y,angle,rect)
                    break
                cost[i] = np.inf
        if not best:
            raise ValueError('No free area for '+ref)
        _,x,y,angle,rect = best
        position(fp,x,y,angle)
        options = [(degree[net],math.dist(xy(pins[ref][n]),(tx,ty)),n,target,num)
                   for n,net in links for target,num,tx,ty in anchors[net]]
        _,distance,n,target,num = min(options)
        rules[ref] = dict(pair=[n,target,num], side='B' if fp.IsFlipped() else 'F',
                          area=[v+pad for v,pad in zip(rect,(-.01,-.01,.01,.01))],
                          angles=[angle],max_mm=round(distance+.02,4))
        register(ref)
        pending.remove(ref)
    return dict(step=step,gap=gap,place=rules)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board',type=Path)
    parser.add_argument('output',type=Path)
    parser.add_argument('--step',type=float,default=.5)
    parser.add_argument('--gap',type=float,default=.65)
    args=parser.parse_args()
    cfg=propose(k.LoadBoard(str(args.board.resolve())),args.step,args.gap)
    with args.output.open('x') as stream:
        json.dump(cfg,stream,indent=2)
