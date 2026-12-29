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


def checkpoints(folder,rt):
    crossing='0 12 0 12\nn 1 0 A\np 20 120 0 A\np 220 120 0 B\nn 2 0 B\np 120 20 0 C\np 120 220 0 D\n'
    for engine in ('grid2','grid'):
        state=folder/(engine+'.state')
        gate=folder/(engine+'.pause')
        gate.touch()
        def run(name,**flags):
            cmd=[rt.BIN/(engine+'.exe'),folder/(engine+name),'7']
            if engine=='grid2':
                cmd+=['100','.2','.5','.2','.2','100','--smooth']
            return subprocess.run(cmd,input=crossing,text=True,capture_output=True,
                                  env=dict(os.environ,**flags),timeout=30)
        pause=run('start',PCB_PAUSE=str(gate),PCB_SAVE=str(state))
        assert pause.returncode==75,pause.stderr
        assert run('full').returncode==0
        assert run('resume',PCB_LOAD=str(state)).returncode==0
        assert (folder/(engine+'full')).read_bytes()==(folder/(engine+'resume')).read_bytes()
        print('Pause and resume OK',engine)


def worker(args):
    result=subprocess.run(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=90)
    print(result.stdout.decode('utf-8','replace')[-2000:])
    result.check_returncode()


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
    if rt.WINDOWS:
        from scipy.sparse.linalg import spsolve
    lib=ctypes.CDLL(str(rt.renderer(root)))
    assert lib.draw and lib.intersects
    print('Loaded GUI, renderer and collision library')
    src=root/'examples/divider'
    with tempfile.TemporaryDirectory(prefix='Проверка PCB ') as folder:
        folder=Path(folder)
        QSettings.setPath(QSettings.Format.IniFormat,QSettings.Scope.UserScope,str(folder))
        QSettings.setDefaultFormat(QSettings.Format.IniFormat)
        if rt.WINDOWS:
            checkpoints(folder,rt)
            child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])
            try:
                rt.stop(child.pid)
                assert child.wait(timeout=10)!=0
            finally:
                if child.poll() is None:
                    child.kill()
            print('Stop OK')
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
                worker([sys.executable,'-B',__file__,str(board),str(count)])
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
            audit=json.loads((w.report/'drc.json').read_text())
            print('Warnings',sorted({v['type'] for v in audit['violations'] if v['severity']=='warning'}))
            assert not any(w.active['drc'][key] for key in ('errors','opens','parity'))
            assert raw==board.read_bytes()
            if count==2:
                import artwork
                output=artwork.export(w.active,'*','Тест',folder,size=512,ru=True)
                assert {p.suffix for p in output.iterdir()}=={'.png','.pdf','.svg'}
                print('PNG/SVG/PDF OK')
                w.race=dict(seeds='7, 42',workers=2,goal='balanced')
                w.go.click()
                wait()
                race=json.loads((w.root/'race.json').read_text())
                assert race['finished'] and all(r['state']=='ok' for r in race['rows'])
                print('Seed race OK',race['winner'])
                w.load_board(w.result)
                wait()
                assert w.replace_btn.isEnabled(),w.replace_btn.toolTip()
                w.start(replace=dict(fixed=[],move=[],tries=1,minutes=15))
                wait()
                assert w.replaced and w.replaced['outcome']!='refused' and (w.root/w.replaced['present']['board']).is_file()
                w.outcome.close()
                print('New places OK',w.replaced['outcome'])
            w.close()
        worker([sys.executable,"-I","-B","-X","utf8",root/"src/solder_export.py",root/"soldering",board,folder,"","1"])
        assert (folder/"solder-catalog/solder.html").exists()
        scene=folder/'3d'
        scene.mkdir()
        worker([sys.executable,'-B',root/'src/board3d.py',board,scene])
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
