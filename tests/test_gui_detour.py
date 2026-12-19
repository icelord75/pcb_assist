import pytest
from seed_race import repair_result

@pytest.mark.parametrize('change', [dict(opens=1),dict(parity=None),dict(parity=1)])
def test_unsafe_repair(tmp_path,change):
    drc=dict(opens=0,parity=0)
    drc.update(change)
    with pytest.raises(ValueError,match='parity'):
        repair_result(tmp_path,tmp_path/'test.kicad_pcb',dict(issues=[],drc=drc,vias=[]),None,None,98,{})

def test_budget(tmp_path):
    with pytest.raises(ValueError,match='via'):
        repair_result(tmp_path,None,dict(issues=[],drc=dict(opens=0,parity=0),vias=[1,2]),None,None,1,{})


def test_detour_desktop(tmp_path):
    import os, sys, subprocess
    from pathlib import Path
    pytest.importorskip('PyQt6')
    subprocess.run([sys.executable,'-B','-c',"""
import sys,time,json
from pathlib import Path
from gui import Window,QApplication
app=QApplication([])
w=Window()
w.show()
def wait():
    end=time.monotonic()+120
    while w.proc and time.monotonic()<end:
        app.processEvents()
        time.sleep(.02)
    assert not w.proc,w.log.toPlainText()
wait()
w.output=Path(sys.argv[1])
assert not w.detour.isEnabled()
w.route.setChecked(True)
w.detour.click()
assert w.optimize.isChecked() and not w.optimize.isEnabled()
w.budget.setValue(9)
for race in (None,dict(seeds='7,42',workers=2,goal='balanced')):
    w.race=race
    w.go.click()
    wait()
    assert w.job['optimize'] and w.job['detour'] and w.job['via_limit']==9
    assert w.result and w.result.parent.parent.name=='detour',w.log.toPlainText()
    assert w.active['drc']['opens']==0
    if race:
        assert all(row['detour'].startswith('before/') for row in w.standings['rows'])
    else:
        assert json.loads((w.root/'detour/attempts.json').read_text())['selected'].startswith('before/')
w.close()
""",str(tmp_path)],cwd=Path(__file__).resolve().parents[1],check=True,timeout=270,
                   env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)))


def test_partial_audit_not_promoted(tmp_path,monkeypatch):
    import subprocess
    import json
    def failed(cmd,**kwargs):
        assert 'PCB_ASSIST_FRAME' not in kwargs['env']
        assert kwargs['env']['TMPDIR']==str(tmp_path/'detour-tmp')
        assert cmd[-1]=='1'
        report=tmp_path/'detour'/'report'
        report.mkdir(parents=True)
        (report/'metrics.json').write_text(json.dumps({'active':{}}))
        return subprocess.CompletedProcess(cmd,2)
    monkeypatch.setattr(subprocess,'run',failed)
    data=dict(issues=[],drc=dict(opens=0,parity=0),vias=[])
    with pytest.raises(RuntimeError,match='verification'):
        repair_result(tmp_path,tmp_path/'test.kicad_pcb',data,None,None,None,dict(PCB_ASSIST_FRAME='live'))


def test_race_excess_retains_diagnostics():
    from seed_race import reject_for_repair,reject
    data=dict(issues=[],drc=dict(opens=0,parity=0,errors=1),vias=[1,2])
    assert reject_for_repair(data,1)
    assert not reject_for_repair(data,2)
    assert reject(dict(**data['drc'],issues=[],vias=2),1)==['errors','via_limit']
