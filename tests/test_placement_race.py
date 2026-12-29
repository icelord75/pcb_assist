import json
from pathlib import Path
import pytest
from auto_profile import propose
from place import k, position, optimize, xy
from placement_race import metrics, winner, MODES, bus


def parked():
    b=k.LoadBoard(str(Path('examples/divider/divider.kicad_pcb').resolve()))
    for i,f in enumerate(b.GetFootprints()):
        if f.GetReference()!='J1':
            position(f,180+10*i,30,0)
    return b


def test_compact_unchanged():
    b=parked()
    assert propose(b)==propose(b,mode='compact')
    with pytest.raises(ValueError):
        propose(b,mode='unknown')


@pytest.mark.parametrize('mode',MODES)
def test_roundtrip(mode):
    board=parked()
    def pose():
        return {f.GetReference():(tuple(xy(f)),f.GetOrientationDegrees()) for f in board.GetFootprints()}
    before=pose()
    cfg=json.loads(json.dumps(propose(board,mode=mode)))
    assert before==pose()
    optimize(board,cfg)
    assert before['J1']==pose()['J1']
    for ref in cfg['place']:
        for coord in pose()[ref][0]:
            assert coord/cfg['step']==pytest.approx(round(coord/cfg['step']))
    m=metrics(board,cfg['place'])
    assert 0<=m['order']<=100 and m['mm']>0


def test_ranking():
    a=dict(mode='grid',mm=100,order=95,blocked=['A1'])
    b=dict(mode='balanced',mm=102,order=90,blocked=[])
    c=dict(mode='compact',mm=100,order=40,blocked=[])
    assert winner([a,b,c])=='balanced'
    assert winner([a,dict(mode='grid',error='failed')]) is None
    assert bus('/cpu/AD13')=='/cpu/AD'
    assert not bus('Net-(R10-Pad1)')


def test_race_isolation_and_blocked_net_count(tmp_path,monkeypatch):
    import escape_check
    from placement_race import compare
    board=parked()
    src=tmp_path/'divider.kicad_pcb'
    k.SaveBoard(str(src),board,True)
    old=src.read_bytes()
    results=iter(['SIG R1.1 blocked\nSIG R2.2 blocked','GND C1.1',''])
    monkeypatch.setattr(escape_check,'make_probe',lambda *args:lambda:next(results))
    report=compare(src,{})
    assert report['winner']=='balanced'
    assert report['entries'][0]['blocked']==['SIG']
    assert src.read_bytes()==old
    assert all(set(v['profile']['place'])=={'C1','R1','R2'} for v in report['entries'])


def test_partial_failure_keeps_other_modes(tmp_path,monkeypatch):
    import auto_profile,escape_check
    from placement_race import compare
    b=parked()
    src=tmp_path/'divider.kicad_pcb'
    k.SaveBoard(str(src),b,True)
    def reject_grid(board,step,gap,tht,mode):
        if mode=='grid':
            raise ValueError('no space')
        return propose(board,step,gap,tht,mode)
    monkeypatch.setattr(auto_profile,'propose',reject_grid)
    monkeypatch.setattr(escape_check,'make_probe',lambda *args:lambda:'')
    result=compare(src,{})
    assert result['entries'][1]['error']=='no space'
    assert result['winner'] in ('balanced','compact')
