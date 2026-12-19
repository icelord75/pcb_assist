"""Validate the locked subset independently of whole-net critical snapshots."""
from freeze import geometry, verify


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
    for t in unlocked:
        board.Delete(t)
    verify_locks(board,locks)
    return locks


def existing_pour(board, pour):
    layer=board.GetLayerID(pour['layer'])
    return any(not z.GetIsRuleArea() and z.GetLayerSet().Contains(layer)
               and z.GetNetname()==pour['net'] for z in board.Zones())
