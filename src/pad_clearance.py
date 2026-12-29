"""Pads whose own clearance exceeds the common gap, as input for the grid routers."""
from collections import defaultdict
import functools
import heapq
import math
import pcbnew as k
from multilayer import outline_of

ROUND=k.CORNER_STRATEGY_ROUND_ALL_CORNERS
STEPS=((1,0),(0,1),(-1,0),(0,-1),(1,1),(-1,1),(-1,-1),(1,-1))


def local(pad):
    """Local clearance in nm of the pad, or of its footprint. KiCad lets it replace net class and custom rules."""
    return pad.GetClearanceOverrides(None) or 0


def edges(poly):
    for i in range(poly.OutlineCount()):
        for chain in [poly.COutline(i),*[poly.CHole(i,j) for j in range(poly.HoleCount(i))]]:
            points=[chain.CPoint(j) for j in range(chain.PointCount())]
            yield from (k.SEG(a,b) for a,b in zip(points,points[1:]+points[:1]))


def split(edge,step):
    n=max(1,math.ceil(k.ToMM(edge.Length())/step))
    points=[k.VECTOR2I(*(round(a+(b-a)*i/n) for a,b in zip(edge.A,edge.B))) for i in range(n+1)]
    return map(k.SEG,points,points[1:])


def capsule(a,b,radius):
    shape=k.PCB_SHAPE()
    shape.SetShape(k.SHAPE_T_SEGMENT)
    shape.SetLayer(k.F_Cu)
    shape.SetStart(a)
    shape.SetEnd(b)
    shape.SetWidth(2*k.FromMM(radius))
    return outline_of(shape,k.F_Cu)


def box(low,high):
    poly=k.SHAPE_POLY_SET()
    poly.NewOutline()
    for x,y in ((low[0],low[1]),(high[0],low[1]),(high[0],high[1]),(low[0],high[1])):
        poly.Append(k.FromMM(x),k.FromMM(y))
    return poly


def grown(poly,mm):
    result=k.SHAPE_POLY_SET(poly)
    result.Inflate(k.FromMM(mm+.001),ROUND,1000)  # Its arcs are chords, up to .001 mm inside the circle.
    return result


def apart(poly,item):
    """Distance in mm to a point or segment, 0 inside."""
    square=poly.SquaredDistanceToSeg(item) if isinstance(item,k.SEG) else poly.SquaredDistance(item)
    return math.sqrt(square)/1e6


class Exits:
    """Ways out for tracks that start too close to a foreign pad with a large clearance.

    The source board breaks that clearance already. Without a way out the whole board would stay unrouted.
    """
    def __init__(self,rows,outline,edge,signals,gaps,half,ticks):
        self.zero=ticks((0,0))
        self.inside=outline.inset(edge+half)
        area=self.inside.BBox()
        self.bounds=[[round(mm*20+o) for mm,o in zip(k.ToMM(at),self.zero)] for at in (area.GetOrigin(),area.GetEnd())]
        self.gaps,self.half=gaps,half
        self.walls=[]  # Net, layer, outline and full distance of every pad with a larger clearance.
        self.rows=[]  # Net, layer or None, two points, radius, net kind, gap, whether it is a rectangle.
        for tag,*row in rows:
            if tag=='s':
                net,kind,z,x,y,u,v,r,rect,_=row
                self.rows.append((net,z if z in signals else None,x,y,u,v,r,kind,0,rect))
            elif tag=='hole':
                net,x,y,u,v,r,gap,_=row
                self.rows.append((net,None,x,y,u,v,r,None,gap,0))
            elif tag=='keep' and row[1]:
                z,_,_,x,y,u,v=row
                self.rows.append((0,z,x,y,u,v,0,None,0,1))
        for name in ('taken','regions','tiles','owners','within'):
            setattr(self,name,functools.cache(getattr(self,name)))

    def mm(self,x,y):
        return [(v-o)/20 for v,o in zip((x,y),self.zero)]

    def point(self,cell):
        return k.VECTOR2I_MM(*self.mm(*cell))

    def reaches(self,layer,kind):
        for net,z,x,y,u,v,r,other,gap,rect in self.rows:
            if z in (None,layer):
                yield net,x,y,u,v,r+self.half+(gap if other is None else max(self.gaps[other],self.gaps[kind])),rect

    def taken(self,layer,kind):
        """Net that owns a grid cell, 0 if several do, as in the engine."""
        cells={}
        (left,top),(right,bottom)=self.bounds
        for net,x,y,u,v,reach,rect in self.reaches(layer,kind):
            dx,dy=u-x,v-y
            square=dx*dx+dy*dy
            span=20*reach+1
            for j in range(max(top,math.floor(min(y,v)-span)),min(bottom,math.ceil(max(y,v)+span))+1):
                for i in range(max(left,math.floor(min(x,u)-span)),min(right,math.ceil(max(x,u)+span))+1):
                    if cells.get((i,j),net)!=net:
                        cells[i,j]=0
                        continue
                    if rect:
                        a,b=max(x-i,0,i-u),max(y-j,0,j-v)
                    else:
                        t=min(1,max(0,((i-x)*dx+(j-y)*dy)/square)) if square else 0
                        a,b=x+t*dx-i,y+t*dy-j
                    # Grid 2 keeps .004 mm more off the corner of a rectangle.
                    if math.hypot(a,b)*.05<reach+(.004 if rect and a and b else 0)-1e-6:
                        cells[i,j]=net
        return cells

    def regions(self,layer,kind):
        """Parts of a layer where every net keeps all clearances, the largest first."""
        # The grid cannot pass every narrow neck, hence .02 mm.
        used=k.SHAPE_POLY_SET()
        for _,x,y,u,v,reach,rect in self.reaches(layer,kind):
            a,b=self.mm(x,y),self.mm(u,v)
            used.Append(grown(box(a,b),reach+.02) if rect else capsule(k.VECTOR2I_MM(*a),k.VECTOR2I_MM(*b),reach+.02))
        for _,z,poly,need in self.walls:
            if z==layer:
                used.Append(grown(poly,need+self.half+.02))
        used.Simplify()
        free=k.SHAPE_POLY_SET(self.inside)
        free.BooleanSubtract(used)
        return sorted((free.UnitSet(i) for i in range(free.OutlineCount())),key=lambda part: -part.Area())

    def tiles(self,layer):
        """Walls near every square millimetre."""
        result=defaultdict(list)
        for net,z,poly,need in self.walls:
            if z==layer:
                area=poly.BBox(k.FromMM(need+self.half))
                (x,y),(u,v)=[(math.floor((mm*20+o)/20) for mm,o in zip(k.ToMM(at),self.zero))
                             for at in (area.GetOrigin(),area.GetEnd())]
                for i in range(x,u+1):
                    for j in range(y,v+1):
                        result[i,j].append((net,poly,need+self.half))
        return result

    def owners(self,layer,cell):
        """Nets of the pads that a foreign track on this cell comes too close to."""
        near=self.tiles(layer).get((cell[0]//20,cell[1]//20))
        at=self.point(cell) if near else None
        return {net for net,poly,reach in near or () if apart(poly,at)<reach-1e-6}

    def within(self,cell):
        return self.inside.Contains(self.point(cell))

    def find(self,net,kind,start,layer):
        """The best straight way to every region and a bent one to the largest if none leads there.

        A way is a list of segments. Returns also whether a straight one was found.
        """
        taken,regions=self.taken(layer,kind),self.regions(layer,kind)
        def tight(cell):
            return bool(self.owners(layer,cell)-{net})
        def clear(cell):
            return taken.get(cell,net)==net and self.within(cell)
        def region(cell):
            at=self.point(cell)
            return next((n for n,part in enumerate(regions) if part.Contains(at)),None)
        ways={}
        for dx,dy in STEPS:
            cell,cost=start,0
            while True:
                cell=cell[0]+dx,cell[1]+dy
                if not clear(cell):
                    break
                cost+=math.hypot(dx,dy)*(10 if tight(cell) else 1)
                part=None if tight(cell) else region(cell)
                if part is not None:
                    ways[part]=min(ways.get(part,(math.inf,)),(cost,[start,cell]))
                    break
        straight=bool(ways)
        if straight and 0 not in ways:
            # The limit holds the time below about a second.
            before,best,todo={start:None},{start:0},[(0,start)]
            while todo and len(best)<100000:
                cost,cell=heapq.heappop(todo)
                if cost>best[cell]:
                    continue
                if not tight(cell) and regions[0].Contains(self.point(cell)):
                    path=[cell]
                    while before[cell]:
                        cell=before[cell]
                        path.append(cell)
                    ways[0]=cost,[path[0],*(b for a,b,c in zip(path,path[1:],path[2:])
                                            if (b[0]-a[0],b[1]-a[1])!=(c[0]-b[0],c[1]-b[1])),path[-1]]
                    break
                for dx,dy in STEPS:
                    then=cell[0]+dx,cell[1]+dy
                    if clear(then):
                        total=cost+math.hypot(dx,dy)*(10 if tight(then) else 1)
                        if total<best.get(then,math.inf):
                            best[then],before[then]=total,cell
                            heapq.heappush(todo,(total,then))
        if 0 in ways and not any(map(tight,self.cells(ways[0][1]))):
            return [],straight
        return [k.SEG(self.point(a),self.point(b)) for _,path in ways.values() for a,b in zip(path,path[1:])],straight

    @staticmethod
    def cells(path):
        for (a,b),(c,d) in zip(path,path[1:]):
            n=max(abs(c-a),abs(d-b))
            yield from ((a+(c-a)*i//n,b+(d-b)*i//n) for i in range(n+1))


def emit_clearances(pads,anchors,rows,outline,edge,indices,gaps,width,ticks,emit,strict=False):
    """Widen the copper and holes of pads whose local clearance exceeds the common gap, for other nets only.

    anchors: (net code, kind, x, y, native layer) of every point that needs a track. rows: what is exported so far.
    gaps: common gap in mm of every net kind. indices: native index of every signal layer.
    Lines instead of a wider rectangle, because that would also keep the pad's own vias away.
    strict: no way out for a track that starts too close to such a pad.
    """
    needs=[local(p)/1e6 for p in pads]
    wide=[i for i,need in enumerate(needs) if need>min(gaps)]
    if not wide:
        return
    half=width/2
    nets=[p.GetNetCode() or -1 for p in pads]
    boxes=[p.GetBoundingBox() for p in pads]
    def kind_of(room):
        """The engine adds the gap of a kind to the radius. Take the widest one that fits."""
        return max((n for n,gap in enumerate(gaps) if gap<=room),key=lambda n:gaps[n],default=None)
    # The middle of a diagonal step comes closer to a corner than both its ends.
    # The engine takes a radius of at most 5 mm. KiCad DRC judges the rest.
    full={i:min(math.hypot(needs[i]+half,.05/math.sqrt(2))-half,5+gaps[kind_of(needs[i])]) for i in wide}
    around={i:boxes[i].GetInflated(k.FromMM(full[i]+half)) for i in wide}
    def foreign(i,j):
        return i!=j and (nets[i]!=nets[j] or nets[i]==-1)
    def meets(i,layer):
        return pads[i].HasHole() or pads[i].IsOnLayer(layer)
    @functools.cache
    def shape(i,layer):
        poly=outline_of(pads[i],layer)
        if pads[i].HasHole():
            pads[i].TransformHoleToPolygon(poly,0,5000,k.ERROR_OUTSIDE)  # KiCad holds tracks off the hole as well.
            poly.Simplify()
        return poly
    @functools.cache
    def crowded(i,j,layer):
        """Whether the source board breaks the clearance of one of these pads."""
        need=max((needs[n] for n in (i,j) if n in full),default=0)
        return (need>0 and foreign(i,j) and meets(j,layer) and
                boxes[i].GetInflated(k.FromMM(need)).Intersects(boxes[j]) and
                any(apart(shape(i,layer),e)<need for e in edges(shape(j,layer))))
    exits=Exits(rows,outline,edge,set(indices.values()),gaps,half,ticks)
    exits.walls=[(nets[i],index,shape(i,layer),full[i]) for layer,index in indices.items() for i in wide if meets(i,layer)]
    ways,jammed={layer:[] for layer in indices},{layer:set() for layer in indices}
    for net,kind,x,y,z in anchors:
        spot=exits.point((x,y))
        own=[j for j in range(len(pads)) if nets[j]==net and boxes[j].Contains(spot) and pads[j].HitTest(spot)]
        for layer,index in indices.items():
            if z in indices.values() and z!=index:
                continue
            near=[i for i in wide if nets[i]!=net and meets(i,layer) and (
                around[i].Contains(spot) and apart(shape(i,layer),spot)<full[i]+half-1e-6
                or any(crowded(i,j,layer) for j in own))]
            if near and not strict:
                found,straight=exits.find(net,kind,(x,y),index)
                ways[layer]+=[(net,way) for way in found]
                if not straight:
                    jammed[layer].update(own,near)
    # Pins in the middle of an array see no straight way out. Leave room for one track between its pads.
    arrays={layer:[] for layer in indices}
    for layer,seeds in jammed.items():
        while seeds:
            array,todo=set(),[seeds.pop()]
            while todo:
                i=todo.pop()
                if i not in array:
                    array.add(i)
                    todo+=[j for j in range(len(pads)) if j not in array and crowded(i,j,layer)]
            seeds-=array
            arrays[layer].append(array)
    for i in wide:
        for layer,index in indices.items():
            if not meets(i,layer):
                continue
            poly=shape(i,layer)
            def line(edge,room,radius=None):
                kind=kind_of(room)
                if kind is not None:
                    emit('s',nets[i],kind,index,*ticks(k.ToMM(edge.A)),*ticks(k.ToMM(edge.B)),
                         round(room-gaps[kind] if radius is None else radius,6),0,0)
            cuts=[way for net,way in ways[layer] if net!=nets[i] and apart(poly,way)<full[i]+half]
            reach=around[i].GetInflated(k.FromMM(full[i]+half+.1))  # Pads further away do not halve its clearance.
            array=[j for array in arrays[layer] if i in array for j in array if foreign(i,j) and reach.Intersects(boxes[j])]
            if array:
                for e in (piece for edge in edges(poly) for piece in split(edge,.5)):
                    line(e,min([full[i],*(k.ToMM(e.Distance(way))-half-.001 for way in cuts),
                                *(apart(shape(j,layer),e)/2-half-.045 for j in array)]))
            elif cuts:
                gap=gaps[kind_of(needs[i])]
                area=grown(poly,full[i]-gap)
                for way in cuts:
                    area.BooleanSubtract(capsule(way.A,way.B,max(gaps)+half+.002))
                # Its border, then lines further inside that are as thick as they are deep.
                depth=0
                while area.OutlineCount():
                    for e in edges(area):
                        line(e,needs[i],max(0,depth-.005))
                    step=max(depth,gap+.04)
                    area.Deflate(k.FromMM(step),ROUND,5000)
                    depth+=step
            else:
                for e in edges(poly):
                    line(e,full[i])
