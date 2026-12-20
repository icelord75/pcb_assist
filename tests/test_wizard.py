import pytest
from wizard import tasks, race_settings, verify_inputs, metrics

def test_actions():
    assert tasks(2,0,0,True)==['finish','place']
    assert tasks(2,4,0,True)==['reroute']
    assert tasks(2,4,1,True)==[]
    assert tasks(4,4,4,True)==['finish','place']
    assert tasks(4,5,4,True)==['reroute']
    assert tasks(6,0,0,False)==['finish']
    assert tasks(8,0,0,True)==['finish','place']
    assert tasks(8,5,4,True)==['reroute']
    assert tasks(10,0,0,True)==[]

def test_race():
    assert race_settings('fast',7,True) is None
    assert race_settings('vias',42,True)['goal']=='vias'
    with pytest.raises(ValueError):
        race_settings('balanced',7,False)

def test_input_change(tmp_path):
    path=tmp_path/'rules.json'
    path.write_text('{}')
    f=verify_inputs([path])
    with pytest.raises(ValueError):
        verify_inputs([],f)
    with pytest.raises(ValueError):
        verify_inputs([path],{str(path):'invalid'})

def test_metrics():
    assert metrics(dict(traces=[],vias=[],length=0))==dict(length=0,vias=0,bends=0)


def test_off_board():
    from wizard import outside_refs
    board=dict(bounds=[0,0,10,10],parts={
        'C1':dict(xy=[0,0],pads=[['1','a',20,20]]),
        'C2':dict(xy=[15,20],pads=[['1','b',10,5]]),
        'C3':dict(xy=[20,20],pads=[['1','c',20,20]]),
        'Logo':dict(xy=[20,20],pads=[])})
    assert outside_refs(board)==['C3']


def test_wizard_dialog(tmp_path):
    import os,sys,subprocess
    from pathlib import Path
    script="""
from gui import QApplication,Window
from wizard_gui import Wizard
from PyQt6.QtCore import QTimer
import time,sys
from pathlib import Path
app=QApplication([])
def wait(fn):
    limit=time.monotonic()+35
    while not fn():
        app.processEvents()
        time.sleep(.02)
        assert time.monotonic()<limit
w=Window('examples/divider/divider.kicad_pcb')
w.show()
wait(lambda:w.proc is None)
assert w.wizard_btn.isEnabled()
w.language.setCurrentText('EN')
d=Wizard(w)
d.show()
wait(lambda:d.baseline is not None)
for i in range(6):
    d.preset.setCurrentIndex(i)
    assert d.go.isEnabled(),d.error.text()
d.goal.setCurrentIndex(1)
d.begin.setChecked(False)
assert not d.help.isVisible() and d.goal.currentData()=='balanced'
d.power.setText('bad=1')
assert not d.go.isEnabled()
d.power.clear()
d.defaults()
assert d.go.isEnabled()
d.reject()
assert w.proc is None and w.root is None
w.close()
"""
    subprocess.run([sys.executable,'-B','-c',script],check=True,timeout=55,
        env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path),
                 PYTHONPATH=str(Path(__file__).resolve().parents[1]/'src')))


def test_placement_feedback():
    from wizard import misplaced
    parts={'C1':dict(side='F',angle=0,pads=[['1','x',1,2]]),
           'J1':dict(side='F',angle=0,pads=[['1','x',4,6]])}
    rule=dict(pair=['1','J1',1],side='F',max_mm=4)
    assert misplaced(parts,{'C1':rule})==['C1']
    rule['max_mm']=5
    assert not misplaced(parts,{'C1':rule})
    rule['angles']=[90]
    assert misplaced(parts,{'C1':rule})==['C1']


def test_missing_schematic_conflict_and_stop(tmp_path):
    import os,sys,subprocess,shutil
    from pathlib import Path
    source=Path('examples/contours')
    for name in ['divider.kicad_pcb','divider.kicad_pro','profile.json','grid2.json']:
        shutil.copy2(source/name,tmp_path/name)
    code="""
from gui import QApplication,Window
from wizard_gui import Wizard
import sys,time,json
from pathlib import Path
app=QApplication([])
board=Path(sys.argv[1])
def wait(fn):
    start=time.monotonic()
    while not fn():
        app.processEvents()
        time.sleep(.02)
        assert time.monotonic()-start<40
w=Window(str(board))
w.show()
wait(lambda:w.proc is None)
d=Wizard(w)
d.show()
wait(lambda:d.baseline is not None)
assert d.baseline['parity'] is None
d.goal.setCurrentIndex(2)
assert not d.go.isEnabled()
d.defaults()
assert d.go.isEnabled(),d.error.text()
w.rule_set={'profile':d.cfg,'grid':dict(d.grid,first_nets=['/VIN'],last_nets=['/VIN']),'link':False}
d.refresh()
assert not d.go.isEnabled()
w.rule_set=None
d.refresh()
assert d.go.isEnabled()
d.go.click()
assert w.proc
wait(lambda:int(w.proc.processId())>1)
w.stop()
wait(lambda:w.proc is None)
assert w.phase=='stopped' and w.result is None
w.wizard_result.close()
w.close()
"""
    subprocess.run([sys.executable,'-B','-c',code,tmp_path/'divider.kicad_pcb'],check=True,timeout=60,
                   env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path),
                            PYTHONPATH=str(Path('src').resolve())))
