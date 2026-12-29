"""Validate the locked subset independently of whole-net critical snapshots."""
from freeze import geometry, verify
import netless


def locked_signature(board):
    return {t.m_Uuid.AsString(): [t.GetNetname(), geometry(board,t)]
            for t in board.GetTracks() if t.IsLocked()}


def verify_locks(board, expected):
    if locked_signature(board) != expected:
        raise ValueError('Locked copper changed')


def prepare(board, rules, frozen, reroute):
    verify(board,frozen)
    locks=locked_signature(board)
    partial=set(rules['partial'])
    extra={name for name,_ in locks.values()} - set(frozen['copper'])
    if extra != partial:
        raise ValueError(f'Check critical.json and grid.json partial. Expected partial: {sorted(extra)}')
    unlocked=[t for t in board.GetTracks() if not t.IsLocked()]
    if unlocked and not reroute:
        raise ValueError('Unlocked copper. Select Reroute copy.')
    if unlocked and (lost := [row for row in netless.joints(board) if not all(t.IsLocked() for t in row['tracks'])]):
        raise ValueError(f'Tracks without a net join pins: {netless.describe(lost)}. A new route would lose these connections. '
                         'Give these pins a net in the schematic first')
    for t in unlocked:
        board.Delete(t)
    verify_locks(board,locks)
    return locks


def existing_pour(board, pour):
    layer=board.GetLayerID(pour['layer'])
    return any(not z.GetIsRuleArea() and z.GetLayerSet().Contains(layer)
               and z.GetNetname()==pour['net'] for z in board.Zones())
