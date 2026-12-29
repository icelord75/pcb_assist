"""Pads as they are, for boards where a track cannot leave the bounding box of a pad or its centre."""
import math

import pcbnew as k
from multilayer import outline_of, strips

SIDES = (k.F_Cu,k.B_Cu)
RADIUS = 5  # mm, the router takes no larger circle of copper
NODES = 2000  # about as many points of a large pad are offered to the router


def simple(pad):
    """Whether both sides have the same copper, so that its shape and size may be asked without a layer."""
    return pad.Padstack().Mode()==k.PADSTACK.MODE_NORMAL


def plain(pad):
    """A rectangle along the grid is its own bounding box. A hole without copper keeps its box too."""
    return pad.GetAttribute()==k.PAD_ATTRIB_NPTH or not any(pad.IsOnLayer(layer) for layer in SIDES) or (
        simple(pad) and pad.GetShape()==k.PAD_SHAPE_RECTANGLE and abs((pad.GetOrientation().AsDegrees()+45)%90-45)<1e-6)


def outline(pad, common=False):
    """Its copper on both sides together, or what both sides have in common."""
    sides = [outline_of(pad,layer) for layer in SIDES if pad.IsOnLayer(layer)]
    poly = sides[0]
    for other in sides[1:]:
        if common:
            poly.BooleanIntersection(other)
        else:
            poly.Append(other)
    poly.Simplify()
    return poly


def emit_pad(pad, layer, ticks, emit):
    net = pad.GetNetCode() or -1
    if not plain(pad) and simple(pad) and pad.GetShape()==k.PAD_SHAPE_CIRCLE and k.ToMM(pad.GetSize().x)/2<=RADIUS:
        at = ticks(k.ToMM(pad.ShapePos(k.F_Cu)))
        emit('s',net,0,layer,*at,*at,k.ToMM(pad.GetSize().x)/2,0,2)
        return
    if plain(pad):
        box = pad.GetBoundingBox()
        rows = [(k.ToMM(box.GetOrigin()),k.ToMM(box.GetEnd()))]
    else:
        rows = strips(outline(pad),.02)
    for low,high in rows:
        emit('s',net,0,layer,*ticks(low),*ticks(high),0,1,0)


def nodes(pad, origin, anchor):
    """Grid points on the copper of the pad except its anchor."""
    poly = outline(pad,True)
    if not poly.OutlineCount():
        return []
    box = poly.BBox()
    step = max(1,math.ceil(math.sqrt(k.ToMM(box.GetWidth())*k.ToMM(box.GetHeight())/.0025/NODES)))
    zero = [round(v*1e6) for v in origin]
    def line(low,high,o,a):
        """The points of one axis that are a multiple of step away from the anchor."""
        first,last = math.ceil((low-o)/50000),math.floor((high-o)/50000)
        return range(first+(a-first)%step,last+1,step)
    result = []
    for x in line(box.GetX(),box.GetRight(),zero[0],anchor[0]):
        for y in line(box.GetY(),box.GetBottom(),zero[1],anchor[1]):
            at = k.VECTOR2I(zero[0]+50000*x,zero[1]+50000*y)
            if (x,y)!=tuple(anchor) and pad.HitTest(at) and poly.Contains(at):
                result.append((x,y))
    return result


def overlaps(board, skip=()):
    """Pairs of pads of different nets whose copper lies on each other. The source board is shorted there."""
    pads = []
    for fp in board.GetFootprints():
        if fp.GetReference() not in skip:
            pads += [(p.GetBoundingBox(),p,fp) for p in fp.Pads() if p.GetAttribute()!=k.PAD_ATTRIB_NPTH and
                     any(p.IsOnLayer(layer) for layer in SIDES)]
    pads.sort(key=lambda row: row[0].GetX())
    found,active = [],[]
    for box,pad,fp in pads:
        active = [row for row in active if row[0].GetRight()>=box.GetX()]
        for other,near,owner in active:
            if near.GetNetCode()==pad.GetNetCode() or not other.Intersects(box):
                continue
            if fp.IsNetTie() and fp.m_Uuid.AsString()==owner.m_Uuid.AsString():
                continue
            for layer in SIDES:
                if pad.IsOnLayer(layer) and near.IsOnLayer(layer):
                    common = outline_of(pad,layer)
                    common.BooleanIntersection(outline_of(near,layer))
                    if common.Area()>1e8:  # 0.0001 mm2, more than the error of the outlines
                        found.append((near,pad))
                        break
        active.append((box,pad,fp))
    return found


def describe(board):
    def name(pad):
        return f'{pad.GetParentFootprint().GetReference()}.{pad.GetNumber()} ({pad.GetNetname() or "no net"})'
    return [f'{name(a)} lies on {name(b)}, the board is shorted there and routing cannot mend it' for a,b in overlaps(board)]
