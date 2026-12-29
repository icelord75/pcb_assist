"""KiCad board material, shared by placement, grid routing, pours and reports."""
import math
import pcbnew as k
from references import display_refs


def ring(chain):
    return [tuple(k.ToMM(chain.CPoint(i))) for i in range(chain.PointCount())]


def owns_edges(fp):
    return any(t.GetLayer() == k.Edge_Cuts for t in fp.GraphicalItems())


class Outline:
    def __init__(self, board):
        items = list(board.GetDrawings())
        for f in board.GetFootprints():
            items.extend(f.GraphicalItems())
        edges = [t for t in items if t.GetLayer() == k.Edge_Cuts]
        self.poly = k.SHAPE_POLY_SET()
        self.rings = []
        self.error = 0
        if not edges:
            return
        if (not board.GetBoardPolygonOutlines(self.poly, False)
                or self.poly.OutlineCount() != 1):
            raise ValueError('Expected one closed, non-intersecting Edge.Cuts outline with optional cutouts')
        # KiCad may report a false intersection for a polygon with holes.
        # KiCad builds the topology, check each closed ring individually.
        outer = self.poly.COutline(0)
        holes = [self.poly.CHole(0,i) for i in range(self.poly.HoleCount(0))]
        for chain in [outer, *holes]:
            single = k.SHAPE_POLY_SET()
            single.AddOutline(chain)
            if not chain.IsClosed() or single.IsSelfIntersecting():
                raise ValueError("Invalid Edge.Cuts ring")
        for i, hole in enumerate(holes):
            if outer.Intersects(hole) or not outer.PointInside(hole.CPoint(0)):
                raise ValueError("Cutout crosses outer Edge.Cuts")
            for other in holes[:i]:
                if (hole.Intersects(other) or hole.PointInside(other.CPoint(0))
                        or other.PointInside(hole.CPoint(0))):
                    raise ValueError("Overlapping Edge.Cuts cutouts")
        self.rings = [ring(chain) for chain in [outer, *holes]]
        if any(len(r)<3 for r in self.rings):
            raise ValueError('Degenerate Edge.Cuts ring')
        if any(t.GetClass() != 'PCB_SHAPE' or t.GetShape() not in
               (k.SHAPE_T_SEGMENT, k.SHAPE_T_RECT) for t in edges):
            self.error = max(.005, k.ToMM(board.GetDesignSettings().m_MaxError))
        xs, ys = zip(*self.rings[0])
        self.bounds = [min(xs), min(ys), max(xs), max(ys)]
        self.rectangle = len(self.rings)==1 and len(xs)==4 and len(set(xs))==len(set(ys))==2

    def require(self):
        if not self.rings:
            raise ValueError('Missing Edge.Cuts outline')
        return self

    def emit(self, origin, emit):
        for r in self.rings:
            emit('ring', self.error, len(r),
                 *(round((v-o)*20, 7) for pt in r for v,o in zip(pt,origin)))

    def inset(self, margin):
        if not math.isfinite(margin) or margin < 0:
            raise ValueError('Invalid outline margin')
        poly = k.SHAPE_POLY_SET(self.require().poly)
        amount = k.FromMM(margin+self.error)
        if amount:
            poly.Deflate(amount, k.CORNER_STRATEGY_ROUND_ALL_CORNERS, 1000)
        if not poly.OutlineCount():
            raise ValueError('Margin removes the entire board')
        return poly

    def fits(self, rect, gap):
        if not self.rings:
            return True
        x,y,u,v = rect
        d = gap+self.error
        l,t,r,b = self.bounds
        if x-d < l or u+d > r or y-d < t or v+d > b:
            return False
        if self.rectangle:
            return True
        # Subtract actual material. A small cutout wholly inside the box
        # would pass a test of just the four corners.
        a = k.VECTOR2I(math.floor((x-d)*1e6), math.floor((y-d)*1e6))
        c = k.VECTOR2I(math.ceil((u+d)*1e6), math.ceil((v+d)*1e6))
        rem = k.SHAPE_POLY_SET()
        rem.NewOutline()
        for i,j in ((a.x,a.y),(c.x,a.y),(c.x,c.y),(a.x,c.y)):
            rem.Append(i,j)
        rem.BooleanSubtract(self.poly)
        return rem.OutlineCount() == 0

    def preplaced(self, fp):
        if not self.rings:
            return False
        return (owns_edges(fp) or self.poly.Contains(fp.GetPosition())
                or any(self.poly.Contains(p.GetPosition()) for p in fp.Pads()))


def protected(board, cfg, outline):
    return {ref for ref,f in display_refs(board)
            if f.IsLocked() or f.GetReference() in cfg.get('fixed', {}) or outline.preplaced(f)}
