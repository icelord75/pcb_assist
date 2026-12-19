import pytest
from seed_race import parse_seeds, choose, corners, workers, reject

def test_input():
    assert parse_seeds('7, 42 61;7')==[7,42,61]
    for bad in ['7,7','-1 4','0 hello','2147483648,9']:
        with pytest.raises(ValueError):
            parse_seeds(bad)

def test_goals():
    rows=[dict(seed=i,vias=v,length=l,bends=b,state='ok') for i,v,l,b in [
        (7,50,120,130),(42,54,105,105),(61,55,100,130),(63,70,120,98)]]
    rows.append(dict(seed=11,state='review',vias=0,length=1,bends=1))
    for goal,want in [('balanced',42),('vias',7),('length',61),('bends',63)]:
        assert choose(rows,goal)['seed']==want
    assert choose(rows[-1:],'balanced') is None
    assert choose([rows[0],dict(rows[0],seed=31)],'balanced')['seed']==7

def test_validation():
    row=dict(errors=0,opens=0,parity=0,vias=3,issues=[])
    assert reject(row,3)==[]
    assert reject(row,2)==['via_limit']
    for k in ('errors','opens','parity','issues'):
        assert reject(dict(row,**{k:1}),3)==[k]
    assert reject(dict(row,parity=None),3)==['no_schematic']

def test_geometry():
    a=['a','F.Cu',0,0,1,0,.2]
    assert corners([a,['a','F.Cu',1,0,2,0,.2]])==0
    assert corners([a,['a','F.Cu',1,0,2,1,.2]])==1
    assert corners([a,['a','B.Cu',1,0,2,1,.2]])==0

def test_resources():
    assert workers(6,2,[0,0,10,10],4,16,12<<30)==2
    assert workers(6,6,[0,0,10,10],4,2,12<<30)==2
    assert workers(0,8,[0,0,10,10],4,16,12<<30)==4
    with pytest.raises(ValueError):
        workers(4,3,[0,0,1000,1000],4,8,1<<30)


def test_race_ui(tmp_path):
    import os, sys, subprocess
    from pathlib import Path
    pytest.importorskip('PyQt6')
    subprocess.run([sys.executable,'-B','-c',"""
import sys,time,json
from pathlib import Path
from gui import QApplication,Window,QTimer
app=QApplication([])
w=Window()
w.show()
def wait(until):
    end=time.monotonic()+155
    while not until() and time.monotonic()<end:
        app.processEvents()
        time.sleep(.02)
    assert until(), w.log.toPlainText()
wait(lambda:w.proc is None)
w.language.setCurrentText('EN')
w.output=Path(sys.argv[1])
def options():
    d=app.activeModalWidget()
    d.seeds.setText('42, 7, 42')
    d.workers.setValue(2)
    d.apply()
QTimer.singleShot(40,options)
w.race_btn.click()
assert w.race['seeds']=='42, 7' and not w.seed.isEnabled()
w.go.click()
working=w.root
wait(lambda: w.standings or w.proc is None)
w.results_btn.click()
assert w.results_dialog.table.rowCount()==2
wait(lambda:w.proc is None)
assert w.phase=='done', w.log.toPlainText()
s=json.loads((w.root/'race.json').read_text())
assert s['winner']==w.seed.value() and s['finished']
assert w.result.is_file() and w.result.is_relative_to(w.root/'trials'/str(w.seed.value()))
assert all(r['state']=='ok' and r['conflicts']==0 for r in s['rows'])
assert len(w.passes)==next(r['step'] for r in s['rows'] if r['seed']==s['winner'])
assert working.parent.parent in (Path.home()/'tmp',Path('/tmp'))
assert w.root==w.output/working.name
for r in s['rows']:
    assert (w.root/r['pcb']).is_file()
    assert not (w.root/'trials'/str(r['seed'])/'tmp').exists()
w.results_dialog.close()
w.language.setCurrentText('RU')
w.go.click()
wait(lambda:w.standings or w.proc is None)
w.stop_btn.click()
wait(lambda:w.proc is None)
assert not w.result and w.phase=='stopped'
w.close()
""",str(tmp_path)],cwd=Path(__file__).resolve().parents[1],check=True,
        env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)),timeout=210)


def test_progress(tmp_path):
    from seed_race import progress
    folder=tmp_path/'route'
    folder.mkdir()
    (folder/'passes.log').write_text('grid 800 200\n42 12 1 GND:12\n43 0 0\n')
    assert progress(tmp_path)=={'step':44,'conflicts':0}


def test_no_winner_without_schematic(tmp_path):
    import sys, subprocess, json, shutil
    from pathlib import Path
    home=Path(__file__).resolve().parents[1].resolve()
    src=home/'examples/contours'
    board=tmp_path/'divider.kicad_pcb'
    shutil.copyfile(src/board.name,board)
    shutil.copyfile(src/'divider.kicad_pro',board.with_suffix('.kicad_pro'))
    out=tmp_path/'race'
    out.mkdir()
    job=dict(board=str(board),grid=str(src/'grid2.json'),profile=str(src/'profile.json'),critical='',seed=7,
             escape=False,place=True,rotate=True,route=True,reroute=False,layers=2,
             race=dict(seeds='7,42',workers=1,goal='vias'))
    (out/'job.json').write_text(json.dumps(job))
    subprocess.run([sys.executable,'-B',home/'src/gui_worker.py','run',out],check=True,timeout=170)
    data=json.loads((out/'race.json').read_text())
    assert data['finished'] and data['winner'] is None
    assert not (out/'route-seed.json').exists()
    assert all('no_schematic' in r['reasons'] for r in data['rows'])
