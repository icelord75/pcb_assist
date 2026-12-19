from pathlib import Path
import pytest
import run_history as h


def test_cleanup(tmp_path,monkeypatch):
    log=[]
    monkeypatch.setattr(h.subprocess,'run',lambda cmd,**kw:log.append(cmd))
    root=tmp_path/'run'
    route=root/'route'
    route.mkdir(parents=True)
    for name in ('router','input','state.dat','test.kicad_pcb','passes.log'):
        (route/name).write_text('test')
    (route/'paths').symlink_to(route/'test.kicad_pcb')
    (root/'trials').symlink_to(tmp_path)
    for state in ('running','paused','error','stopped'):
        assert not h.candidates(root,state)
    preview=h.candidates(root,'done')
    assert set(preview)=={'route/router','route/input'}
    (route/'input').write_text('new')
    with pytest.raises(ValueError):
        h.trash(root,'done',preview)
    assert not log
    h.trash(root,'done',h.candidates(root,'done'))
    assert log[0][:3]==['gio','trash','--']
    (root/'paused.json').touch()
    assert not h.candidates(root,'done')


def test_recent(tmp_path):
    from PyQt6.QtCore import QSettings
    settings=QSettings(str(tmp_path/'local.ini'),QSettings.Format.IniFormat)
    root=tmp_path/'run'
    for phase in ['running','paused']:
        h.remember(settings,root,tmp_path/'demo.kicad_pcb',phase,{'race':{'seeds':'7 42'}})
    rows=h.entries(settings)
    assert len(rows)==1 and rows[0]['state']=='paused' and rows[0]['seeds']=='7 42'


def test_history_and_repeated_pause(tmp_path,monkeypatch):
    from PyQt6.QtCore import QSettings,QTimer
    from PyQt6.QtWidgets import QApplication,QWidget,QPushButton
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    app=QApplication.instance() or QApplication([])
    w=QWidget()
    w.settings=QSettings(str(tmp_path/'desktop.ini'),QSettings.Format.IniFormat)
    w.t=lambda ru,en:en
    root=tmp_path/'run'
    root.mkdir()
    (root/'paused.json').touch()
    h.remember(w.settings,root,tmp_path/'gone.kicad_pcb','paused',{'seed':7})
    seen=[]
    w.resume_run=seen.append
    def inspect():
        dialog=app.activeModalWidget()
        buttons={b.text():b for b in dialog.findChildren(QPushButton)}
        seen.extend([buttons['Clean up…'].isEnabled(),buttons['Source'].isEnabled()])
        buttons['Resume'].click()
        dialog.reject()
    QTimer.singleShot(0,inspect)
    h.show(w)
    assert seen==[False,False,root]
