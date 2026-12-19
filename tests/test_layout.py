import math
import os
import subprocess
import sys
import pytest
from layout_diff import compare,alignment,arc_points


def frame(*traces):
    return dict(bounds=[0,0,10,10],traces=traces,vias=[],via_sizes=[],parts={})


def wire(a,b,n='A',l='F.Cu',w=.2):
    return [n,l,a,0,b,0,w]


def test_union():
    a=frame(wire(0,4),wire(3,6))
    b=frame(wire(6,2),wire(0,2))
    assert all(not r['traces'] for r in compare(a,b))
    c=frame(wire(1,3))
    left,right=compare(a,c)
    assert left['length']==4 and right['length']==0


@pytest.mark.parametrize('change',[dict(n='A1'),dict(l='B.Cu'),dict(w=.21)])
def test_track_identity(change):
    a=frame(wire(0,1))
    b=frame(wire(0,1,**change))
    assert [r['length'] for r in compare(a,b)]==[1,1]


def test_offset_diagonal():
    a=frame(['N','F.Cu',0,0,3,-3,.15])
    b=frame(['N','F.Cu',13,17,11,19,.15],['N','F.Cu',11,19,10,20,.15])
    b['bounds']=[10,20,10,10]
    assert alignment(a,b,False)[1]==(0,0,20,30)
    offset,rect=alignment(a,b,True)
    assert rect==(0,0,10,10)
    assert all(not r['traces'] for r in compare(a,b,offset))


def test_via_identity():
    a,b=frame(),frame()
    for d in a,b:
        d.update(vias=[['A',2,3],['B',2,4]],via_sizes=[[.5,.2],[.5,.2]],stack=['F.Cu','In1.Cu','B.Cu'])
    b['via_sizes'][1]=[.5,.25]
    assert [r['vias'] for r in compare(a,b)]==[{1},{1}]
    b.update(via_layers=[['F.Cu','In1.Cu'],b['stack']])
    assert [r['vias'] for r in compare(a,b)]==[{0,1},{0,1}]


def test_arc():
    pts=arc_points((-1,0),(0,1),(1,0),(0,0))
    assert pts==arc_points((1,0),(0,1),(-1,0),(0,0))[::-1]
    assert all(y>=0 for x,y in pts)
    assert max(1-math.hypot((x+u)/2,(y+v)/2) for (x,y),(u,v) in zip(pts,pts[1:]))<=.001


def test_layer_pick():
    pytest.importorskip('PyQt6')
    from net_pick import candidates
    d=frame(wire(0,2),wire(1,3,n='A1',l='B.Cu'))
    d['parts']={'U1':dict(side='B',pads=[['1','VCC',2,2,2,2,45,0]])}
    d['pad_shapes']={'U1':[dict(layers={'B.Cu':[[[1,2],[2,1],[3,2],[2,3]]]})]}
    assert set(candidates(d,'*',1.5,0,50))=={'A','A1'}
    assert set(candidates(d,'F.Cu',1.5,.09,50))=={'A'}
    assert not candidates(d,'F.Cu',2,2,50)
    assert not candidates(d,'B.Cu',1.05,1.05,50)
    assert set(candidates(d,'B.Cu',2,2,50))=={'VCC'}


def test_desktop(tmp_path):
    pytest.importorskip('PyQt6')
    subprocess.run([sys.executable,'-B','-c',"""
from gui import *
from layout_dialog import Comparison
from PyQt6.QtTest import QTest
app=QApplication([])
w=Window()
w.show()
def wait(x):
    for _ in range(500):
        if not x.proc:return
        QTest.qWait(20)
    raise AssertionError('worker timeout')
wait(w)
assert w.base
f=w.base
ref,pad=next((r,p) for r,c in f['parts'].items() for p in c['pads'] if p[1])
pt=pad[2:4]
w.canvas.focus(*pt)
QTest.qWait(30)
pos=w.canvas.rect().center()
QTest.mouseClick(w.canvas,Qt.MouseButton.LeftButton,pos=pos)
assert w.canvas.exact==pad[1]
w.search.setText('abc')
assert not w.canvas.exact
c=Comparison(w,Board,HOME)
c.show()
c.load(1,w.src)
wait(c)
assert c.diffs and not any(d['nets'] for d in c.diffs)
a,b=c.boards
a.magnify(2)
QTest.mousePress(a,Qt.MouseButton.LeftButton,pos=pos)
QTest.mouseMove(a,pos+QPointF(10,10).toPoint())
QTest.mouseRelease(a,Qt.MouseButton.LeftButton,pos=pos+QPointF(10,10).toPoint())
assert a.zoom==b.zoom==2 and a.pan==b.pan and not a.exact
c.layer.setCurrentIndex(c.layer.findData('B.Cu'))
assert a.layer==b.layer=='B.Cu'
c.wipe.click()
QTest.qWait(30)
assert a.geometry()==b.geometry()
for value,expected in [(0,b),(1000,a)]:
    c.slider.setValue(value)
    assert c.canvas.childAt(50,50) is expected
c.slider.setValue(500)
c.resize(1050,650)
QTest.qWait(30)
assert c.canvas.childAt(50,50) is a and c.canvas.childAt(a.width()-50,50) is b
c.wipe.click()
QTest.qWait(30)
assert a.mask().isEmpty() and a.geometry().right()<b.geometry().left()
c.accept()
w.close()
"""],env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)),check=True,timeout=40)
