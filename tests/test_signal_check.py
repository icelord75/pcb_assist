import pytest
import pcbnew as k
from signal_check import Plane,joined,proximity,validate,suggest,exposure,audit


@pytest.mark.parametrize('cfg',[{'analog':'ADC'}, {'analog':['CLK'],'digital':['CLK']},
                                {'gap_mm':True},{'gap_mm':0},{'min_mm':-1},{'ground':['GND','GND']},
                                {'gap_mm':float('nan')},{'wrong':1}])
def test_invalid(cfg):
    with pytest.raises(ValueError):
        validate(cfg)


def test_roles():
    cfg=suggest({'CLK':'Default','AIN':'Analog','GND':'Power','VBUS':'Power',
                 'B':'Bus','/SIGNAL':'Default'},{'sensitive':['/SIGNAL']})
    assert cfg['digital']==['B','CLK'] and cfg['analog']==['/SIGNAL','AIN']
    assert cfg['ground']==['GND']


def test_overlap_and_layer():
    cfg=validate(dict(analog=['AD'],digital=['CLK']))
    rows=[('AD','F',(0,0),(10,0),.2),('CLK','F',(0,.4),(6,.4),.2),
          ('CLK','F',(6,.4),(10,.4),.2),('CLK','B',(0,0),(10,0),.2)]
    r,=proximity(rows,cfg)
    assert r['gap']==pytest.approx(.2) and r['mm']==pytest.approx(10)
    assert not proximity([rows[0],rows[-1]],cfg)
    assert not exposure((0,0),(1,0),(0,.7),(1,.7),.7)
    assert exposure((0,0),(10,0),(5,1),(5,-1),.5)==pytest.approx((.45,.55,0))


def rect(x,y,a,b):
    p=k.SHAPE_POLY_SET()
    p.NewOutline()
    for u,v in ((x,y),(a,y),(a,b),(x,b)):
        p.Append(round(u*1e6),round(v*1e6))
    return p


def test_hole_union_and_narrow_slot():
    p=rect(0,0,10,10)
    p.BooleanSubtract(rect(5,2,5.013,8))
    ground=Plane([p])
    gap,=ground.gaps((1,3),(9,3))
    assert gap[0][0]==pytest.approx(5) and gap[1][0]==pytest.approx(5.013)
    assert not list(Plane([p,rect(4,1,6,9)]).gaps((9,3),(1,3)))


def test_bent_gap():
    groups=list(joined([[(0,0),(.3,0)],[(.3,.4),(.3,0)],[(1,1),(2,2)]]))
    assert list(map(len,groups))==[2,1]


def test_no_reference():
    b=k.BOARD()
    b.SetCopperLayerCount(4)
    n=k.NETINFO_ITEM(b,'CLK')
    b.Add(n)
    t=k.PCB_TRACK(b)
    t.SetLayer(k.B_Cu)
    t.SetNet(n)
    t.SetStart(k.VECTOR2I(0,0))
    t.SetEnd(k.VECTOR2I(1000000,0))
    b.Add(t)
    r=audit(b,dict(digital=['CLK'],analog=['missing']))
    assert not r['gaps'] and not r['comparable']
    assert r['unreferenced']=={'B.Cu':1} and r['missing']==['missing']


def test_zone_without_ground_tracks():
    import os,subprocess,sys
    pytest.importorskip('PyQt6')
    subprocess.run([sys.executable,'-B','-c',"""
from PyQt6.QtWidgets import QApplication,QWidget
from signal_dialog import SignalDialog
app=QApplication([])
w=QWidget()
w.t=lambda ru,en: en
d=SignalDialog(w,dict(net_classes={'/SDA':'Default'},zone_nets=['GND']),{},None)
assert d.values()['ground']==['GND'] and d.run.isEnabled()
d.roles['GND'].setCurrentIndex(0)
assert not d.run.isEnabled()
"""],check=True,env=dict(os.environ,QT_QPA_PLATFORM='offscreen'))
