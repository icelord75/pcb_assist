"""Return-path screening using filled copper islands. Distances in mm."""
from collections import defaultdict
import math
import pcbnew as k


def options(raw):
    cfg=dict(via_mm=.5,drill_mm=.2,pitch_mm=3.,limit=10)
    if not isinstance(raw,dict) or raw.keys()-cfg.keys():
        raise ValueError('Unknown ground stitching options')
    cfg.update(raw)
    if (type(cfg['limit']) is not int or not 1<=cfg['limit']<=250 or
        any(type(x) not in (int,float) or not math.isfinite(x) for x in cfg.values()) or
        not .1<=cfg['drill_mm']<cfg['via_mm']<=2 or
        not max(.5,cfg['via_mm']+.2)<=cfg['pitch_mm']<=100):
        raise ValueError('Check via diameter, drill, spacing and via limit')
    return cfg


def classify(refs,bridges,radius):
    """Each reference is a set of (net, layer, zone UUID, island) tuples."""
    if len(refs)<2 or not all(refs):
        return 'unknown',None
    if set.intersection(*refs):
        return 'shared',None
    for i,(dist,islands) in enumerate(bridges):
        if all(group & islands for group in refs):
            return ('near' if dist<=radius else 'far'),i
    return 'missing',None


def planes(board,names):
    result=[]
    for z in board.Zones():
        if z.GetIsRuleArea():
            continue
        if z.GetNetname() not in names:
            continue
        for layer in z.GetLayerSet().CuStack():
            poly=z.GetFilledPolysList(layer)
            if poly.OutlineCount():
                result.append((z.GetNetname(),layer,z.m_Uuid.AsString(),poly))
    return result


def islands(zones,pos,layer=None):
    return {(n,l,key,i) for n,l,key,p in zones if layer is None or layer==l
            if p.Contains(pos) for i in range(p.OutlineCount()) if p.Contains(pos,i)}


def xy(v):
    return list(k.ToMM(v.GetPosition()))


def examine(board,cfg):
    board.BuildConnectivity()
    conn=board.GetConnectivity()
    stack=list(board.GetEnabledLayers().CuStack())
    zones=planes(board,cfg['ground'])
    selected=set(cfg['analog']+cfg['digital'])
    radius=cfg['return_mm']
    branches=defaultdict(list)
    grounds=[]
    signals=[]
    name=board.GetLayerName
    for t in board.GetTracks():
        net=t.GetNetname()
        if net not in selected and net not in cfg['ground']:
            continue
        if t.GetClass()=='PCB_VIA':
            layers=[l for l in stack if t.IsOnLayer(l) and conn.IsConnectedOnLayer(t,l)]
            if net in cfg['ground']:
                ids={a for a in islands(zones,t.GetPosition()) if a[0]==net and a[1] in layers}
                grounds.append((dict(net=net,xy=xy(t),layers=list(map(name,layers)),
                                     fills=sorted({name(a[1]) for a in ids}),locked=t.IsLocked()),ids))
            elif net in selected:
                signals.append((t,layers))
        elif net in selected:
            a,b=tuple(t.GetStart()),tuple(t.GetEnd())
            for u,v in ((a,b),(b,a)):
                branches[net,t.GetLayer(),u].append(v)
    grounds.sort(key=lambda pair:(pair[0]['net'],pair[0]['xy']))
    for v,_ in grounds:
        v['spacing']=min((math.dist(v['xy'],w['xy']) for w,_ in grounds
                          if w is not v and w['net']==v['net']),default=None)
        v['incomplete']=len(v['layers'])<2
    via_points={(t.GetNetname(),tuple(t.GetPosition())) for t,_ in signals}
    rows=[]
    for t,layers in signals:
        a=tuple(t.GetPosition())
        pos=xy(t)
        net=t.GetNetname()
        refs=[]
        for layer in layers:
            targets=branches[net,layer,a]
            if not targets:
                refs.append(set())
            for b in targets:
                # Walk short collinear splits and bends up to the next junction.
                group=set()
                u,v=a,b
                walked=0
                seen={a}
                while v not in seen and walked<1500000:
                    span=math.dist(u,v)
                    if not span:
                        break
                    for step in (450000,650000,1000000,1500000):
                        if step<=walked:
                            continue
                        f=min(1,(step-walked)/span)
                        pt=k.VECTOR2I(*(round(x+(y-x)*f) for x,y in zip(u,v)))
                        for other in stack:
                            if abs(stack.index(other)-stack.index(layer))==1:
                                group.update(islands(zones,pt,other))
                        if group or f==1:
                            break
                    seen.add(v)
                    nxt=[w for w in branches[net,layer,v] if w!=u]
                    if group or len(nxt)!=1 or (net,v) in via_points:
                        break
                    walked+=span
                    u,v=v,nxt[0]
                refs.append(group)
        order=sorted(range(len(grounds)),key=lambda i:math.dist(pos,grounds[i][0]['xy']))
        bridges=[(math.dist(pos,grounds[i][0]['xy']),grounds[i][1]) for i in order]
        state,i=classify(refs if len(layers)>=2 else [],bridges,radius)
        nearest=bridges[0][0] if bridges else None
        end=grounds[order[i]][0]['xy'] if i is not None else pos
        rows.append(dict(net=net,xy=pos,layers=list(map(name,layers)),state=state,
                         distance=bridges[i][0] if i is not None else None,nearest=nearest,
                         refs=[sorted({name(x[1]) for x in group}) for group in refs],
                         layer=name(layers[0]) if layers else 'F.Cu',lines=[[pos,end]],focus=[pos,end]))
    rows.sort(key=lambda r:(['missing','far','unknown','near','shared'].index(r['state']),
                            -(r['distance'] or 0),r['net'],r['xy']))
    return dict(returns=rows,ground_vias=[v for v,_ in grounds],
                ground_layers=sorted({name(l) for _,l,_,_ in zones}))


def candidates(board,net,cfg,report,masks,rules,limit):
    import contacts
    from board_outline import Outline
    outline=Outline(board).require()
    zones=planes(board,[net])
    radius=cfg['via_mm']/2
    pitch=cfg['pitch_mm']
    margin=radius+max(.2,rules.get('gap_mm',0))
    inset=outline.inset(radius+max(.3,rules.get('edge_mm',0)))
    dist=k.FromMM(radius+.02)
    obstacles=[]
    for obj in [*board.GetPads(),*board.GetTracks(),*board.Zones(),
                *(z for fp in board.GetFootprints() for z in fp.Zones())]:
        if isinstance(obj,k.ZONE) and not obj.GetIsRuleArea():
            continue
        bb=obj.GetBoundingBox()
        bb.Inflate(k.FromMM(margin))
        obstacles.append(bb)
    for _,l,t,r,b in masks.values():
        box=k.BOX2I(k.VECTOR2I(l,t),k.VECTOR2I(r-l,b-t))
        box.Inflate(k.FromMM(radius+.4))
        obstacles.append(box)
    for l,t,r,b in contacts.edge_boxes(board,outline):
        box=k.BOX2I(k.VECTOR2I(l,t),k.VECTOR2I(r-l,b-t))
        box.Inflate(k.FromMM(radius))
        obstacles.append(box)
    old=[v['xy'] for v in report['ground_vias']]
    hot=[r['xy'] for r in report['returns'] if r['state'] in ('missing','far')]
    x,y,r,b=outline.bounds
    step=max(.1,min(pitch/15,.15),math.sqrt((r-x)*(b-y)/60000))
    pool=[]
    for i in range(math.ceil((r-x)/step)):
        for j in range(math.ceil((b-y)/step)):
            point=[round(x+(i+.5)*step,5),round(y+(j+.5)*step,5)]
            pos=k.VECTOR2I(*map(k.FromMM,point))
            if not inset.Contains(pos):
                continue
            hits={l for _,l,_,p in zones if p.Contains(pos) and not p.CollideEdge(pos,None,dist)}
            if len(hits)<2 or any(bb.Contains(pos) for bb in obstacles):
                continue
            spacing=min((math.dist(point,o) for o in old),default=math.inf)
            if spacing<pitch:
                continue
            near=min((math.dist(point,o) for o in hot),default=math.inf)
            pool.append((near,-spacing,point))
    chosen=[]
    for _,__,point in sorted(pool):
        if all(math.dist(point,c)>=pitch for c in chosen):
            chosen.append(point)
            if len(chosen)==limit:
                break
    return chosen
