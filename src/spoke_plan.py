"""Tell the two-layer router which thermal spokes KiCad is going to draw. See native/grid2_spokes.h."""
import faulthandler
from itertools import takewhile
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

PREPARE = 90   # seconds for the fill of the bare board, most of them pass while the router is compiled
REFINE = 60    # seconds for the tracks, after the last pass
HATCHED = 3


def rays(cx,cy,sx,sy,rotation,angle,gap,clearance,width):
    # Intersect each spoke with the oriented pad rectangle (an estimate for rounded pads).
    for quarter in range(4):
        a=math.radians(angle+90*quarter)
        radius=min(sx/max(abs(math.cos(a)),1e-9),sy/max(abs(math.sin(a)),1e-9))/2
        d=a+math.radians(rotation)
        dx,dy=math.cos(d),-math.sin(d)
        end=radius+gap+width
        yield (cx+radius*dx,cy+radius*dy,cx+end*dx,cy+end*dy,clearance+width/2)


def crossings(b,cfg):
    """Rows of the soft thermal map, NET LAYER X Y U V RADIUS in ticks, and the same rays by pad."""
    import pcbnew as k
    from grid import net_token
    ox,oy=cfg['origin']
    rows=[]
    pads={}
    for z in b.Zones():
        if z.GetIsRuleArea() or z.GetNetCode()<=0:
            continue
        outline=z.Outline()
        for p in b.GetPads():
            if p.GetNetCode()!=z.GetNetCode() or not outline.Contains(p.GetPosition()):
                continue
            kind=p.GetLocalZoneConnection()
            if kind==k.ZONE_CONNECTION_INHERITED:
                kind=z.GetPadConnection()
            if kind!=k.ZONE_CONNECTION_THERMAL and not (kind==k.ZONE_CONNECTION_THT_THERMAL and p.GetAttribute()==k.PAD_ATTRIB_PTH):
                continue
            gap=k.ToMM(p.GetLocalThermalGapOverride() or z.GetThermalReliefGap())
            width=k.ToMM(p.GetLocalThermalSpokeWidthOverride() or z.GetThermalReliefSpokeWidth())
            clear=max(cfg['gap_mm'],k.ToMM(z.GetLocalClearance() or 0))
            x,y=p.GetPosition()
            sx,sy=p.GetSize()
            for layer,l in [(k.F_Cu,0),(k.B_Cu,2)]:
                if not p.IsOnLayer(layer) or not z.IsOnLayer(layer):
                    continue
                for ray in rays(k.ToMM(x)-ox,k.ToMM(y)-oy,k.ToMM(sx),k.ToMM(sy),
                                p.GetOrientationDegrees(),p.GetThermalSpokeAngleDegrees(),gap,clear,width):
                    coords=[round(a*20,5) for a in ray]
                    rows.append((p.GetNetCode(),l,*coords))
                    pads.setdefault(p.m_Uuid.AsString(),dict(owner=net_token(p.GetNetname()),rays=[]))['rays'].append([l,*coords])
    return rows,pads


def pours(b,origin,clearance):
    """What native/grid2_spokes.h needs to foresee the fill, from the pours of the board without tracks.

    pour NET LAYER CLEARANCE HALF_MIN_WIDTH, then area N X Y ... (its rings), then for every thermal pad
    pad WANTED NEEDED N X Y ... N X Y ... (middle of the gap, edge of the pad) and
    ray X Y U V HALF_WIDTH for each spoke that can exist, from the pad to the pour, and
    thin X Y U V HALF_WIDTH for other copper across the gap, too narrow for a spoke.
    KiCad asks for NEEDED spokes and also counts the thin ones, WANTED of the others are possible.
    Empty if the relief cannot be measured. All in ticks of 50 um.
    """
    import pcbnew as k
    import spokes
    out=[]
    if spokes.hatched(b):
        return out
    k.ZONE_FILLER(b).Fill(b.Zones())
    def ticks(x,y):
        return f'{x/5e4-origin[0]*20:.3f} {y/5e4-origin[1]*20:.3f}'
    def ring(line):
        return ' '.join([str(line.PointCount()),*(ticks(q.x,q.y) for q in (line.CPoint(n) for n in range(line.PointCount())))])
    def strip(part,rim,gap,reach,fill,core):
        """Middle line and half width of copper across the gap, up to the solid pour when it is in reach.

        part is a thin slice in the middle of the gap.
        """
        line=part.Outline(0)
        spots=[line.CPoint(n) for n in range(line.PointCount())]
        x,y=(sum(v)/len(spots) for v in ((q.x for q in spots),(q.y for q in spots)))
        edge=rim.Outline(0).NearestPoint(k.VECTOR2I(int(x),int(y)))
        size=math.hypot(x-edge.x,y-edge.y) or 1
        dx,dy=(x-edge.x)/size,(y-edge.y)/size
        half=max(abs((q.x-x)*dy-(q.y-y)*dx) for q in spots)
        def point(d):
            return k.VECTOR2I(int(edge.x+d*dx),int(edge.y+d*dy))
        way=takewhile(lambda d:fill.Contains(point(d)),range(int(size),int(reach),25000))
        end=next((d for d in way if core.Contains(point(d))),gap)
        return f'{ticks(edge.x,edge.y)} {ticks(*point(end))} {min(200,max(half,10000)/5e4):.3f}'
    need=spokes.required(b)
    near={}
    for p in b.GetPads():
        for layer in (k.F_Cu,k.B_Cu):
            for z in spokes.zones(b,p,layer):
                near.setdefault((spokes.same(z),layer),[]).append(p)
    for z in b.Zones():
        if z.GetIsRuleArea() or z.GetNetCode()<=0:
            continue
        for layer,l in [(k.F_Cu,0),(k.B_Cu,2)]:
            pads=near.get((spokes.same(z),layer))
            if not pads:
                continue
            whole=z.GetFilledPolysList(layer)
            half=max(z.GetMinThickness()//2-1000,0)
            core=k.SHAPE_POLY_SET(whole)
            holes=k.SHAPE_POLY_SET()
            for p in pads:
                holes.BooleanAdd(spokes.shape(p,layer,spokes.relief(p,z,layer)[1]*.9))
            core.BooleanSubtract(holes)
            core.Deflate(half,k.CORNER_STRATEGY_CHAMFER_ALL_CORNERS,2000)
            if not core.OutlineCount():
                continue
            clear=max(clearance*1e6,z.GetLocalClearance() or 0)
            out.append(f'pour {z.GetNetCode()} {l} {clear/5e4:.3f} {half/5e4:.3f}')
            for n in range(core.OutlineCount()):
                out+=['area '+ring(core.Outline(n)),*('area '+ring(core.Hole(n,h)) for h in range(core.HoleCount(n)))]
            for p in pads:
                width,gap=spokes.relief(p,z,layer)
                rim,middle=spokes.shape(p,layer),spokes.shape(p,layer,max(gap,50000)/2)
                centre=p.ShapePos(layer)
                # A big pour is slow to ask point by point. Only its part near the pad matters.
                box,m=rim.BBox(),2*max(gap,50000)+3*width+200000
                left,top,right,bottom=box.GetX()-m,box.GetY()-m,box.GetRight()+m,box.GetBottom()+m
                fill=k.SHAPE_POLY_SET()
                fill.NewOutline()
                for corner in ((left,top),(right,top),(right,bottom),(left,bottom)):
                    fill.Append(*map(int,corner))
                inner=k.SHAPE_POLY_SET(fill)
                fill.BooleanIntersection(whole)
                inner.BooleanIntersection(core)
                lines,crossed=[],[]
                for quarter in range(4):
                    a=math.radians(p.GetThermalSpokeAngleDegrees()+90*quarter+p.GetOrientationDegrees())
                    def point(d,side=0):
                        return k.VECTOR2I(int(centre.x+d*math.cos(a)+side*math.sin(a)),int(centre.y-d*math.sin(a)+side*math.cos(a)))
                    def leave(shape,d):
                        while shape.Contains(point(d)):
                            d+=25000
                        return d
                    start=leave(rim,0)
                    mid=leave(middle,start)
                    # Copper behind a fixed track does not belong to this spoke.
                    way=takewhile(lambda d:fill.Contains(point(d)),range(int(mid),int(mid+gap+2*width),25000))
                    end=next((d for d in way if inner.Contains(point(d))),None)
                    if end and all(fill.Contains(point(mid,t*width)) for t in (-.4,0,.4)):
                        lines.append(f'ray {ticks(*point(start))} {ticks(*point(end))} {width/1e5:.3f}')
                        crossed.append(point(mid))
                band=spokes.shape(p,layer,max(gap,50000)*.51)
                band.BooleanSubtract(spokes.shape(p,layer,max(gap,50000)*.49))
                band.BooleanIntersection(fill)
                spare=[q for q in spokes.islands(band) if not any(q.Collide(c,50000) for c in crossed)]
                spare=sorted(spare,key=lambda q:-q.Area())[:min(8,max(0,band.OutlineCount()-len(lines)))]
                if (lines or spare) and middle.OutlineCount():
                    out+=[f'pad {min(need,len(lines))} {need} {ring(middle.Outline(0))} {ring(rim.Outline(0))}',*lines,
                          *(f'thin {strip(q,rim,gap,2*gap+2*width,fill,inner)}' for q in spare)]
    return out


def living(board):
    """The spokes of a routed board on the outer layers: [(net, layer, start, end, radius, clearance)] in nm.

    Fills the zones. The radius is what spokes.py needs to count the spoke, 80 % of its width.
    """
    import pcbnew as k
    found=[]
    for row in pours(board,(0,0),0):
        kind,*row=row.split()
        if kind=='pour':
            net=board.FindNet(int(row[0])).GetNetname()
            layer={0:k.F_Cu,2:k.B_Cu}[int(row[1])]
            gap=round(float(row[2])*5e4)
        elif kind=='ray':
            x,y,u,v,half=(round(float(a)*5e4) for a in row)
            found.append((net,layer,(x,y),(u,v),int(half*.8),gap))
    return found


class Plan:
    """The files for the router, made beside the compiler. Without them the board is routed as before.

    spokes tells it what to keep, spokes.map makes the way over a spoke dearer from the first pass.
    KiCad cannot interrupt a fill, so the work has its own process.
    """
    def __init__(self,pcb,cfg,out):
        import spokes
        self.file,self.map,self.out = out/'spokes',out/'spokes.map',out
        self.end = time.monotonic()+PREPARE
        self.proc,self.reason = None,None
        previous = os.environ.get('PCB_PREVIOUS')
        if not cfg.get('thermal_spokes',True):
            self.reason = 'off in the settings'
        elif spokes.custom(pcb):
            self.reason = 'project rules change the thermal relief'
        elif previous:
            # A resumed search must go on with the plan it started with.
            if (Path(previous)/'spokes').is_file():
                for file in (self.map,self.file):
                    shutil.copyfile(Path(previous)/file.name,file)
            else:
                self.reason = 'the paused run had none'
        else:
            with (out/'spokes.log').open('x') as log:
                self.proc = subprocess.Popen([sys.executable,'-B',__file__,pcb,out/'grid2.json',self.file,self.map],
                                             stdout=log,stderr=subprocess.STDOUT)

    def __enter__(self):
        return self

    def __exit__(self,*_):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()

    def variables(self):
        """Environment of the router. Empty without a plan."""
        if self.proc:
            if self.proc.poll() is None:
                print('Grid 2 · thermal spokes · filling the bare board',flush=True)
            try:
                code = self.proc.wait(max(0,self.end-time.monotonic()))
                self.reason = {0:None,HATCHED:'a hatched pour is finer than its spokes'}.get(code,f'preparation failed ({code}), see spokes.log')
            except subprocess.TimeoutExpired:
                self.reason = f'no fill of the bare board within {PREPARE} s'
        if not self.reason and not self.file.stat().st_size:
            self.reason = 'no pads with thermal relief'
        if self.reason:
            return {}
        print('Grid 2 · thermal spokes · kept while routing',flush=True)
        return dict(PCB_THERMAL=str(self.map),PCB_SPOKES=str(self.file),PCB_SPOKES_SECONDS=str(REFINE))

    def report(self,failed=None):
        """Say what became of the spokes, in the log and in spokes.json."""
        reason = failed or self.reason
        row = dict(used=not reason)
        if reason:
            row['reason'] = reason
        else:
            lines = [l.split() for l in (self.out/'passes.log').read_text(errors='replace').splitlines() if l.startswith('@spoke_pads ')]
            if lines:
                row.update(zip(('pads','damaged','left'),map(int,lines[-1][1:4])),seconds=float(lines[-1][4]))
        (self.out/'spokes.json').write_text(json.dumps(row,indent=2)+'\n')
        if reason:
            print('Grid 2 · thermal spokes not kept ·',reason,flush=True)
        elif 'pads' in row:
            print(f"Grid 2 · thermal spokes · pads {row['pads']}, damaged {row['damaged']}, left {row['left']} · {row['seconds']:.1f} s",flush=True)


def main(pcb,rules,dest,thermal):
    import pcbnew as k
    import contacts
    import spokes
    began = time.monotonic()
    # The parent may be gone. This works without the interpreter, which a fill can hold.
    faulthandler.dump_traceback_later(PREPARE+10,exit=True)
    board = k.LoadBoard(pcb)
    cfg = json.loads(Path(rules).read_text())
    for track in list(board.GetTracks()):
        board.Delete(track)
    contacts.protect_fills(board,cfg)
    Path(thermal).write_text(''.join(' '.join(map(str,row))+'\n' for row in crossings(board,cfg)[0]))
    rows = pours(board,cfg['origin'],cfg['gap_mm'])
    if not rows and spokes.hatched(board):
        return HATCHED
    # A pour without a pad to keep is of no use to the router.
    text = '\n'.join(rows)+'\n' if any(row.startswith('pad ') for row in rows) else ''
    scratch = Path(dest+'.tmp')
    scratch.write_text(text)
    scratch.replace(dest)
    print(f'{time.monotonic()-began:.1f} s')
    return 0


if __name__=='__main__':
    sys.exit(main(*sys.argv[1:]))
