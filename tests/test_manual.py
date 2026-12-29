from pathlib import Path
import pytest
import pcbnew as k
from assist import view, snapshot
from manual import pose, render_part
from gui_worker import apply_manual, load

SRC = Path(__file__).resolve().parents[1]/'examples/divider/divider.kicad_pcb'


def demo(tmp_path):
    root = tmp_path/'input'
    root.mkdir()
    pcb = snapshot(SRC, root)
    return pcb, load(pcb)


def test_move_and_lock(tmp_path):
    pcb, board = demo(tmp_path)
    data = view(board, {})
    edits = {r:pose(data['parts'][r]) for r in ['C1','R2']}
    edits['R2']['lock'] = True
    edits['C1'].update(xy=[111,59], turns=1)
    cfg = {'groups':[['R1','C1','R2']]}
    path, board = apply_manual(tmp_path, pcb, board, cfg, edits)
    assert path.parent.name=='edited' and pcb.read_bytes()==SRC.read_bytes()
    assert board.FindFootprintByReference('R2').IsLocked()
    assert not board.FindFootprintByReference('C1').IsLocked()
    assert not cfg['groups']
    assert set(cfg['fixed'])=={'C1','R2'}
    after = view(board, cfg)
    render_part(data, 'C1', edits['C1'])
    for a,b in zip(data['parts']['C1']['pads'],after['parts']['C1']['pads']):
        assert a[2:4]==pytest.approx(b[2:4])
    assert not after['issues']


@pytest.mark.parametrize('case',['profile','locked','copper','outside','overlap'])
def test_rejected(tmp_path,case):
    pcb,b = demo(tmp_path)
    fp=b.FindFootprintByReference('R1')
    edit=pose(view(b,{})['parts']['R1'])
    edit['xy']={'outside':[0,0],'overlap':[115,54]}.get(case,[110,59])
    if case=='locked':
        fp.SetLocked(True)
    if case=='copper':
        b.Add(k.PCB_TRACK(b))
    cfg={'fixed':{'R1':{}}} if case=='profile' else {}
    with pytest.raises(ValueError):
        apply_manual(tmp_path,pcb,b,cfg,{'R1':edit})
    assert pcb.read_bytes()==SRC.read_bytes()


def test_edit_desktop(tmp_path):
    import os, subprocess, sys
    pytest.importorskip('PyQt6')
    subprocess.run([sys.executable,'-B','-c',"""
import sys,time,json
from pathlib import Path
from PyQt6.QtTest import QTest
from PyQt6.QtCore import QPoint, QPointF, Qt, QTimer
from gui import Window,QApplication
app=QApplication([])
w=Window()
w.show()
def wait():
    end=time.monotonic()+60
    while w.proc and time.monotonic()<end:
        app.processEvents()
        time.sleep(.015)
    assert w.proc is None,w.log.toPlainText()
wait()
w.output=Path(sys.argv[1])
original=w.src.read_bytes()
w.language.setCurrentText('EN')
w.edit.click()
c=w.canvas
assert c.reason('J1') and not c.reason('R1')
def center(ref):
    c.transform()
    x,y=c.data['parts'][ref]['xy']
    return (c.center+QPointF((x-c.mid.x())*c.sign,y-c.mid.y())*c.scale).toPoint()
def drag(ref,offset):
    pt=center(ref)
    QTest.mousePress(c,Qt.MouseButton.LeftButton,pos=pt)
    QTest.mouseMove(c,pt+offset)
    QTest.mouseRelease(c,Qt.MouseButton.LeftButton,pos=pt+offset)
def menu(ref,name):
    def click():
        m=app.activePopupWidget()
        a=next(a for a in m.actions() if a.text()==name)
        QTest.mouseClick(m,Qt.MouseButton.LeftButton,pos=m.actionGeometry(a).center())
    QTimer.singleShot(40,click)
    QTest.mouseClick(c,Qt.MouseButton.RightButton,pos=center(ref))
drag('J1',QPoint(20,0))
assert not w.edits
drag('R1',QPoint(0,round(c.scale*4)))
assert abs(w.edits['R1']['xy'][1]-58)<.1
menu('R1','↶ 90°')
menu('R1','Lock')
assert w.edits['R1']['turns']==1 and w.edits['R1']['lock']
drag('R1',QPoint(20,0))
assert w.edits['R1']['xy'][0]==110
menu('R1','Unlock')
assert not w.edits['R1']['lock']
menu('R1','Lock')
w.before.click()
assert c.data['parts']['R1']['xy']==[110,54]
w.edit.click()
assert c.data['parts']['R1']['angle']==(w.base['parts']['R1']['angle']+90)%360
w.place.setChecked(True)
w.go.click()
wait()
assert w.result,w.log.toPlainText()
assert w.active['parts']['R1']['xy']==w.edits['R1']['xy']
assert w.src.read_bytes()==original
w.edit.click()
menu('R1','Reset edit')
assert not w.edits
w.base['parts']['R2']['side']='B'
w.side.setCurrentIndex(w.side.findData('B.Cu'))
c.refresh_draft()
drag('R2',QPoint(round(c.scale),0))
assert abs(w.edits['R2']['xy'][0]-114)<.1
menu('R2','↶ 90°')
assert w.edits['R2']['turns']==3
w.close()
""",str(tmp_path)],cwd=SRC.parents[2],check=True,
        env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)),timeout=90)


def test_duplicate_artwork_is_view_only(tmp_path):
    pcb,b=demo(tmp_path)
    for _ in range(2):
        fp=k.FOOTPRINT(b)
        fp.SetReference('G***')
        b.Add(fp)
    keys=[r for r in view(b,{})['parts'] if r.startswith('G***')]
    assert keys==['G***#2','G***#1'] or keys==['G***#1','G***#2']
    with pytest.raises(ValueError,match='protected'):
        apply_manual(tmp_path,pcb,b,{}, {keys[0]:{}})
    assert sum(f.GetReference()=='G***' for f in b.GetFootprints())==2
    for fp in b.GetFootprints():
        if fp.GetReference()=='G***':
            fp.SetReference('U1')
            for number in '12':
                pad=k.PAD(fp)
                pad.SetNumber(number)
                fp.Add(pad)
    assert view(b,{})['repeats']==[dict(ref='U1',parts=['U1#1','U1#2'],nets=[])]
    with pytest.raises(ValueError,match='protected'):
        apply_manual(tmp_path,pcb,b,{}, {'U1#1':{}})
