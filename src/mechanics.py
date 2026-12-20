"""Mechanical constraints in top-view board coordinates, mm."""
from place import publish_pose, k, box, xy, overlap, pad
from board_outline import Outline
import math


def via_keepouts(board, cfg):
    for ref, number in cfg.get('no_vias', []):
        fp = board.FindFootprintByReference(ref)
        found = [p for p in fp.Pads() if p.GetNumber() == number]
        if not found:
            raise ValueError(f'{ref}.{number}: pad not found')
        for p in found:
            z = k.ZONE(board)
            z.SetIsRuleArea(True)
            z.SetLayerSet(k.LSET.AllCuMask(board.GetCopperLayerCount()))
            z.SetDoNotAllowVias(True)
            z.SetDoNotAllowTracks(False)
            z.SetDoNotAllowPads(False)
            z.SetDoNotAllowZoneFills(False)
            z.SetDoNotAllowFootprints(False)
            rect = p.GetBoundingBox()
            left, right = rect.GetX(), rect.GetRight()
            top, bottom = rect.GetY(), rect.GetBottom()
            poly = z.Outline()
            poly.NewOutline()
            for x,y in ((left,top),(right,top),(right,bottom),(left,bottom)):
                poly.Append(x,y)
            board.Add(z)


def inspect(board, cfg):
    fps = {f.GetReference():f for f in board.GetFootprints()}
    border = None
    issues = []
    for ref, rule in cfg.get('fixed', {}).items():
        if ref not in fps:
            issues.append(f"{ref}: нет на плате")
            continue
        fp = fps[ref]
        if (math.dist(xy(fp), rule['xy']) > .001 or
                abs(math.remainder(fp.GetOrientationDegrees()-rule['angle'],360)) > .001
                or fp.IsFlipped() != (rule['side']=='B')):
            issues.append(f'{ref}: положение или поворот')
        for num, net in rule.get('pins', {}).items():
            if pad(fp,num).GetNetname() != net:
                issues.append(f'{ref}.{num}: ожидалась цепь {net}')
        if 'edge' in rule:
            # Project the body against the local edge on its anchor line.
            spec = rule['edge']
            axis, sign = {'top': (1,-1), 'bottom':(1,1), 'left':(0,-1), 'right':(0,1)}[spec['side']]
            fab = k.B_Fab if fp.IsFlipped() else k.F_Fab
            coords = [sign*k.ToMM(pt)[axis] for item in fp.GraphicalItems()
                      if item.GetLayer()==fab and item.GetClass()=='PCB_SHAPE'
                      for pt in (item.GetStart(),item.GetEnd())]
            if border is None:
                try:
                    border = Outline(board).rings
                except ValueError:
                    border = []
            offset = xy(fp)[1-axis]
            outline = []
            for loop in border[:1]:
                for a,b in zip(loop,loop[1:]+loop[:1]):
                    u,v = a[1-axis],b[1-axis]
                    if u != v and min(u,v) <= offset <= max(u,v):
                        outline.append(a[axis]+(offset-u)*(b[axis]-a[axis])/(v-u))
            if not coords or not outline:
                issues.append(f'{ref}: нет контура Fab или Edge.Cuts')
            else:
                body = max(coords)
                amount = body-min((sign*v for v in outline),key=lambda v:abs(v-body))
                if not spec['min']-1e-6 <= amount <= spec['max']+1e-6:
                    issues.append(f'{ref}: выход за край {amount:.3f} мм')
        if 'cable' not in rule:
            continue
        for name, other in fps.items():
            if name == ref:
                continue
            rects = [box(p) for p in other.Pads() if p.GetDrillSize().x]
            if fp.IsFlipped()==other.IsFlipped() and name not in cfg.get('pads_only', []):
                rects.append(box(other))
            if any(overlap(r,rule['cable'],0) for r in rects):
                issues.append(f'{name} перекрывает кабель {ref}')
    vias = [box(t) for t in board.GetTracks() if t.GetClass()=='PCB_VIA']
    for ref, num in cfg.get('no_vias', []):
        for p in fps[ref].Pads():
            if p.GetNumber()==num and any(overlap(box(p),v,0) for v in vias):
                issues.append(f'{ref}.{num}: переходное под лапкой')
    return issues+access_issues(board,cfg)


def side_of(fp):
    return 'B' if fp.IsFlipped() else 'F'


def items(fp,side,cfg):
    if side_of(fp)==side and fp.GetReference() not in cfg.get('pads_only',[]):
        yield box(fp)
    layer=k.F_Cu if side=='F' else k.B_Cu
    for p in fp.Pads():
        if p.GetDrillSize().x or p.IsOnLayer(layer):
            yield box(p)


def obstacles(board,cfg,side,exclude=None):
    from access import corridor
    access=cfg.get('access',{})
    for tag,*rect in access.get('zones',[]):
        if tag in (side,'*'):
            yield 'zone',rect
    for ref,spec in access.get('ports',{}).items():
        fp=board.FindFootprintByReference(ref)
        if fp and side_of(fp)==side and ref!=exclude:
            yield ref,corridor(box(fp),fp.GetOrientationDegrees(),spec)
    if cfg.get('auto_sides'):
        layer=k.F_Cu if side=='F' else k.B_Cu
        for zone in board.Zones():
            if zone.GetIsRuleArea() and zone.GetDoNotAllowFootprints() and zone.IsOnLayer(layer):
                yield 'footprint keepout',box(zone)
    if cfg.get('auto_sides') or access.get('ports') or access.get('zones'):
        import contacts
        masks=contacts.stored(board)
        if cfg.get('contact_refs'):
            masks.update(contacts.windows(board,cfg['contact_refs']))
        for layer,x,y,r,b in masks.values():
            if layer==(k.F_Cu if side=='F' else k.B_Cu):
                yield 'contact',[v/1e6 for v in (x,y,r,b)]


def access_issues(board,cfg):
    from access import validate, corridor, facing, blocked_edge
    access=cfg.get('access',{})
    if not access:
        return []
    validate(access)
    issues=[]
    fps={fp.GetReference():fp for fp in board.GetFootprints()}
    border=Outline(board).rings
    for tag,*rect in access.get('zones',[]):
        for side in ('F','B') if tag=='*' else (tag,):
            for name,fp in fps.items():
                if any(overlap(r,rect,0) for r in items(fp,side,cfg)):
                    issues.append(f'{name}: запрет размещения ({side})')
            for ref,rule in cfg.get('fixed',{}).items():
                if rule['side']==side and 'cable' in rule and overlap(rect,rule['cable'],0):
                    issues.append(f'{ref}: кабель пересекает запрет ({side})')
    for ref,spec in access.get('ports',{}).items():
        if ref not in fps:
            raise ValueError(f'{ref}: missing connector')
        fp=fps[ref]
        side=side_of(fp)
        angle=fp.GetOrientationDegrees()
        rect=corridor(box(fp),angle,spec)
        if blocked_edge(rect,facing(spec,angle),border):
            issues.append(f'{ref}: кабель не выходит за внешний край или пересекает вырез')
        for name,other in fps.items():
            if name!=ref and any(overlap(r,rect,0) for r in items(other,side,cfg)):
                issues.append(f'{name} перекрывает кабель {ref}')
        for name,r in obstacles(board,cfg,side,ref):
            if overlap(rect,r,0):
                issues.append(f'{ref}: конфликт кабеля с {name}')
        for name,rule in cfg.get('fixed',{}).items():
            if name!=ref and rule['side']==side and 'cable' in rule and overlap(rect,rule['cable'],0):
                issues.append(f'{ref}: конфликт кабеля с {name}')
    return issues


def orient_ports(board,cfg,outline,pinned,probe):
    """Place explicitly selected loose SMD connectors before ordinary placement."""
    from access import validate, corridor, facing, blocked_edge
    from place import position
    access=cfg.get('access',{})
    validate(access)
    ports=access.get('ports',{})
    for ref in ports.keys()-pinned:
        if not ports[ref].get('auto'):
            raise ValueError(f'{ref}: place the connector first or enable automatic edge placement')
    pending={r for r,s in ports.items() if s.get('auto') and r not in pinned}
    if not pending:
        return
    outline.require()
    if len(board.GetTracks()):
        raise ValueError('Automatic connector placement requires a board without tracks')
    gap=cfg.get('gap',.1)
    loose=set(cfg.get('place',{}))-pinned
    for ref in sorted(pending):
        fp=board.FindFootprintByReference(ref)
        if (not fp or not list(fp.Pads()) or ref in loose or
                any(p.GetAttribute()!=k.PAD_ATTRIB_SMD for p in fp.Pads()) or
                any(ref in g for g in cfg.get('groups',[]))):
            raise ValueError(f'{ref}: expected a separate loose SMD connector')
        spec=ports[ref]
        side=side_of(fp)
        old=(*xy(fp),fp.GetOrientationDegrees())
        keep=list(cfg.get('keepout',{}).get(side,[]))
        blocks=[r for name,r in obstacles(board,cfg,side,ref) if name not in pending]
        blocks.extend(rule['cable'] for rule in cfg.get('fixed',{}).values()
                      if 'cable' in rule and rule['side']==side)
        for other in board.GetFootprints():
            if other.GetReference() not in pending|loose:
                blocks.extend(items(other,side,cfg))
        candidates=[]
        ring=outline.rings[0]
        # Sample perimeter projections, not the bounding box. Try all four outward normals.
        for turn in range(4 if access.get('rotate',True) else 1):
            angle=(old[2]+90*turn)%360
            face=facing(spec,angle)
            axis=int(face in 'NS')
            sign=-1 if face in 'NW' else 1
            position(fp,0,0,angle)
            local=box(fp)
            near=local[axis+(2 if sign>0 else 0)]
            mid=(local[1-axis]+local[3-axis])/2
            for a,b in zip(ring,ring[1:]+ring[:1]):
                span=abs(a[1-axis]-b[1-axis])
                if span<1e-8:
                    continue
                n=math.ceil(span/.5)
                projection=(old[1-axis]+mid-a[1-axis])/(b[1-axis]-a[1-axis])
                for t in [max(0,min(1,projection)),*(i/n for i in range(n+1))]:
                    p=[u+(v-u)*t for u,v in zip(a,b)]
                    for inset in (gap+outline.error+.01,gap+.5,gap+1):
                        q=list(p)
                        q[axis]-=near+sign*inset
                        q[1-axis]-=mid
                        x,y=[round(v,6) for v in q]
                        rect=[round(v+d,6) for v,d in zip(local,(x,y,x,y))]
                        cable=corridor(rect,angle,spec)
                        if any(overlap(rect,o,gap) for o in keep+blocks):
                            continue
                        if any(overlap(cable,o,0) for o in blocks):
                            continue
                        if blocked_edge(cable,face,outline.rings) or not outline.fits(rect,gap):
                            continue
                        candidates.append((inset,math.dist(old[:2],(x,y)),turn,x,y,angle))
        pending.remove(ref)
        for _,_,_,x,y,angle in sorted(candidates):
            position(fp,x,y,angle)
            if any(not outline.fits(box(p),gap) or any(overlap(box(p),r,gap) for r in keep+blocks)
                   for p in fp.Pads()):
                continue
            if not probe or not probe(pending|loose):
                publish_pose(board,fp)
                print(f'{ref} → {facing(spec,angle)} {angle}° ({x},{y})',flush=True)
                break
        else:
            position(fp,*old)
            raise ValueError(f'{ref}: no accessible edge position')
