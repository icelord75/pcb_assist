import os
from pathlib import Path
import subprocess
import sys
import pytest
pytest.importorskip("PyQt6")
from gui import paths_frame

def test_frame():
    data=paths_frame('A 100 0 0 0 20 0 0 20 0 3 20 0 2 20 40 2\n',[-1,5])
    assert data['vias']==[['A',0,5]]
    assert data['length']==3
    assert data['traces'][1]==['A','B.Cu',0,5,0,7,.1]


def test_desktop(tmp_path):
    # Use the actual UI and worker, no desktop session or user settings required.
    subprocess.run([sys.executable,'-B','-c',"""
import sys,time
from pathlib import Path
from gui import Window,QApplication,HOME
app=QApplication([])
w=Window()
w.show()
def wait():
    end=time.monotonic()+90
    while w.proc and time.monotonic()<end:
        app.processEvents()
        time.sleep(.015)
    assert w.proc is None, w.log.toPlainText()
wait()
assert w.phase=='ready',w.log.toPlainText()
assert w.output==Path.home()/'tmp'/'pcb-assist-runs'
w.output=Path(sys.argv[1])
original=w.src.read_bytes()
w.language.setCurrentText('EN')
assert w.go.text().endswith('Run')
assert w.live_view.isChecked() and w.live_view.text()=='Live routing'
w.language.setCurrentText('RU')
assert w.go.text().endswith('Запустить')
w.route.setChecked(True)
w.go.click()
work=w.root
assert work.parent.parent in (Path.home()/'tmp',Path('/tmp'))
assert not (w.output/work.name).exists()
wait()
assert w.root==w.output/work.name
assert w.report.is_relative_to(w.root) and w.result.is_relative_to(w.root)
import run_history
rows=run_history.entries(w.settings)
assert len(rows)==1 and rows[0]['folder']==str(w.root)
assert not (w.root/'live.paths').exists()
assert (w.root/'route/passes.log').exists()
assert w.result and w.result.is_file(), w.log.toPlainText()
assert w.passes and w.frame and w.active['drc']['opens']==0
assert w.active['traces'] and not w.base['traces']
assert 'live' not in w.active
w.live_view.click()
assert not w.live_view.isChecked()
w.before.click()
assert w.canvas.data is w.base
w.after.click()
assert w.canvas.data is w.active
assert w.src.read_bytes()==original
w.go.click()
app.processEvents()
w.stop_btn.click()
wait()
assert w.phase=='stopped' and not w.result
w.close()
""",str(tmp_path)],cwd=Path(__file__).resolve().parents[1],check=True,
                   env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)),timeout=130)
