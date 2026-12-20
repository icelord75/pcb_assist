"""Physical KiCad stack and ordered signal-layer indices for Grid 6/8."""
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
    if len(copper) not in (6,8):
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


def barriers(board,layers,ticks,emit):
    for z in list(board.Zones())+[z for fp in board.GetFootprints() for z in fp.Zones()]:
        if not z.GetIsRuleArea():
            continue
        # Conservative rectangle even for irregular or rotated keepouts.
        bb=z.GetBoundingBox()
        a=ticks((k.ToMM(bb.GetLeft()),k.ToMM(bb.GetTop())))
        b=ticks((k.ToMM(bb.GetRight()),k.ToMM(bb.GetBottom())))
        if z.GetDoNotAllowVias():
            emit('keep',0,0,1,*a,*b)
        if z.GetDoNotAllowTracks():
            for index,layer in enumerate(layers):
                if z.IsOnLayer(layer):
                    emit('keep',index,1,0,*a,*b)


def check_vias(board):
    for via in board.GetTracks():
        if via.GetClass()=='PCB_VIA' and (via.TopLayer()!=k.F_Cu or via.BottomLayer()!=k.B_Cu
                                         or via.GetViaType()!=k.VIATYPE_THROUGH):
            raise ValueError('Grid 6/8 supports through vias only')


def custom_boxes(pad,layer):
    """Cover actual custom copper with horizontal strips, conservatively filling holes."""
    poly=pad.GetEffectivePolygon(layer,k.ERROR_OUTSIDE)
    if not poly or not poly.OutlineCount():
        raise ValueError('No copper outline for custom pad '+pad.GetNumber())
    for i in range(poly.OutlineCount()):
        chain=poly.COutline(i)
        points=[k.ToMM(chain.CPoint(j)) for j in range(chain.PointCount())]
        low=min(y for x,y in points)
        top=max(y for x,y in points)
        while low<top:
            high=min(top,low+.01)
            xs=[x for x,y in points if low<=y<=high]
            for (x,y),(u,v) in zip(points,points[1:]+points[:1]):
                for level in (low,high):
                    if min(y,v)<level<max(y,v):
                        xs.append(x+(u-x)*(level-y)/(v-y))
            yield (min(xs),low),(max(xs),high)
            low=high
