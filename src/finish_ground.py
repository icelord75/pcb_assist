"""Local thermal trials and consent-bound GND zone cutouts, on disposable boards."""
import hashlib
import json
import math
import re

import contacts
import pcbnew as k
from optimize import Space, uid


def targets(board, report):
    pads = {uid(p): p for p in board.GetPads() if p.GetNetname() == 'GND'
            and not p.IsLocked() and not p.GetParentFootprint().IsLocked()}
    zones = {uid(z): z for z in board.Zones() if z.GetNetname() == 'GND'
             and not z.IsLocked() and not z.GetIsRuleArea()
             and len(list(z.GetLayerSet().CuStack())) == 1}
    for row in report['violations']:
        if row['type'] != 'starved_thermal':
            continue
        ids = {i['uuid'] for i in row['items']}
        if len(ids & pads.keys()) == len(ids & zones.keys()) == 1:
            yield pads[next(iter(ids & pads.keys()))], zones[next(iter(ids & zones.keys()))]


def thermal_text(text, pads, width, angle=45, gap=None):
    # KiCad 10 Python bindings cannot pass std::optional<int> to the pad setters.
    # Only touch uniquely identified modern pad records without local overrides.
    ids = set(pads)
    def replace(match):
        body = match.group()
        found = re.findall(r'\(uuid "([^"]+)"\)', body)
        if len(found)!=1 or found[0] not in ids:
            return body
        if width is None:
            # Turn the spokes only. Their width and gap stay with the zones or the pad.
            angled = re.sub(r'\(thermal_bridge_angle [^()]+\)', f'(thermal_bridge_angle {angle})', body)
            return angled if '(thermal_bridge_angle ' in body else body.replace('(uuid "', f'(thermal_bridge_angle {angle}) (uuid "')
        if (gap is not None and '(thermal_bridge_angle ' in body
                and '(thermal_gap ' not in body and '(thermal_bridge_width ' not in body):
            body = re.sub(r'\(thermal_bridge_angle [^()]+\)', f'(thermal_bridge_angle {angle})', body)
            return body.replace('(uuid "', f'(thermal_gap {gap}) (thermal_bridge_width {width}) (uuid "')
        if '(thermal_' in body:
            return body
        return body.replace('(uuid "', f'(thermal_gap {width if gap is None else gap}) (thermal_bridge_width {width}) '
                            f'(thermal_bridge_angle {angle}) (uuid "')
    return re.sub(r'(?ms)^\t\t\(pad .*?^\t\t\)$', replace, text)


def free_via(board, cfg, net='GND'):
    """legal(point): whether a via of this net has room there. Add a place that is taken to legal.near."""
    space = Space(board,{})
    space.floor = k.FromMM(cfg['gap_mm'])
    space.edge_floor = k.FromMM(cfg['edge_mm'])
    space.gap = max(space.floor, space.edge_floor)
    probe = k.PCB_VIA(board)
    probe.SetNet(board.FindNet(net))
    diameter = k.FromMM(cfg['via_mm'])
    edges = contacts.edge_boxes(board)
    near = [(tuple(t.GetPosition())) for t in board.GetTracks() if t.GetClass()=='PCB_VIA']
    pads = [(p,p.GetBoundingBox()) for p in board.GetPads() if p.GetNetname()==net]
    closed = [z.Outline() for z in (*board.Zones(),*(z for f in board.GetFootprints() for z in f.Zones()))
              if z.GetIsRuleArea() and z.GetDoNotAllowVias() and any(z.IsOnLayer(l) for l in space.layers)]
    def legal(a):
        if any(area.Collide(k.VECTOR2I(*a),diameter//2) for area in closed):
            return False
        if contacts.in_edge(edges,a,diameter//2) or any(math.dist(tuple(a),v)<diameter+space.floor for v in near):
            return False
        if any(p.HitTest(a,diameter//2+105500) for p,box in pads
               if box.GetX()-diameter<=a.x<=box.GetRight()+diameter and
                  box.GetY()-diameter<=a.y<=box.GetBottom()+diameter):
            return False
        return all(space.clear(probe,l,tuple(a),tuple(a),diameter) for l in space.layers)
    legal.near = near
    return legal


def via_sites(board, report, cfg, limit):
    """Nearest legal annulus in two overlapping GND fills. Never save the probe."""
    if limit <= 0:
        return []
    zones = [z for z in board.Zones() if z.GetNetname()=='GND' and not z.GetIsRuleArea()]
    # GetLayer() returns UNDEFINED_LAYER for shared zones. Never pass it
    # to GetFilledPolysList: KiCad can abort before Python can catch it.
    if (len(zones)!=2 or any(z.IsLocked() for z in zones)
            or {z.GetLayer() for z in zones}!={k.F_Cu,k.B_Cu}):
        return []
    for zone in zones:
        zone.SetIslandRemovalMode(k.ISLAND_REMOVAL_MODE_NEVER)
    k.ZONE_FILLER(board).Fill(board.Zones())
    polys = [z.GetFilledPolysList(z.GetLayer()) for z in zones]
    legal = free_via(board,cfg)
    diameter = k.FromMM(cfg['via_mm'])
    pitch = 100000
    offsets = sorted((math.hypot(i,j),i,j) for i in range(-45,46) for j in range(-45,46)
                     if 14 <= math.hypot(i,j) <= 45)
    points = []
    for pad,z in targets(board,report):
        origin = pad.GetPosition()
        for _,i,j in offsets:
            a = origin + k.VECTOR2I(i*pitch,j*pitch)
            if not all(s.Contains(a) and not s.CollideEdge(a,None,diameter//2) for s in polys):
                continue
            if legal(a):
                points.append(dict(pad=uid(pad),xy=list(k.ToMM(a))))
                legal.near.append(tuple(a))
                break
        if len(points)>=limit:
            break
    return points


def stored_sites(path, *args):
    """via_sites() for limited.run, which cannot take a board."""
    return via_sites(k.LoadBoard(str(path)),*args)


def proposals(board, report, digest):
    cuts = []
    for pad,zone in targets(board,report):
        if zone.GetLayer() not in (k.F_Cu,k.B_Cu) or pad.GetAttribute()!=k.PAD_ATTRIB_PTH:
            continue
        x,y = k.ToMM(pad.GetPosition())
        radius = max(pad.GetSize())//2 + max(zone.GetThermalReliefGap(),zone.GetMinThickness()) + 250000
        poly = zone.Outline()
        if (poly.OutlineCount()!=1 or not poly.Contains(pad.GetPosition())
                or poly.CollideEdge(pad.GetPosition(),None,math.ceil(radius*1.42))):
            continue
        r = k.ToMM(radius)
        if any(max(abs(c['x']-x),abs(c['y']-y)) <= c['r']+r for c in cuts):
            continue
        item = dict(x=x,y=y,r=r,layer=board.GetLayerName(zone.GetLayer()),zone=uid(zone),
                    ref=pad.GetParentFootprint().GetReference()+'.'+pad.GetNumber(),pad=uid(pad))
        item['id'] = hashlib.sha256((digest+json.dumps(item,sort_keys=True)).encode()).hexdigest()
        cuts.append(item)
    return cuts


def apply_cuts(board, cuts, approved):
    zones = {uid(z):z for z in board.Zones()}
    if not set(approved) <= {c['id'] for c in cuts}:
        raise ValueError('Unknown or stale cutout approval')
    for c in cuts:
        if c['id'] not in approved:
            continue
        poly = zones[c['zone']].Outline()
        poly.NewHole(0)
        for i,j in [(-1,-1),(-1,1),(1,1),(1,-1)]:
            poly.Append(k.FromMM(c['x']+i*c['r']),k.FromMM(c['y']+j*c['r']),0,poly.HoleCount(0)-1)
