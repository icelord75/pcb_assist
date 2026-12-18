"""Reusable, exact copper snapshots for KiCad 10. Integer coordinates are nm."""
import argparse
import json
from pathlib import Path

import pcbnew as k


def geometry(board, track):
    a, b = track.GetStart(), track.GetEnd()
    if track.GetClass() == 'PCB_VIA':
        if track.TopLayer() != k.F_Cu or track.BottomLayer() != k.B_Cu:
            raise ValueError('Only through vias can be frozen')
        return ['via', a.x, a.y, track.GetWidth(k.F_Cu), track.GetDrillValue()]
    if track.GetClass() != 'PCB_TRACK':
        raise ValueError('Only straight segments and through vias can be frozen')
    p, q = sorted([(a.x, a.y), (b.x, b.y)])
    return [board.GetLayerName(track.GetLayer()), *p, *q, track.GetWidth()]


def endpoints(board, names):
    result = {name: [] for name in names}
    for fp in board.GetFootprints():
        for pad in fp.Pads():
            name = pad.GetNetname()
            if name not in result:
                continue
            p, size = pad.GetPosition(), pad.GetSize()
            result[name].append([fp.GetReference(), pad.GetNumber(), p.x, p.y,
                                 fp.IsFlipped(), pad.GetOrientationDegrees() % 360,
                                 size.x, size.y, int(pad.GetShape()), pad.GetDrillSize().x])
    for points in result.values():
        points.sort()
    return result


def capture(board, names, require_locks=False):
    nets = {name: [] for name in names}
    for t in board.GetTracks():
        name = t.GetNetname()
        if name in nets:
            if require_locks and not t.IsLocked():
                raise ValueError(f'{name}: unlocked copper')
            nets[name].append(geometry(board, t))
    pads = endpoints(board, nets)
    for name, pieces in nets.items():
        if not pieces or not pads[name]:
            raise ValueError(f'{name}: missing copper or pads')
        pieces.sort()
    return {'layers': board.GetCopperLayerCount(), 'pads': pads, 'copper': nets}


def check_connections(board, names, report):
    # Map by KiCad UUID so that net names and translated DRC messages need no parsing.
    objects = [p for f in board.GetFootprints() for p in f.Pads()] + list(board.GetTracks())
    ids = {o.m_Uuid.AsString(): o.GetNetname() for o in objects if o.GetNetname() in names}
    for violation in report['unconnected_items']:
        for item in violation['items']:
            if item['uuid'] in ids:
                raise ValueError(f"Open frozen net: {ids[item['uuid']]}")


def verify(board, expected):
    actual = capture(board, expected['copper'], require_locks=True)
    if actual != expected:
        changed = [name for name in expected['copper']
                   if any(actual[key][name] != expected[key][name] for key in ('pads','copper'))]
        raise ValueError(f'Frozen copper, stack or terminals changed: {changed}')


def install(board, snapshot, *, extend=False, lock=True):
    nets = snapshot['copper']
    if board.GetCopperLayerCount() != snapshot['layers']:
        raise ValueError('Layer count changed')
    current = endpoints(board, nets)
    if current != snapshot['pads']:
        raise ValueError('Pads changed: ' + ', '.join(n for n in nets if current[n] != snapshot['pads'][n]))
    existing = {name: [] for name in nets}
    for t in board.GetTracks():
        if t.GetNetname() in nets:
            existing[t.GetNetname()].append(geometry(board,t))
    if not extend and any(existing.values()):
        raise ValueError('Remove existing routing of target nets from the input design first')
    for name, pieces in nets.items():
        for layer, x, y, *args in pieces:
            if layer == 'via':
                width, drill = args
                t = k.PCB_VIA(board)
                t.SetLayerPair(k.F_Cu, k.B_Cu)
                t.SetPosition(k.VECTOR2I(x, y))
                t.SetDrill(drill)
            else:
                u, v, width = args
                layer_id = board.GetLayerID(layer)
                if layer_id not in board.GetEnabledLayers().CuStack():
                    raise ValueError(f'Missing layer {layer}')
                t = k.PCB_TRACK(board)
                t.SetLayer(layer_id)
                t.SetStart(k.VECTOR2I(x, y))
                t.SetEnd(k.VECTOR2I(u, v))
            t.SetWidth(width)
            t.SetNet(board.FindNet(name))
            t.SetLocked(lock)
            board.Add(t)
    expected = dict(snapshot, copper={n: sorted(existing[n]+parts) for n,parts in nets.items()})
    if capture(board, nets, require_locks=lock) != expected:
        raise ValueError("Saved route geometry differs from board")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board', type=Path)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('--nets', nargs='+', help='Save selected routes from a DRC-checked board')
    args = parser.parse_args()
    board = k.LoadBoard(str(args.board.resolve()))
    if args.nets:
        snap = capture(board, args.nets)
        with args.snapshot.open('x') as out:
            json.dump(snap, out, ensure_ascii=False, sort_keys=True)
    else:
        verify(board, json.loads(args.snapshot.read_text()))
        print('Площадки, медь и блокировка совпадают')
