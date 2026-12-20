import json
import os
from pathlib import Path

import pytest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
pytest.importorskip('PyQt6')
from PyQt6.QtWidgets import QApplication
from settings_editor import Settings, write_bundle, escape_rules

@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def board(layers=2):
    return dict(layers=layers, bounds=[0,0,20,10], traces=[], vias=[], preplaced=['J1'],
                parts={r:dict(side='F',pads=[['1','VCC',0,0,1,1,0,0]])
                       for r in ('C1','J1')}, ground_planes=1)


@pytest.mark.parametrize('layers',[2,4])
@pytest.mark.parametrize("language",["EN","DE","ZH","RU"])
def test_roundtrip(app,tmp_path,layers,language):
    p={'extra':{'keep':True},'fixed':{'J1':{'xy':[1,1]}},'place':{},'step':.1,'gap':.2}
    g={'origin':[.123456,10.1]}
    if layers==4:
        g.update(power=['VCC'],via_limit=0,partial=[],start=['J'])
    else:
        g.update(offsets={'C1.1':[.125,0]},width_mm=.125)
    dlg=Settings(None,board(layers),p,g,False,language)
    assert dlg.tabs.count()==4
    a,b,enabled=dlg.values()
    assert (a,b,enabled)==(p,g,False)
    write_bundle(tmp_path/'files',a,b,layers)
    assert json.loads((tmp_path/'files/profile.json').read_text())==p
    with pytest.raises(FileExistsError):
        write_bundle(tmp_path/'files',{}, {},layers)


def test_escape(app):
    dlg=Settings(None,board(),{}, {'width_mm':.15},False,'RU')
    dlg.mode.setCurrentIndex(1)
    dlg.grid.fields['drill_mm'].setText('0,8')
    with pytest.raises(ValueError):
        dlg.values()
    dlg.grid.fields['drill_mm'].setText('0,21')
    a,b,on=dlg.values()
    assert on and a['escape']==b and b['drill_mm']==.21
    assert escape_rules({'via_limit':0,'power':['VCC']},4)=={'power':['VCC']}
    with pytest.raises(ValueError):
        escape_rules({'partial':['GND']},4)


def test_desktop_editor(tmp_path):
    import subprocess,sys
    subprocess.run([sys.executable,'-B','-c',"""
import json,sys,time
from pathlib import Path
from PyQt6.QtCore import QTimer
from gui import Window,QApplication
from settings_editor import Rule
app=QApplication([])
w=Window()
w.show()
def wait():
    end=time.monotonic()+90
    while w.proc and time.monotonic()<end:
        app.processEvents()
        time.sleep(.015)
    assert w.proc is None,w.log.toPlainText()
wait()
w.output=Path(sys.argv[1])
files=[Path(w.files[k]) for k in ('grid','profile')]
original=[f.read_bytes() for f in files]
def change():
    d=app.activeModalWidget()
    d.grid.fields['passes'].setText('432')
    rule=Rule(d.placement,'C1')
    assert rule.target.currentData()==('J1','1')
    rule.limit.setText('5')
    rule.commit()
    d.apply()
QTimer.singleShot(30,change)
w.rules_btn.click()
assert w.rule_set['profile']['place']['C1']['max_mm']==5
w.route.setChecked(True)
w.go.click()
wait()
assert w.result,w.log.toPlainText()
assert json.loads((w.root/'grid2.json').read_text())['passes']==432
assert json.loads((w.root/'profile.json').read_text())['place']['C1']['max_mm']==5
assert w.active['drc']['opens']==0
assert [f.read_bytes() for f in files]==original
w.close()
""",str(tmp_path)],cwd=Path(__file__).resolve().parents[1],check=True,
        env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)),timeout=115)


def test_custom_escape_and_reset(app):
    g={'power':['VCC'],'via_limit':0}
    dlg=Settings(None,board(4),{},g,True,'RU')
    assert dlg.mode.currentIndex()==1
    p,grid,on=dlg.values()
    assert on and 'via_limit' not in p['escape'] and grid==g
    dlg.mode.setCurrentIndex(2)
    dlg.probe_nets.values['power']=[]
    p,grid,on=dlg.values()
    assert p['escape']['power']==[] and grid==g
    dlg.build()
    assert dlg.mode.currentIndex()==1 and dlg.values()[0]['escape']['power']==['VCC']
    dlg.nets.values['digital']=['VCC']
    with pytest.raises(ValueError):
        dlg.values()


def test_new_placement_rule(app):
    from settings_editor import Rule
    d=Settings(None,board(),{'fixed':{'J1':{}}},{},False,'EN')
    rule=Rule(d.placement,None)
    assert rule.ref.currentText()=='C1' and rule.target.currentData()==('J1','1')
    rule.angles[0].setChecked(False)
    rule.commit()
    p,_,_=d.values()
    assert p['place']['C1']==dict(side='F',pair=['1','J1','1'],area=[0,0,20,10],
                                   max_mm=5,angles=[90,180,270])
    assert p['step']==.1 and p['gap']==.2
    d.placement.list.setCurrentRow(0)
    d.placement.remove()
    assert not d.placement.rules
