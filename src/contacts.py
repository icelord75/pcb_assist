"""Protect rectangular common mask openings. All geometry here in integer nm."""
import math

import pcbnew as k
from board_outline import Outline

MARGIN = 50000
PREFIX = 'PCB Assist contact '
LAYERS = {k.F_Mask:k.F_Cu, k.B_Mask:k.B_Cu}
FINGERS = 5        # contacts on either side make an edge connector. The legs of an SMA socket at the edge are fewer
EDGE = 2000000     # nm from the contacts to the edge that they belong to


def windows(board, refs):
    result = {}
    for ref in refs:
        fps = [fp for fp in board.GetFootprints() if fp.GetReference()==ref]
        if len(fps)!=1:
            raise ValueError(f'Unknown or ambiguous contact footprint {ref}')
        count = 0
        for m in fps[0].GraphicalItems():
            if m.GetLayer() not in LAYERS:
                continue
            b = m.GetBoundingBox()
            if (not isinstance(m,k.PCB_SHAPE) or m.GetShape() not in (k.SHAPE_T_POLY,k.SHAPE_T_RECT)
                or m.GetWidth() or m.GetFillMode()!=k.FILL_T_FILLED_SHAPE
                or b.GetWidth()<=0 or b.GetHeight()<=0
                or copper(m,m.GetLayer()).Area()!=b.GetWidth()*b.GetHeight()):
                raise ValueError(f'{ref}: expected solid rectangular mask polygons')
            result[m.m_Uuid.AsString()] = (LAYERS[m.GetLayer()],b.GetX(),b.GetY(),b.GetRight(),b.GetBottom())
            count += 1
        if not count:
            raise ValueError(f'{ref}: no contact windows')
    return result


def lanes(board, cfg, rect):
    l,x,y,r,d = rect
    vertical = r-x >= d-y
    area = k.BOX2I(k.VECTOR2I(x,y),k.VECTOR2I(r-x,d-y))
    found = {}
    for p in board.GetPads():
        bb = p.GetBoundingBox()
        if not p.IsOnLayer(l) or not area.Intersects(bb):
            continue
        ref = p.GetParentFootprint().GetReference()
        if (ref not in cfg['contact_refs'] or not area.Contains(bb)
            or p.GetAttribute()!=k.PAD_ATTRIB_SMD or ref+'.'+p.GetNumber() in cfg['offsets']):
            raise ValueError(f'Unexpected pad or offset in window: {ref}.{p.GetNumber()}')
        pos = p.GetPosition()
        a = pos.x if vertical else pos.y
        origin = cfg['origin'][0 if vertical else 1]
        index = round((a/1e6-origin)*20)
        delta = abs(round(origin*1e6)+50000*index-a)
        if index in found or 2*delta+round(cfg['width_mm']*1e6) > (bb.GetWidth() if vertical else bb.GetHeight()):
            raise ValueError(f'No unique contact lane for {ref}.{p.GetNumber()}')
        found[index] = p.GetNetCode() or -1
    if not found:
        raise ValueError('Empty contact window')
    return vertical, found


def emit_windows(board,cfg,emit,ticks):
    for rect in windows(board,cfg.get('contact_refs',[])).values():
        l,x,y,r,d = rect
        vertical, exits = lanes(board,cfg,rect)
        emit('window',0 if l==k.F_Cu else 2,*ticks([x/1e6,y/1e6]),*ticks([r/1e6,d/1e6]),
             int(vertical),len(exits))
        for index,code in exits.items():
            emit(index,code)


def rectangle(x,y,r,d):
    poly = k.SHAPE_POLY_SET()
    poly.NewOutline()
    for i,j in [(x,y),(r,y),(r,d),(x,d)]:
        poly.Append(i,j)
    return poly


def protect_fills(board, cfg):
    for key,(l,x,y,r,d) in windows(board,cfg['contact_refs']).items():
        name = PREFIX+key
        existing = [z for z in board.Zones() if z.GetZoneName()==name]
        if existing:
            if len(existing)!=1 or not generated(existing[0],{key:(l,x,y,r,d)}):
                raise ValueError(f'Contact area has been modified: {name}')
            continue
        z = k.ZONE(board)
        z.SetZoneName(name)
        z.SetLayer(l)
        z.SetIsRuleArea(True)
        z.SetDoNotAllowTracks(False)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowFootprints(False)
        z.SetDoNotAllowVias(True)
        z.SetDoNotAllowZoneFills(True)
        margin = MARGIN
        outline = z.Outline()
        outline.RemoveAllContours()
        outline.NewOutline()
        for a,b in [(x-margin,y-margin),(r+margin,y-margin),(r+margin,d+margin),(x-margin,d+margin)]:
            outline.Append(a,b)
        board.Add(z)


def edge_boxes(board, outline=None):
    """[(x,y,right,bottom)]: where no via may stand, one box for each connector whose contacts are the edge of the board.

    That is a part with FINGERS pads or more on either side, all without solder paste, along an edge. The box holds the contacts
    and what lies between them and the edge. Of 54 boards with one only 3 have a via there.
    """
    result = []
    for fp in board.GetFootprints():
        pads = [p for p in fp.Pads() if p.GetAttribute() in (k.PAD_ATTRIB_SMD,k.PAD_ATTRIB_CONN)
                and not p.IsOnLayer(k.F_Paste) and not p.IsOnLayer(k.B_Paste)]
        if fp.GetOrientationDegrees()%90 or min(sum(p.IsOnLayer(l) for p in pads) for l in LAYERS.values())<FINGERS:
            continue
        boxes = [p.GetBoundingBox() for p in pads]
        x,y,r,d = (f(values) for f,values in zip((min,min,max,max),zip(*(
            (b.GetX(),b.GetY(),b.GetRight(),b.GetBottom()) for b in boxes))))
        outline = outline or Outline(board).require()
        rings = [outline.poly.COutline(0),*(outline.poly.CHole(0,i) for i in range(outline.poly.HoleCount(0)))]
        def beside(a, b):
            """Whether the whole side runs along the edge. Distance() of a closed ring is 0 inside of it, so ask its segments."""
            points = [k.VECTOR2I(*(u+(v-u)*i//8 for u,v in zip(a,b))) for i in range(9)]
            return all(any(ring.CSegment(i).Distance(p)<=EDGE for ring in rings for i in range(ring.SegmentCount())) for p in points)
        left,top,right,bottom = beside((x,y),(x,d)),beside((x,y),(r,y)),beside((r,y),(r,d)),beside((x,d),(r,d))
        if left or top or right or bottom:
            result.append((x-EDGE*left,y-EDGE*top,r+EDGE*right,d+EDGE*bottom))
    return result


def in_edge(boxes, at, radius=0):
    """Whether a via of this radius at this place, both in nm, would reach into one of edge_boxes()."""
    return any(math.hypot(max(x-at[0],at[0]-r,0),max(y-at[1],at[1]-d,0))<max(radius,1) for x,y,r,d in boxes)


def copper(item,layer):
    geom = k.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(geom,layer,0,200,k.ERROR_OUTSIDE)
    return geom


def crossing(board,refs,tracks):
    """Those of the tracks that enter a window and belong to a net of its pads."""
    found = []
    for l,x,y,r,d in windows(board,refs).values():
        area = k.BOX2I(k.VECTOR2I(x,y),k.VECTOR2I(r-x,d-y))
        nets = {p.GetNetCode() for p in board.GetPads() if p.IsOnLayer(l) and area.Intersects(p.GetBoundingBox())}
        for t in tracks:
            if t.IsOnLayer(l) and t.GetNetCode() in nets and area.Intersects(t.GetBoundingBox()):
                geom = copper(t,l)
                geom.BooleanIntersection(rectangle(x,y,r,d))
                if geom.Area():
                    found.append(t)
    return found


def inspect(board,cfg):
    """Intersect actual copper with openings; no dependence on KiCad DRC masks."""
    reports = []
    for key,rect in windows(board,cfg['contact_refs']).items():
        l,x,y,r,d = rect
        clip = rectangle(x,y,r,d)
        vertical,exits = lanes(board,cfg,rect)
        allowed = {}
        half = round(cfg['width_mm']*500000)+500  # round-cap polygon tolerance
        for axis,net in exits.items():
            c = round(cfg['origin'][0 if vertical else 1]*1e6)+axis*50000
            strip = (rectangle(c-half,y,c+half,d) if vertical
                     else rectangle(x,c-half,r,c+half))
            allowed.setdefault(net,k.SHAPE_POLY_SET()).BooleanAdd(strip)
        report = dict(window=key,layer=board.GetLayerName(l),pads=len(exits),
                      vias=[],foreign_tracks=[],fill_mm2=0,exits=[])
        for t in board.GetTracks():
            if not t.IsOnLayer(l):
                continue
            geom = copper(t,l)
            geom.BooleanIntersection(clip)
            if not geom.Area():
                continue
            if t.GetClass()=='PCB_VIA':
                report['vias'].append(t.GetNetname())
                continue
            if t.GetNetCode() in allowed:
                geom.BooleanSubtract(allowed[t.GetNetCode()])
            if geom.Area():
                report['foreign_tracks'].append(t.GetNetname())
            else:
                report['exits'].append(t.GetNetname())
        for z in board.Zones():
            if z.GetIsRuleArea() or not z.IsOnLayer(l):
                continue
            geom = k.SHAPE_POLY_SET(z.GetFilledPolysList(l))
            geom.BooleanIntersection(clip)
            report['fill_mm2'] += geom.Area()/1e12
        reports.append(report)
    return reports


def audit(board,cfg,path):
    import json
    results = inspect(board,cfg)
    path.write_text(json.dumps(results,indent=2,ensure_ascii=False)+'\n')
    if any(row['vias'] or row['foreign_tracks'] or row['fill_mm2'] for row in results):
        raise ValueError(f'Copper in contact window: see {path}')


def stored(board):
    """Use the saved areas as optimizer barriers even without a profile."""
    result = {}
    for z in board.Zones():
        if z.GetIsRuleArea() and z.GetZoneName().startswith(PREFIX):
            key = z.GetZoneName()[len(PREFIX):]
            box = z.Outline().BBox()
            result[key] = (z.GetLayer(), box.GetX(),box.GetY(),box.GetRight(),box.GetBottom())
    return result


def generated(zone, masks):
    """Never bypass an unrelated or manually enlarged track/via keepout."""
    name = zone.GetZoneName()
    if not name.startswith(PREFIX) or zone.GetDoNotAllowTracks():
        return False
    mask = masks.get(name[len(PREFIX):])
    if not mask or not zone.GetDoNotAllowVias() or not zone.GetDoNotAllowZoneFills():
        return False
    l,x,y,r,d = mask
    if not zone.IsOnLayer(l) or zone.IsOnLayer(k.B_Cu if l==k.F_Cu else k.F_Cu):
        return False
    diff = rectangle(x-MARGIN,y-MARGIN,r+MARGIN,d+MARGIN)
    diff.BooleanXor(zone.Outline())
    return diff.Area()==0
