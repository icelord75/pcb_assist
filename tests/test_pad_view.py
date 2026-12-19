"""Geometry tests for the scene shared by GUI and report."""
import pcbnew as k
from pad_view import pad_geometry
import pytest


def make_pad():
    board=k.BOARD()
    fp=k.FOOTPRINT(board)
    board.Add(fp)
    pad=k.PAD(fp)
    fp.Add(pad)
    pad.SetPosition(k.VECTOR2I_MM(10,10))
    return board,fp,pad


def test_rotated_slot():
    board,fp,p=make_pad()
    p.SetShape(k.PAD_SHAPE_OVAL)
    p.SetSize(k.VECTOR2I(k.FromMM(5.08),k.FromMM(2.54)))
    p.SetDrillShape(k.PAD_DRILL_SHAPE_OBLONG)
    p.SetDrillSize(k.VECTOR2I(k.FromMM(4.572),k.FromMM(1)))
    p.SetOrientationDegrees(90)
    d=pad_geometry(p,board)
    assert d['drill']==[4.572,1.]
    for layer in ['F.Cu','B.Cu']:
        x,y=zip(*d['layers'][layer][0])
        assert abs(max(x)-min(x)-2.54)<.01
        assert abs(max(y)-min(y)-5.08)<.01


def test_bottom_and_npth():
    board,fp,p=make_pad()
    p.SetAttribute(k.PAD_ATTRIB_SMD)
    layers=k.LSET()
    layers.AddLayer(k.B_Cu)
    p.SetLayerSet(layers)
    p.SetSize(k.VECTOR2I_MM(2,2))
    p.SetDrillSize(k.VECTOR2I(0,0))
    assert set(pad_geometry(p,board)['layers'])=={'B.Cu'}
    p.SetAttribute(k.PAD_ATTRIB_NPTH)
    p.SetDrillSize(k.VECTOR2I_MM(2,2))
    assert pad_geometry(p,board)==dict(drill=[2.,2.],layers={})


def test_live_dimensions():
    pytest.importorskip("PyQt6")
    from gui import paths_frame
    assert paths_frame('S 100 10 20 3',[0,0],.65,.35)['via_sizes']==[[.65,.35]]
