import pytest
from live_race import heat_frame, ranking, interpolate, frame_for


def test_heat():
    frame=heat_frame('8 4001\n-2 1 0 3001\n-2 1 3 1000\n',[3,4])
    assert frame['cells']==[(1,5,'F.Cu',3001),(1,5,'via',1000)]
    assert heat_frame('9 0\n',[0,0])['total']==0
    with pytest.raises(ValueError):
        heat_frame('9 3\n0 0 2 2',[0,0])


def test_order():
    rows=[dict(seed=8,state='routing',conflicts=8),dict(seed=7,state='routing',conflicts=0),
          dict(seed=6,state='queued'),dict(seed=5,state='failed',conflicts=0)]
    assert [r['seed'] for r in ranking(rows,None)][:2]==[7,8]
    assert rows[0]['seed']==8
    assert frame_for(rows,8)==8 and frame_for(rows,5)==8


def test_turn():
    assert interpolate([0,0],350,[2,4],10,.5)==(1,2,360)


def test_layers_and_vias():
    from live_race import visible_cells
    heat=heat_frame('2 30\n0 0 0 1\n0 0 1 4\n0 0 2 15\n0 0 3 10',[0,0])
    for layer,total in zip(('*','F.Cu','In2.Cu','B.Cu','In1.Cu'),(30,11,14,25,10)):
        assert visible_cells(heat,layer)[0,0]==total


def test_ranking_respects_winner():
    rows=[dict(seed=1,state='ok',vias=2),dict(seed=2,state='ok',vias=1),
          dict(seed=3,state='ok',vias=4),dict(seed=4,state='review',vias=0)]
    assert [r['seed'] for r in ranking(rows,3,'vias')]==[3,2,1,4]


def test_motion_and_preview(tmp_path):
    import os,subprocess,sys
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    subprocess.run([sys.executable,'-B','-c',"""
from gui import Window,QApplication
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from pathlib import Path
import sys,copy
app=QApplication([])
w=Window()
w.show()
while w.proc: QTest.qWait(20)
w.root=Path(sys.argv[1])
ref=next(iter(w.active['parts']))
original=copy.deepcopy(w.base)
part=w.active['parts'][ref]
event=dict(event='part',ref=ref,xy=[1,2],angle=90,box=part['box'],pads=part['pads'],shapes=[])
w.receive(dict(event))
assert w.motion.timer.isActive()
w.show_board(False)
w.canvas.grab()
w.live_view.click()
assert not w.motion.moves and not w.motion.timer.isActive()
w.receive(dict(event,angle=0))
assert not w.motion.moves and original==w.base
w.live_view.click()
w.initial_copper={'traces':[],'vias':[],'length':0}
w.standings=dict(goal='balanced',winner=None,workers=2,limit=3,rows=[])
for seed,n in ((1,12),(2,7)):
    d=w.root/'trials'/str(seed)
    (d/'route').mkdir(parents=True)
    (d/'route/grid2.json').write_text('{"origin":[100,50]}')
    (d/'live.paths').write_text('X 150 10 10 0 40 40 0\\n!live frame 1 1 0\\n')
    (d/'live.paths.heat').write_text('1 0\\n')
    w.standings['rows'].append(dict(state='routing',seed=seed,step=1,conflicts=n))
w.show_race()
QTest.qWait(80)
dlg=w.results_dialog
assert len(dlg.previews.cache)==2 and dlg.rows[0]['seed']==2
QTest.mouseClick(dlg.table.viewport(),Qt.MouseButton.LeftButton,pos=dlg.table.visualRect(dlg.table.model().index(0,0)).center())
assert w.watch_seed==2
w.poll_paths()
assert w.heat['total']==0 and w.attempt=='2'
w.live_view.click()
assert not dlg.previews.cache
w.reset()
assert w.heat is None and w.watch_seed is None
w.close()
""",str(tmp_path)],cwd=root,env=dict(os.environ,PYTHONPATH=str(root/'src'),
        QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)),check=True,timeout=40)
