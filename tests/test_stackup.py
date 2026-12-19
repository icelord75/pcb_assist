from pathlib import Path
import pytest
import stackup as s

DEMO = Path(__file__).resolve().parents[1]/'examples/divider/divider.kicad_pcb'


def test_template_round_trip():
    text = DEMO.read_text()
    board = s.Board(text)
    assert not board.explicit and board.nominal == 1600
    assert s.total(board.rows) == 1600
    board.rows[1]['um'] = 45
    saved = board.render()
    assert s.Board(saved).explicit
    assert s.Board(saved).nominal == 1610
    assert s.Board(saved).render() == saved
    assert s.Board(saved).rest == board.rest


def test_unsupported():
    text = s.Board(DEMO.read_text()).render()
    with pytest.raises(ValueError):
        s.Board(text.replace('(type "core")','(type "core") (addsublayer)'))
    with pytest.raises(ValueError):
        s.Board(text.replace('"B.Mask"\n\t\t\t\t(type','"No.Mask"\n\t\t\t\t(type'))
    b = s.Board(text)
    b.rows[1]['um'] = float('nan')
    with pytest.raises(ValueError):
        b.render()


def test_solver_search():
    calc = lambda w,g: 90 + (155-w)*.2 + (g-175)*.1
    for mode in ('width','gap'):
        answer = s.search(calc,150,175,90,mode)
        assert answer[2] == 90
    assert s.search(calc,150,175,90,'check')[2] == 91


def test_copy_and_drc(tmp_path):
    import hashlib
    original = DEMO.read_bytes()
    digest = hashlib.sha256(original).hexdigest()
    board = s.Board(original.decode())
    board.rows[1]['um'] = 40
    board.rows[2]['dk'] = 4.5
    out = tmp_path/'output'
    job = dict(path=str(DEMO),donor=str(DEMO),digest=digest,donor_digest=digest,
               output=str(out),rows=board.rows,geometry={})
    result = s.save(job)
    assert original == DEMO.read_bytes()
    assert result['before']==result['after']
    saved = s.Board(Path(result['path']).read_text())
    assert saved.rows[2]['dk']==4.5 and saved.nominal==1605
    with pytest.raises(FileExistsError):
        s.save(job)
    with pytest.raises(ValueError,match='Board changed'):
        s.save(dict(job,output=str(tmp_path/'stale'),digest='stale'))


def test_impedance_limits():
    rows = s.Board(DEMO.read_text()).rows
    with pytest.raises(ValueError,match='resolution'):
        s.calculate(dict(rows=rows,width=10,gap=10,front=False,mode='check',domain=1500,target=90))


def test_stack_dialog(tmp_path):
    import sys
    import subprocess
    import os
    pytest.importorskip('PyQt6')
    code = """
from pathlib import Path
import sys,time
from PyQt6.QtWidgets import QApplication,QWidget
from stackup_gui import StackDialog
app = QApplication([])
owner = QWidget()
owner.src = Path(sys.argv[1])
owner.result = None
owner.output = Path(sys.argv[2])
owner.t = lambda ru,en:en
d = StackDialog(owner)
d.show()
app.processEvents()
assert 'Template' in d.origin.text()
assert d.reference.text()=='B.Cu'
d.side.setCurrentIndex(1)
assert d.reference.text()=='F.Cu'
d.fields[2][0].setValue(115)
d.run.click()
assert not d.save.isEnabled()
d.close_button.click()
end = time.monotonic()+25
while not d.save.isEnabled() and time.monotonic()<end:
    app.processEvents()
    time.sleep(.01)
assert 'stopped' in d.status.text(), d.status.text()
d.reset.click()
assert d.rows()[2]['um']==1530
d.close()
"""
    subprocess.run([sys.executable,'-B','-c',code,DEMO,tmp_path],check=True,timeout=30,
                   env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)))
