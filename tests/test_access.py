import pytest
from access import corridor, facing, blocked_edge, validate


def test_turns():
    spec=dict(face='S',width=4,depth=6,inset=.5)
    assert corridor([1,1,5,5],0,spec)==[1,4.5,5,11]
    assert corridor([1,1,5,5],90,spec)==[4.5,1,11,5]
    assert facing(spec,180)=='N'
    assert facing(spec,-90)=='W'
    with pytest.raises(ValueError):
        facing(spec,45)


def test_cutout_and_width():
    outer=[[0,0],[10,0],[10,10],[0,10]]
    hole=[[5,2],[6,2],[6,3],[5,3]]
    assert not blocked_edge([4,-1,7,4],'N',[outer])
    assert blocked_edge([4,-1,7,4],'N',[outer,hole])
    assert blocked_edge([4,1,7,4],'N',[outer])
    assert blocked_edge([4,-1,7,4],'S',[outer])
    assert blocked_edge([4,-1,7,4],'N',[])


@pytest.mark.parametrize('bad',[{'zones':[['F',1,2,1,3]]},{'zones':[['X',1,2,3,4]]},
                                {'ports':{'J1':dict(face='N',depth=1,width=-1,inset=0)}}])
def test_invalid(bad):
    with pytest.raises(ValueError):
        validate(bad)


def sample():
    from pathlib import Path
    from place import k,position
    board=k.LoadBoard(str(Path(__file__).resolve().parents[1]/'examples/contours/divider.kicad_pcb'))
    fp=board.FindFootprintByReference('R1')
    position(fp,109,44,0)
    spec=dict(face='S',width=2,depth=4,inset=.2,auto=True)
    cfg=dict(step=.1,gap=.1,place={},access=dict(ports={'R1':spec}))
    return board,fp,cfg


def test_loose_and_protected():
    from place import optimize,xy
    from mechanics import access_issues
    board,fp,cfg=sample()
    optimize(board,cfg)
    assert fp.GetOrientationDegrees()%360==180
    assert not access_issues(board,cfg)
    old=xy(fp)
    cfg['access']['zones']=[['F',100,49,118,54]]
    optimize(board,cfg)
    assert xy(fp)==old
    assert any('R1' in msg for msg in access_issues(board,cfg))


def test_no_escape_and_lock():
    from place import optimize,xy
    board,fp,cfg=sample()
    cfg['access']['zones']=[['*',95,40,125,70]]
    with pytest.raises(ValueError,match='no accessible'):
        optimize(board,cfg)
    assert tuple(xy(fp))==(109,44)
    fp.SetLocked(True)
    optimize(board,cfg)
    assert tuple(xy(fp))==(109,44)


def test_rotation_disabled():
    from place import optimize
    board,fp,cfg=sample()
    cfg['access']['rotate']=False
    optimize(board,cfg)
    assert fp.GetOrientationDegrees()%360==0


def test_blocked_cable_both_sides():
    from place import optimize,xy,k,position
    from mechanics import access_issues
    board,fp,cfg=sample()
    optimize(board,cfg)
    x,y=xy(fp)
    obstruction=board.FindFootprintByReference('R2')
    position(obstruction,x,y-1,0)
    assert any('R2' in msg and 'R1' in msg for msg in access_issues(board,cfg))
    obstruction.Flip(obstruction.GetPosition(),k.FLIP_DIRECTION_LEFT_RIGHT)
    assert not access_issues(board,cfg)
    p=list(obstruction.Pads())[0]
    p.SetDrillSize(k.VECTOR2I(300000,300000))
    assert any('R2' in msg and 'R1' in msg for msg in access_issues(board,cfg))


def test_dialog(tmp_path):
    import os,sys,subprocess
    from pathlib import Path
    pytest.importorskip('PyQt6')
    code="""
from gui import *
from access_gui import AccessDialog
from PyQt6.QtTest import QTest
app=QApplication([])
w=Window()
w.show()
for _ in range(1000):
    QTest.qWait(10)
    if not w.proc: break
assert w.mechanics_btn.isEnabled()
for language in ('RU','EN'):
    w.switch(language)
    d=AccessDialog(w,Board,{})
    d.show()
    QTest.qWait(50)
    d.side.setCurrentIndex(1)
    c=d.canvas
    c.transform()
    def at(x,y):
        return (c.center+QPointF((x-c.mid.x())*c.sign,y-c.mid.y())*c.scale).toPoint()
    QTest.mousePress(c,Qt.MouseButton.LeftButton,pos=at(103,54))
    QTest.mouseRelease(c,Qt.MouseButton.LeftButton,pos=at(101,52))
    assert d.zones[0][0]=='B' and not w.region
    assert max(abs(a-b) for a,b in zip(d.zones[0][1:],[101,52,103,54]))<.06
    d.remove()
    assert not d.zones
    d.refs.setCurrentText('R1')
    d.face.setCurrentIndex(1)
    d.finish()
    assert d.result() and 'R1' in d.ports
    assert not w.access
"""
    subprocess.run([sys.executable,'-B','-c',code],cwd=Path(__file__).resolve().parents[1],check=True,timeout=30,
                   env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)))
