"""Mechanical constraints in top-view board coordinates, mm."""
from place import k, box, xy, overlap, pad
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
    return issues
