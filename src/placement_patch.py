"""Restore the connections of moving plated pads inside a bounded outer-layer window."""
from collections import defaultdict
import math
import os
import subprocess

import pcbnew as k
import area
from board_outline import Outline
from board_rules import emit_drill
from grid import net_token
import grid2
import sides
from optimize import ends,uid
from place import box,envelope,overlap,position

TICK=50000
SIDES={k.F_Cu:0,k.B_Cu:2}


def terminal(pt,layer,width):
    x,y=(round(v/TICK) for v in pt)
    if math.dist(pt,(x*TICK,y*TICK))>=width/2:
        raise ValueError('No grid point inside terminal')
    return x,y,layer


def shift(board,plan,margin,retry=False):
    old=defaultdict(list)
    rects=[]
    for ref,move in plan['moves'].items():
        f=board.FindFootprintByReference(ref)
        rects.append(envelope(f))
        for p in f.Pads():
            if p.GetNetname():
                old[p.GetNetname()].append((tuple(p.GetPosition()),p))
        if f.IsLocked() and not move['unlock']:
            raise ValueError('Locked')
        f.SetLocked(False)
        position(f,*move['target'])
        rects.append(envelope(f))
    outline=Outline(board).require()
    x,y,u,v=outline.bounds
    l,t,r,b=[fn(axis) for fn,axis in zip((min,min,max,max),zip(*rects))]
    for pad in ([margin,margin*.75,margin*.5] if retry else [margin]):
        selection=[max(x,l-pad),max(y,t-pad),min(u,r+pad),min(v,b+pad)]
        if not outline.rectangle and not outline.fits(selection,0):
            reason='Window intersects a cutout or the outline'
        elif (selection[2]-selection[0])*(selection[3]-selection[1])>9000:
            reason='Local window too large'
        else:
            break
    else:
        raise ValueError(reason)
    return old,selection


def extend_ports(board,ports,widths,rect):
    """Move dangling terminals past old pad stubs up to a retained junction."""
    by_net=defaultdict(list)
    for t in board.GetTracks():
        if t.GetNetname() in ports:
            by_net[t.GetNetname()].append(t)
    pads=defaultdict(list)
    for p in board.GetPads():
        if p.GetNetname() in ports:
            pads[p.GetNetname()].append(p)
    removed=set()
    for name,points in ports.items():
        for initial in sorted(points.copy()):
            x,y,z=initial
            if z==3 or initial not in points:
                continue
            layer=k.F_Cu if z==0 else k.B_Cu
            for _ in range(3):
                pt=k.VECTOR2I(x*TICK,y*TICK)
                if any(p.IsOnLayer(layer) and p.HitTest(pt) for p in pads[name]):
                    break
                hits=[t for t in by_net[name] if t.IsOnLayer(layer) and t.HitTest(pt)]
                if len(hits)!=1:
                    break
                t=hits[0]
                if t.GetClass()!='PCB_TRACK' or t.IsLocked() or not area.inside(t,rect):
                    break
                a,b=sorted(ends(t),key=lambda q:math.dist(q,tuple(pt)))
                if math.dist(a,tuple(pt))>TICK or math.dist(a,b)>4000000:
                    break
                # Never drop a branch landing on the middle of the stub.
                if any(t.HitTest(k.VECTOR2I(*q)) and q!=b
                       for u in by_net[name] if u!=t and u.IsOnLayer(layer) for q in ends(u)):
                    break
                if any(p.IsOnLayer(layer) and distance(tuple(p.GetPosition()),a,b)
                       <=(math.hypot(*p.GetSize())+t.GetWidth())/2 for p in pads[name]):
                    break
                rest=[u for u in by_net[name] if u!=t and u.IsOnLayer(layer)
                      and b in ends(u)]
                if not rest:
                    break
                end=terminal(b,z,min(t.GetWidth(),min(u.GetWidth(layer) if u.GetClass()=='PCB_VIA'
                                                       else u.GetWidth() for u in rest)))
                if end in points:
                    break
                points.remove((x,y,z))
                points.add(end)
                x,y,z=end
                widths[name]=max(widths[name],t.GetWidth())
                removed.add(uid(t))
                by_net[name].remove(t)
                board.Delete(t)
    return removed


def cut(board,old,rect):
    ports=defaultdict(set)
    removed=set()
    widths=defaultdict(int)
    for tr in list(board.GetTracks()):
        name=tr.GetNetname()
        if name not in old or tr.GetClass()!='PCB_TRACK':
            continue
        layer=SIDES[tr.GetLayer()]
        a,b=ends(tr)
        matches=[]
        for prev,pad in old[name]:
            if not tr.HitTest(k.VECTOR2I(*prev)):
                continue
            widths[name]=max(widths[name],tr.GetWidth())
            pin=terminal(tuple(pad.GetPosition()),3,min(pad.GetSize()))
            if not pad.HitTest(k.VECTOR2I(pin[0]*TICK,pin[1]*TICK)):
                raise ValueError('Pad anchor outside copper')
            ports[name].add(pin)
            matches.append(prev)
        if not matches:
            continue
        if (not tr.IsLocked() and area.inside(tr,rect)
                and all(p in (a,b) for p in matches)):
            for endpoint in (a,b):
                if endpoint not in matches:
                    ports[name].add(terminal(endpoint,layer,tr.GetWidth()))
            removed.add(uid(tr))
            board.Delete(tr)
        else:
            for prev in matches:
                term=terminal(prev,layer,tr.GetWidth())
                if not tr.HitTest(k.VECTOR2I(term[0]*TICK,term[1]*TICK)):
                    raise ValueError('No retained anchor')
                ports[name].add(term)
    return removed,ports,widths


def local_input(board,selection,ports,side=None):
    x,y,u,v=selection
    lines=[]
    def emit(*fields):
        lines.append(' '.join(map(str,fields)))
    def ticks(point):
        return [c*20 for c in point]
    emit(x,u,y,v)
    emit('area',*ticks(selection))
    if side in sides.LAYERS:
        emit('side',SIDES[sides.LAYERS[side]])
    for zone in list(board.Zones())+[z for f in board.GetFootprints() for z in f.Zones()]:
        if zone.GetIsRuleArea() and (zone.GetDoNotAllowVias() or zone.GetDoNotAllowTracks()):
            emit('s',-1,0,3,*ticks(box(zone)),0,1,0)
    for p in board.GetPads():
        if not overlap(selection,box(p),4):
            continue
        drill=bool(p.GetDrillSize().x)
        if drill:
            emit_drill(board,p,emit,ticks)
        for side in ([3] if drill else [z for l,z in SIDES.items() if p.IsOnLayer(l)]):
            if p.GetShape()==k.PAD_SHAPE_CIRCLE and not any(tuple(p.GetOffset())):
                cx,cy=(v/TICK for v in p.GetPosition())
                emit('s',p.GetNetCode() or -1,0,side,cx,cy,cx,cy,p.GetSize().x/2e6,0,0)
                # Keep the drill exclusion of a pad even on its own net.
                emit('s',p.GetNetCode() or -1,0,side,cx,cy,cx,cy,0,1,0)
                continue
            emit('s',p.GetNetCode() or -1,0,side,*ticks(box(p)),0,1,0)
    for t in board.GetTracks():
        if not overlap(selection,box(t),4):
            continue
        via=t.GetClass()=='PCB_VIA'
        if via:
            emit_drill(board,t,emit,ticks)
        side=3 if via else SIDES[t.GetLayer()]
        width=t.GetWidth(k.F_Cu) if via else t.GetWidth()
        emit('s',t.GetNetCode() or -1,0,side,*(v/TICK for pt in ends(t) for v in pt),width/2e6,0,0)
    for name,points in sorted(ports.items()):
        if len(points)<2:
            continue
        emit('n',board.FindNet(name).GetNetCode(),0,net_token(name))
        for i,p in enumerate(sorted(points)):
            emit('p',*p,'port'+str(i))
    return '\n'.join(lines)+'\n'


def elbow(a,b):
    dx,dy=b[0]-a[0],b[1]-a[1]
    n=min(abs(dx),abs(dy))
    return a[0]+(n if dx>0 else -n),a[1]+(n if dy>0 else -n)


def leads(board,old,rect):
    """Retarget just the incident segments for small translations. DRC is mandatory."""
    pins={(name,prev):tuple(p.GetPosition()) for name,pairs in old.items() for prev,p in pairs}
    removed=set()
    for t in list(board.GetTracks()):
        if t.IsLocked() or t.GetClass()!='PCB_TRACK' or not area.inside(t,rect):
            continue
        a,b=ends(t)
        net=t.GetNetname()
        x,y=pins.get((net,a),a),pins.get((net,b),b)
        if (a,b)==(x,y) or x==y:
            continue
        # Place the diagonal at the pad rather than moving the remote junction.
        mid=elbow(x,y) if x!=a else elbow(y,x)
        for p,q in ((x,mid),(mid,y)):
            if p==q:
                continue
            tr=k.PCB_TRACK(board)
            tr.SetLayer(t.GetLayer())
            tr.SetWidth(t.GetWidth())
            tr.SetNet(t.GetNet())
            tr.SetStart(k.VECTOR2I(*p))
            tr.SetEnd(k.VECTOR2I(*q))
            board.Add(tr)
        removed.add(uid(t))
        board.Delete(t)
    return removed


def release_neighbors(board,rect,ports,widths,gap,limit=3):
    """Open bounded straight spans only. Keep branches and vias as hard anchors."""
    anchors=[(net,(x*TICK,y*TICK),side) for net,points in ports.items()
             for x,y,side in points]
    candidates=[]
    tracks=list(board.GetTracks())
    for t in tracks:
        if (t.GetClass()!='PCB_TRACK' or t.IsLocked() or not t.GetNetname()
                or t.GetNetname() in ports or not area.inside(t,rect)):
            continue
        side=SIDES[t.GetLayer()]
        a,b=ends(t)
        if a==b:
            continue
        d=min((distance(pt,a,b)-(t.GetWidth()+widths.get(n,0))/2
               for n,pt,z in anchors if z in (3,side)),default=math.inf)
        if d<=gap*1e6+TICK:
            candidates.append((d,uid(t),t))
    freed=set()
    for _,key,t in sorted(candidates):
        name=t.GetNetname()
        if name in ports or len(freed)>=limit:
            continue
        a,b=ends(t)
        layer=t.GetLayer()
        joins=set()
        branch=False
        for other in board.GetTracks():
            if uid(other)==key or other.GetNetname()!=name or not other.IsOnLayer(layer):
                continue
            for pt in ends(other):
                if pt in (a,b):
                    joins.add(pt)
                elif t.HitTest(k.VECTOR2I(*pt)):
                    branch=True
        for pad in board.GetPads():
            if pad.GetNetname()==name and pad.IsOnLayer(layer):
                pt=tuple(pad.GetPosition())
                if pt in (a,b):
                    joins.add(pt)
                elif distance(pt,a,b)<=(math.hypot(*pad.GetSize())+t.GetWidth())/2:
                    branch=True
        if branch or len(joins)!=2:
            continue
        ports[name].update(terminal(pt,SIDES[layer],t.GetWidth()) for pt in (a,b))
        widths[name]=t.GetWidth()
        freed.add(key)
        board.Delete(t)
    return freed


def repair(board,plan,folder,exe,cfg,seed,margin,seconds,retry=False,details=None):
    before=area.records(board)
    old,window=shift(board,plan,margin,retry)
    rect=area.bounds(window)
    if not retry and all(m['start'][2]==m['target'][2] and
           math.dist(m['start'][:2],m['target'][:2])<=1.0 for m in plan['moves'].values()):
        removed=leads(board,old,rect)
        if removed:
            return rect,before,removed
    removed,ports,widths=cut(board,old,rect)
    if not any(len(v)>1 for v in ports.values()):
        raise ValueError('No local connections')
    if retry:
        extended=extend_ports(board,ports,widths,rect)
        removed.update(extended)
        if details is not None:
            details['extended']=sorted(extended)
            details['window']=rect
        freed=release_neighbors(board,rect,ports,widths,cfg['gap_mm'])
        removed.update(freed)
        if details is not None:
            details['released']=sorted(freed)
    data=local_input(board,window,ports,cfg.get('side'))
    (folder/'input').write_text(data)
    width=max(round(cfg['width_mm']*1000),math.ceil(max(widths.values())/1000))
    args=[exe,folder/'paths',str(seed),str(width),str(cfg['gap_mm']),str(cfg['via_mm']),
          str(cfg['drill_mm']),str(max(.05,cfg['edge_mm'])),'35']
    env={a:v for a,v in os.environ.items() if not a.startswith('PCB_ASSIST_')}
    with (folder/'passes.log').open('x') as log:
        proc=subprocess.run(args,input=data,text=True,stderr=log,env=env,timeout=seconds)
    if proc.returncode:
        raise ValueError('Local router exit '+str(proc.returncode))
    lines=(folder/'paths').read_text().splitlines()
    # Grid 2's two external layers and through vias apply to both supported stacks.
    grid2.apply(board,dict(cfg,origin=[0,0]),lines)
    return rect,before,removed


def distance(pt,a,b):
    x,y=b[0]-a[0],b[1]-a[1]
    if x==y==0:
        return math.dist(pt,a)
    ratio=((pt[0]-a[0])*x+(pt[1]-a[1])*y)/(x*x+y*y)
    t=max(0,min(1,ratio))
    return math.hypot(pt[0]-a[0]-t*x,pt[1]-a[1]-t*y)


class RouteIndex:
    """Rank likely obstructions before DRC. Units are integer nanometres."""
    cell=4000000

    def __init__(self,b):
        self.by_cell=defaultdict(list)
        self.endpoints=defaultdict(list)
        for tr in b.GetTracks():
            a,c=ends(tr)
            via=tr.GetClass()=='PCB_VIA'
            n=tr.GetNetname()
            width=tr.GetWidth(k.F_Cu) if via else tr.GetWidth()
            if not via and not tr.IsLocked():
                self.endpoints[n,a].append(c)
                self.endpoints[n,c].append(a)
            for x in range(min(a[0],c[0])//self.cell,max(a[0],c[0])//self.cell+1):
                for y in range(min(a[1],c[1])//self.cell,max(a[1],c[1])//self.cell+1):
                    self.by_cell[x,y].append((n,a,c,width/2))

    def rank(self,parts,poses,gap):
        bumps=0
        saving=0
        for ref,target in poses.items():
            fp=parts[ref]
            if target[2]!=fp.GetOrientationDegrees():
                continue
            offset=[k.FromMM(v)-u for v,u in zip(target,fp.GetPosition())]
            for pad in fp.Pads():
                old=tuple(pad.GetPosition())
                pt=tuple(a+b for a,b in zip(old,offset))
                net=pad.GetNetname()
                for end in self.endpoints[net,old]:
                    mid=elbow(pt,end)
                    saving+=math.dist(old,end)-math.dist(pt,mid)-math.dist(mid,end)
                radius=min(pad.GetSize())/2+gap*1e6
                x,y=(v//self.cell for v in pt)
                for i in range(x-1,x+2):
                    for j in range(y-1,y+2):
                        for n,a,c,r in self.by_cell[i,j]:
                            if n!=net and distance(pt,a,c)<radius+r-1:
                                bumps+=1
        return bumps,round(saving/1e6,6)
