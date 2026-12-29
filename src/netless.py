"""Tracks that join pins without a net. KiCad reports no open connection there, so nobody would miss them after a new route."""
from collections import defaultdict

import pcbnew as k
from board_rules import emit_drill
from multilayer import outline_of, strips, via_width
from references import display_refs
from replace_words import say


def loose(board):
    """The tracks, arcs and vias without a net, in board order."""
    return [t for t in board.GetTracks() if t.GetNetCode() <= 0]


def groups(board):
    """[dict(tracks, pins, nets)]: tracks without a net that touch each other, with the pins without a net and the nets that they touch.

    `pins` is {(name of the part, pad number)}. Pads of one part with the same number are one pin.
    """
    own = loose(board)
    if not own:
        return []
    nodes = [(t, None) for t in own]
    for name, fp in display_refs(board):
        nodes += [(p, (name, p.GetNumber())) for p in fp.Pads() if p.GetAttribute() != k.PAD_ATTRIB_NPTH]
    nodes += [(t, None) for t in board.GetTracks() if t.GetNetCode() > 0]
    nodes += [(d, None) for d in board.GetDrawings() if d.GetClass() == 'PCB_SHAPE' and d.IsOnCopperLayer()]
    layers = [layer for layer in board.GetEnabledLayers().CuStack()]
    boxes = [item.GetBoundingBox() for item, _ in nodes]
    parent, shapes = list(range(len(nodes))), {}

    def root(i):
        while parent[i] != i:
            parent[i] = i = parent[parent[i]]
        return i

    def shape(i, layer):
        if (i, layer) not in shapes:
            shapes[i, layer] = outline_of(nodes[i][0], layer)
        return shapes[i, layer]

    def touch(i, j):
        for layer in layers:
            if nodes[i][0].IsOnLayer(layer) and nodes[j][0].IsOnLayer(layer):
                common = k.SHAPE_POLY_SET(shape(i, layer))
                common.BooleanIntersection(shape(j, layer))
                if common.Area() > 0:
                    return True
        return False
    active = []
    for i in sorted(range(len(nodes)), key=lambda i: boxes[i].GetX()):
        active = [j for j in active if boxes[j].GetRight() >= boxes[i].GetX()]
        for j in active:
            # Copper with a net joins nothing here, it only names the net.
            if min(i, j) < len(own) and root(i) != root(j) and boxes[i].Intersects(boxes[j]) and touch(i, j):
                parent[root(i)] = root(j)
        active.append(i)
    found = defaultdict(lambda: dict(tracks=[], pins=set(), nets=set()))
    for i, (item, pin) in enumerate(nodes):
        row = found[root(i)]
        if i < len(own):
            row['tracks'].append(item)
        elif item.GetNetCode() > 0:
            row['nets'].add(item.GetNetname())
        elif pin:
            row['pins'].add(pin)
    return [row for row in found.values() if row['tracks']]


def pin_names(row):
    return ' - '.join([f'{name}.{number}' if number else name or 'a part without a name' for name, number in sorted(row['pins'])] +
                      [f'net {net}' for net in sorted(row['nets'])])


def describe(rows, most=8):
    return '; '.join(map(pin_names, rows[:most]))+(f' and {len(rows)-most} more' if len(rows) > most else '')


def reached(board):
    """[dict(tracks, pins, nets)]: pins without a net on which a track of a net ends. Opening a board, KiCad gives the net
    also to tracks without one that touch it, but never to the pin. An unnamed pad is no pin."""
    ends = [(tuple(at), t) for t in board.GetTracks() if t.GetNetCode() > 0 for at in {tuple(t.GetStart()), tuple(t.GetEnd())}]
    found = {}
    for name, fp in display_refs(board):
        for p in fp.Pads():
            if p.GetNetCode() > 0 or not p.GetNumber() or p.GetAttribute() == k.PAD_ATTRIB_NPTH:
                continue
            box = p.GetBoundingBox()
            x, y, right, bottom = box.GetX(), box.GetY(), box.GetRight(), box.GetBottom()
            for at, t in ends:
                if x <= at[0] <= right and y <= at[1] <= bottom and p.HitTest(k.VECTOR2I(*at)) and any(map(p.IsOnLayer, t.GetLayerSet().CuStack())):
                    row = found.setdefault(t.GetNetname(), dict(tracks=[], pins=set(), nets={t.GetNetname()}))
                    row['tracks'].append(t)
                    row['pins'].add((name, p.GetNumber()))
    return list(found.values())


def joints(board):
    """The groups that join two pins or more. Raises ValueError when pins hang on a net that they do not have: no router can keep that."""
    rows = [row for row in groups(board) if row['pins'] and len(row['pins'])+len(row['nets']) > 1]
    if mixed := sorted([row for row in rows if row['nets']]+reached(board), key=pin_names):
        raise ValueError(say('joined_pins', pins=describe(mixed)))
    return sorted(rows, key=pin_names)


def pins(rows):
    """What the groups join, to compare two boards."""
    return {frozenset(row['pins']) for row in rows}


def emit(board, index, ticks, emit_row):
    """The kept tracks as fixed copper for the router of two layers. `index` is {layer of KiCad: layer of the router}."""
    for t in loose(board):
        if t.GetClass() == 'PCB_VIA':
            at = ticks(k.ToMM(t.GetPosition()))
            emit_drill(board, t, emit_row, ticks)
            emit_row('s', -1, 0, 3, *at, *at, via_width(board, t)/2e6, 0, 0)
        elif t.GetClass() == 'PCB_TRACK':
            emit_row('s', -1, 0, index[t.GetLayer()], *ticks(k.ToMM(t.GetStart())), *ticks(k.ToMM(t.GetEnd())), k.ToMM(t.GetWidth())/2, 0, 0)
        else:
            for low, high in strips(outline_of(t, t.GetLayer()), .02):
                emit_row('s', -1, 0, index[t.GetLayer()], *ticks(low), *ticks(high), 0, 1, 0)
