"""Shared desktop platform boundary. No Qt import in the KiCad workers."""
import os
from pathlib import Path
import signal
import subprocess
import threading
import time

WINDOWS=os.name=='nt'
BIN=Path(__file__).resolve().parents[1]/'bin'
# One grid2 for every caller. Without PCB_ variables it finds the same paths as before. windows/build.ps1 has the same list.
FLAGS={'grid2':['-DGRID2_FAST','-DGRID2_RELIEF']}


def program(source,output,opt='-O3',**options):
    if WINDOWS:
        exe=BIN/(Path(source).stem+'.exe')
        if not exe.is_file():
            raise FileNotFoundError(str(exe))
        return exe
    subprocess.run(['g++',opt,'-std=c++17',*FLAGS.get(Path(source).stem,[]),source,'-o',output],check=True,**options)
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


def end_with_parent():
    """End this worker and its programs when the application that started it is gone, also after a crash."""
    parent=os.getppid()

    def watch():
        if WINDOWS:
            import ctypes
            kernel=ctypes.windll.kernel32
            kernel.OpenProcess.restype=ctypes.c_void_p
            handle=kernel.OpenProcess(0x100000,False,parent)  # SYNCHRONIZE
            if not handle:
                return
            kernel.WaitForSingleObject(ctypes.c_void_p(handle),0xFFFFFFFF)
            stop(os.getpid(),force=True)
        else:
            while os.getppid()==parent:
                time.sleep(1)
            if os.getpgrp()==os.getpid():  # see session()
                stop(os.getpid(),force=True)
        os._exit(1)
    threading.Thread(target=watch,daemon=True).start()


def recycle(paths,**options):
    if WINDOWS:
        from PyQt6.QtCore import QFile
        for path in paths:
            if not QFile.moveToTrash(str(path))[0]:
                raise OSError(f'Cannot recycle {path}')
    else:
        subprocess.run(['gio','trash','--',*map(str,paths)],check=True,**options)
