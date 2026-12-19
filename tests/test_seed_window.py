import os,sys,subprocess
from pathlib import Path


def test_seed_window(tmp_path):
    subprocess.run([sys.executable,'-B','-c',"""
import time,sys
from pathlib import Path
from gui import QApplication,Window
app=QApplication([])
w=Window()
w.show()
def wait():
    end=time.time()+90
    while w.proc and time.time()<end:
        app.processEvents()
        time.sleep(.02)
    assert w.proc is None
wait()
w.output=Path(sys.argv[1])
w.route.setChecked(True)
w.seed.setValue(232)
w.go.click()
wait()
assert w.result,w.log.toPlainText()
board=w.src
w.load_board(board)
wait()
assert w.seed.value()==232
w.receive(dict(event='route',limit=350,seed=232,attempt=1,total=3))
w.passes=[(10,2)]
w.receive(dict(event='route',limit=350,seed=42,attempt=2,total=3))
assert not w.passes and w.seed.value()==42
w.receive(dict(event='optimize'))
w.receive(dict(event='optimization',stage='smooth'))
assert w.phase=='optimize' and '7 / 11' in w.summary.text()
w.load_board(board)
wait()
assert w.seed.value()==232
w.close()
""",str(tmp_path)],cwd=Path(__file__).resolve().parents[1],check=True,
        env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)),timeout=120)
