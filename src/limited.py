"""Run one function in a child process with a time limit. KiCad sometimes never returns from a zone
fill, and nothing inside the same process can interrupt it."""
import multiprocessing
import os
import signal
import subprocess
import sys
import time

import desktop_runtime

LIMITS = (180,600)  # seconds per try. A hung fill usually passes when repeated, a huge board needs the longer one
_idle = []
_inside = False


def watch():
    """End this child and the programs it started together with the application. The child cannot do
    it: a stuck fill holds the interpreter. taskkill /T does the same on Windows."""
    os.setsid()  # stop() then reaches those programs too
    if not os.fork():
        application = multiprocessing.parent_process()
        # Any other pipe kept open here hides a crash of the child or blocks the application at its end.
        os.closerange(0,application.sentinel)
        os.closerange(application.sentinel+1,os.sysconf('SC_OPEN_MAX'))
        application.join()
        os.killpg(0,signal.SIGKILL)


def work(pipe):
    global _inside
    _inside = True
    if not desktop_runtime.WINDOWS:
        watch()
    while True:
        try:
            pipe.send(None)  # ready
            function,args = pipe.recv()
        except (EOFError,ConnectionError):
            return
        try:
            answer = True,function(*args)
        except Exception as exc:
            answer = False,exc
        sys.stdout.flush()
        pipe.send(answer)


def start():
    while _idle:
        child,pipe = _idle.pop()
        if child.is_alive():
            return child,pipe
        stop(child,pipe)
    context = multiprocessing.get_context('spawn')
    here,there = context.Pipe()
    child = context.Process(target=work,args=(there,),daemon=True)
    child.start()
    there.close()
    return child,here


def stop(child, pipe):
    try:
        desktop_runtime.stop(child.pid,force=True)
    except ProcessLookupError:
        pass
    child.kill()
    child.join()
    pipe.close()


def ask(pipe, task, limit):
    """(True, result) or (False, exception). None if there is no answer in time."""
    end = time.monotonic()+limit
    if pipe.poll(limit):
        pipe.recv()  # ready. Before that a long task could block send() without a limit
        pipe.send(task)
        if pipe.poll(max(0,end-time.monotonic())):
            return pipe.recv()


def run(function, *args, limits=None, reset=None, keep=False):
    """function(*args) from a child process. Arguments, result and exceptions must be picklable.

    Raises subprocess.TimeoutExpired after the last limit and CalledProcessError if the child died.
    A child stopped halfway may leave files behind: reset() is called before every new try.
    keep leaves the child for the next call, for many short steps one after the other, not for
    several threads at once. It ends with the program.
    Inside such a child the function runs directly: only the limit and the retry of the outer call apply.
    """
    if _inside:
        return function(*args)
    name = function.__qualname__
    limits = limits or LIMITS
    for n,limit in enumerate(limits):
        if n and reset:
            reset()
        child,pipe = start()
        answer = None
        try:
            answer = ask(pipe,(function,args),limit)
        except (EOFError,ConnectionError):
            child.join()
            raise subprocess.CalledProcessError(child.exitcode,name) from None
        finally:
            if answer and keep:
                _idle.append((child,pipe))
            else:
                stop(child,pipe)
        if answer:
            good,value = answer
            if good:
                return value
            raise value
        print(f'{name}: no answer in {limit} s',flush=True)
    raise subprocess.TimeoutExpired(name,limits[-1])
