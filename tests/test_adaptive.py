from pathlib import Path
import subprocess
import pytest
from adaptive import faults, reassess
ROOT=Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('layers',[2,4])
def test_diagnostics(tmp_path,layers):
    exe=tmp_path/'router'
    subprocess.run(['g++','-O2',ROOT/'native'/('grid.cpp' if layers==4 else 'grid2.cpp'),'-o',exe],check=True)
    args=[exe,'--trial','7']+([] if layers==4 else ['100','.2','.5','.2','.2','1'])
    def probe(body):
        r=subprocess.run(args,input='0 10 0 10\n'+body,text=True,capture_output=True)
        return faults(r.stderr,[0,0])
    assert probe('n 1 0 A\np 5 0 0 U.1\np 160 160 0 U.2\n')[0]['kind']=='blocked'
    assert probe('s -1 0 3 90 0 110 200 0 1 0\nn 1 0 A\np 30 50 0 U.1\np 160 50 0 U.2\n')[0]['kind']=='unreachable'
    assert not probe('n 1 0 A\np 30 50 0 U.1\np 160 50 0 U.2\n')


def test_failure_feedback(tmp_path):
    import json
    from adaptive import feedback
    route=tmp_path/'route'
    route.mkdir()
    (route/'grid2.json').write_text('{"origin":[-5,3]}')
    log=route/'passes.log'
    log.write_text('0 111 21\n')
    assert feedback(tmp_path,17,2) is None
    log.write_text('@fault congestion A 40 80 2 1 -\n12 1 1\n')
    assert feedback(tmp_path,17,2)['faults'][0]['xy']==[-3,7]
    (route/'paths').touch()
    assert feedback(tmp_path,17,2) is None
    (tmp_path/'race.json').write_text(json.dumps(dict(rows=[dict(seed=7,state='review')])))
    assert feedback(tmp_path,7,2) is None


def test_placement_and_race(tmp_path):
    import sys,json
    src=ROOT/'examples/contours'
    board=src/'divider.kicad_pcb'
    original=board.read_bytes()
    job=dict(board=str(board),grid=str(src/'grid2.json'),profile=str(src/'profile.json'),
             seed=7,place=True,route=True,escape=False,rotate=True,reroute=False,adaptive=True,
             layers=2,race=dict(seeds='7,42',workers=2,goal='balanced'))
    (tmp_path/'job.json').write_text(json.dumps(job))
    subprocess.run([sys.executable,'-B',ROOT/'src/gui_worker.py','run',tmp_path],check=True,timeout=240)
    trial=json.loads((tmp_path/'placement/adaptive.json').read_text())
    assert trial['initial']['faults'] and not trial['final']['faults']
    assert [m['ref'] for m in trial['history']]==['C1']
    assert trial['movable']==['C1']
    rows=json.loads((tmp_path/'race.json').read_text())['rows']
    for row in rows:
        assert row['state']=='ok'
        stage=tmp_path/'trials'/str(row['seed'])/'stage'/board.name
        assert stage.read_bytes()==(tmp_path/'placement'/board.name).read_bytes()
    assert board.read_bytes()==original


def test_no_improvement_restores_pose(tmp_path,monkeypatch):
    import json,adaptive
    from place import k,optimize
    from assist import view
    src=ROOT/'examples/contours'
    cfg=json.loads((src/'profile.json').read_text())
    board=k.LoadBoard(str(src/'divider.kicad_pcb'))
    original=view(board,cfg)
    optimize(board,cfg)
    c=board.FindFootprintByReference('C1')
    before=adaptive.pose(c)
    fixed=dict(score=[1,1,1],faults=[dict(kind='blocked',net='/VIN',xy=before[:2],layer=0)])
    monkeypatch.setattr(adaptive,'engine',lambda *args:lambda:fixed)
    monkeypatch.setattr(adaptive,'violations',lambda *args:None)
    result=reassess(board,cfg,original,dict(grid={},seed=7),tmp_path)
    assert result['tests'] and not result['history']
    assert adaptive.pose(c)==before
    assert adaptive.eligible(board,cfg,view(board,cfg),{})=={}


def test_retry_entire_race(tmp_path,monkeypatch):
    """Inject a failed round to exercise the worker's archive/relaunch path."""
    import json,gui_worker,seed_race
    src=ROOT/'examples/contours'
    job=dict(board=str(src/'divider.kicad_pcb'),grid=str(src/'grid2.json'),
             profile=str(src/'profile.json'),layers=2,seed=7,escape=False,place=True,
             route=True,rotate=True,reroute=False,adaptive=True,
             race=dict(seeds='7,42',workers=2,goal='balanced'))
    (tmp_path/'job.json').write_text(json.dumps(job))
    calls=[]
    def compete(root,spec,pcb,*args):
        calls.append((spec['race']['seeds'],pcb.parent.name))
        (root/'trials').mkdir()
        folder=root/'trials/7/route'
        folder.mkdir(parents=True)
        (folder/'grid2.json').write_text('{"origin":[100,50]}')
        (folder/'passes.log').write_text('@fault congestion /VIN 70 90 0 1 -\n')
        state='failed' if len(calls)==1 else 'review'
        (root/'race.json').write_text(json.dumps(dict(rows=[dict(seed=7,state=state),dict(seed=42,state=state)])))
    def command(args,**kwargs):
        folder=Path(args[5])
        folder.mkdir()
        (folder/Path(args[4]).name).write_bytes(Path(args[4]).read_bytes())
        (folder/'metrics.json').write_text('{"active":{"issues":[]}}')
        history=[] if not calls else [dict(ref='C1')]
        (folder/'adaptive.json').write_text(json.dumps(dict(history=history)))
        return subprocess.CompletedProcess(args,0)
    monkeypatch.setattr(gui_worker.subprocess,'run',command)
    monkeypatch.setattr(seed_race,'compete',compete)
    gui_worker.execute(tmp_path)
    assert calls==[('7,42','placement'),('7,42','placement-2')]
    assert (tmp_path/'round-1/race.json').exists()


def test_adaptive_desktop(tmp_path):
    import os,sys
    pytest.importorskip('PyQt6')
    subprocess.run([sys.executable,'-B','-c',"""
import time,sys
from pathlib import Path
from gui import QApplication,Window
app=QApplication([])
w=Window()
w.show()
def wait():
    deadline=time.monotonic()+150
    while w.proc and time.monotonic()<deadline:
        app.processEvents()
        time.sleep(.02)
    assert not w.proc,w.log.toPlainText()
wait()
w.output=Path(sys.argv[1])
w.language.setCurrentText('RU')
assert not w.adaptive.isChecked()
w.place.setChecked(False)
assert not w.adaptive.isEnabled()
w.place.setChecked(True)
w.adaptive.setChecked(True)
w.rotate.setChecked(True)
w.escape.setChecked(True)
w.route.setChecked(True)
w.language.setCurrentText('EN')
assert w.adaptive.text()=='Trial routing'
w.go.click()
wait()
assert w.result and w.active['drc']['opens']==0,w.log.toPlainText()
assert 'nets / points' in w.log.toPlainText()
assert (w.root/'placement/adaptive.json').exists()
w.close()
""",str(tmp_path)],cwd=ROOT,timeout=330,check=True,
                   env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)))
