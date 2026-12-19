import os
from pathlib import Path
import subprocess
import pytest
from test_grid_field import engine

def test_checkpoint(engine,tmp_path):
    board='0 12 0 12\nn 1 0 A\np 20 120 0 A\np 220 120 0 B\nn 2 0 B\np 120 20 0 C\np 120 220 0 D\n'
    def run(name,**env):
        args=[engine,tmp_path/name,'7']
        if engine.name=='grid2':
            args+=['100','.2','.5','.2','.2','100','--smooth']
        return subprocess.run(args,input=board,text=True,capture_output=True,
                              env=dict(os.environ,**env),timeout=30)
    gate=tmp_path/'pause'
    gate.touch()
    state=tmp_path/'state'
    paused=run('one',PCB_PAUSE=str(gate),PCB_SAVE=str(state))
    assert paused.returncode==75,paused.stderr
    reference=run('full')
    resumed=run('two',PCB_LOAD=str(state))
    assert resumed.returncode==reference.returncode==0
    assert (tmp_path/'two').read_bytes()==(tmp_path/'full').read_bytes()
    assert run('bad',PCB_LOAD=str(gate)).returncode==3


def test_saved_inputs_and_damage(tmp_path):
    import json
    import run_state as rs
    initial=tmp_path/'initial'
    initial.mkdir()
    src=tmp_path/'board.kicad_pcb'
    src.write_text('original board')
    cfg=tmp_path/'profile.json'
    cfg.write_text('{"test":1}')
    job=dict(board=str(src),profile=str(cfg),place=False)
    rs.publish(initial/'job.json',job)
    rs.prepare(initial,dict(job))
    route=initial/'route'
    route.mkdir()
    state=route/'state.dat'
    state.write_text('saved')
    with pytest.raises(SystemExit) as paused:
        rs.suspend(initial,src,0,42)
    assert paused.value.code==75
    src.rename(tmp_path/'moved.kicad_pcb')
    cfg.rename(tmp_path/'moved.json')
    dest=tmp_path/'next'
    dest.mkdir()
    rs.publish(dest/'continue.json',{'from':str(initial)})
    assert rs.prepare(dest,job)==initial
    assert Path(job['board']).read_text()=='original board'
    assert json.loads(Path(job['profile']).read_text())==dict(test=1)
    state.write_text('broken')
    with pytest.raises(ValueError,match='damaged'):
        rs.verify(initial)


def test_incompatible_input(tmp_path,monkeypatch):
    import run_state as rs
    prev=tmp_path/'prev'
    prev.mkdir()
    (prev/'state.dat').write_text('state')
    rs.publish(prev/'state.json',{})
    monkeypatch.setenv('PCB_PREVIOUS',str(prev))
    (tmp_path/'input').write_text('changed')
    with pytest.raises(ValueError,match='checkpoint'):
        rs.engine([Path(__file__),tmp_path/'out','7'],tmp_path)
