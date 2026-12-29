"""Keep thermal spokes while finished copper is straightened or widened. KiCad reports only a part of the losses."""
import pcbnew as k

import spokes


class Guard:
    """The spokes of one board. A changed copy of it must not connect any pad worse.

    rays are the living spokes for Space.spoke(), so that most changes stay out of them at once.
    Without a board that can be measured nothing is guarded.
    """
    def __init__(self, pcb, board):
        self.rays,self.good = [],None
        if spokes.custom(pcb) or spokes.hatched(board):
            return
        from spoke_plan import living
        self.rays = living(board)  # fills the zones
        self.good,self.cut = self.state(board)

    def state(self, board):
        """Pads with enough connections and pads without a spoke, by name: KiCad 4 boards get new UUIDs at every load."""
        table = spokes.survey(board)
        names = {spokes.uid(p):name for name,p in spokes.named(board).items()}
        return [{(names[u],l,z) for u,l,z in rows} for rows in
                (spokes.steady(table,spokes.required(board)),spokes.cut_off(board,table))]

    def worse(self, board):
        """[(pad, layer)] of a filled copy that lost a connection KiCad asks for, or the last spoke."""
        if self.good is None:
            return []
        self.seen = self.state(board)
        good,cut = self.seen
        pads = spokes.named(board)
        return [(pads[name],l) for name,l in sorted({row[:2] for row in (self.good-good)|(cut-self.cut)}) if name in pads]

    def accept(self):
        """The copy judged last is the board to compare with from now on."""
        if self.good is not None:
            self.good,self.cut = self.seen


def gap(zone, track, layer):
    """How far the pour stays from the track, in nm: the larger clearance of the two. A net class may ask for more than the zone."""
    return max(zone.GetLocalClearance() or 0,zone.GetOwnClearance(layer),track.GetOwnClearance(layer))


def pockets(pad, zone, layer):
    """Pieces of the pour at this pad that are separate once the pad is taken away. The largest one is no pocket."""
    around = spokes.window(pad,zone,layer)
    rest = k.SHAPE_POLY_SET(zone.GetFilledPolysList(layer))
    rest.BooleanSubtract(spokes.shape(pad,layer,spokes.relief(pad,zone,layer)[1]*.44))
    return [p for p in sorted(spokes.islands(rest),key=lambda p:p.Area())[:-1] if p.Collide(around,0)]


def near(board, pad, layer, fresh, classes=False):
    """Nets of the fresh tracks that stand beside the pad or close the pour behind it. classes also looks at the clearance of net classes."""
    found = set()
    for z in spokes.zones(board,pad,layer):
        places = [spokes.window(pad,z,layer),*pockets(pad,z,layer)]
        reach = lambda t: (gap(z,t,layer) if classes else z.GetLocalClearance() or 0)+z.GetMinThickness()+100000
        found.update(t.GetNetname() for t in fresh if t.IsOnLayer(layer)
                     and any(p.Collide(t.GetEffectiveShape(layer),reach(t)) for p in places))
    return found
