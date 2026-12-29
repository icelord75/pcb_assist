"""A KiCad fill that never returns must not stop the application."""
import ctypes
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parents[1]/d) for d in ('tests','src')]
import finish_ground
import limited
import spokes
import thermal_guard
from test_spokes import SIDES, load, make, pad

CFG = dict(width_mm=.2,gap_mm=.2,edge_mm=.3,via_mm=.6,drill_mm=.3)
ROTATIONS = spokes.rotations


def hang(log, *_):
    """Like a stuck fill: inside C code, with the interpreter locked."""
    with open(log,'a') as f:
        f.write(f'{os.getpid()}\n')
    ctypes.PyDLL(None).pause()


def with_program(log):
    subprocess.Popen(['sleep','300'])
    hang(log)


def nested():
    return limited.run(os.getpid)==os.getpid()


def crash():
    os.kill(os.getpid(),signal.SIGSEGV)


def refuse():
    raise ValueError('no such pad')


def second_time(log, value):
    if not Path(log).exists():
        hang(log)
    return value


def stuck_rotations(path, *_):
    path.write_text('half of a board')
    hang(path.parent.parent/'pids')


def rotations_once(path, *args):
    if not (path.parent.parent/'pids').exists():
        stuck_rotations(path)
    return ROTATIONS(path,*args)


def stuck_board(pcb, *_):
    hang(pcb.parent/'pids')


def alive(log):
    """Processes of the children named in log, together with the programs they started."""
    groups,found = set(Path(log).read_text().split()),[]
    for f in Path('/proc').glob('[0-9]*/stat'):
        try:
            status,_,group = f.read_text().rsplit(')',1)[1].split()[:3]
        except (FileNotFoundError,ProcessLookupError):
            continue
        if group in groups and status!='Z':
            found.append(int(f.parent.name))
    return found


def gone(log):
    end = time.monotonic()+10
    while alive(log) and time.monotonic()<end:
        time.sleep(.05)
    return bool(Path(log).read_text().strip()) and not alive(log)


@pytest.fixture
def quick(monkeypatch):
    """The first try is stopped soon. The second has time for a real fill."""
    monkeypatch.setattr(limited,'LIMITS',(6,60))


@pytest.fixture
def never(monkeypatch):
    monkeypatch.setattr(limited,'LIMITS',(4,4))


def test_answer_error_and_crash():
    assert limited.run(pow,2,5)==32
    with pytest.raises(ValueError,match='no such pad'):
        limited.run(refuse)
    with pytest.raises(subprocess.CalledProcessError) as exc:
        limited.run(crash)
    assert exc.value.returncode==-signal.SIGSEGV


def test_stops_the_function_and_its_programs(tmp_path):
    with pytest.raises(subprocess.TimeoutExpired):
        limited.run(with_program,tmp_path/'pids',limits=(3,))
    assert gone(tmp_path/'pids')


def test_second_try_starts_clean(tmp_path,quick):
    calls = []
    assert limited.run(second_time,tmp_path/'pids',7,reset=lambda:calls.append(1))==7
    assert calls==[1] and gone(tmp_path/'pids')


def test_one_child_serves_many_steps(tmp_path):
    first = limited.run(os.getpid,keep=True)
    assert limited.run(os.getpid,keep=True)==first!=os.getpid()
    with pytest.raises(ValueError):
        limited.run(refuse,keep=True)
    with pytest.raises(subprocess.TimeoutExpired):
        limited.run(hang,tmp_path/'pids',limits=(2,),keep=True)
    assert gone(tmp_path/'pids') and str(first)==(tmp_path/'pids').read_text().strip()
    assert limited.run(os.getpid) not in (first,os.getpid()) and not limited._idle


def test_waiting_child_may_change_the_thread_or_die():
    seen = []
    t = threading.Thread(target=lambda:seen.append(limited.run(os.getpid,keep=True)))
    t.start()
    t.join()
    time.sleep(.2)
    assert limited.run(os.getpid,keep=True)==seen[0]
    os.kill(seen[0],signal.SIGKILL)
    time.sleep(.2)
    assert limited.run(os.getpid) not in seen


def test_program_ends_with_a_waiting_child(tmp_path):
    code = f'import sys; sys.path[:0]={sys.path!r}\nimport os,limited\nprint(limited.run(os.getpid,keep=True))'
    p = subprocess.run([sys.executable,'-c',code],capture_output=True,text=True,timeout=30)
    (tmp_path/'pids').write_text(p.stdout)
    assert p.returncode==0 and p.stderr=='' and gone(tmp_path/'pids')


def test_limited_step_inside_another():
    assert limited.run(nested)


def test_limit_covers_the_start(tmp_path):
    """A child stuck in an import does not read its arguments. They do not fit into the pipe."""
    path = tmp_path/'slow.py'
    path.write_text(f"""import sys,time
if __name__=='__mp_main__':
    time.sleep(60)
sys.path[:0]={sys.path!r}
import limited
if __name__=='__main__':
    limited.run(len,bytes(10**6),limits=(2,))
""")
    p = subprocess.run([sys.executable,path],capture_output=True,text=True,timeout=30)
    assert 'TimeoutExpired' in p.stderr


@pytest.mark.parametrize('sign',[signal.SIGTERM,signal.SIGKILL])
def test_stopped_application_leaves_nothing(tmp_path,sign):
    code = f'import sys; sys.path[:0]={sys.path!r}\nimport limited,test_limited\nlimited.run(test_limited.with_program,{str(tmp_path/"pids")!r})'
    p = subprocess.Popen([sys.executable,'-c',code],start_new_session=True)
    end = time.monotonic()+30
    while not (tmp_path/'pids').exists() and time.monotonic()<end:
        time.sleep(.05)
    time.sleep(.2)
    assert len(alive(tmp_path/'pids'))>=2
    os.killpg(p.pid,sign)  # as the Stop button does
    p.wait()
    assert gone(tmp_path/'pids')


def guarded(folder):
    from finish import audit
    folder.mkdir()
    path = folder/'a.kicad_pcb'
    make(path,SIDES[:3])
    (folder/'refill.json').write_text(json.dumps(audit(path)))
    thermal_guard.protect(path,CFG)
    return path,json.loads((folder/'thermal/summary.json').read_text())


def test_guard_goes_on_without_the_hung_variant(tmp_path,monkeypatch,never,capsys):
    monkeypatch.setattr(spokes,'rotations',stuck_rotations)
    path,log = guarded(tmp_path/'board')
    first = log['history'][0]
    assert first['stage']=='rotate' and not first['accepted'] and 'timed out' in first['fill_error']
    assert 'Thermal variant skipped' in capsys.readouterr().out
    # The later stages have run, and their winner was verified as usual.
    assert any(h['stage']=='bridges' for h in log['history']) and gone(tmp_path/'board/thermal/pids')
    b = load(path)
    assert log['after']==0 and spokes.sound(b,pad(b),spokes.joins(b,pad(b)))


def test_guard_goes_on_without_via_sites(tmp_path,monkeypatch,never):
    monkeypatch.setattr(spokes,'rotations',unturned)
    monkeypatch.setattr(finish_ground,'stored_sites',stuck_board)
    path,log = guarded(tmp_path/'board')
    stages = [h['stage'] for h in log['history']]
    first = log['history'][stages.index('sites')]
    assert not first['accepted'] and 'stuck_board' in first['fill_error'] and 'bridges' in stages[stages.index('sites'):]
    logs = list(tmp_path.rglob('pids'))
    assert logs and all(map(gone,logs))
    b = load(path)
    assert log['after']==0 and spokes.sound(b,pad(b),spokes.joins(b,pad(b)))


def test_guard_repeats_a_hung_fill(tmp_path,monkeypatch,quick):
    monkeypatch.setattr(spokes,'rotations',rotations_once)
    path,log = guarded(tmp_path/'board')
    assert (tmp_path/'board/thermal/pids').exists()
    assert log['after']==0 and [h['stage'] for h in log['history'] if h['accepted']]==['rotate']
    b = load(path)
    assert spokes.sound(b,pad(b),spokes.joins(b,pad(b)))


def unturned(*_):
    return {}
