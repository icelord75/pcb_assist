from pathlib import Path
import os
import subprocess
import sys
import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]


def test_section():
    from board3d import section
    rows=[['F.Mask',20],['F.Cu',35],['core',1530],['B.Cu',35],['B.Mask',20]]
    via=['GND',10,9,.6,.3,'F.Cu','B.Cu']
    mesh=section(rows,via)
    assert mesh.shape[1]==12 and np.isfinite(mesh).all()
    assert len(mesh)>200
    assert len(section(rows,None))<len(mesh)
    with pytest.raises(ValueError):
        section(rows,[*via[:4],0,*via[5:]])


def test_selection():
    from types import SimpleNamespace
    from viewer3d import selected
    w=SimpleNamespace(before=SimpleNamespace(isChecked=lambda:False),src=Path('source'),result=None)
    assert selected(w)==w.src
    w.result=Path('result')
    assert selected(w)==w.result
    w.before.isChecked=lambda:True
    assert selected(w)==w.src


def test_dialog(tmp_path):
    subprocess.run([sys.executable,'-B','-c',"""
from gui import QApplication, Window
from viewer3d import Viewer
import time
app=QApplication([])
w=Window()
def wait(condition):
    end=time.monotonic()+60
    while not condition() and time.monotonic()<end:
        app.processEvents()
        time.sleep(.02)
    assert condition()
wait(lambda:not w.proc)
assert w.view3d.isEnabled()
v=Viewer(w)
v.show()
wait(lambda:v.scene is not None or v.failed)
assert not v.failed,v.status.text()
assert v.canvas.grab().width()>200
xyz=v.canvas.mesh[:,:9].reshape(-1,3)
assert abs(xyz.max(0)+xyz.min(0)).max()<.001
if v.hide_part.count()>1:
    old=len(v.canvas.mesh)
    v.hide_part.setCurrentIndex(1)
    assert len(v.canvas.mesh)<old
    v.hide_part.setCurrentIndex(0)
    assert len(v.canvas.mesh)==old
v.spin.click()
wait(lambda:v.canvas.yaw!=v.canvas.default_yaw)
v.mode.setCurrentIndex(1)
assert v.canvas.cut
v.close()
v=Viewer(w)
v.show()
v.reject()
assert not v.temp.exists()
w.close()
"""],env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)),cwd=ROOT,timeout=90,check=True)


def test_transform_and_blind_via():
    from board3d import section,transform
    t=transform(dict(translation=[.1,.2,.3],rotation=[0,0,2**-.5,2**-.5],scale=[2,2,2]))
    assert np.allclose(t@[1,0,0,1],[.1,2.2,.3,1])
    rows=[['F.Cu',35],['core',100],['In1.Cu',35],['core',1000],['B.Cu',35]]
    mesh=section(rows,['V',1,1,.45,.2,'F.Cu','In1.Cu'])
    from board3d import GOLD
    gold=mesh[(mesh[:,9:]==GOLD).all(axis=1)]
    assert np.isclose(gold[:,2:9:3].min(),.6025-.17)


def test_missing_result_and_fallback(tmp_path,monkeypatch):
    import board3d
    from subprocess import CalledProcessError
    run=subprocess.run
    def simulate(command,**kwargs):
        if command[0]=='kicad-cli':
            raise CalledProcessError(1,command)
        return run(command,**kwargs)
    monkeypatch.setattr(subprocess,'run',simulate)
    src=ROOT/'examples/divider/divider.kicad_pcb'
    before=src.read_bytes()
    board3d.prepare(src,tmp_path)
    import json
    data=json.loads((tmp_path/'scene.json').read_text())
    assert data['fallback'] and not data['modeled'] and data['missing']
    assert src.read_bytes()==before
    with pytest.raises(FileNotFoundError):
        board3d.prepare(tmp_path/'missing.kicad_pcb',tmp_path)


def test_legacy_paths(tmp_path):
    from board3d import model_paths
    lib=tmp_path/'lib'
    lib.mkdir()
    (lib/'part.step').touch()
    (tmp_path/'local.step').touch()
    old='(model "${KICAD6_3DMODEL_DIR}/part.wrl")'
    missing='(model "${KICAD6_3DMODEL_DIR}/missing.wrl")'
    raw=old+'\n'+missing+'\n(model "local.step")\n(property "Value" "${KIPRJMOD}")'
    result,count=model_paths(raw,tmp_path,lib)
    assert count==1 and str(lib/'part.step') in result and missing in result
    assert str(tmp_path/'local.step') in result and '(property "Value" "${KIPRJMOD}")' in result
