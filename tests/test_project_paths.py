"""The public desktop and CLI commands work outside the checkout."""
from pathlib import Path
import os
import re
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("name", ["assist.py", "grid.py", "grid2.py", "src/compare.py"])
def test_external_command(tmp_path, name):
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    subprocess.run([sys.executable, "-B", ROOT/name, "--help"],
                   cwd=tmp_path, env=env, check=True, timeout=30)


def test_desktop_paths(tmp_path):
    pytest.importorskip("PyQt6")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", XDG_CONFIG_HOME=str(tmp_path))
    env.pop("PYTHONPATH", None)
    code = """
from pathlib import Path
import sys
root = Path(sys.argv[1])
sys.path.insert(0, str(root))
from gui import Window, QApplication, HOME
from fabrication import profiles
from solder_gui import ExportDialog
assert HOME == root
app = QApplication([])
w = Window()
assert w.src == root/'examples/contours/divider.kicad_pcb'
assert w.output == Path.home()/'tmp/pcb-assist-runs'
assert not w.windowIcon().isNull()
assert profiles()
assert Path(ExportDialog(w).root.text()) == root/'soldering'
import time
end = time.monotonic()+45
while w.proc and time.monotonic()<end:
    app.processEvents()
    time.sleep(.01)
assert w.phase == 'ready', w.log.toPlainText()
w.close()
"""
    subprocess.run([sys.executable, "-B", "-c", code, str(ROOT)],
                   cwd=tmp_path, env=env, check=True, timeout=60)


def test_document_links():
    for page in [*ROOT.glob("*.md"), *(ROOT/"docs").glob("*.md")]:
        for link in re.findall(r"\]\(([^)#\s]+)", page.read_text()):
            if "://" not in link:
                assert (page.parent/link).exists(), (page,link)
