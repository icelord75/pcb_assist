from copy import deepcopy
import json
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
pytest.importorskip('PyQt6')
from PyQt6.QtWidgets import QApplication
from settings_editor import Settings
from test_settings import board
import presets


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def editor(layers=2,identity='a',profile=None,grid=None):
    return Settings(None,dict(board(layers),sha256=identity*64),profile or {},grid or {},False,'EN')


@pytest.mark.parametrize('layers',[2,4])
def test_board_profile(app,tmp_path,layers):
    d=editor(layers,profile={'title':'Плата', 'extra':{'keep':1}},grid={'origin':[1,2]})
    d.mode.setCurrentIndex(1)
    saved=presets.capture(d,'board','Профиль 1')
    file=tmp_path/'test.json'
    presets.write(file,saved)
    with pytest.raises(FileExistsError):
        presets.write(file,saved)
    loaded=presets.read(file)
    target=editor(layers)
    original=target.values()
    candidate=presets.prepare(target,loaded)
    assert original==target.values()
    target.stage(candidate)
    assert target.mode.currentIndex()==1 and target.values()==d.values()
    target.build()
    assert original==target.values()
    with pytest.raises(ValueError):
        presets.prepare(editor(layers,'b'),saved)
    with pytest.raises(ValueError):
        presets.prepare(editor(6-layers),saved)


def test_transfer(app):
    d=editor(grid={'passes':711,'origin':[0,1],'offsets':{'C1.1':[.1,0]},
                   'contact_refs':['J1'],'contact_retry':True,'first_nets':['VCC']})
    target=editor(identity='b',profile={'fixed':{'J1':{}}},grid={'origin':[4,5],'offsets':{'C1.1':[0,.1]}})
    data=presets.capture(d,'template','Grid 2')
    assert 'C1' not in json.dumps(data) and 'VCC' not in json.dumps(data)
    target.stage(presets.prepare(target,data))
    p,g,on=target.values()
    assert p['fixed']=={'J1':{}} and g['origin']==[4,5] and g['passes']==711
    assert g['offsets']=={'C1.1':[0,.1]} and not g.get('contact_refs') and not on
    with pytest.raises(ValueError):
        presets.prepare(editor(4),data)
    for extra in ({'origin':[1,2]},{'passes':0},{'via_mm':.01}):
        bad=deepcopy(data)
        bad['grid'].update(extra)
        with pytest.raises(ValueError):
            presets.prepare(target,bad)


def test_four_layer_template(app):
    d=editor(4,grid={'power':['VCC'],'via_limit':30,'gap_mm':.18})
    dest=editor(4,'b',grid={'digital':['VCC'],'via_limit':15})
    saved=presets.capture(d,'template','4L')
    dest.stage(presets.prepare(dest,saved))
    _,g,_=dest.values()
    assert g['gap_mm']==.18 and g['via_limit']==15 and g['digital']==['VCC']
    assert not g.get('power')


def test_cancel_and_confirm(app,tmp_path,monkeypatch):
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QFileDialog,QPlainTextEdit
    d=editor(grid={'passes':432})
    path=tmp_path/'example.pcbprofile.json'
    presets.write(path,presets.capture(d,'template','Example'))
    monkeypatch.setattr(QFileDialog,'getOpenFileName',lambda *a:(str(path),''))
    target=editor(grid={'passes':200})
    shown=[]
    def inspect():
        dialog=app.activeModalWidget()
        shown.append(dialog.findChild(QPlainTextEdit).toPlainText())
        if len(shown)==1:
            dialog.reject()
        else:
            dialog.accept()
    for expected in [200,432]:
        QTimer.singleShot(0,inspect)
        presets.choose(target,False)
        assert target.values()[1]['passes']==expected
    assert all('200' in text and '432' in text for text in shown)
    target.build()
    assert target.values()[1]['passes']==200


def test_malformed_and_custom_escape(app):
    d=editor()
    d.mode.setCurrentIndex(2)
    d.custom.fields['gap_mm'].setText('.28')
    saved=presets.capture(d,'board','Custom')
    dest=editor()
    dest.stage(presets.prepare(dest,saved))
    assert dest.values()==d.values() and dest.mode.currentIndex()==2
    for field,value in [('format','unknown'),('mode',False),('grid',{'passes':-1}),
                        ('profile',{'escape':{},'watch':[{}]})]:
        with pytest.raises(ValueError):
            presets.prepare(dest,{**saved,field:value})
