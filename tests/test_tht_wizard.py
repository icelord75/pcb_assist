"""Exercise the approval boundary in Qt without starting the router."""
import os
from pathlib import Path
import subprocess
import sys


def test_preview_approval(tmp_path):
    from place import k,position
    b=k.LoadBoard(str(Path('examples/divider/divider.kicad_pcb').resolve()))
    fp=b.FindFootprintByReference('R1')
    for p in fp.Pads():
        p.SetAttribute(k.PAD_ATTRIB_PTH)
        p.SetLayerSet(k.LSET.AllCuMask())
        p.SetDrillSize(k.VECTOR2I(400000,400000))
    position(fp,160,80,0)
    src=tmp_path/'parked.kicad_pcb'
    k.SaveBoard(str(src),b,True)
    code="""
from gui import QApplication,Window
from wizard_gui import Wizard,QPlainTextEdit,QComboBox
from PyQt6.QtCore import QTimer
import time,sys
app=QApplication([])
def wait(fn):
    limit=time.monotonic()+60
    while not fn():
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()<limit
w=Window(sys.argv[1])
w.show()
wait(lambda:w.proc is None)
labels=set()
for lang in ('RU','EN','DE','ZH'):
    w.language.setCurrentText(lang)
    d=Wizard(w)
    d.show()
    wait(lambda:d.baseline is not None)
    assert d.tht.isEnabled() and not d.go.isEnabled()
    labels.add(d.tht.text())
    assert d.strategy.currentData()=='balanced'
    d.strategy.setCurrentIndex(d.strategy.findData(dict(RU='race',EN='grid',DE='compact',ZH='balanced')[lang]))
    for ok in (False,True):
        if lang=='RU' and not ok:
            continue
        def reply():
            box=app.activeModalWidget()
            if box and box!=d and box.findChild(QPlainTextEdit):
                if lang=='RU':
                    selector=box.findChild(QComboBox)
                    selector.setCurrentIndex(selector.findData('grid'))
                box.accept() if ok else box.reject()
            else:
                QTimer.singleShot(20,reply)
        QTimer.singleShot(20,reply)
        d.tht.click()
        wait(lambda:d.tht.isEnabled())
        assert bool(d.proposal)==ok and d.go.isEnabled()==ok,d.error.text()
    if lang=='RU':
        assert d.effective['placement_mode']=='grid'
    assert d.effective['allow_tht'] and w.rule_set is None
    d.tht.click()
    assert not d.go.isEnabled() and not d.proposal
    d.reject()
assert len(labels)==4
w.close()
"""
    subprocess.run([sys.executable,'-B','-c',code,src],check=True,timeout=110,
                   env=dict(os.environ,QT_QPA_PLATFORM='offscreen',HOME=str(tmp_path),
                            XDG_CONFIG_HOME=str(tmp_path),PYTHONPATH=str(Path('src').resolve())))
