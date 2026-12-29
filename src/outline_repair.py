"""Conservative Edge.Cuts preflight. Use integer KiCad units until display."""
from collections import defaultdict
import math
import pcbnew as k
from board_outline import Outline

LIMIT=k.FromMM(.05)


def point(v):
    return (v.x,v.y)


def mm(pt):
    return [k.ToMM(v) for v in pt]


def edges(board):
    items=list(board.GetDrawings())
    for fp in board.GetFootprints():
        items.extend(fp.GraphicalItems())
    return {str(e.m_Uuid.AsString()):e for e in items if e.GetLayer()==k.Edge_Cuts
            and e.GetClass()=='PCB_SHAPE' and e.GetShape() in (k.SHAPE_T_SEGMENT,k.SHAPE_T_ARC)}


def edge_state(board):
    return {uid:(point(e.GetStart()),point(e.GetEnd()))+
            ((point(e.GetArcMid()),) if e.GetShape()==k.SHAPE_T_ARC else ())
            for uid,e in edges(board).items()}


def places(fixes):
    """The repairs without the IDs of their lines. A board of KiCad 5 holds none, so KiCad makes up new ones each time it loads it."""
    return [{key:value for key,value in f.items() if key!='uuid'} for f in fixes]


def _move(items,fixes,undo=False):
    for f in fixes:
        e=items[f['uuid']]
        xy=f['old_nm' if undo else 'new_nm']
        (e.SetStart if f['end']==0 else e.SetEnd)(k.VECTOR2I(*xy))


def inspect_edges(board):
    """Trial on the disposable loaded board only. Restore all endpoints."""
    report=dict(status='ok',limit_mm=.05,fixes=[],points=[],lines=[])
    try:
        Outline(board).require()
    except ValueError as err:
        report.update(status='manual',reason=str(err))
    items=edges(board)
    nodes=defaultdict(list)
    for uid,e in items.items():
        a,b=point(e.GetStart()),point(e.GetEnd())
        nodes[a].append((uid,0))
        nodes[b].append((uid,1))
        if e.GetShape()==k.SHAPE_T_SEGMENT:
            report['lines'].append([mm(a),mm(b)])
    free={p:v[0] for p,v in nodes.items() if len(v)==1}
    # KiCad tolerates some open vertices up to 10 µm. Ignore nm rounding.
    if report['status']!='ok':
        report['points']=[mm(p) for p in sorted(free)]
    if not free or any(len(v)>2 for v in nodes.values()):
        return report
    # Include occupied junctions when checking uniqueness. Do not snap through one.
    cells=defaultdict(list)
    for x,y in nodes:
        cells[x//LIMIT,y//LIMIT].append((x,y))
    mates={}
    for p in free:
        x,y=p[0]//LIMIT,p[1]//LIMIT
        near=[q for i in range(x-1,x+2) for j in range(y-1,y+2)
              for q in cells.get((i,j),()) if q!=p and math.dist(p,q)<=LIMIT]
        if len(near)!=1 or near[0] not in free:
            return report
        mates[p]=near[0]
    fixes=[]
    for p,q in sorted(mates.items()):
        if p>q:
            continue
        if math.dist(p,q)<=2:
            continue
        if mates[q]!=p or free[p][0]==free[q][0]:
            return report
        candidates=[]
        for src,dest in ((p,q),(q,p)):
            uid,index=free[src]
            e=items[uid]
            if e.IsLocked() or e.GetShape()!=k.SHAPE_T_SEGMENT:
                continue
            length=math.dist(point(e.GetStart()),point(e.GetEnd()))
            if length>2*LIMIT:
                candidates.append((length,src,dest,uid,index))
        if not candidates:
            return report
        # Keep the longer line (or arc) as the reference.
        _,src,dest,uid,index=min(candidates)
        fixes.append(dict(uuid=uid,end=index,old_nm=list(src),new_nm=list(dest),
                          gap_mm=math.dist(src,dest)/1e6))
    if not fixes:
        return report
    state=edge_state(board)
    try:
        _move(items,fixes)
        outline=Outline(board).require()
        report.update(status='ready',fixes=fixes,ring_count=len(outline.rings),
                      points=[mm(p) for p in sorted(free)])
        report.pop('reason',None)
    except ValueError as err:
        report['reason']=str(err)
    finally:
        _move(items,fixes,True)
    if state!=edge_state(board):
        raise ValueError('Could not restore trial Edge.Cuts geometry')
    return report


def corrected_copy(board,scan,target):
    """Write a new file only. Never continue on failed topology or round trip."""
    if scan['status']!='ready' or target.exists():
        raise ValueError('Expected verified gaps and a new output path')
    _move(edges(board),scan['fixes'])
    old=edge_state(board)
    Outline(board).require()
    if not k.SaveBoard(str(target),board,True):
        raise ValueError('KiCad could not save corrected outline')
    fixed=k.LoadBoard(str(target))
    new=edge_state(fixed)
    if old.keys()!=new.keys() or any(len(old[u])!=len(new[u]) or
            any(math.dist(p,q)>2 for p,q in zip(old[u],new[u])) for u in old):
        raise ValueError('Edge.Cuts changed during KiCad round trip')
    if len(Outline(fixed).require().rings)!=scan['ring_count']:
        raise ValueError('Cutout count changed during KiCad round trip')
    if inspect_edges(fixed)['status']!='ok':
        raise ValueError('Unresolved gap after KiCad round trip')
    return fixed
