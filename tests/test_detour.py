from pathlib import Path
import json
import subprocess

import pytest
import pcbnew as k

from detour import (candidates, pin, via_count, valid, overlap,
                    window_state, uid)
import grid2

ROOT=Path(__file__).resolve().parents[1]


def test_grid_precision_and_count():
    cfg={'origin':[10,-10]}
    assert pin(cfg,(10050000,-9900000),2)==(1,2,2)
    with pytest.raises(ValueError):
        pin(cfg,(10055000,-9900000),2)
    assert via_count(['n 100 3 3 0 3 3 3 3 3 2 4 3 2'])==1
    assert via_count(['n 100 3 3 0 3 4 0'])==0


def test_gate():
    def report(*ids):
        return dict(unconnected_items=[],schematic_parity=[],violations=[
            dict(type='clearance',severity='error',items=[{'uuid':i}]) for i in ids])
    before=report('edge','hole')
    baseline=report('edge')
    assert valid(report('edge'),before,baseline)
    for result in (report('hole'),report('other'),report('edge','hole'),
                   dict(report(),unconnected_items=[{}]),dict(report(),schematic_parity=[{}])):
        assert not valid(result,before,baseline)


def test_same_net_overlap():
    b=k.BOARD()
    def line(x,y,z=k.F_Cu):
        t=k.PCB_TRACK(b)
        t.SetStart(k.VECTOR2I(x,0))
        t.SetEnd(k.VECTOR2I(y,0))
        t.SetLayer(z)
        return t
    assert overlap(line(0,100),line(150,50))
    assert not overlap(line(0,100),line(100,150))
    assert not overlap(line(0,100),line(50,150,k.B_Cu))


def test_no_via_search(tmp_path):
    exe=tmp_path/'router'
    subprocess.run(['g++','-O2','-std=c++17',ROOT/'native/grid2.cpp','-o',exe],check=True)
    def search(mode):
        data=f"""0 10 0 10
{mode}
n 1 0 TEST
p 60 50 0 a
p 140 50 2 b
"""
        return subprocess.run([exe,'--escape','7','100','.2','.5','.2','.24','1'],
                              input=data,capture_output=True,text=True,check=True).stdout
    assert not search('')
    assert 'TEST' in search('planar')


def test_locked_and_mandatory_pads():
    base=ROOT/'fixtures/smooth/report'
    if not (base/'drc.json').exists():
        pytest.skip('Requires smoothed test board')
    board=k.LoadBoard(str(next(base.glob('*.kicad_pcb'))))
    cfg=grid2.settings(json.loads((ROOT/'fixtures/route/grid2.json').read_text()))
    d=json.loads((base/'drc.json').read_text())
    plans=list(candidates(board,d,cfg))
    assert any(len(p['pins'])>2 and p['pins'][-1][-1]==3 for p in plans)
    for t in board.GetTracks():
        if uid(t)==plans[0]['fault']:
            t.SetLocked(True)
    assert not list(candidates(board,d,cfg))
    window_state(board,cfg)
    z=next(z for z in board.Zones() if z.GetIsRuleArea())
    z.SetDoNotAllowVias(False)
    with pytest.raises(ValueError):
        window_state(board,cfg)


def test_nothing_to_repair_behind_a_full_list(tmp_path, monkeypatch):
    """The list of KiCad may hide errors of tracks. That alone is no error, and nothing has been changed yet."""
    import detour
    from freeze import capture
    report = dict(unconnected_items=[],schematic_parity=[],violations=[
        dict(type='solder_mask_bridge',severity='error',description=str(i),items=[],fixed=True) for i in range(199)])
    assert detour.drc_key.hidden(report)==['solder_mask_bridge']
    board = tmp_path/'a.kicad_pcb'
    k.SaveBoard(str(board),k.CreateEmptyBoard())
    board.with_suffix('.kicad_sch').write_text('')
    monkeypatch.setattr(detour,'drc',lambda path:report)
    monkeypatch.setattr(detour,'candidates',lambda *a:pytest.fail('a repair has begun'))
    class Final(Exception):
        pass
    def run(command, **options):
        assert command[2].name=='assist.py'
        raise Final
    monkeypatch.setattr(detour.subprocess,'run',run)
    out = tmp_path/'out'
    out.mkdir()
    with pytest.raises(Final):
        detour.repair(board,out,board,dict(contact_refs=[]),{},capture(k.LoadBoard(str(board)),[]),9)
