"""Exercise the shipped application from the actual launcher without touching user boards."""
import contextlib
import ctypes
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import traceback


def check():
    os.environ['QT_QPA_PLATFORM']='offscreen'
    print(sys.version,sys.path)
    from gui import Window,QApplication
    import desktop_runtime as rt
    import seed_race
    from PyQt6.QtCore import QSettings
    root=Path(__file__).resolve().parents[1]
    app=QApplication([])
    assert seed_race.available()>0
    from scipy.sparse.linalg import spsolve
    lib=ctypes.CDLL(str(rt.renderer(root)))
    assert lib.draw and lib.intersects
    print('Loaded GUI, renderer and collision library')
    src=root/'examples/divider'
    with tempfile.TemporaryDirectory(prefix='Проверка PCB ') as folder:
        folder=Path(folder)
        QSettings.setPath(QSettings.Format.IniFormat,QSettings.Scope.UserScope,str(folder))
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        def wait():
            end=time.monotonic()+120
            while w.proc and time.monotonic()<end:
                app.processEvents()
                time.sleep(.02)
            print(w.log.toPlainText()[-2500:])
            assert w.proc is None
        for count in (2,4,6,8):
            copy=folder/str(count)
            copy.mkdir()
            for file in src.glob('*.kicad_*'):
                shutil.copy2(file,copy/file.name)
            board=copy/'divider.kicad_pcb'
            if count>2:
                subprocess.run([sys.executable,'-B',__file__,str(board),str(count)],check=True)
            raw=board.read_bytes()
            w=Window(str(board))
            w.show()
            wait()
            assert w.phase=='ready' and w.layers==count
            w.output=folder
            w.route.setChecked(True)
            assert w.go.isEnabled()
            w.go.click()
            wait()
            assert w.result and w.result.exists()
            print('Grid',count,w.active['drc'])
            assert not any(w.active['drc'][key] for key in ('errors','opens','parity'))
            assert raw==board.read_bytes()
            w.close()
        subprocess.run([sys.executable,"-I","-B","-X","utf8",root/"src/solder_export.py",root/"soldering",board,folder,"","1"],check=True)
        assert (folder/"solder-catalog/solder.html").exists()
        scene=folder/'3d'
        scene.mkdir()
        subprocess.run([sys.executable,'-B',root/'src/board3d.py',board,scene],check=True)
        assert (scene/'scene.json').is_file()
        print('3D scene OK')


def stage(path,count):
    import pcbnew as k
    board=k.LoadBoard(path)
    board.SetCopperLayerCount(count)
    if count==4:
        net=k.NETINFO_ITEM(board,'GND')
        board.Add(net)
        zone=k.ZONE(board)
        zone.SetLayer(k.In1_Cu)
        zone.SetNet(net)
        poly=zone.Outline()
        poly.NewOutline()
        for x,y in [(100,50),(120,50),(120,64),(100,64)]:
            poly.Append(k.FromMM(x),k.FromMM(y))
        board.Add(zone)
    k.SaveBoard(path,board,True)


if __name__=='__main__':
    if len(sys.argv)==3:
        stage(sys.argv[1],int(sys.argv[2]))
    else:
        with (Path(tempfile.gettempdir())/'pcb-assist-check.log').open('w',encoding='utf-8',buffering=1) as log:
            with contextlib.redirect_stdout(log),contextlib.redirect_stderr(log):
                try:
                    check()
                    print('PASS')
                except Exception:
                    traceback.print_exc()
                    sys.exit(1)
