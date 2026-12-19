import math
import pytest
from length_match import patterns,goal,guarded


@pytest.mark.parametrize('b',[(8000000,0),(0,-8000000),(-6000000,6000000)])
def test_geometry(b):
    a=(0,0)
    options=list(patterns(a,b,2100000,400000))
    assert {n for n,p in options}>={1,2}
    for n,path in options:
        assert (path[0],path[-1])==(a,b)
        assert abs(sum(math.dist(s,e) for s,e in zip(path,path[1:]))-math.dist(a,b)-2100000)<20
        steps=[(x-u,y-v) for (u,v),(x,y) in zip(path,path[1:])]
        assert all((x or y) and (not x or not y or abs(x)==abs(y)) for x,y in steps)
        assert all(x*u+y*v>0 for (x,y),(u,v) in zip(steps,steps[1:]))


def test_reject():
    assert not list(patterns((0,0),(20,30),500000,300000))
    assert not list(patterns((0,0),(300000,0),500000,300000))
    assert goal([2,3],None)==3
    assert goal([2,3],4)==4
    for v in [2.9,float('nan'),0]:
        with pytest.raises(ValueError):
            goal([2,3],v)
    for name in ('/DP','/USB_D-','+3V3','/SD_P','AGND','VCC','/VBUS'):
        assert guarded(name)
    assert not guarded('/A5')


def test_own_net_spacing_and_failure():
    from length_match import own_clear
    _,path=next(patterns((0,0),(6000000,0),800000,400000))
    a,b=path[2],path[3]
    assert not own_clear(path,[(a,b,50000)],200000,100000)
    assert own_clear(path,[((0,-700000),(6000000,-700000),50000)],200000,100000)


def test_guard_existing_findings():
    from finish import signature
    def finding(uid):
        return dict(violations=[dict(type='clearance',severity='error',items=[dict(uuid=uid)])],
                    unconnected_items=[])
    assert signature(finding('b'),{})-signature(finding('a'),{})


def test_real_copper(tmp_path):
    from pathlib import Path
    import pcbnew as k
    import length_match as lm
    src=tmp_path/'divider.kicad_pcb'
    b=lm.load(Path(__file__).resolve().parents[1]/'examples/divider/divider.kicad_pcb')
    a,c=[p.GetPosition() for p in b.GetPads() if p.GetNetname()=='/MID']
    t=k.PCB_TRACK(b)
    t.SetNet(b.FindNet('/MID'))
    t.SetLayer(k.F_Cu)
    t.SetWidth(k.FromMM(.2))
    t.SetStart(a)
    t.SetEnd(c)
    b.Add(t)
    t.SetLocked(True)
    assert lm.inventory(b,{})['/MID']['reason']=='locked'
    t.SetLocked(False)
    assert lm.inventory(b,{'grid':{'pair':['/MID']}})['/MID']['reason']=='protected'
    k.SaveBoard(str(src),b)
    original=src.read_bytes()
    opts=dict(names=['/MID'],target=4.2,tol=.01,gap=.2)
    details=lm.execute(src,tmp_path/'ok',opts)
    assert details['after']['/MID']==pytest.approx(4.2,abs=.001)
    assert details['initial']['opens']==details['final']['opens']
    assert (tmp_path/'ok'/'result'/src.name).is_file()
    with pytest.raises(ValueError,match='No space'):
        lm.execute(src,tmp_path/'reject',dict(opts,target=1000))
    assert not (tmp_path/'reject'/'result').exists()
    assert src.read_bytes()==original


def test_dialog(tmp_path):
    import os,subprocess,sys
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable,'-B','-c',"""
from pathlib import Path
import sys
from gui import QApplication,Window
from length_gui import LengthDialog
from PyQt6.QtCore import Qt
import pcbnew as k
app=QApplication([])
p=Path(sys.argv[1])/'divider.kicad_pcb'
b=k.LoadBoard('examples/divider/divider.kicad_pcb')
a,c=[p.GetPosition() for p in b.GetPads() if p.GetNetname()=='/MID']
t=k.PCB_TRACK(b)
t.SetNet(b.FindNet('/MID'))
t.SetLayer(k.F_Cu)
t.SetWidth(k.FromMM(.2))
t.SetStart(a)
t.SetEnd(c)
b.Add(t)
k.SaveBoard(str(p),b)
w=Window(p)
if w.proc:
    w.proc.waitForFinished(30000)
w.output=p.parent
d=LengthDialog(w)
assert d.proc.waitForFinished(15000)
d.items['/MID'].setCheckState(0,Qt.CheckState.Checked)
assert not d.go.isEnabled()
d.auto.click()
d.target.setValue(3.)
assert not d.go.isEnabled()
d.target.setValue(4.2)
assert d.go.isEnabled()
d.go.click()
assert d.proc.waitForFinished(40000)
assert d.report.isEnabled(),d.status.text()
assert (d.root/'result'/p.name).exists()
assert '<polyline' in (d.root/'index.html').read_text()
""",str(tmp_path)],cwd=root,env=dict(os.environ,QT_QPA_PLATFORM='offscreen',
        XDG_CONFIG_HOME=str(tmp_path),PYTHONPATH=str(root/'src')),timeout=90,check=True)
