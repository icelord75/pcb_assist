from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_about(tmp_path):
    subprocess.run([sys.executable, '-B', '-c', """
from PyQt6.QtWidgets import QApplication, QMessageBox
from unittest.mock import patch
from gui import Window
from desktop_options import VERSION
app = QApplication([])
w = Window()
assert VERSION in w.windowTitle()
with patch.object(QMessageBox, 'about') as about:
    for lang, title in [('RU', 'О программе'), ('EN', 'About')]:
        w.switch(lang)
        w.updates.about()
        _, header, text = about.call_args.args
        assert title in header and VERSION in text and 'GPL-3.0-only' in text
w.close()
"""], cwd=ROOT, env=dict(os.environ, QT_QPA_PLATFORM='offscreen',
                          XDG_CONFIG_HOME=str(tmp_path)), check=True, timeout=40)
