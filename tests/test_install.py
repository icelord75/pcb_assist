"""Install to a disposable home. Exercise the real launcher without a display."""
import os
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]


def test_install_and_plugin(tmp_path):
    home=tmp_path/'Demo user'
    home.mkdir()
    env=dict(os.environ,HOME=str(home),XDG_CONFIG_HOME=str(home/'.config'),
             XDG_DATA_HOME=str(home/'.local/share'),KICAD_CONFIG_HOME=str(home/'.config/kicad'),
             QT_QPA_PLATFORM='offscreen',TMPDIR=str(home))
    env.pop('PYTHONPATH',None)
    def run(*args,check=True):
        return subprocess.run([sys.executable,'-B',*args],cwd=home,env=env,text=True,
                              capture_output=True,check=check,timeout=180)
    install=ROOT/'tools/install.py'
    first=run(install).stdout
    assert first==run(install).stdout
    dest,launcher,desktop,plugin=map(Path,first.splitlines()[-4:])
    assert all(p.is_relative_to(home) for p in (dest,launcher,desktop,plugin))
    assert (dest/'VERSION').read_bytes()==(ROOT/'VERSION').read_bytes()
    if (ROOT/'revision.txt').exists():
        assert (dest/'revision.txt').read_bytes()==(ROOT/'revision.txt').read_bytes()
    assert not list(dest.rglob('*.bak-*'))
    assert not (dest/'tests').exists() and not (dest/'local-demos.json').exists()
    assert len(list(dest.rglob('*.kicad_pcb')))==2
    local=(ROOT/'tests/fixtures/boards').is_dir()
    start=(ROOT/'tests/fixtures/demos/p13live-start').is_dir()
    if local:
        dest=Path(run(install,'--local-demos').stdout.splitlines()[-4])
    result=run('-c',CHECK,str(dest),str(launcher),str(8+start if local else 2),check=False)
    print(result.stdout)
    assert result.returncode==0,result.stderr
    ui=run('-c',CATALOG,str(dest),check=False)
    assert ui.returncode==0,ui.stderr
    launcher.write_text('other command')
    assert run(install,check=False).returncode!=0
    assert launcher.read_text()=='other command'


CHECK=r"""
import hashlib,sys,time,subprocess,os
from pathlib import Path
from unittest.mock import patch
import pcbnew,wx
from PyQt6.QtCore import QSettings
root=Path(sys.argv[1])
sys.path.insert(0,str(root/'src'))
import demos
registered=[]
pcbnew.ActionPlugin.register=lambda self:registered.append(self)
pcbnew.LoadPlugins(b'',b'',b'')
assert not pcbnew.GetWizardsBackTrace(),pcbnew.GetWizardsBackTrace()
plugin,=registered
entries=demos.catalog(lambda ru,en:en)
assert len(entries)==int(sys.argv[3])
def digest(file):
    return hashlib.sha256(file.read_bytes()).digest()
with patch.object(wx,'MessageBox',return_value=wx.YES),patch.object(pcbnew,'GetBoard',return_value=None),patch.object(subprocess,'Popen') as start:
    plugin.Run()
    start.assert_not_called()
for title,src in entries:
    before=digest(src)
    copy=demos.copy_project(src)
    assert copy!=src and digest(copy)==before
    board=pcbnew.LoadBoard(str(copy))
    assert board
    children=[]
    spawn=subprocess.Popen
    def launch(args,**kw):
        assert args==[sys.argv[2],str(copy)]
        children.append(spawn(args,**kw))
    with patch.object(pcbnew,'GetBoard',return_value=board),patch.object(subprocess,'Popen',launch):
        with patch.object(wx,'MessageBox',return_value=wx.NO):
            plugin.Run()
            assert not children
        with patch.object(wx,'MessageBox',return_value=wx.YES):
            plugin.Run()
    proc,=children
    try:
        end=time.monotonic()+25
        settings=QSettings('PCB Assist','Desktop')
        while time.monotonic()<end and proc.poll() is None:
            settings.sync()
            if str(copy) in settings.value('history/projects',[],type=list):
                break
            time.sleep(.1)
        else:
            raise AssertionError(title)
        assert digest(copy)==before==digest(src)
        print(title,board.GetCopperLayerCount(),'layers',flush=True)
    finally:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=10)
"""

CATALOG=r"""
import sys,time
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1])/'src'))
from gui import QApplication,Window,QTimer,QListWidget
import demos
app=QApplication([])
window=Window()
window.show()
def wait():
    end=time.monotonic()+60
    while window.proc and time.monotonic()<end:
        app.processEvents()
        time.sleep(.02)
    assert window.proc is None and window.phase=='ready',window.log.toPlainText()
wait()
for i,(title,path) in enumerate(demos.catalog(window.t)):
    window.language.setCurrentText('RU' if i%2 else 'EN')
    assert window.demo_btn.text()==('Демо' if i%2 else 'Demos')
    def select():
        dialog=app.activeModalWidget()
        dialog.findChild(QListWidget).setCurrentRow(i)
        dialog.accept()
    QTimer.singleShot(25,select)
    window.demo_btn.click()
    wait()
    assert window.src.is_relative_to(demos.BASE) and window.src.read_bytes()==path.read_bytes()
    assert window.title.text().startswith('DEMO')
window.close()
"""
