from pathlib import Path
import pytest
from auto_profile import propose
from place import optimize, k, position, xy
from board_outline import Outline


def divider():
    return k.LoadBoard(str(Path(__file__).resolve().parents[1]/'examples/divider/divider.kicad_pcb'))


def state(board):
    return {f.GetReference():(tuple(xy(f)),f.GetOrientationDegrees(),f.GetLayer())
            for f in board.GetFootprints()}


def test_parked_placement():
    profiles = []
    for angle in (0,90):
        board = divider()
        for i,fp in enumerate(board.GetFootprints()):
            if fp.GetReference() != 'J1':
                position(fp, 180+i*10, 40+angle, angle)
        before = state(board)
        cfg = propose(board)
        assert before == state(board)
        profiles.append(cfg)
        assert set(cfg['place']) == {'C1','R1','R2'}
        optimize(board,cfg)
        assert state(board)['J1'] == before['J1']
        outline = Outline(board).require()
        assert all(outline.preplaced(fp) for fp in board.GetFootprints())
    assert profiles[0] == profiles[1]


def test_reject_locked_or_port_outside():
    board = divider()
    with pytest.raises(ValueError,match='No parked'):
        propose(board)
    fp = board.FindFootprintByReference('J1')
    position(fp,180,100,0)
    with pytest.raises(ValueError,match='ports|Locked'):
        propose(board)
    fp.SetLocked(True)
    with pytest.raises(ValueError,match='Locked'):
        propose(board)
