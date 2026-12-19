from pathlib import Path
import os
import shutil

import pytest

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
pytest.importorskip('pcbnew')
pytest.importorskip('PyQt6')
from PyQt6.QtWidgets import QApplication, QWidget
from PyQt6.QtGui import QImage
from finish_ground import thermal_text, apply_cuts
from finish_gui import CutDialog, FinishDialog


def test_local_thermal_only():
    pad='\t\t(pad "1" thru_hole circle\n\t\t\t(uuid "a")\n\t\t)'
    other=pad.replace('"a"','"b"')
    text=pad+'\n'+other
    edited=thermal_text(text,['a'],.32)
    assert edited.endswith(other) and edited.count('(thermal_gap 0.32)')==1
    assert thermal_text(edited,['a'],.5)==edited


def test_stale_consent():
    class Board:
        def Zones(self):
            return []
    cuts=[{'id':'new'}]
    apply_cuts(Board(),cuts,[])
    with pytest.raises(ValueError,match='stale'):
        apply_cuts(Board(),cuts,['old'])


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_individual_consent(app,tmp_path):
    image=QImage(4,4,QImage.Format.Format_RGB32)
    image.fill(0)
    assert image.save(str(tmp_path/'cut.png'))
    cuts=[dict(id=i,ref=i,layer='F.Cu',x=0,y=0,r=1,image=i if i=='missing' else 'cut.png')
          for i in ['one','two','missing']]
    dlg=CutDialog(None,cuts,tmp_path,lambda ru,en:en)
    assert not dlg.selected()
    assert not dlg.choices['missing'].isEnabled()
    dlg.choices['two'].setChecked(True)
    assert dlg.selected()==['two']
    dlg.choices['two'].setChecked(False)
    assert not dlg.selected()


@pytest.mark.skipif(not shutil.which('kicad-cli'),reason='requires KiCad CLI')
def test_gui_copy(app,tmp_path):
    w=QWidget()
    w.src=Path(__file__).resolve().parents[1]/'examples/divider/divider.kicad_pcb'
    before=w.src.read_bytes()
    w.result=w.rule_set=None
    w.files=w.base={}
    w.output=tmp_path
    w.t=lambda ru,en:en
    dlg=FinishDialog(w)
    dlg.start()
    assert dlg.proc.waitForFinished(60000),dlg.log.toPlainText()
    assert dlg.report.isEnabled(),dlg.log.toPlainText()
    assert (dlg.root/'result'/w.src.name).is_file()
    assert (dlg.root/'result/reopened.json').is_file()
    assert w.src.read_bytes()==before
