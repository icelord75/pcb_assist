"""Boards with all their copper on one side, as people make them at home. A new route must not need the other side."""
import json
from pathlib import Path

import pcbnew as k

LAYERS = {'top': k.F_Cu, 'bottom': k.B_Cu}
KEPT = '.drawn-side.json'  # travels with a copy of the same name whose tracks are gone
TIME = 600                 # seconds for a side that the program has found, before it takes both. 12 of 14 boards that can be routed there need less
ENOUGH = .5                # of the nets have copper. A board that is hardly begun tells nothing about its sides


def used(board):
    """'top' or 'bottom' when all tracks, copper areas and connected SMD pads lie there, else None. Copper drawings count when they have a net. Vias alone need no second side."""
    if board.GetCopperLayerCount() != 2:
        return None
    zones = [z for z in [*board.Zones(), *(z for fp in board.GetFootprints() for z in fp.Zones())] if not z.GetIsRuleArea()]
    tracks = [t for t in board.GetTracks() if t.GetClass() != 'PCB_VIA']
    pads = {}
    for p in board.GetPads():
        if p.GetNetCode() > 0:
            pads.setdefault(p.GetNetCode(), []).append(p)
    nets = {code for code, row in pads.items() if len(row) > 1}
    copper = {item.GetNetCode() for item in [*tracks, *zones]} & nets
    shapes = [d for d in [*board.GetDrawings(), *(d for fp in board.GetFootprints() for d in fp.GraphicalItems())]
              if d.GetClass() == 'PCB_SHAPE' and d.IsOnCopperLayer() and d.GetNetCode() > 0]
    if not tracks or len(copper) < ENOUGH*len(nets):
        return None
    for name, layer in LAYERS.items():
        other = next(x for x in LAYERS.values() if x != layer)
        smd = (p for code in nets for p in pads[code] if not p.GetDrillSize().x)
        if not any(item.IsOnLayer(other) for item in [*tracks, *zones, *shapes, *smd]):
            return name


def remember(board):
    """Write used() beside a copy before its tracks go."""
    file = Path(board.GetFileName()).with_suffix(KEPT)
    side = chosen(board, {})
    file.unlink(missing_ok=True)
    if side:
        file.write_text(json.dumps(dict(side=side))+'\n', encoding='utf-8')
    return side


def chosen(board, cfg):
    """The only side for tracks, None for both: what the settings say, or how the board is made."""
    side = cfg.get('side', 'auto')
    if side != 'auto':
        return side if side in LAYERS else None
    if any(t.GetNetCode() > 0 for t in board.GetTracks()):
        return used(board)
    file = Path(board.GetFileName()).with_suffix(KEPT) if board.GetFileName() else None
    if not file or not file.is_file():
        return None
    try:
        side = json.loads(file.read_text(encoding='utf-8'))['side']
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError(f'{file.name} cannot be read: {error}') from None
    if side not in LAYERS:
        raise ValueError(f'{file.name} cannot be read: unknown side {side!r}')
    return side


def settle(board, cfg):
    """cfg for the router with chosen() written in. Call it while the board still has its tracks."""
    side = chosen(board, cfg)
    return dict(cfg, side=side) if side else {key: value for key, value in cfg.items() if key != 'side' or value == 'both'}


def crossed(board, cfg):
    """How many routed tracks and vias break the promise of cfg['side']."""
    layer = LAYERS.get(cfg.get('side'))
    return 0 if layer is None else sum(t.GetNetCode() > 0 and (t.GetClass() == 'PCB_VIA' or t.GetLayer() != layer) for t in board.GetTracks())
