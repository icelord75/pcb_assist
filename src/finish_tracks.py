"""Protect existing landings and supply nets during local path simplification."""
import math

import pcbnew as k
import net_classes
from decouple import supply
from optimize import Space, ends, uid
from straighten import patches, apply


def distance(q,a,c):
    dx,dy=c[0]-a[0],c[1]-a[1]
    t=max(0,min(1,((q[0]-a[0])*dx+(q[1]-a[1])*dy)/max(1,dx**2+dy**2)))
    return math.hypot(q[0]-a[0]-dx*t,q[1]-a[1]-dy*t)


def simplify(board,job,avoid,away=()):
    """away: nets that would come too close to another circuit, see barriers.py."""
    skip=set(job.skip)|set(away)
    skip.update(z.GetNetname() for z in board.Zones())
    pads={}
    for pad in board.GetPads():
        pads.setdefault(pad.GetNetname(),[]).append((tuple(pad.GetPosition()),tuple(pad.GetSize())))
    tracks={}
    for t in board.GetTracks():
        name=t.GetNetname()
        leaf=name.upper().split('/')[-1]
        if (net_classes.member(t.GetNetClassName(),{'Power'}) or leaf.startswith('+') or supply(leaf)
                or leaf in ('GND','VCC','VSS','VOUT','VBUS')):
            skip.add(name)
        if t.GetClass()=='PCB_TRACK':
            tracks[uid(t)]=ends(t)
    space=Space(board,{})
    cfg=job.cfg
    space.floor=k.FromMM(max(v for key,v in cfg.items() if key.endswith('gap_mm')))
    space.edge_floor=k.FromMM(cfg['edge_mm'])
    space.gap=max(space.gap,space.floor,space.edge_floor)
    changes=[]
    for plan in patches(board,space,job.held,skip,None,None):
        old=[tracks[i] for i in plan['remove']]
        if any(distance(pt,*pair)<2500000 for pt in avoid for pair in old+plan['add']):
            continue
        r=plan['width']/2
        if any(min(distance(q,*pair) for pair in old)<=max(size)/2+r and
               min(distance(q,*pair) for pair in plan['add'])>min(size)/2-r
               for q,size in pads.get(plan['net'],[])):
            continue
        changes.append(plan)
    if changes:
        apply(board,changes)
        return dict(paths=len(changes))
