"""Reopen the pour to a pad that starves because tracks have closed it. For boards with two copper layers.

detour() lays the closing track anew beside the way that the pour needs. link() joins a closed piece of the pour to the
pour of the other side with a via. Both only change the copy they are given, thermal_guard.py judges it.
"""
import heapq
import math
from pathlib import Path
import subprocess
import time

import pcbnew as k

import class_widths
import detour as local
import finish_ground
from grid import net_token
import grid2
import spoke_guard
import spoke_plan
import spokes
import stitch
from optimize import chains, ends, uid

NM = 1000000
STEP = 100000       # the raster on which the way of the pour is searched
REACH = 1500000     # tracks this near to the relief can be what has closed it
FAR = 12*NM         # copper that reaches this far from the pad is taken for open
LONGER = 20*NM      # a new track may be longer than the old one by this much
MOST = 3            # tracks that may be laid anew for one pad
SECONDS = 90        # for one pad and one kind of repair
ASIDE = k.Dwgs_User # a track on this layer is no copper. Unlike a removed one it needs no care when it comes back


class Late(Exception):
    """The time for this pad is over."""


class Site:
    """One starved pad on one layer of one board: job is (pad UUID, layer, spokes.key() of the zone)."""
    def __init__(self, pcb, job, until=math.inf):
        self.pcb,self.job,self.until = Path(pcb),job,until
        self.load()

    def load(self):
        name,self.layer,key = self.job
        self.board = k.LoadBoard(str(self.pcb))
        # A few boards have pads with the same UUID. The one that is meant has this pour.
        found = [(p,z) for p in self.board.GetPads() if uid(p)==name for z in spokes.zones(self.board,p,self.layer) if spokes.key(z)==key]
        if not found:
            raise ValueError('the pad has no such pour')
        # With several of them in one pour it is the one with the fewest spokes, as spokes.survey() has it.
        self.pad,self.zone = found[0] if len(found)==1 else min(found,key=lambda f:spokes.around(self.board,f[0],self.layer,f[1]))

    def fill(self):
        """Only this pour. KiCad fills the others when the finished copy is checked."""
        if time.monotonic()>self.until:
            raise Late
        k.ZONE_FILLER(self.board).Fill([self.zone])

    def sound(self):
        self.fill()
        return spokes.sound(self.board,self.pad,{self.job[1:]})

    def own(self, layer=None):
        layer = self.layer if layer is None else layer
        return [i for i in (*self.board.GetPads(),*self.board.GetTracks())
                if i.GetNetCode()==self.pad.GetNetCode() and i.IsOnLayer(layer)]

    def open(self):
        """The pieces of the pour that lead somewhere, as one shape."""
        found,own = k.SHAPE_POLY_SET(),self.own()
        for piece,_ in spokes.outlines(self.zone,self.layer):
            if spokes.leads(piece,self.pad,self.layer,own):
                found.BooleanAdd(piece)
        return found


class Chain:
    """Unbranched copper of another net. lo and hi bound the tracks that have to give way."""
    def __init__(self, tracks, path, vias):
        self.tracks,self.path = tracks,path
        self.net,self.width,self.layer = tracks[0].GetNetname(),tracks[0].GetWidth(),tracks[0].GetLayer()
        self.vias = {p for p in (path[0],path[-1]) if (self.net,p) in vias}
        self.name = self.net,path[0],path[-1]
        self.lo = self.hi = 0

    def grow(self, close):
        """Take in the tracks with these numbers and one more on each side. True if that is more than before."""
        if not close:
            return False
        old = self.lo,self.hi
        lo,hi = max(0,min(close)-1),min(len(self.tracks),max(close)+2)
        self.lo,self.hi = (min(lo,self.lo),max(hi,self.hi)) if self.hi else (lo,hi)
        return old!=(self.lo,self.hi)

    def cut(self, whole=False):
        return self.tracks if whole else self.tracks[self.lo:self.hi]

    def tips(self, whole=False):
        return (self.path[0],self.path[-1]) if whole else (self.path[self.lo],self.path[self.hi])

    def pins(self, cfg, whole=False):
        return [local.pin(cfg,p,3 if p in self.vias else local.LAYERS[self.layer]) for p in self.tips(whole)]


def split(group, path, pads):
    """The chain in parts [(tracks, path)] that end where it passes a pad: a pad off the raster has no corner of its own there."""
    edges = {frozenset(ends(t)):t for t in group}
    tracks = [edges[frozenset(e)] for e in zip(path,path[1:])]
    cuts = [0,*(n for n in range(1,len(path)-1) if any(p.HitTest(k.VECTOR2I(*path[n])) for p in pads)),len(tracks)]
    return [(tracks[a:b],path[a:b+1]) for a,b in zip(cuts,cuts[1:])]


def movable(site, cfg, chain, nodes, fixed, whole=False):
    """Whether these tracks can be taken out and joined again at their two ends."""
    cut,tips = chain.cut(whole),chain.tips(whole)
    if tips[0]==tips[1] or any(t.IsLocked() or uid(t) in fixed for t in cut):
        return False
    try:
        chain.pins(cfg,whole)
    except ValueError:
        return False
    tips = [k.VECTOR2I(*p) for p in tips]
    copper = [i for i in site.nets[chain.net] if i.GetClass()!='PCB_TRACK' and i.IsOnLayer(chain.layer)]
    ends_ = [i for i in copper if any(i.HitTest(p) for p in tips)]
    # Copper of the net that touches the tracks anywhere else would lose them.
    for p in nodes.get((chain.net,chain.layer),()):
        at = k.VECTOR2I(*p)
        if p not in chain.path and any(t.HitTest(at) for t in cut) and not any(i.HitTest(at) for i in ends_):
            return False
    known = {uid(i) for i in ends_}
    return not any(uid(i) not in known and any(i.GetEffectiveShape(chain.layer).Collide(t.GetEffectiveShape(chain.layer),0) for t in cut)
                   for i in copper)


def close(site, chain):
    """Numbers of the tracks beside the pad or beside a closed piece of its pour."""
    pad,zone,layer = site.pad,site.zone,site.layer
    around = spokes.window(pad,zone,layer)
    places = [(around,REACH),*((p,100000) for p in site.pockets)]
    gap = spoke_guard.gap(zone,chain.tracks[0],layer)+zone.GetMinThickness()
    return [n for n,t in enumerate(chain.tracks) if any(p.Collide(t.GetEffectiveShape(k.UNDEFINED_LAYER),gap+more) for p,more in places)]


def closing(site, cfg, skip, fixed, tried=()):
    """The fewest chains that have to give way for the pad to be sound, and those of them that can do so in full length.

    None if other copper closes the pour. tried: chains (net, ends) that have found no other way.
    """
    board,layer = site.board,site.layer
    nodes,site.nets = {},{}
    for i in (*board.GetPads(),*board.GetTracks()):
        site.nets.setdefault(i.GetNetname(),[]).append(i)
        if i.GetClass()!='PAD':
            for on in board.GetEnabledLayers().CuStack():
                if i.IsOnLayer(on):
                    nodes.setdefault((i.GetNetname(),on),set()).update(ends(i))
    row = [Chain(*part,vias) for group,path,vias,*_ in chains(board,set(skip)|{site.pad.GetNetname()}) if group[0].GetLayer()==layer
           for part in split(group,path,[i for i in site.nets[group[0].GetNetname()] if i.GetClass()=='PAD' and i.IsOnLayer(layer)])]
    def aside(chosen):
        out = {uid(t) for c in chosen for t in c.cut()}
        for c in row:
            for t in c.tracks:
                goal = ASIDE if uid(t) in out else layer
                if t.GetLayer()!=goal:
                    t.SetLayer(goal)
    def good(chosen):
        aside(chosen)
        return site.sound()
    # What stands behind the nearest tracks may close the pour as well.
    chosen,site.shut = [],spoke_guard.pockets(site.pad,site.zone,layer)
    for _ in range(3):
        site.pockets = spoke_guard.pockets(site.pad,site.zone,layer)
        grown = []
        for c in row:
            old = c.lo,c.hi
            if c.name in tried or not c.grow(close(site,c)):
                continue
            if movable(site,cfg,c,nodes,fixed):
                grown.append(c)
            else:
                c.lo,c.hi = old
        if not grown:
            return None
        chosen = [c for c in row if c in chosen or c in grown]
        if good(chosen):
            break
    else:
        return None
    # Usually one of many is enough. Let them come back in groups, then one by one.
    size = len(chosen)//2
    while size:
        for part in [chosen[n:n+size] for n in range(0,len(chosen),size)]:
            less = [c for c in chosen if c not in part]
            if less and good(less):
                chosen = less
        size //= 2
    good(chosen)
    return chosen,[c for c in chosen if movable(site,cfg,c,nodes,fixed,True)]


def path_of(start, thin, middle, goal):
    """The shortest way through thin from the end of a spoke to a place where goal is true: points in nm, None if there is none."""
    seen = {}
    def at(n):
        return k.VECTOR2I(middle.x+n[0]*STEP,middle.y+n[1]*STEP)
    def free(n):
        if n not in seen:
            seen[n] = thin.Contains(at(n))
        return seen[n]
    first = round((start.x-middle.x)/STEP),round((start.y-middle.y)/STEP)
    dist = {n:0 for i in range(-6,7) for j in range(-6,7) if free(n:=(first[0]+i,first[1]+j))}
    queue,back = [(0,n) for n in sorted(dist)],{}
    while queue:
        far,n = heapq.heappop(queue)
        if far>dist[n]:
            continue
        if max(map(abs,n))*STEP>=FAR or goal(at(n)):
            way = [n]
            while way[-1] in back:
                way.append(back[way[-1]])
            return [(at(n).x,at(n).y) for n in way]
        for i,j in ((1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)):
            m = n[0]+i,n[1]+j
            d = far+math.hypot(i,j)
            if d<dist.get(m,math.inf) and free(m):
                dist[m],back[m] = d,n
                heapq.heappush(queue,(d,m))


def room(site, goal):
    """What must stay free: the living spokes and, for each of them, the way of the pour to open copper. [(point, point, half width)], [the same]."""
    pad,zone,layer = site.pad,site.zone,site.layer
    half = zone.GetMinThickness()//2
    fill = k.SHAPE_POLY_SET(zone.GetFilledPolysList(layer))
    middle = pad.GetPosition()
    width,gap = spokes.relief(pad,zone,layer)
    bridges,starts = [],[]
    for ray in spoke_plan.rays(middle.x,middle.y,*pad.GetSize(layer),pad.GetOrientationDegrees(),pad.GetThermalSpokeAngleDegrees(),gap,0,width):
        a,b = k.VECTOR2I(*map(round,ray[:2])),k.VECTOR2I(*map(round,ray[2:4]))
        if fill.Contains(k.VECTOR2I((a.x+b.x)//2,(a.y+b.y)//2)) and fill.Contains(b):
            bridges.append(((a.x,a.y),(b.x,b.y),width//2))
            starts.append(b)
    frame = k.SHAPE_POLY_SET()
    frame.NewOutline()
    for x,y in ((-1,-1),(1,-1),(1,1),(-1,1)):
        frame.Append(middle.x+x*(FAR+NM),middle.y+y*(FAR+NM))
    fill.BooleanIntersection(frame)
    ways = []
    # In the middle of the pour if there is room, else along its edge.
    for spare in (60000,20000,-50000):
        thin = k.SHAPE_POLY_SET(fill)
        thin.Deflate(half+spare,k.CORNER_STRATEGY_CHAMFER_ALL_CORNERS,5000)
        found = [w for w in (path_of(s,thin,middle,goal) for s in starts) if w]
        if len(found)>len(ways):
            ways = found
        if len(ways)==len(starts):
            break
    return bridges,[[(a,b,half+5000) for a,b in zip(w,w[1:])] or [(w[0],w[0],half+5000)] for w in sorted(ways,key=len)]


def lay(site, cfg, chain, whole, keep, exe, length):
    """Lay the missing tracks of the chain on the board in site.pcb, around keep. How much longer they are than length in nm, None if there is no way."""
    board = k.LoadBoard(str(site.pcb))
    if chain.width!=round(cfg['width_mm']*1e6):
        cfg = class_widths.rules_for(board,cfg,chain.width)
        if not cfg:
            return None
    net,code = board.FindNet(chain.net).GetNetCode(),site.pad.GetNetCode()
    more = max(0,chain.gap-round(cfg['gap_mm']*1e6))
    rows = local.obstacles(board,dict(cfg),dict(remove=[]))
    for a,b,half in keep:
        rows += ' '.join(map(str,('s',code,0,local.LAYERS[site.layer],*local.ticks(cfg,a),*local.ticks(cfg,b),(half+more)/1e6,0,0)))+'\n'
    rows += f'planar\nn {net} 0 {net_token(chain.net)}\n'
    rows += ''.join(f'p {x} {y} {l} terminal{n}\n' for n,(x,y,l) in enumerate(chain.pins(cfg,whole)))
    found = site.pcb.parent/'paths'
    run = subprocess.run([exe,found,'0',str(math.ceil(cfg['width_mm']*1000)),*[str(cfg[key]) for key in ('gap_mm','via_mm','drill_mm','edge_mm')],'1'],
                         text=True,input=rows,capture_output=True,timeout=max(1,min(60,site.until-time.monotonic())))
    if run.returncode==2:
        return None
    if run.returncode:
        raise ValueError(f'the router has stopped with code {run.returncode}')
    paths = class_widths.exact(found.read_text().splitlines(),chain.width)
    if local.via_count(paths):
        return None
    board = k.LoadBoard(str(site.pcb))
    old = [t for t in board.GetTracks() if t.GetNetname()==chain.net]
    before = {uid(t) for t in old}
    grid2.apply(board,cfg,paths)
    new = [t for t in board.GetTracks() if t.GetNetname()==chain.net and uid(t) not in before]
    more = sum(t.GetLength() for t in new)-length
    if more>LONGER or any(local.overlap(a,b) for a in new for b in old):
        return None
    k.SaveBoard(str(site.pcb),board,True)
    return more


def around(site, cfg, chosen, free, open_, exe):
    """Lay the chosen chains anew on the copy, beside the way of the pour. How much longer they are in mm, None if there is no way."""
    middle,shut = site.pad.GetPosition(),site.shut
    def reached(at):
        return open_.Contains(at) and (max(abs(at.x-middle.x),abs(at.y-middle.y))>1200000 or not any(p.Contains(at) for p in shut))
    old = {}
    for c in chosen:
        c.gap = spoke_guard.gap(site.zone,c.tracks[0],site.layer)
        for whole in (False,True):
            old[c,whole] = [uid(t) for t in c.cut(whole)],sum(t.GetLength() for t in c.cut(whole))
    longer = set(free)==set(chosen) and any(old[c,True]!=old[c,False] for c in chosen)
    original = site.pcb.read_bytes()
    need = spokes.required(site.board)
    flat = lambda rows: [s for row in rows for s in row]
    keeps = []
    def ladder():
        """What to keep free, the most first."""
        def rows(goal):
            bridges,ways = room(site,goal)
            for keep in (bridges+flat(ways),bridges+flat(ways[:need]),flat(ways[:need]),bridges+flat(ways[:1])):
                if keep not in keeps:
                    keeps.append(keep)
                    yield keep
        yield from rows(reached)
        # The new track may go round the end of the way and close the pour again. Then the way has to lead on to other copper of the net.
        site.pcb.write_bytes(original)
        site.load()
        gone = {u for c in chosen for u in old[c,False][0]}
        for t in site.board.GetTracks():
            if uid(t) in gone:
                t.SetLayer(ASIDE)
        site.fill()
        anchors = k.SHAPE_POLY_SET()
        for i in site.own():
            at = i.GetPosition()
            if i.GetClass()!='PCB_TRACK' and uid(i)!=uid(site.pad) and max(abs(at.x-middle.x),abs(at.y-middle.y))<FAR:
                anchors.BooleanAdd(spokes.shape(i,site.layer,NM))
        yield from rows(lambda at:reached(at) and anchors.Contains(at))
    for whole in (False,True) if longer else (False,):
        gone = {u for c in chosen for u in old[c,whole][0]}
        for keep in list(keeps) if whole else ladder():
            site.pcb.write_bytes(original)
            board = k.LoadBoard(str(site.pcb))
            for t in list(board.GetTracks()):
                if uid(t) in gone:
                    board.Delete(t)
            k.SaveBoard(str(site.pcb),board,True)
            if None in (more := [lay(site,cfg,c,whole,keep,exe,old[c,whole][1]) for c in chosen]):
                continue
            site.load()
            if site.sound():
                return round(sum(more)/1e6,3)
    site.pcb.write_bytes(original)
    site.load()


def detour(pcb, job, cfg, exe, skip=(), fixed=(), tried=(), seconds=SECONDS):
    """Lay the tracks that close the pour to this pad anew on the copy pcb. dict(nets, longer_mm), or dict(why) and the copy is of no use.

    Both tell in tried which chains have been taken so far. With them a second call looks for the next solution.
    """
    tried,nets = set(tried),[]
    try:
        site = Site(pcb,job,time.monotonic()+seconds)
        while found := closing(site,cfg,skip,set(fixed),tried):
            chosen,free = found
            names = [c.net for c in chosen]
            tried.update(c.name for c in chosen)
            if len(chosen)>MOST:
                return dict(why='too many tracks close the pour',nets=sorted(set(names)))
            open_ = Site(pcb,job).open()
            open_.Deflate(site.zone.GetMinThickness()//2,k.CORNER_STRATEGY_CHAMFER_ALL_CORNERS,5000)
            longer = around(site,cfg,chosen,free,open_,exe)
            if longer is not None:
                return dict(nets=names,longer_mm=longer,tried=sorted(tried))
            nets += [n for n in dict.fromkeys(names) if n not in nets]
        return dict(why='no other way for the tracks',nets=nets) if nets else dict(why='no track can give way')
    except (Late,subprocess.TimeoutExpired):
        return dict(why='out of time',nets=nets)
    except ValueError as error:   # arcs, keepouts and other things the local router does not know
        return dict(why=str(error),nets=nets)


def link(pcb, job, cfg, limit, floor, stubs=False, tried=(), seconds=SECONDS):
    """Join the closed pieces of the pour at this pad to the pour of the other side with one or two vias, or with one via and,
    for a spoke that is still missing, a short track (stubs). dict(vias, xy_mm), or dict(why) and the copy is as it was.

    tried: the xy_mm that KiCad or another check has refused. They are left out. In the answer: a second call with stubs makes sense.
    """
    import thermal_guard
    try:
        site = Site(pcb,job,time.monotonic()+seconds)
        board,pad,layer = site.board,site.pad,site.layer
        other = k.B_Cu if layer==k.F_Cu else k.F_Cu
        around,own = spokes.window(pad,site.zone,layer),site.own()
        closed = [p for p,_ in spokes.outlines(site.zone,layer) if p.Collide(around,0) and not spokes.leads(p,pad,layer,own)]
        beyond = k.SHAPE_POLY_SET()
        for z in board.Zones():
            if z.GetNetCode()==pad.GetNetCode() and z.IsOnLayer(other) and not z.GetIsRuleArea():
                items = site.own(other)
                for piece,_ in spokes.outlines(z,other):
                    if spokes.leads(piece,pad,other,items):
                        beyond.BooleanAdd(piece)
        radius = round(cfg['via_mm']*5e5)
        legal = finish_ground.free_via(board,cfg,pad.GetNetname())
        places = [sites(pad.GetPosition(),piece,beyond,radius,legal) for piece in closed]
        places = [p for p in places if p]
        if not places or limit<1:
            return dict(why='no room for a via in the closed pour')
        tries = [(a,) for a in sorted(a for p in places for a in p)]
        if len(places)>1 and limit>1 and not stubs:
            tries += sorted((a,b) for n,p in enumerate(places) for q in places[n+1:] for a in p[:3] for b in q[:3])
        for places in tries:
            xy = [[a[1]/1e6,a[2]/1e6] for a in places]
            if xy in tried:
                continue
            added = stitch.insert(board,pad.GetNetname(),cfg,xy)
            good = site.sound()
            if stubs:
                good = thermal_guard.stub(board,thermal_guard.room(board,cfg),pad,site.zone,layer,max(floor,site.zone.GetMinThickness()))
            if good:
                k.SaveBoard(str(pcb),board,True)
                return dict(vias=sorted(added),xy_mm=xy)
            for t in list(board.GetTracks()):
                if uid(t) in added:
                    board.Delete(t)
        return dict(why='a via in the closed pour is not enough',tried=True)  # but with a short track it may be
    except Late:
        return dict(why='out of time')
    except ValueError as error:
        return dict(why=str(error))


def sites(middle, piece, beyond, radius, legal, count=8):
    """[(distance, x, y)] of the nearest places for a via that both pours take in whole."""
    both = k.SHAPE_POLY_SET(piece)
    both.BooleanIntersection(beyond)
    both.Deflate(radius+20000,k.CORNER_STRATEGY_CHAMFER_ALL_CORNERS,5000)
    if not both.OutlineCount():
        return []
    box = both.BBox()
    def raster(low, high, own):
        low,high = max(low,own-FAR),min(high,own+FAR)
        return range(own+math.ceil((low-own)/STEP)*STEP,high+1,STEP)
    near = sorted((math.hypot(x-middle.x,y-middle.y),x,y) for x in raster(box.GetX(),box.GetRight(),middle.x)
                  for y in raster(box.GetY(),box.GetBottom(),middle.y))
    found = []
    for row in near:
        if all(math.dist(row[1:],f[1:])>600000 for f in found) and both.Contains(k.VECTOR2I(*row[1:])) and legal(k.VECTOR2I(*row[1:])):
            found.append(row)
            if len(found)==count:
                break
    return found


def bare(pcb, jobs):
    """Those of the jobs that starve even on the board without any track or via of another net: jobs is [(*job, net)]."""
    found = []
    for net in sorted({net for *_,net in jobs}):
        board = k.LoadBoard(str(pcb))
        for t in list(board.GetTracks()):
            if t.GetNetname()!=net:
                board.Delete(t)
        k.ZONE_FILLER(board).Fill(board.Zones())
        pads = {uid(p):p for p in board.GetPads()}
        found += [(name,*on) for name,*on,own in jobs if own==net and not spokes.sound(board,pads[name],{tuple(on)})]
    return found
