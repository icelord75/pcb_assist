from pathlib import Path
import json
import subprocess

import pytest

from grid2 import settings,k
import contacts

ROOT=Path(__file__).resolve().parents[1]
CASE=ROOT/'fixtures/input'


def case():
    if not (CASE/'icesio_V2.kicad_pcb').is_file():
        pytest.skip('iCESIO fixture unavailable')
    return (k.LoadBoard(str(CASE/'icesio_V2.kicad_pcb')),
            settings(json.loads((CASE/'grid2.json').read_text())))


@pytest.mark.parametrize('value',['U$1',[2],[''],['U$1','U$1']])
def test_validate(value):
    with pytest.raises(ValueError):
        settings({'contact_refs':value})


def test_openings():
    board,cfg=case()
    assert not contacts.windows(board,[])
    with pytest.raises(ValueError):
        contacts.windows(board,['NO_SUCH_PART'])
    with pytest.raises(ValueError):
        contacts.windows(board,['R1'])
    masks=contacts.windows(board,cfg['contact_refs'])
    assert sorted(len(contacts.lanes(board,cfg,m)[1]) for m in masks.values())==[9,35]
    with pytest.raises(ValueError):
        for m in masks.values():
            contacts.lanes(board,dict(cfg,width_mm=.5),m)


def test_contact_fill_and_violations():
    board,cfg=case()
    k.ZONE_FILLER(board).Fill(board.Zones())
    before=contacts.inspect(board,cfg)
    assert sum(len(r['vias']) for r in before)==6
    assert sum(r['fill_mm2'] for r in before)>3.4
    assert any('/SEG19' in r['foreign_tracks'] for r in before if r['pads']==9)
    contacts.protect_fills(board,cfg)
    contacts.protect_fills(board,cfg)
    assert sum(z.GetIsRuleArea() for z in board.Zones())==2
    k.ZONE_FILLER(board).Fill(board.Zones())
    assert not any(r['fill_mm2'] for r in contacts.inspect(board,cfg))


def test_grid_layers(tmp_path):
    exe=tmp_path/'router'
    subprocess.run(['g++','-std=c++17','-O2',ROOT/'native/grid2.cpp','-o',exe],check=True)
    def probe(layer,x,y,axis=1):
        data=f"""0 10 0 10
window 0 60 90 140 110 {axis} 1
100 1
n 1 0 SIG
p {x} {y} {layer} A.1
p 100 40 {layer} A.2
"""
        return subprocess.run([exe,'--escape','7','100','.2','.5','.2','.24','1'],
                              input=data,text=True,capture_output=True,check=True).stdout
    assert not probe(0,100,100)
    assert 'blocked' in probe(0,85,100)
    assert 'blocked' in probe(0,85,89)
    assert not probe(2,85,100)
    assert not probe(0,85,100,0)


def test_keepout_identity():
    board,cfg=case()
    contacts.protect_fills(board,cfg)
    masks=contacts.windows(board,cfg['contact_refs'])
    assert contacts.stored(board).keys()==masks.keys()
    z=next(z for z in board.Zones() if z.GetIsRuleArea())
    assert contacts.generated(z,masks)
    z.SetDoNotAllowTracks(True)
    assert not contacts.generated(z,masks)
    with pytest.raises(ValueError):
        contacts.protect_fills(board,cfg)


def test_unsupported_hollow_window():
    board,cfg=case()
    fp=board.FindFootprintByReference('U$1')
    item=next(m for m in fp.GraphicalItems() if m.GetLayer()==k.F_Mask)
    item.SetFilled(False)
    with pytest.raises(ValueError):
        contacts.windows(board,cfg['contact_refs'])


def test_solved_copy():
    from io import StringIO
    from grid2 import export
    board,cfg=case()
    path=CASE.parent/'result/icesio_V2.kicad_pcb'
    if not path.exists():
        pytest.skip('No solved iCESIO test board')
    saved=k.LoadBoard(str(path))
    assert contacts.windows(board,cfg['contact_refs'])==contacts.windows(saved,cfg['contact_refs'])
    k.ZONE_FILLER(saved).Fill(saved.Zones())
    checks=contacts.inspect(saved,cfg)
    assert sorted(len(set(m['exits'])) for m in checks)==[8,35]
    assert not any(m['vias'] or m['foreign_tracks'] or m['fill_mm2'] for m in checks)
    for t in list(saved.GetTracks()):
        saved.Delete(t)
    data=StringIO()
    export(saved,cfg,data)
    assert data.getvalue().count('window ')==2
    with pytest.raises(ValueError,match='keepouts'):
        export(saved,dict(cfg,contact_refs=[]),StringIO())


def test_retry_setting():
    assert not settings({})['contact_retry']
    with pytest.raises(ValueError):
        settings({'contact_retry':True})
    assert settings({'contact_refs':['J1'],'contact_retry':True})['contact_retry']
