import pytest
import pcbnew as k
from optimize import process
from power import validate, audit


@pytest.mark.parametrize('bad',[None,[],{'N':True},{'N':0},{'':.2},{'N':float('nan')},{'N':11}])
def test_bad_target(bad):
    with pytest.raises(ValueError):
        validate(bad)


@pytest.mark.parametrize('layers',[2,4])
def test_partial(layers):
    board=k.BOARD()
    board.SetCopperLayerCount(layers)
    nets={}
    for n in ['A','B','C']:
        nets[n]=k.NETINFO_ITEM(board,n)
        board.Add(nets[n])
    def track(n,x,y,end):
        t=k.PCB_TRACK(board)
        t.SetNet(nets[n])
        t.SetLayer(k.F_Cu)
        t.SetStart(k.VECTOR2I(x,y))
        t.SetEnd(k.VECTOR2I(end,y))
        t.SetWidth(100000)
        board.Add(t)
        return t
    track('A',0,0,4000000)
    track('A',0,2000000,1000000).SetLocked(True)
    track('B',0,300000,1000000)
    track('C',0,4000000,1000000)
    cfg={'A':.4,'C':.2}
    initial=audit(board,cfg)
    assert initial['A']['below']==5 and initial['A']['locked']==1
    for mode in ('width','necks'):
        process(board,{},set(),cfg,mode,grid=dict(gap_mm=.2,edge_mm=.2))
    after=audit(board,{**cfg,'B':.4})
    assert after['B']['minimum']==.1 and after['C']['minimum']==.2
    assert after['A']['locked']==1 and 1<after['A']['below']<5
    assert after['A']['total']==5
    assert after['A']['segments'][0]['layer']=='F.Cu'
    assert audit(board,{'missing':.3})['missing']['minimum'] is None


def test_dialog():
    import os,sys,subprocess
    pytest.importorskip('PyQt6')
    subprocess.run([sys.executable,'-B','-c',"""
from power_dialog import *
from PyQt6.QtWidgets import QApplication,QWidget
app=QApplication([])
w=QWidget()
w.t=lambda ru,en: en
d=PowerDialog(w,dict(traces=[['/VCC','F.Cu',0,0,3,4,.1],['GND','B.Cu',0,0,1,0,.1]]),{},['GND'])
assert d.selected()=={'/VCC':.25}
check,spin=d.rows['/VCC']
assert d.table.item(check.row(),4).text()=='5.000'
spin.setValue(.1)
assert d.table.item(check.row(),4).text()=='0.000'
check.setCheckState(Qt.CheckState.Unchecked)
assert not d.widen.isEnabled()
check.setCheckState(Qt.CheckState.Checked)
d.audit.click()
assert d.mode=='audit' and d.selected()=={'/VCC':.1}
"""],check=True,env=dict(os.environ,QT_QPA_PLATFORM='offscreen'))
