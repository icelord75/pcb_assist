import json
import subprocess
from pathlib import Path

import pytest
import area
ROOT=Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('layers',[2,4])
def test_limits(tmp_path,layers):
    exe=tmp_path/'router'
    subprocess.run(['g++','-std=c++17','-O2',ROOT/'native'/('grid2.cpp' if layers==2 else 'grid.cpp'),'-o',exe],check=True)
    args=[exe,tmp_path/'paths','7']+(['100','.2','.5','.2','.2','1'] if layers==2 else [])
    def test(region):
        data='0 10 0 10\n'+region+'s -1 0 3 95 60 105 140 0 1 0\nn 1 0 A\np 60 100 0 A.1\np 140 100 0 A.2\n'
        return subprocess.run(args,input=data,text=True,capture_output=True).returncode
    assert test('')==0
    assert test('area 40 50 160 150\n')==0
    assert test('area 40 65 160 135\n')==2
    assert test('area 60 40 160 160\n')==2


def routed():
    k=area.k
    board=k.BOARD()
    net=k.NETINFO_ITEM(board,'SIG')
    board.Add(net)
    # Two long segments cross the selection. Only the dogleg may be removed.
    area.grid2.apply(board,dict(origin=[0,0]),['SIG 100 10 80 0 50 80 0 70 100 0 90 100 0 110 80 0 170 80 0'])
    return board


def test_whole_boundary_and_no_mutation():
    board=routed()
    before=area.records(board)
    rect=area.bounds([2,2,6,6])
    cfg=dict(origin=[0,0],width_mm=.1)
    items=list(area.plans(board,rect,cfg,set(),set()))
    assert len(items)==1
    item=items[0]
    assert len(item['remove'])==3
    assert set(item['pins'])=={(50,80,0),(110,80,0)}
    assert not list(area.plans(board,rect,cfg,set(),{'SIG'}))
    assert not list(area.plans(board,rect,dict(cfg,origin=[.001,0]),set(),set()))
    assert area.attempt(board,item,['SIG 100 50 80 0 110 80 0'],cfg,False,rect)=='changed'
    area.check(board,rect,before,set(item['remove']),{})
    outer=next(t for t in board.GetTracks() if area.uid(t) in before)
    outer.SetWidth(125000)
    with pytest.raises(ValueError,match='Retained'):
        area.check(board,rect,before,set(item['remove']),{})


def test_via_radius_and_branch():
    board=routed()
    k=area.k
    cfg=dict(origin=[0,0],width_mm=.1,via_mm=.5,drill_mm=.2)
    area.grid2.apply(board,cfg,['SIG 100 70 100 0 70 110 0 70 110 3'])
    via=next(t for t in board.GetTracks() if t.GetClass()=='PCB_VIA')
    assert not area.inside(via,area.bounds([2,2,6,5.75]))
    assert area.inside(via,area.bounds([2,2,6,5.76]))
    items=list(area.plans(board,area.bounds([2,2,6,6]),cfg,set(),set()))
    assert all((70,100,0) in item['pins'] for item in items)
    for t in board.GetTracks():
        t.SetLocked(True)
    assert not list(area.plans(board,area.bounds([2,2,6,6]),cfg,set(),set()))


def test_fill_change_outside_selection():
    board=routed()
    k=area.k
    zone=k.ZONE(board)
    zone.SetLayer(k.F_Cu)
    board.Add(zone)
    zone.Outline().NewOutline()
    for pt in [(0,0),(10000000,0),(10000000,10000000),(0,10000000)]:
        zone.Outline().Append(*pt)
    rect=area.bounds([2,2,6,6])
    with pytest.raises(ValueError,match='Zone fill'):
        area.check(board,rect,area.records(board),set(),{})


@pytest.mark.parametrize('value',[[0,0,0,1],[1,0,-1,2],[0,1,float('nan'),2],[0,0,1],None])
def test_invalid(value):
    with pytest.raises(ValueError):
        area.bounds(value)


def test_selection_gui(tmp_path):
    import os
    import sys
    pytest.importorskip('PyQt6')
    script = """
from gui import *
from PyQt6.QtTest import QTest
app=QApplication([])
w=Window(Path('examples/contours/divider.kicad_pcb').resolve())
w.show()
end=time.monotonic()+30
while w.proc and time.monotonic()<end:
    QTest.qWait(20)
assert w.base
w.base['traces']=[['A','F.Cu',104,55,106,55,.1],['A','F.Cu',106,55,115,55,.1]]
w.enable()
w.zone.click()
app.processEvents()
assert w.zone.isChecked() and not w.go.isEnabled()
c=w.canvas
c.layer='B.Cu'
c.magnify(1.05)
c.pan=QPointF(13,8)
c.transform()
def at(x,y):
    return (c.center+QPointF((x-c.mid.x())*c.sign,y-c.mid.y())*c.scale).toPoint()
start,end=at(103,53),at(108,58)
QTest.mousePress(c,Qt.MouseButton.LeftButton,pos=start)
QTest.mouseMove(c,end)
QTest.mouseRelease(c,Qt.MouseButton.LeftButton,pos=end)
assert w.region_info==(1,1) and w.go.isEnabled()
assert max(abs(x-y) for x,y in zip(w.region,[103,53,108,58]))<.08
QTest.mouseClick(c,Qt.MouseButton.RightButton,pos=start)
assert not w.region and not w.go.isEnabled()
"""
    subprocess.run([sys.executable,'-B','-c',script],cwd=ROOT,check=True,timeout=45,
                   env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)))
