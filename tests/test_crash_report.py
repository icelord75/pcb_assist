import json
from urllib.parse import urlsplit,parse_qs,unquote_plus
from crash_report import save, draft


def test_privacy_and_preview(tmp_path):
    secret='ICE_SECRET'
    detail='grid2: Anchor outside pad or board: '+secret+' <b>\nRuntimeError: no audit'
    report=save(tmp_path,'route',detail,dict(seed=7,layers=2,board='/home/'+secret,settings=secret),1)
    assert report['category']=='anchor'
    folder=report['folder']
    assert '<b>\n' not in (folder/'index.html').read_text()
    assert secret in (folder/'report.json').read_text()
    title,body,url=draft(report)
    assert secret not in unquote_plus(url)
    assert urlsplit(url).netloc=='github.com'
    assert parse_qs(urlsplit(url).query)==dict(title=[title],body=[body])
    assert 'seed: 7' in body


def test_no_raw_strings(tmp_path):
    r=save(tmp_path,'private-stage','private error',dict(seed='private',layers='private'),'private')
    r['versions']['python']='private'
    r['category']='private'
    assert 'private' not in unquote_plus(draft(r)[2])


def test_detour(tmp_path):
    path=tmp_path/'optimized/report'
    path.mkdir(parents=True)
    (path/'metrics.json').write_text('{}')
    (path/'demo.kicad_pcb').write_text('private')
    r=save(tmp_path,'detour','ValueError: Detour requires connectivity, profile checks and schematic parity',{},1)
    assert r['category']=='detour-preconditions'
    assert 'optimized/report/demo.kicad_pcb' in r['artifacts']
    assert r['folder']!=save(tmp_path,'route','error',{},1)['folder']


def test_gui_crash_and_cancel(tmp_path):
    import os,subprocess,sys
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    code=r"""
from pathlib import Path
import sys,time
from gui import Window,QApplication
from wizard_gui import Wizard
from PyQt6.QtCore import QProcess
from PyQt6.QtGui import QDesktopServices
import crash_report
app=QApplication([])
root=Path(sys.argv[1])
def wait(fn):
    limit=time.monotonic()+30
    while not fn():
        app.processEvents()
        assert time.monotonic()<limit
        time.sleep(.02)
w=Window('examples/divider/divider.kicad_pcb')
w.show()
wait(lambda:w.proc is None)
w.output=root
assert w.wizard_btn.objectName()=='primary'
d=Wizard(w)
d.reject()
assert not w.crash
d=Wizard(w)
wait(lambda:d.baseline is not None)
assert d.auto_detour
d.baseline['parity']=236
d.refresh()
assert not d.auto_detour
d.check_error(QProcess.ProcessError.FailedToStart)
d.check_failure('duplicate',1)
assert len(list(root.glob('crash-*')))==1
d.reject()
bad=root/'missing.kicad_pcb'
w.load_board(bad)
wait(lambda:w.proc is None)
assert w.crash and w.crash['stage']=='preview'
assert w.open_btn.objectName()=='primary'
assert w.wizard_btn.objectName()!='primary'
assert len(list(w.output.glob('crash-*')))==1
saved=sys.excepthook
sys.excepthook=lambda *args:None
crash_report.hook(lambda:w)
try:
    raise RuntimeError('/home/SECRET')
except RuntimeError:
    sys.excepthook(*sys.exc_info())
finally:
    sys.excepthook=saved
assert w.crash['stage']=='interface'
assert 'SECRET' not in crash_report.draft(w.crash)[2]
w.close()
"""
    subprocess.run([sys.executable,'-B','-c',code,str(tmp_path)],cwd=root,check=True,
                   timeout=80,env=dict(os.environ,HOME=str(tmp_path),QT_QPA_PLATFORM='offscreen',
                       PYTHONPATH=str(root/'src'),XDG_CONFIG_HOME=str(tmp_path/'config')))
