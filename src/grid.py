"""Experimental router for 4/6/8-layer boards. Only use on a staged copy."""
from project_paths import NATIVE
import multilayer
import pad_clearance
import argparse
import json
import math
from datetime import date
import shutil
from pathlib import Path
import subprocess
import desktop_runtime
import sys
from collections import Counter,defaultdict

from board_outline import Outline
from board_rules import emit_drill
from board_rules import FOUR, resolve
from assist import changed, snapshot, view
from place import k, box, xy
from router import pour
from freeze import verify
from references import check_refs
from reroute4 import locked_signature, verify_locks

LAYERS = [k.F_Cu,k.In2_Cu,k.B_Cu]
OUTER = ['F.Cu','B.Cu']


def signals(cfg):
    """KiCad layers behind the native indices of a four-layer board."""
    return [k.F_Cu,k.B_Cu] if cfg.get('signal_layers')==OUTER else LAYERS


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
    multi=count in (6,8) or (count==4 and cfg.get('signal_layers')==OUTER)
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
    rows=[]
    def emit(*fields):
        rows.append(fields)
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
    multilayer.barriers(b,layers,ticks,emit,pending or ())
    if pending is not None and not multi and sum(
            not z.GetIsRuleArea() and z.IsOnLayer(k.In1_Cu) and z.GetNetname()=='GND' for z in b.Zones())!=1:
        raise ValueError('escape expects one GND plane on In1.Cu')
    ground,rings=ref if multi else k.In1_Cu,[]
    if not multi or plane is not None:
        rings=multilayer.ground_area(b,ground,pending or ())
        if rings is None or (pending is not None and not rings):
            raise ValueError('Empty GND plane')
        for ring in rings:
            emit('plane',0,len(ring),*(v for point in ring for v in ticks(point)))
    # Inner copper keeps at least the .125 mm that the router reserves for vias.
    margin=max(.125,*(dims[key] for key in dims if key.endswith('gap_mm')))
    multilayer.emit_graphics(b,{layer:i for i,layer in enumerate(layers)},margin,
                             max(.15,dims['width_mm'])/2,ticks,emit,pending or ())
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
    copper=list(b.GetEnabledLayers().CuStack())
    def on_plane(item):
        return bool(rings) and item.IsOnLayer(ground) and multilayer.inside(rings,xy(item))
    # The plane already holds a blind ground via and the pad it stands in.
    grounded={t.m_Uuid.AsString():t for t in b.GetTracks() if t.GetClass()=='PCB_VIA' and t.GetNetname()=='GND'
              and 'GND' in cfg['partial'] and not multilayer.is_through(t) and on_plane(t)}
    members=Counter(p.GetNetname() for f in b.GetFootprints() if not pending or f.GetReference() not in pending
                    for p in f.Pads() if any(p.IsOnLayer(l) for l in copper))
    for f in b.GetFootprints():
        if pending and f.GetReference() in pending:
            continue
        for p in f.Pads():
            n=p.GetNetname()
            ref=f.GetReference()+'.'+p.GetNumber()
            drilled=p.GetDrillSize().x
            if not drilled and not any(p.IsOnLayer(l) for l in copper):
                # Stencil and mask openings hold no copper, even when they carry a net.
                for net,layer,low,high in multilayer.openings(b,p):
                    emit('s',net,0,layers.index(layer),*ticks(low),*ticks(high),0,1,0)
                continue
            sides=[through] if drilled else [i for i,l in enumerate(layers) if p.IsOnLayer(l)]
            if not drilled:
                for layer in copper:
                    if p.IsOnLayer(layer) and layer not in layers:
                        multilayer.reserve(multilayer.outline_of(p,layer),max(margin,pad_clearance.local(p)/1e6),ticks,emit)
            if not sides:
                # Only a pad that still needs a track is a problem. A ground pad lies in its plane.
                if (n and members[n]>1 and n not in fixed and ref not in cfg['connected']
                        and not (n=='GND' and on_plane(p))):
                    raise ValueError('Internal-only pad: '+ref)
                continue
            if drilled:
                emit_drill(b,p,emit,ticks)
            bb=box(p)
            for z in sides:
                layer=k.F_Cu if z==through else layers[z]
                if ref in cfg['mounts']:
                    shape(p,z,bb[:2],bb[2:],.095,1)
                if p.GetShape(layer)==k.PAD_SHAPE_CIRCLE and not (drilled and p.Padstack().Mode()!=k.PADSTACK.MODE_NORMAL):
                    center=k.ToMM(p.ShapePos(layer))
                    shape(p,z,center,center,(bb[2]-bb[0])/2 if drilled else k.ToMM(p.GetSize(layer).x)/2)
                elif p.GetShape(layer)==k.PAD_SHAPE_CUSTOM and z!=through:
                    for low,high in multilayer.custom_boxes(p,layer):
                        shape(p,z,low,high,0,1)
                elif (p.GetOrientationDegrees() % 90 and not drilled
                      and p.GetShape(layer) in (k.PAD_SHAPE_RECT, k.PAD_SHAPE_ROUNDRECT, k.PAD_SHAPE_OVAL)):
                    for low, high in angled_boxes(k.ToMM(p.ShapePos(layer)), k.ToMM(p.GetSize(layer)),
                                                   p.GetOrientationDegrees()):
                        shape(p,z,low,high,0,1)
                else:
                    shape(p,z,bb[:2],bb[2:],0,1)
            z=sides[0]
            if n and n not in fixed and ref not in cfg['connected'] and not (n=='GND' and any(
                    p.HitTest(t.GetPosition()) and any(p.IsOnLayer(l) and t.IsOnLayer(l) for l in copper)
                    for t in grounded.values())):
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
              k.ToMM(multilayer.via_width(b,t) if via else t.GetWidth())/2)
        if via and t.GetNetname() in cfg['partial'] and t.m_Uuid.AsString() not in grounded:
            if not multilayer.is_through(t):
                raise ValueError('A partial net needs a through via: '+t.GetNetname())
            pad(t,through,'fixed')
    groups={n:v for n,v in sorted(groups.items()) if len(v)>1 or (n=='GND' and not (multi and plane is None))}
    pad_clearance.emit_clearances(
        [p for f in b.GetFootprints() if f.GetReference() not in (pending or ()) for p in f.Pads()],
        [(code,kind(n),x,y,z) for n,v in groups.items() for code,x,y,z,_ in v],rows,outline,dims['edge_mm'],
        {layer:i for i,layer in enumerate(layers)},[dims[key] for key in ('gap_mm','power_gap_mm','digital_gap_mm')],
        max(.15,dims['width_mm']),ticks,emit)
    for n,v in groups.items():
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
    mapped=count in (6,8) or (count==4 and (cfg or {}).get('signal_layers')==OUTER)
    layers=multilayer.layer_map(board,cfg or {}) if mapped else LAYERS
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
    check_refs(b,cfg,json.loads((root/'profile.json').read_text()))
    initial = view(b,{})
    resolve(b,cfg,b.GetCopperLayerCount(),out)
    verify(b,frozen)
    if not args.no_pour and b.GetCopperLayerCount()==4:
        # Before the export: a ground pour can join the parts of a divided plane.
        pour(b,json.loads((root/'routing.json').read_text())['pour'])
    with (out/'input').open('x') as stream:
        export(b,cfg,stream)
    (out/'grid.json').write_text(json.dumps(cfg, indent=2, ensure_ascii=False)+'\n')
    if b.GetCopperLayerCount() in (6,8):
        mapping={key:cfg[key] for key in ('signal_layers','reserved_layers','ground_reference')}
        mapping['via_type']='through'
        (out/'layer-map.json').write_text(json.dumps(mapping,indent=2)+'\n')
    binary=out/'router'
    binary=desktop_runtime.program(NATIVE/'grid.cpp',binary)
    from run_state import engine
    result=engine([binary,out/'paths',str(args.seed)],out)
    if result.returncode:
        with (out/'passes.log').open() as log:
            print(''.join(log.readlines()[:3]).strip(),file=sys.stderr)
        parser.exit(1,f"Routing failed ({result.returncode}). See {out/'passes.log'}\n")
    with (out/'paths').open() as lines:
        apply(b,cfg['origin'],lines,cfg)
    k.ZONE_FILLER(b).Fill(b.Zones())
    verify(b,frozen)
    verify_locks(b,locks)
    pcb=snapshot(args.stage.resolve(),out)
    pcb.rename(str(pcb)+'.bak-'+date.today().strftime('%Y%m%d')+'-grid')
    k.SaveBoard(str(pcb),b)
    shutil.copy2(pcb,str(pcb)+date.today().strftime('.bak-%Y%m%d-refill'))
    subprocess.run(['kicad-cli','pcb','drc','--refill-zones','--save-board',
                    '--all-track-errors','--format','json','-o',out/'refill.json',pcb],check=True,timeout=900)
    from thermal_guard import protect
    if b.GetCopperLayerCount()==4:
        protect(pcb,resolve(b,cfg,4),set(frozen['copper']) | set(cfg['partial']))
    saved=k.LoadBoard(str(pcb))
    verify(saved,frozen)
    verify_locks(saved,locks)
    final=view(saved,{})
    if changed(initial,final,'parts','pad_shapes'):
        raise ValueError("Footprint or pad changed")
    audit = subprocess.run([sys.executable,'-B',Path(__file__).with_name('assist.py'),pcb,out/'report',
                    '--profile',root/'profile.json','--frozen',root/'critical.json'])
    if audit.returncode:
        raise SystemExit(audit.returncode)


if __name__=='__main__':
    main()
