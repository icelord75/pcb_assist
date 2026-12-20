"""Shared desktop platform boundary. No Qt import in the KiCad workers."""
import os
from pathlib import Path
import signal
import subprocess

WINDOWS=os.name=='nt'
BIN=Path(__file__).resolve().parents[1]/'bin'


def program(source,output,opt='-O3',**options):
    if WINDOWS:
        exe=BIN/(Path(source).stem+'.exe')
        if not exe.is_file():
            raise FileNotFoundError(str(exe))
        return exe
    subprocess.run(['g++',opt,'-std=c++17',source,'-o',output],check=True,**options)
    return output


def renderer(folder):
    return BIN/'view3d.dll' if WINDOWS else folder/'draw.so'


def cpu_count():
    return len(os.sched_getaffinity(0)) if hasattr(os,'sched_getaffinity') else (os.cpu_count() or 1)


def session(proc):
    if not WINDOWS:
        from PyQt6.QtCore import QProcess
        proc.setUnixProcessParameters(QProcess.UnixProcessFlag.CreateNewSession)


def stop(pid,force=False):
    if not WINDOWS:
        os.killpg(pid,signal.SIGKILL if force else signal.SIGTERM)
        return
    # Only target the worker's process tree. Never match by image name.
    if pid<=1:
        raise ProcessLookupError(pid)
    result=subprocess.run([Path(os.environ['SystemRoot'])/'System32/taskkill.exe','/PID',str(pid),'/T','/F'],
                          creationflags=subprocess.CREATE_NO_WINDOW,capture_output=True)
    if result.returncode:
        raise ProcessLookupError(pid)


def recycle(paths,**options):
    if WINDOWS:
        from PyQt6.QtCore import QFile
        for path in paths:
            if not QFile.moveToTrash(str(path))[0]:
                raise OSError(f'Cannot recycle {path}')
    else:
        subprocess.run(['gio','trash','--',*map(str,paths)],check=True,**options)
