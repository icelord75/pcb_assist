"""Keep original outlines on Fab and rebuild only the unobstructed silk."""
import json
import math
import re

import pcbnew as k
from board_outline import Outline
from silkscreen import objects, poly, uid

SILK = {'silk_edge_clearance','silk_overlap','silk_over_copper'}


def rank(item):
    obj, fp = item
    if (not isinstance(obj,k.PCB_SHAPE) or obj.IsLocked() or
            obj.GetLayer() not in (k.F_SilkS,k.B_SilkS) or
            obj.GetFillMode()!=k.FILL_T_NO_FILL or obj.GetWidth()<=0 or
            (fp and (fp.IsLocked() or any(tag in fp.GetFPIDAsString().lower()
                                        for tag in ('logo','polarity'))))):
        return 9
    return {k.SHAPE_T_SEGMENT:0,k.SHAPE_T_CIRCLE:1,k.SHAPE_T_ARC:1}.get(obj.GetShape(),9)


def curve(t):
    a,c=tuple(t.GetStart()),tuple(t.GetEnd())
    if t.GetShape()==k.SHAPE_T_SEGMENT:
        return math.dist(a,c),lambda v: k.VECTOR2I(*(round(x+(y-x)*v) for x,y in zip(a,c)))
    center=t.GetCenter()
    rad=t.GetRadius()
    circ=t.GetShape()==k.SHAPE_T_CIRCLE
    start=0 if circ else math.atan2(a[1]-center.y,a[0]-center.x)
    angle=2*math.pi if circ else math.radians(t.GetArcAngle().AsDegrees())*(1 if t.IsClockwiseArc() else -1)
    def point(v):
        return center+k.VECTOR2I(round(rad*math.cos(start+angle*v)),round(rad*math.sin(start+angle*v)))
    if not circ and math.dist(tuple(point(.5)),tuple(t.GetArcMid()))>5000:
        angle=-angle
    if not circ and (math.dist(tuple(point(1)),c)>5000 or math.dist(tuple(point(.5)),tuple(t.GetArcMid()))>5000):
        raise ValueError('Unsupported silk arc')
    return rad*abs(angle),point


def clip(board,report):
    items={uid(o):(o,f) for o,f in objects(board)}
    items.update({uid(o):(o,o.GetParentFootprint()) for o in board.GetPads()})
    blocks={}
    for row in report['violations']:
        if row['type'] not in SILK or len(row['items'])!=2:
            continue
        a,c=[i['uuid'] for i in row['items']]
        if a not in items or c not in items:
            continue
        if rank(items[a])>rank(items[c]):
            a,c=c,a
        if rank(items[a])<9:
            blocks.setdefault(a,set()).add(c)
    outline=Outline(board).require().poly
    changed=[]
    for key,obstacles in blocks.items():
        t,f=items[key]
        layer=t.GetLayer()
        r=t.GetWidth()//2+max(90000,board.GetDesignSettings().m_SilkClearance)
        bad=[]
        edge=False
        for key2 in obstacles:
            o,_=items[key2]
            if o.GetLayer()==k.Edge_Cuts:
                edge=True
            elif isinstance(o,k.PAD):
                bad.append(poly(o,k.F_Cu if layer==k.F_SilkS else k.B_Cu,r+80000))
            else:
                bad.append(poly(o,layer,r))
        def valid(pt):
            return not any(shape.Contains(pt) for shape in bad) and (
                not edge or (outline.Contains(pt) and not outline.CollideEdge(pt,None,r+100000)))
        try:
            length,point=curve(t)
        except ValueError:
            continue
        n=max(2,math.ceil(length/20000))
        lo=None
        runs=[]
        for i in range(n+2):
            if i<=n and valid(point(i/n)):
                if lo is None:
                    lo=i
            elif lo is not None:
                if (i-1-lo)*length/n>=220000:
                    runs.append((lo,i-1))
                lo=None
        if runs==[(0,n)]:
            continue
        t.SetLayer(k.F_Fab if layer==k.F_SilkS else k.B_Fab)
        changed.append(key)
        for start,end in runs:
            obj=k.PCB_SHAPE(f or board)
            obj.SetLayer(layer)
            obj.SetWidth(t.GetWidth())
            if t.GetShape()==k.SHAPE_T_SEGMENT:
                obj.SetShape(k.SHAPE_T_SEGMENT)
                obj.SetStart(point(start/n))
                obj.SetEnd(point(end/n))
            else:
                obj.SetShape(k.SHAPE_T_ARC)
                obj.SetArcGeometry(point(start/n),point((end+start)/2/n),point(end/n))
            (f or board).Add(obj)
    return dict(graphics=changed) if changed else None


def recover(board, folder, report):
    ids={i['uuid'] for v in report['violations'] if v['type']=='lib_footprint_issues'
         for i in v['items']}
    fps=[f for f in board.GetFootprints() if uid(f) in ids]
    if not fps:
        return
    table=folder/'fp-lib-table'
    text=table.read_text() if table.exists() else '(fp_lib_table\n (version 7)\n)'
    name='PCB_Assist_local'
    if name in text or not text.rstrip().endswith(')') or (folder/'footprint-source.json').exists():
        return
    lib=folder/(name+'.pretty')
    if lib.exists() or lib.is_symlink():
        return
    lib.mkdir()
    sources={}
    plugin=k.PCB_IO_MGR.FindPlugin(k.PCB_IO_MGR.KICAD_SEXP)
    for i,f in enumerate(fps):
        key=re.sub('[^a-zA-Z0-9_-]','_',f.GetReference())[:60]+'_'+str(i+1)
        sources[uid(f)]=dict(original=f.GetFPIDAsString(),local=name+':'+key,ref=f.GetReference())
        f.SetFPIDAsString(name+':'+key)
        plugin.FootprintSave(str(lib),k.FOOTPRINT(f))
    entry=f'(lib (name "{name}")(type "KiCad")(uri "${{KIPRJMOD}}/{lib.name}")(options "")(descr "Board-derived snapshots"))'
    table.write_text(text.rstrip()[:-1]+'\n '+entry+'\n)\n')
    (folder/'footprint-source.json').write_text(json.dumps(sources,indent=2))
    return dict(reconstructed=len(fps))
