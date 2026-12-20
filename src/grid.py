"""Experimental router for 4/6/8-layer boards. Only use on a staged copy."""
from project_paths import NATIVE
import multilayer
import argparse
import json
import math
from datetime import date
import shutil
from pathlib import Path
import subprocess
import sys
from collections import defaultdict

from board_outline import Outline
from board_rules import emit_drill
from board_rules import FOUR, resolve
from assist import snapshot, view
from place import k, box, xy
from router import pour
from freeze import verify
from reroute4 import locked_signature, verify_locks

LAYERS = [k.F_Cu,k.In2_Cu,k.B_Cu]


def net_token(name):
    """Encode whitespace for the native text protocol, including literal prefix collisions."""
    if name.startswith('@hex:') or any(c.isspace() for c in name):
        return '@hex:' + name.encode().hex()
    return name


def angled_boxes(center, size, degrees):
    """Outer cover of a rotated rectangle, including narrow corners, in mm."""
    cx, cy = center
    w, h = (v / 2 for v in size)
    a = math.radians(-degrees)
    c, s = math.cos(a), math.sin(a)
    points = [(cx+x*c-y*s, cy+x*s+y*c) for x,y in
              ((-w,-h), (w,-h), (w,h), (-w,h))]
    bottom, top = min(y for _,y in points), max(y for _,y in points)
    count = max(1, math.ceil((top-bottom)/.02))
    for i in range(count):
        lo = bottom + (top-bottom)*i/count
        hi = top if i+1 == count else bottom + (top-bottom)*(i+1)/count
        xs = [x for x,y in points if lo <= y <= hi]
        for (x,y),(u,v) in zip(points,points[1:]+points[:1]):
            for level in (lo,hi):
                if min(y,v) < level < max(y,v):
                    xs.append(x+(u-x)*(level-y)/(v-y))
        yield (min(xs),lo), (max(xs),hi)


def export(b, cfg, out, *, pending=None):
    count=b.GetCopperLayerCount()
    multi=count in (6,8)
    if multi:
        multilayer.check_vias(b)
        layers=multilayer.layer_map(b,cfg)
        ref,plane=multilayer.reference(b,layers)
        cfg['ground_reference']=k.LayerName(ref) if ref is not None else None
    else:
        layers=LAYERS
    through=len(layers)
    if not multi and count!=4:
        raise ValueError('Expected F / GND / signal / B')
    if not multi and not any(not z.GetIsRuleArea() and z.GetNetname()=='GND' and z.IsOnLayer(k.In1_Cu) for z in b.Zones()):
        raise ValueError('Expected an In1.Cu ground plane')
    def ticks(pt):
        return [(v-o)*20 for v,o in zip(pt,origin)]
    def emit(*fields):
        print(*fields,file=out)
    outline = Outline(b).require()
    x0,y0,x1,y1 = outline.bounds
    xs,ys = (x0,x1),(y0,y1)
    origin = cfg.setdefault('origin', [math.floor(min(axis)*20)/20 for axis in (xs,ys)])
    if not isinstance(origin,list) or len(origin)!=2 or not all(
            type(v) in (int,float) and math.isfinite(v) for v in origin):
        raise ValueError('Expected origin [x,y]')
    emit(*(round(v-origin[i//2],6) for i,v in enumerate((min(xs),max(xs),min(ys),max(ys)))))
    if multi:
        emit('!stack',through,int(plane is not None))
    dims=resolve(b,cfg,count)
    if dims!=FOUR:
        emit('@rules',*(dims[key] for key in FOUR))
    from grid_rules import priorities
    ranks=priorities(cfg)
    outline.emit(origin, emit)
    if multi:
        multilayer.barriers(b,layers,ticks,emit)
        if plane is not None:
            for ring in [plane.COutline(0),*[plane.CHole(0,i) for i in range(plane.HoleCount(0))]]:
                emit('plane',0,ring.PointCount(),*(v for i in range(ring.PointCount())
                                                   for v in ticks(k.ToMM(ring.CPoint(i)))))
    if pending is not None and not multi:
        zones = list(b.Zones()) + [z for f in b.GetFootprints() for z in f.Zones()]
        # The enlarged mount obstacles below already protect these entire boxes.
        mounts={tuple(box(p)) for fp in b.GetFootprints() if fp.GetReference() not in pending
                for p in fp.Pads() if fp.GetReference()+'.'+p.GetNumber() in cfg['mounts']}
        if any(z.GetIsRuleArea() and (z.GetDoNotAllowTracks() or
               (z.GetDoNotAllowVias() and tuple(box(z)) not in mounts))
               for z in zones):
            raise ValueError('escape does not support track/via keepouts')
        planes = [z for z in b.Zones() if not z.GetIsRuleArea()
                  and z.IsOnLayer(k.In1_Cu) and z.GetNetname()=='GND']
        if len(planes)!=1:
            raise ValueError('escape expects one GND plane on In1.Cu')
        poly=planes[0].Outline()
        if not poly.OutlineCount():
            raise ValueError('Empty GND plane')
        for index in range(poly.OutlineCount()):
            for ring in [poly.COutline(index), *[poly.CHole(index,i) for i in range(poly.HoleCount(index))]]:
                emit('plane',0,ring.PointCount(),*(v for i in range(ring.PointCount())
                                                   for v in ticks(k.ToMM(ring.CPoint(i)))))
    def kind(n):
        return 1 if n in cfg['power'] else 2 if n in cfg['digital'] else 0
    def shape(p,z,a,c,r=0,rect=0):
        n=p.GetNetname()
        special=1 if n in cfg['sensitive'] else 2 if n in cfg['pair'] else 0
        emit('s',p.GetNetCode() or -1,kind(n),z,*ticks(a),*ticks(c),r,rect,special)
    groups=defaultdict(list)
    def pad(p,z,ref):
        i,j=map(round,ticks(xy(p)))
        groups[p.GetNetname()].append((p.GetNetCode(),i,j,z,ref))
    fixed={t.GetNetname() for t in b.GetTracks()} - set(cfg['partial'])
    for f in b.GetFootprints():
        if pending and f.GetReference() in pending:
            continue
        for p in f.Pads():
            n=p.GetNetname()
            ref=f.GetReference()+'.'+p.GetNumber()
            if multi and not p.GetDrillSize().x and not (p.IsOnLayer(k.F_Cu) or p.IsOnLayer(k.B_Cu)):
                if p.GetNetname():
                    raise ValueError('Internal-only pad: '+ref)
                continue
            z=through if p.GetDrillSize().x else (through-1 if p.IsOnLayer(k.B_Cu) else 0)
            if p.GetDrillSize().x:
                emit_drill(b,p,emit,ticks)
            bb=box(p)
            if ref in cfg['mounts']:
                shape(p,z,bb[:2],bb[2:],.095,1)
            if p.GetShape()==k.PAD_SHAPE_CIRCLE:
                shape(p,z,xy(p),xy(p),(bb[2]-bb[0])/2)
            elif multi and p.GetShape()==k.PAD_SHAPE_CUSTOM and z!=through:
                for low,high in multilayer.custom_boxes(p,layers[z]):
                    shape(p,z,low,high,0,1)
            elif (p.GetOrientationDegrees() % 90 and not p.GetDrillSize().x
                  and p.GetShape() in (k.PAD_SHAPE_RECT, k.PAD_SHAPE_ROUNDRECT, k.PAD_SHAPE_OVAL)):
                for low, high in angled_boxes(k.ToMM(p.ShapePos(layers[z])), k.ToMM(p.GetSize()),
                                               p.GetOrientationDegrees()):
                    shape(p,z,low,high,0,1)
            else:
                shape(p,z,bb[:2],bb[2:],0,1)
            if n and n not in fixed and ref not in cfg['connected']:
                pad(p,z,ref)
    for t in b.GetTracks():
        via=t.GetClass()=='PCB_VIA'
        if not t.IsLocked() or t.GetClass() not in ('PCB_TRACK','PCB_VIA'):
            raise ValueError('Only locked straight tracks and through vias may be present')
        if via:
            emit_drill(b,t,emit,ticks)
        if not via and t.GetLayer() not in layers:
            raise ValueError('Locked track on reserved layer '+k.LayerName(t.GetLayer()))
        shape(t,through if via else layers.index(t.GetLayer()),xy(t),k.ToMM(t.GetEnd()),
              k.ToMM(t.GetWidth(k.F_Cu) if via else t.GetWidth())/2)
        if via and t.GetNetname() in cfg['partial']:
            pad(t,through,'fixed')
    for n,v in sorted(groups.items()):
        if len(v)<2 and (n!='GND' or (multi and plane is None)):
            continue
        emit('n',v[0][0],kind(n),net_token(n))
        if n in ranks:
            emit('priority',ranks[n])
        if n in cfg['partial'] and n!='GND':
            # All existing vias on a partial supply are connected by its locked ring.
            roots=[i for i in v if i[-1]=='fixed']
            if not roots:
                raise ValueError('Missing supply root')
            v=[i for i in v if i[-1]!='fixed']+[roots[-1]]
        for code,x,y,z,ref in sorted(v,key=lambda a:a[-1].startswith(tuple(cfg['start']))):
            emit('p',x,y,z,ref)


def apply(board, origin, paths, cfg=None):
    count=board.GetCopperLayerCount()
    layers=multilayer.layer_map(board,cfg or {}) if count in (6,8) else LAYERS
    dims=resolve(board,cfg or {},count)
    ox,oy=[round(c*1e6) for c in origin]
    for row in paths:
        n,w,*pts=row.split()
        if n.startswith('@hex:'):
            n=bytes.fromhex(n[5:]).decode()
        v=list(map(int,pts))
        prev=None
        for x,y,z in zip(v[::3],v[1::3],v[2::3]):
            q=k.VECTOR2I(x*50000+ox,y*50000+oy)
            if not 0<=z<=len(layers):
                raise ValueError('Invalid path layer index')
            if z==len(layers):
                t=k.PCB_VIA(board)
                t.SetPosition(q)
                t.SetWidth(k.FromMM(dims['via_mm']))
                t.SetDrill(k.FromMM(dims['drill_mm']))
                prev=None
            else:
                if prev is None:
                    prev=q
                    continue
                t=k.PCB_TRACK(board)
                t.SetStart(prev)
                t.SetEnd(q)
                t.SetLayer(layers[z])
                t.SetWidth(int(w)*1000)
                prev=q
            t.SetNet(board.FindNet(n))
            board.Add(t)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('--seed',type=int,default=61)
    parser.add_argument('--no-pour', action='store_true', help='Keep the existing planes only')
    args=parser.parse_args()
    out=args.out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    root=args.stage.resolve().parent
    cfg=json.loads((root/'grid.json').read_text())
    frozen=json.loads((root/'critical.json').read_text())
    b=k.LoadBoard(str(args.stage.resolve()))
    locks=locked_signature(b)
    initial = view(b,{})
    resolve(b,cfg,b.GetCopperLayerCount(),out)
    verify(b,frozen)
    with (out/'input').open('x') as stream:
        export(b,cfg,stream)
    (out/'grid.json').write_text(json.dumps(cfg, indent=2, ensure_ascii=False)+'\n')
    if b.GetCopperLayerCount() in (6,8):
        mapping={key:cfg[key] for key in ('signal_layers','reserved_layers','ground_reference')}
        mapping['via_type']='through'
        (out/'layer-map.json').write_text(json.dumps(mapping,indent=2)+'\n')
    binary=out/'router'
    subprocess.run(['g++','-O3','-std=c++17',NATIVE/'grid.cpp','-o',binary],check=True)
    from run_state import engine
    result=engine([binary,out/'paths',str(args.seed)],out)
    if result.returncode:
        with (out/'passes.log').open() as log:
            print(''.join(log.readlines()[:3]).strip(),file=sys.stderr)
        parser.exit(1,f"Routing failed ({result.returncode}). See {out/'passes.log'}\n")
    with (out/'paths').open() as lines:
        apply(b,cfg['origin'],lines,cfg)
    if not args.no_pour and b.GetCopperLayerCount()==4:
        pour(b,json.loads((root/'routing.json').read_text())['pour'])
    k.ZONE_FILLER(b).Fill(b.Zones())
    verify(b,frozen)
    verify_locks(b,locks)
    pcb=snapshot(args.stage.resolve(),out)
    pcb.rename(str(pcb)+'.bak-'+date.today().strftime('%Y%m%d')+'-grid')
    k.SaveBoard(str(pcb),b)
    shutil.copy2(pcb,str(pcb)+date.today().strftime('.bak-%Y%m%d-refill'))
    subprocess.run(['kicad-cli','pcb','drc','--refill-zones','--save-board',
                    '--all-track-errors','--format','json','-o',out/'refill.json',pcb],check=True)
    from thermal_guard import protect
    if b.GetCopperLayerCount()==4:
        protect(pcb,resolve(b,cfg,4),set(frozen['copper']) | set(cfg['partial']))
    saved=k.LoadBoard(str(pcb))
    verify(saved,frozen)
    verify_locks(saved,locks)
    final=view(saved,{})
    if any(initial[key]!=final[key] for key in ('parts','pad_shapes')):
        raise ValueError("Footprint or pad changed")
    audit = subprocess.run([sys.executable,'-B',Path(__file__).with_name('assist.py'),pcb,out/'report',
                    '--profile',root/'profile.json','--frozen',root/'critical.json'])
    if audit.returncode:
        raise SystemExit(audit.returncode)


if __name__=='__main__':
    main()
