"""Capture only the two public demos, even on an installation with private boards."""
import os
from pathlib import Path
import sys
from unittest.mock import patch

os.environ['QT_QPA_PLATFORM'] = 'offscreen'
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from PyQt6.QtWidgets import QApplication, QDialog, QListWidget, QWidget
from PyQt6.QtCore import QTimer
import gui
import demos
from ui_language import translate, LANGUAGES


class Catalog(QWidget):
    def t(self, ru, en):
        return translate(self.lang, ru, en)


def capture():
    dialog = app.activeModalWidget()
    projects = dialog.findChild(QListWidget)
    projects.setCurrentRow(1)
    dialog.grab().save(str(target))
    dialog.reject()


if __name__ == '__main__':
    app = QApplication([])
    app.setStyle('Fusion')
    app.setStyleSheet(gui.STYLE.replace('CHECK', (gui.ASSETS/'check.svg').as_posix()))
    window = Catalog()
    for lang in LANGUAGES:
        window.lang = lang
        target = Path(sys.argv[1])/lang/'catalog.png'
        if target.exists():
            raise FileExistsError(target)
        with patch.object(demos, 'catalog', return_value=demos.catalog(window.t)[:2]):
            QTimer.singleShot(50, capture)
            demos.choose(window)
        if not target.is_file():
            raise RuntimeError(target)
