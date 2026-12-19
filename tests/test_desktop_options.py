import json
import os
from pathlib import Path
import subprocess
import sys
from xml.etree import ElementTree

import pytest
from desktop_options import compare
from artwork import export


def test_history():
    a,b='a'*40,'b'*40
    body=json.dumps([{'sha':a},{'sha':b}]).encode()
    assert compare(a,body)==('current',a)
    assert compare(b,body)==('new',a)
    assert compare('',body)==('unknown',a)
    assert compare('c'*40,body)==('unknown',a)
    for bad in (b'[]',b'{}',b'[{"sha":"bad"}]',b'no network',body*50000):
        with pytest.raises(ValueError):
            compare(a,bad)


def test_settings(tmp_path):
    subprocess.run([sys.executable,'-B','-c',"""
import time
from gui import Window,QApplication,QTimer,QCheckBox
app=QApplication([])
w=Window()
calls=[]
w.updates.check=lambda: calls.append(True)
w.updates.automatic()
assert calls==[True]
w.settings.setValue('updates/last',int(time.time()))
w.updates.automatic()
assert calls==[True]
def select():
    d=app.activeModalWidget()
    light,auto=d.findChildren(QCheckBox)
    light.setChecked(True)
    auto.setChecked(False)
    d.accept()
QTimer.singleShot(20,select)
w.options_btn.click()
w.settings.setValue('updates/last',0)
w.updates.automatic()
assert calls==[True] and app.property('light')
w.settings.sync()
end=time.monotonic()+30
while w.proc and time.monotonic()<end:
    app.processEvents()
    time.sleep(.01)
assert w.phase=='ready'
assert w.settings.value('appearance/light',type=bool)
from pathlib import Path
from PyQt6.QtWidgets import QPushButton
import os
w.output=Path(os.environ['XDG_CONFIG_HOME'])/'exports'
paths=[]
w.open_path=paths.append
QTimer.singleShot(20,lambda:app.activeModalWidget().findChild(QPushButton,'primary').click())
w.art_btn.click()
assert len(paths)==1 and {f.name for f in paths[0].iterdir()}=={'board.png','board.svg','poster.pdf'}
w.close()
"""],cwd=Path(__file__).resolve().parents[1],check=True,timeout=50,
        env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)))


def test_artwork(tmp_path):
    from PIL import Image
    data=dict(contours=[[(0,0),(20,0),(20,10),(0,10)],[(12,6),(14,6),(14,8),(12,8)]],
              parts={},vias=[('N',5,5)],via_sizes=[(2,1)],
              traces=[('N','F.Cu',1,2,19,2,1),('N','B.Cu',1,8,19,8,1)])
    folder=export(data,'B.Cu','Проверка',tmp_path,size=1000,page='A3')
    with Image.open(folder/'board.png') as png:
        paper=png.getpixel((0,0))
        assert png.getpixel((732,267))==paper
        assert png.getpixel((268,267))!=paper
        assert png.getpixel((360,360))==paper
        assert png.getpixel((500,407))==(109,172,249)
        assert png.getpixel((500,128))==(18,61,58)
    svg=ElementTree.parse(folder/'board.svg')
    assert svg.findall('.//{*}path') and not svg.findall('.//{*}image')
    assert (folder/'poster.pdf').read_bytes().startswith(b'%PDF')


def test_layer_names(tmp_path):
    import pcbnew as k
    from gui_worker import preview_data
    src=Path(__file__).resolve().parents[1]/'examples/divider/divider.kicad_pcb'
    board=k.LoadBoard(str(src))
    board.SetLayerName(k.F_Cu,'Front')
    board.SetLayerName(k.B_Cu,'Back')
    copy=tmp_path/'custom.kicad_pcb'
    k.SaveBoard(str(copy),board,True)
    data=preview_data(copy)
    assert data['stack']==['F.Cu','B.Cu']
    assert all(set(pad['layers'])<={'F.Cu','B.Cu'} for pads in data['pad_shapes'].values() for pad in pads)
