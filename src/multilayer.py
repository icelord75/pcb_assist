"""Physical KiCad stack, keepouts and fixed copper for the grid routers."""
import math
import pcbnew as k


def inspect(board):
    copper=list(board.GetEnabledLayers().CuStack())
    tracks={t.GetLayer() for t in board.GetTracks() if t.GetClass()!='PCB_VIA'}
    signals=[]
    reserved={}
    for layer in copper:
        name=k.LayerName(layer)
        pours=sorted({z.GetNetname() for z in board.Zones() if not z.GetIsRuleArea() and z.IsOnLayer(layer)})
        if layer not in (k.F_Cu,k.B_Cu) and pours and layer not in tracks:
            reserved[name]=pours
        else:
            signals.append(name)
    return dict(signal_layers=signals,planes=reserved)


def layer_map(board,cfg):
    copper=list(board.GetEnabledLayers().CuStack())
    if len(copper)==4:
        if cfg.get('signal_layers')!=['F.Cu','B.Cu']:
            raise ValueError('Explicit four-layer mapping requires outer signals only')
    elif len(copper) not in (6,8):
        raise ValueError('Expected 6 or 8 copper layers')
    names=cfg.get('signal_layers')
    if names is None:
        names=inspect(board)['signal_layers']
    if not isinstance(names,list):
        raise ValueError('Expected a signal_layers list')
    layers=[layer for layer in copper if k.LayerName(layer) in names]
    if (not names or names[0]!='F.Cu' or names[-1]!='B.Cu'
            or names!=[k.LayerName(layer) for layer in layers]):
        raise ValueError('Expected ordered signal_layers from F.Cu to B.Cu')
    cfg['signal_layers']=names
    cfg['reserved_layers']=[k.LayerName(l) for l in copper if l not in layers]
    return layers


def reference(board,layers):
    for layer in board.GetEnabledLayers().CuStack():
        if layer in layers:
            continue
        zones=[z for z in board.Zones() if not z.GetIsRuleArea() and z.IsOnLayer(layer)]
        if len(zones)==1 and zones[0].GetNetname()=='GND' and zones[0].Outline().OutlineCount()==1:
            return layer,zones[0].Outline()
    return None,None


def corners(chain):
    return [k.ToMM(chain.CPoint(i)) for i in range(chain.PointCount())]


def strips(poly,step=.02):
    """Cover outlines minus their holes with boxes in mm. Slanted edges widen a box, never narrow it."""
    for index in range(poly.OutlineCount()):
        edges=[]
        for chain in [poly.COutline(index),*[poly.CHole(index,i) for i in range(poly.HoleCount(index))]]:
            points=corners(chain)
            edges+=[sorted(edge,key=lambda p: p[1]) for edge in zip(points,points[1:]+points[:1])
                    if edge[0][1]!=edge[1][1]]
        edges.sort(key=lambda e: e[0][1])
        levels=sorted({y for edge in edges for _,y in edge})
        active=[]
        for low,high in zip(levels,levels[1:]):
            active=[e for e in active if e[1][1]>low]
            while edges and edges[0][0][1]<=low:
                active.append(edges.pop(0))
            slanted=any(p[0]!=q[0] for p,q in active)
            rows=max(1,math.ceil((high-low)/step)) if slanted else 1
            def across(edge,y):
                (x,v),(u,w)=edge
                return x+(u-x)*(y-v)/(w-v)
            for i in range(rows):
                y=low+(high-low)*i/rows
                v=high if i+1==rows else low+(high-low)*(i+1)/rows
                # No edge starts, ends or crosses another one inside a row.
                row=sorted(active,key=lambda e: across(e,(y+v)/2))
                for left,right in zip(row[::2],row[1::2]):
                    yield (min(across(left,y),across(left,v)),y),(max(across(right,y),across(right,v)),v)


def rule_areas(board,skip=()):
    zones=list(board.Zones())+[z for fp in board.GetFootprints() if fp.GetReference() not in skip
                               for z in fp.Zones()]
    return [z for z in zones if z.GetIsRuleArea()]


def barriers(board,layers,ticks,emit,skip=()):
    copper=list(board.GetEnabledLayers().CuStack())
    for z in rule_areas(board,skip):
        if not any(z.IsOnLayer(layer) for layer in copper):
            continue
        # A through via crosses every layer, so one forbidding copper layer is enough.
        kinds=[(0,0,1)] if z.GetDoNotAllowVias() else []
        if z.GetDoNotAllowTracks():
            kinds+=[(index,1,0) for index,layer in enumerate(layers) if z.IsOnLayer(layer)]
        if kinds:
            for low,high in strips(z.Outline()):
                for kind in kinds:
                    emit('keep',*kind,*ticks(low),*ticks(high))


def ground_fill(board,layer,skip=()):
    """Ground that KiCad can fill on a layer. None for zones without an outline."""
    zones=[z for z in board.Zones() if not z.GetIsRuleArea() and z.IsOnLayer(layer)]
    ground=[z for z in zones if z.GetNetname()=='GND']
    area=k.SHAPE_POLY_SET()
    for z in ground:
        area.BooleanAdd(z.Outline())
    if not area.OutlineCount():
        return None
    for z in zones+rule_areas(board,skip):
        if not z.IsOnLayer(layer) or (not z.GetIsRuleArea() and z.GetNetname()=='GND'):
            continue
        if z.GetIsRuleArea():
            if not z.GetDoNotAllowZoneFills():
                continue
            gap=0
        else:
            if all(z.GetAssignedPriority()<g.GetAssignedPriority() for g in ground):
                continue
            gap=max([z.GetLocalClearance() or 0,*[g.GetLocalClearance() or 0 for g in ground]])
        cut=k.SHAPE_POLY_SET(z.Outline())
        cut.Inflate(gap+max(g.GetMinThickness() for g in ground),k.CORNER_STRATEGY_ROUND_ALL_CORNERS,5000)
        area.BooleanSubtract(cut)
    return area


def pieces(area):
    """One polygon set per connected part."""
    result=[]
    for i in range(area.OutlineCount() if area else 0):
        part=k.SHAPE_POLY_SET()
        part.AddOutline(area.COutline(i))
        for j in range(area.HoleCount(i)):
            part.AddHole(area.CHole(i,j))
        result.append(part)
    return result


def ground_area(board,layer,skip=()):
    """Rings in mm where a barrel reaches the common ground of a plane.

    That is the largest part of the plane with ground pads, plus the places where a barrel in another part
    also meets a ground pour that leads back. Empty for zones without an outline,
    None when other areas leave no ground at all."""
    area=ground_fill(board,layer,skip)
    if area is None:
        return []
    parts=pieces(area)
    if not parts:
        return None
    if len(parts)>1:
        points=[p.GetPosition() for fp in board.GetFootprints() if fp.GetReference() not in skip
                for p in fp.Pads() if p.GetNetname()=='GND']
        points+=[t.GetPosition() for t in board.GetTracks()
                 if t.GetClass()=='PCB_VIA' and t.GetNetname()=='GND' and is_through(t)]
        def used(part):
            return any(part.Contains(p) for p in points)
        parts.sort(key=lambda part: (used(part),part.Area()),reverse=True)
        pours=[pour for other in board.GetEnabledLayers().CuStack() if other!=layer
               for pour in pieces(ground_fill(board,other,skip))]
        def common(part,pour):
            both=k.SHAPE_POLY_SET(part)
            both.BooleanIntersection(pour)
            return both
        area=parts[0]
        while True:
            # A pour leads back only where some ground pad brings a barrel to both.
            live=[used(common(area,pour)) for pour in pours]
            if not any(live):
                break
            for pour,found in zip(pours,live):
                if found:
                    for part in parts[1:]:
                        area.BooleanAdd(common(part,pour))
            pours=[pour for pour,found in zip(pours,live) if not found]
    # Copy the points now: the chains live inside the temporary polygon set.
    return [corners(ring) for i in range(area.OutlineCount())
            for ring in [area.COutline(i),*[area.CHole(i,j) for j in range(area.HoleCount(i))]]]


def inside(rings,point):
    x,y=point
    return sum((v>y)!=(w>y) and x<a+(y-v)*(b-a)/(w-v) for ring in rings
               for (a,v),(b,w) in zip(ring,ring[1:]+ring[:1]))%2==1


def outline_of(item,layer):
    poly=k.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(poly,layer,0,5000,k.ERROR_OUTSIDE)
    poly.Simplify()  # Overlapping strokes would cancel each other in strips().
    return poly


def graphics(board,margin,skip=()):
    """Copper lines, shapes and text as (layer, net code or -1, polygon)."""
    fps=[fp for fp in board.GetFootprints() if fp.GetReference() not in skip]
    items=[(None,t) for t in board.GetDrawings()]
    items+=[(fp,t) for fp in fps for t in [*fp.GetFields(),*fp.GraphicalItems()]]
    copper=list(board.GetEnabledLayers().CuStack())
    for fp,item in items:
        on=[layer for layer in copper if item.IsOnLayer(layer)]
        if not on or item.GetClass() in ('PCB_REFERENCE_IMAGE','PCB_POINT') or (
                hasattr(item,'IsVisible') and not item.IsVisible()):
            continue
        net=item.GetNetCode() if hasattr(item,'GetNetCode') else 0
        for layer in on:
            poly=outline_of(item,layer)
            if item.GetClass().startswith('PCB_DIM_'):
                item.TransformTextToPolySet(poly,0,5000,k.ERROR_OUTSIDE)  # Its shape is the lines only.
                poly.Simplify()
            if item.GetClass()=='BARCODE':
                poly.Inflate(k.FromMM(1),k.CORNER_STRATEGY_ROUND_ALL_CORNERS,5000)  # KiCad's default separation.
            if fp is not None and fp.IsNetTie():
                # KiCad lets the tied nets reach their own pads through this copper.
                for pad in fp.Pads():
                    if pad.IsOnLayer(layer):
                        near=outline_of(pad,layer)
                        near.Inflate(k.FromMM(margin),k.CORNER_STRATEGY_ROUND_ALL_CORNERS,5000)
                        poly.BooleanSubtract(near)
            yield layer,net or -1,poly


def emit_graphics(board,indices,gap,width,ticks,emit,skip=()):
    """indices: native signal index of every routable KiCad layer."""
    for layer,net,poly in graphics(board,gap+width,skip):
        if layer in indices:
            for low,high in strips(poly,.05):
                emit('s',net,0,indices[layer],*ticks(low),*ticks(high),0,1,0)
        else:
            reserve(poly,gap,ticks,emit)


def reserve(poly,gap,ticks,emit):
    """Copper on a layer without tracks only limits the barrels of through vias."""
    for low,high in strips(poly,.05):
        emit('keep',0,0,1,*ticks([v-gap for v in low]),*ticks([v+gap for v in high]))


def aperture_owner(board,pad,mask,layer):
    """Net under a mask opening without copper: -1 for none, None if several nets share it."""
    opening=outline_of(pad,mask)
    nets=set()
    for other in board.GetPads():
        if other.IsOnLayer(layer) and other.GetBoundingBox().Intersects(pad.GetBoundingBox()):
            common=outline_of(other,layer)
            common.BooleanIntersection(opening)
            if common.OutlineCount():
                nets.add(other.GetNetCode() or -1)
    return next(iter(nets)) if len(nets)==1 else None if nets else -1


def openings(board,pad):
    """Mask openings of a pad without copper. Tracks of two nets inside one would be bridged."""
    for mask,layer in ((k.F_Mask,k.F_Cu),(k.B_Mask,k.B_Cu)):
        if pad.IsOnLayer(mask):
            net=aperture_owner(board,pad,mask,layer)
            if net is not None:
                for low,high in strips(outline_of(pad,mask)):
                    yield net,layer,low,high


def is_through(via):
    return via.TopLayer()==k.F_Cu and via.BottomLayer()==k.B_Cu and via.GetViaType()==k.VIATYPE_THROUGH


def check_vias(board):
    for via in board.GetTracks():
        if via.GetClass()=='PCB_VIA' and not is_through(via):
            raise ValueError('Grid 6/8 supports through vias only')


def via_width(board,via):
    """Widest copper of the padstack, because one through obstacle covers every layer."""
    return max(via.GetWidth(layer) for layer in board.GetEnabledLayers().CuStack())


def custom_boxes(pad,layer):
    """Cover the actual custom copper, including its bays and holes."""
    poly=pad.GetEffectivePolygon(layer,k.ERROR_OUTSIDE)
    if not poly or not poly.OutlineCount():
        raise ValueError('No copper outline for custom pad '+pad.GetNumber())
    return strips(poly)
