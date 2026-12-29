"""Count real thermal connections of a pad. KiCad stays silent when a pad has lost every spoke,
and accepts a short track that never leaves the pad. Both look like a repair and add no copper."""
from pathlib import Path
import re

import pcbnew as k

ANGLES = (0,45,15,75,30,60,22.5,67.5)


def uid(item):
    return item.m_Uuid.AsString()


def shape(item, layer, extra=0):
    poly = k.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(poly,layer,int(extra),2000,k.ERROR_INSIDE)
    return poly


def connection(pad, zone):
    """How the pad joins the zone: its own setting, then the footprint's, then the zone's."""
    kind = pad.GetLocalZoneConnection()
    if kind==k.ZONE_CONNECTION_INHERITED and pad.GetParentFootprint():
        kind = pad.GetParentFootprint().GetLocalZoneConnection()
    if kind==k.ZONE_CONNECTION_INHERITED:
        kind = zone.GetPadConnection()
    if kind==k.ZONE_CONNECTION_THT_THERMAL:
        kind = k.ZONE_CONNECTION_THERMAL if pad.GetAttribute()==k.PAD_ATTRIB_PTH else k.ZONE_CONNECTION_FULL
    return kind


def overlaps(pad, zone, layer):
    """A pad at the edge of a pour gets spokes too, even when its centre lies outside."""
    if zone.Outline().Contains(pad.GetPosition()):
        return True
    if not zone.GetBoundingBox().Intersects(pad.GetBoundingBox()):
        return False
    part = shape(pad,layer)
    part.BooleanIntersection(zone.Outline())
    return part.Area()>0


def zones(board, pad, layer):
    """Filled zones that join this pad through thermal spokes on the layer."""
    if not pad.IsOnLayer(layer):
        return []
    return [z for z in board.Zones() if not z.GetIsRuleArea() and z.GetNetCode()>0
            and z.GetNetCode()==pad.GetNetCode() and z.IsOnLayer(layer)
            and connection(pad,z)==k.ZONE_CONNECTION_THERMAL and overlaps(pad,z,layer)]


def relief(pad, zone, layer):
    """Effective spoke width and gap in nm. KiCad never makes a spoke wider than the pad."""
    size = pad.GetSize(layer)
    return (min(pad.GetLocalThermalSpokeWidthOverride() or zone.GetThermalReliefSpokeWidth(),size.x,size.y),
            pad.GetLocalThermalGapOverride() or zone.GetThermalReliefGap())


def window(pad, zone, layer):
    """The neighbourhood where the spokes of this zone can be judged."""
    width,gap = relief(pad,zone,layer)
    return shape(pad,layer,max(gap,50000)+width)


def islands(poly):
    """Separate pieces, each with its own holes."""
    for n in range(poly.OutlineCount()):
        part = k.SHAPE_POLY_SET(poly.Outline(n))
        for h in range(poly.HoleCount(n)):
            part.AddHole(poly.Hole(n,h))
        yield part


def outlines(zone, layer):
    """The separate pieces of a fill: [(piece, whether it is the largest one)]."""
    parts = list(islands(zone.GetFilledPolysList(layer)))
    areas = [p.Area() for p in parts]
    return [(p,a==max(areas)) for p,a in zip(parts,areas)]


def mates(board, layer, net):
    """The copper of a net on one layer: (pads, vias and tracks, {zone: outlines()} if it has several pours)."""
    pours = [z for z in board.Zones() if z.GetNetCode()==net and z.IsOnLayer(layer) and not z.GetIsRuleArea()]
    return ([i for i in (*board.GetPads(),*board.GetTracks()) if i.GetNetCode()==net and i.IsOnLayer(layer)],
            {same(z):outlines(z,layer) for z in pours} if len(pours)>1 else {})


def same(zone):
    """Tells zones of one board apart. Old boards have zones with equal UUIDs."""
    return int(zone.this)


def leads(piece, pad, layer, items):
    """Whether the copper reaches anything but this pad and the tracks that start in it."""
    box,own = piece.BBox(),pad.GetPosition()
    for i in items:
        if not i.GetBoundingBox().Intersects(box):
            continue
        if i.GetClass() in ('PCB_TRACK','PCB_ARC'):
            if pad.HitTest(i.GetStart()) or pad.HitTest(i.GetEnd()):
                continue
        elif i.GetPosition()==own:
            continue
        if piece.Collide(i.GetEffectiveShape(layer),0):
            return True
    return False


def alive(fill, largest, pad, layer, half, items, others, split):
    """Pieces of the whole fill, without this pad, that lead somewhere. A closed pocket does not.

    others: the pieces of the other pours of the net. Pours that touch are one copper.
    """
    parts = [fill]
    # Vias inside the pad touch its spokes there and are no way out. The largest piece needs no such care.
    if split or not largest:
        rest = k.SHAPE_POLY_SET(fill)
        rest.BooleanSubtract(half)
        parts = list(islands(rest))
    areas = [p.Area() for p in parts]
    def joined(p):
        box = p.BBox()
        return any(q.BBox().Intersects(box) and p.Collide(q,0) and (top or leads(q,pad,layer,items)) for q,top in others)
    return [p for p,a in zip(parts,areas) if largest and a==max(areas) or leads(p,pad,layer,items) or joined(p)]


def around(board, pad, layer, zone, near=None, items=None):
    """count() for one zone, measured at this zone's own relief.

    near: [(cut, fill, largest)], the pieces of the fill and the same cut to the neighbourhood of
    the pad. items: mates() of the pad.
    """
    width,gap = relief(pad,zone,layer)
    gap = max(gap,50000)
    region = window(pad,zone,layer)
    box = region.BBox()
    half = shape(pad,layer,gap*.44)
    rim = shape(pad,layer,gap+20000)
    band = shape(pad,layer,gap*.55)
    band.BooleanSubtract(shape(pad,layer,gap*.45))
    items,pours = mates(board,layer,pad.GetNetCode()) if items is None else items
    others = [part for z,parts in pours.items() if z!=same(zone) for part in parts]
    both = k.SHAPE_POLY_SET()
    pieces = []
    for part,fill,largest in ((f,f,top) for f,top in outlines(zone,layer) if f.BBox().Intersects(box)) if near is None else near:
        part = k.SHAPE_POLY_SET(part)
        part.BooleanIntersection(region)
        # A spoke cut short by a foreign track may still cross the middle of the gap and end there.
        outside = k.SHAPE_POLY_SET(part)
        outside.BooleanSubtract(half)
        joined = k.SHAPE_POLY_SET()
        # The pour may close around the pad. Without its hole the ring would cover a dead spoke.
        reach = []
        for piece in islands(outside):
            beyond = k.SHAPE_POLY_SET(piece)
            beyond.BooleanSubtract(rim)
            if beyond.Area()>=.5*width*width:
                at = beyond.Outline(0).CPoint(0)
                reach.append((piece,k.VECTOR2I(at.x,at.y)))
        ends = alive(fill,largest,pad,layer,half,items,others,outside.OutlineCount()>1) if reach else []
        for piece,at in reach:
            if any(e.Collide(at,2000) for e in ends):
                joined.BooleanAdd(piece)
        # What is left after shrinking is wide enough, whatever the angle of the spoke. The drill
        # hole must not shorten the spoke from inside, so the pad counts as solid here.
        core = k.SHAPE_POLY_SET(part)
        core.BooleanAdd(shape(pad,layer))
        core.Deflate(int(.4*width)-1000,k.CORNER_STRATEGY_CHAMFER_ALL_CORNERS,2000)
        core.BooleanIntersection(band)
        core.BooleanIntersection(joined)
        part.BooleanIntersection(band)
        wide = 0
        for j in range(part.OutlineCount()):
            cross = k.SHAPE_POLY_SET(part.Outline(j))
            cross.BooleanIntersection(core)
            if cross.OutlineCount():
                both.AddOutline(part.Outline(j))
                wide += 1
        if wide:
            pieces.append(wide)
    for t in items:
        if t.GetClass()!='PCB_TRACK' or not t.GetBoundingBox().Intersects(box):
            continue
        part = k.SHAPE_POLY_SET(band)
        part.BooleanIntersection(shape(t,layer))
        for j in range(part.OutlineCount()):
            if part.Outline(j).Area()/(gap*.1)>=.8*t.GetWidth():
                both.AddOutline(part.Outline(j))
    both.Simplify()
    return sum(pieces),both.OutlineCount(),min(pieces,default=0)


def key(zone):
    """The same zone on another copy of the board. UUIDs of legacy boards change on import."""
    box = zone.Outline().BBox()
    return zone.GetAssignedPriority(),box.GetX(),box.GetY(),box.GetRight(),box.GetBottom()


def total(rows):
    """count() from {zone: around()}. With several zones the best connected one counts."""
    rows = list(rows.values())
    return (max(r[0] for r in rows),max(r[1] for r in rows),min((r[2] for r in rows if r[2]),default=0)) if rows else None


def crop(part, jobs, out):
    """Cut a large fill down to the neighbourhood of every pad, halving the pads each time."""
    if len(jobs)>2 and part.TotalVertices()>200:
        boxes = [r.BBox() for _,r in jobs]
        axis = (lambda b:b.Centre().x) if (max(b.GetRight() for b in boxes)-min(b.GetX() for b in boxes)
            >max(b.GetBottom() for b in boxes)-min(b.GetY() for b in boxes)) else (lambda b:b.Centre().y)
        jobs = sorted(jobs,key=lambda j:axis(j[1].BBox()))
        for half in (jobs[:len(jobs)//2],jobs[len(jobs)//2:]):
            boxes = [r.BBox() for _,r in half]
            x,y = min(b.GetX() for b in boxes),min(b.GetY() for b in boxes)
            u,v = max(b.GetRight() for b in boxes),max(b.GetBottom() for b in boxes)
            frame = k.SHAPE_POLY_SET()
            frame.NewOutline()
            for a,c in ((x,y),(u,y),(u,v),(x,v)):
                frame.Append(int(a),int(c))
            smaller = k.SHAPE_POLY_SET(part)
            smaller.BooleanIntersection(frame)
            if smaller.OutlineCount():
                crop(smaller,half,out)
        return
    for name,region in jobs:
        near = k.SHAPE_POLY_SET(part)
        near.BooleanIntersection(region)
        if near.OutlineCount():
            out.setdefault(name,[]).append(near)


def survey(board, only=None):
    """{(pad uuid, layer): {zone: around()}} for all thermal pads, or for the listed ones, in one pass."""
    items = {}
    pads = [p for p in board.GetPads() if only is None or uid(p) in only]
    out = {}
    for layer in board.GetEnabledLayers().CuStack():
        jobs = {}
        for n,p in enumerate(pads):
            for z in zones(board,p,layer):
                jobs.setdefault(same(z),(z,[]))[1].append((n,window(p,z,layer)))
        for z,rows in jobs.values():
            near = {}
            for part,largest in outlines(z,layer):
                box,cut = part.BBox(),{}
                crop(part,[r for r in rows if r[1].BBox().Intersects(box)],cut)
                for n,found in cut.items():
                    near.setdefault(n,[]).extend((c,part,largest) for c in found)
            net = z.GetNetCode(),layer
            if net not in items:
                items[net] = mates(board,layer,net[0])
            for n,_ in rows:
                p = pads[n]
                seen = around(board,p,layer,z,near.get(n,[]),items[net])
                kept = out.setdefault((uid(p),layer),{})
                # A few boards have pads with the same UUID. The worst one speaks for all.
                kept[key(z)] = min(seen,kept.get(key(z),seen))
    return out


def count(board, pad, layer):
    """(spokes, connections, least) across the middle of the thermal gap, None without a thermal zone.

    spokes come from the zone fill alone. connections also include same-net tracks that leave
    the pad. least is the smallest number of spokes to one separate piece of the fill, because
    KiCad judges every piece on its own. Copper narrower than 80 % of a spoke or of its own
    track is not counted, nor is a spoke that never reaches the pour or ends in a closed pocket of it.
    """
    return total({key(z):around(board,pad,layer,z) for z in zones(board,pad,layer)})


def leaves(pad, layer, a, b, width):
    """Whether a straight track from the pad reaches past its outline. Inside it adds no copper."""
    return pad.HitTest(a)!=pad.HitTest(b) and shape(pad,layer).Collide(k.SEG(a,b),0) and \
        not shape(pad,layer).Collide(b if pad.HitTest(a) else a,width//2)


def required(board):
    return max(1,board.GetDesignSettings().m_MinResolvedSpokes)


def joins(board, pad):
    """Where the pad has thermal spokes: {(layer, zone)}."""
    return {(l,key(z)) for l in board.GetEnabledLayers().CuStack() for z in zones(board,pad,l)}


def marked(board, report):
    """Pads named in starved_thermal errors: {uuid: {(layer, zone)}}."""
    pads = {uid(p):p for p in board.GetPads()}
    pours = {}
    for z in board.Zones():
        pours.setdefault(uid(z),set()).add(key(z))
    out = {}
    for row in report['violations']:
        if row['type']!='starved_thermal':
            continue
        named = {i.get('uuid') for i in row['items']}
        about = set().union(*(pours[u] for u in named & pours.keys()))
        for u in named & pads.keys():
            on = joins(board,pads[u])
            on = {j for j in on if board.GetLayerName(j[0]) in row.get('description','')} or on
            out.setdefault(u,set()).update({j for j in on if j[1] in about} or on)
    return out


def enough(row, need):
    """Enough connections and at least one visible spoke. Without any spoke KiCad has nothing to report.

    row is around() of one zone. KiCad judges every zone on its own, a good one does not excuse another.
    """
    return row[2]>=1 and row[1]>=need


def sound(board, pad, wanted, before=None):
    """The repair is real: enough connections to the wanted {(layer, zone)} and nothing worse elsewhere.

    before is the survey() of the board the repair started from.
    """
    name = uid(pad)
    now = survey(board,{name})
    need = required(board)
    if not wanted or not all(enough(now.get((name,l),{}).get(z,(0,0,0)),need) for l,z in wanted):
        return False
    for (u,l),rows in (before or {}).items() if before else ():
        if u!=name:
            continue
        for z,old in rows.items():
            # Every pour keeps a spoke. Pours without an error keep all that KiCad asks for.
            if now.get((u,l),{}).get(z,(0,))[0]<min(1 if (l,z) in wanted else need,old[0]):
                return False
    return True


def steady(table, need):
    """Pads that are well connected to a zone: {(uuid, layer, zone)}."""
    return {(*name,z) for name,rows in table.items() for z,r in rows.items() if enough(r,need)}


def rotations(path, wanted, edit):
    """Spoke angles that restore real connections. Width and gap stay as they are on every layer.

    path is a scratch copy of the board, rewritten here. edit(text, {uuid: (None, angle, None)})
    returns the board text with the pad angles changed. Result: {uuid: (None, angle, None)}.
    """
    original = path.read_text()
    board = k.LoadBoard(str(path))
    k.ZONE_FILLER(board).Fill(board.Zones())
    before = survey(board,set(wanted))
    known = {u for u,_ in before}
    need = required(board)
    found = {}
    try:
        for angle in ANGLES:
            left = {key:(None,angle,None) for key,on in wanted.items() if on and key in known and key not in found}
            if not left:
                break
            text = edit(original,left)
            if text==original:
                continue
            path.write_text(text)
            trial = k.LoadBoard(str(path))
            k.ZONE_FILLER(trial).Fill(trial.Zones())
            now = survey(trial,set(left))
            for p in trial.GetPads():
                if (uid(p) in left and sound(trial,p,wanted[uid(p)],before)
                        and all(now[uid(p),l][z][2]>=need for l,z in wanted[uid(p)])):
                    found[uid(p)] = left[uid(p)]
    finally:
        path.write_text(original)
    return found


def cut_off(board, table=None):
    """Pads without a single spoke to a zone: {(uuid, layer, zone)}. KiCad does not report them."""
    return {(*name,z) for name,rows in (survey(board) if table is None else table).items()
            for z,r in rows.items() if not r[0]}


def custom(pcb):
    """Whether project rules change the relief itself. Then the zone settings do not describe the copper."""
    rules = Path(pcb).with_suffix('.kicad_dru')
    return rules.is_file() and bool(re.search(
        r'\(\s*constraint\s+(zone_connection|thermal_relief_gap|thermal_spoke_width|min_resolved_spokes)\b',
        rules.read_text(errors='replace')))


def hatched(board):
    """Whether a pour is hatched finer than its spokes. Such a spoke is hollow and cannot be counted."""
    return any(z.GetFillMode()==k.ZONE_FILL_MODE_HATCH_PATTERN for z in board.Zones()) and any(
        z.GetFillMode()==k.ZONE_FILL_MODE_HATCH_PATTERN and z.GetHatchThickness()<relief(p,z,l)[0]
        for p in board.GetPads() for l in board.GetEnabledLayers().CuStack() for z in zones(board,p,l))


def unmeasured(pcb):
    """Why the spokes of this board cannot be judged, or None."""
    if custom(pcb):
        return 'project rules change the thermal relief'
    if hatched(k.LoadBoard(str(pcb))):
        return 'a hatched pour is finer than its spokes'


def named(board):
    """{(reference, number, n): pad}. Unlike UUIDs and positions, it survives import and placement."""
    groups = {}
    for p in board.GetPads():
        groups.setdefault((p.GetParentFootprint().GetReference(),p.GetNumber()),[]).append(p)
    def order(p):
        own,at = p.GetFPRelativePosition(),p.GetPosition()
        return own.x,own.y,at.x,at.y
    return {(*key,n):p for key,pads in groups.items() for n,p in enumerate(sorted(pads,key=order))}


def lost(before, after):
    """Pads that were well connected on one board and are not on the other.

    [reference, number, n, layer, connections left]. KiCad reports none of them when no spoke is
    left or when a track lies on the last one. With several zones the worst loss is given.
    """
    new,old = named(after),named(before)
    was,now = survey(before),survey(after)
    out = []
    for name,p in old.items():
        for l in sorted({l for l,_ in joins(before,p)}) if name in new else []:
            old_rows,rows = was[uid(p),l],now.get((uid(new[name]),l),{})
            if rows and not any(z in rows for z,r in old_rows.items() if enough(r,required(before))):
                old_rows,rows = {0:total(old_rows)},{0:total(rows)}  # moved to another pour, or the pour has changed
            left = [rows[z][1] for z,r in old_rows.items() if z in rows
                    and enough(r,required(before)) and not enough(rows[z],required(after))]
            if left:
                out.append([*name,after.GetLayerName(l),min(left)])
    return sorted(out)
