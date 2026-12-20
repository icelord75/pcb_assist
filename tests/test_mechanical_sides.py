import json
from pathlib import Path
import subprocess

import numpy as np
import pytest

from board3d import block,PROXY
from collision import evaluate,validate
from place import k,optimize

ROOT=Path(__file__).resolve().parents[1]
DEMO=ROOT/'examples/divider'
CASE=dict(bounds=[0,0,20,20],top=5,bottom=4,posts=[['F',5,5,7,7,1]])

@pytest.fixture(scope='module')
def lib(tmp_path_factory):
    dst=tmp_path_factory.mktemp('renderer')/'test.so'
    subprocess.run(['g++','-std=c++17','-shared','-fPIC','-O2',str(ROOT/'native/view3d.cpp'),'-o',str(dst)],check=True)
    return dst


def test_intersections(lib):
    m=[]
    for rect,lo,hi in [((4,4,8,8),1.6,4),((7,6,10,9),2,6),((10,6,12,9),2,4),
                       ((11,6,13,9),2,4),((2,2,4,4),-5,0)]:
        block(m,rect,lo,hi,PROXY)
    mesh=np.asarray(m,dtype=np.float32)
    data=dict(surface=1.6,ranges={ref:[2 if ref=='D' else 1,[(12*i,12*i+12)]]
              for i,ref in enumerate('ABCDE')})
    hits=evaluate(data,[None,mesh,mesh],lib,CASE)
    assert ('A','B','cross') in hits
    assert ('C','D','estimate') in hits
    assert not any(a=='B' and b=='C' for a,b,_ in hits)
    assert ('A','1','post') in hits and ('E','','bottom') in hits
    assert not any(kind=='post' for _,_,kind in evaluate(data,[None,mesh,mesh],lib,None))


def test_invalid_case():
    for c in [dict(CASE,top=-1),dict(CASE,bounds=[0,0,1,float('nan')]),dict(CASE,posts=[['B',4,0,1,1,0]])]:
        with pytest.raises(ValueError):
            validate(c)


def test_flip_roundtrip(tmp_path):
    cfg=json.loads((DEMO/'profile.json').read_text())
    board=k.LoadBoard(str(DEMO/'divider.kicad_pcb'))
    cap=board.FindFootprintByReference('C1')
    cap.SetPosition(k.VECTOR2I(k.FromMM(132),k.FromMM(60)))
    pins={p.GetNumber():p.GetNetname() for p in cap.Pads()}
    cfg.update(auto_sides=True,enclosure=dict(bounds=[95,45,130,70],top=.1,bottom=5,posts=[]))
    optimize(board,cfg)
    dest=tmp_path/'placed.kicad_pcb'
    k.SaveBoard(str(dest),board,True)
    saved=k.LoadBoard(str(dest))
    fp=saved.FindFootprintByReference('C1')
    assert fp.IsFlipped() and cfg['place']['C1']['side']=='B'
    assert {p.GetNumber():p.GetNetname() for p in fp.Pads()}==pins
    assert all(p.IsOnLayer(k.B_Cu) and not p.IsOnLayer(k.F_Cu) for p in fp.Pads())
    assert not saved.FindFootprintByReference('J1').IsFlipped()


def test_empty_frame(lib):
    mesh=[]
    for rect in [(0,0,10,.2),(0,9.8,10,10),(0,.2,.2,9.8),(9.8,.2,10,9.8),(4,4,6,6)]:
        block(mesh,rect,1.6,4,PROXY)
    data=dict(surface=1.6,ranges={'rim':[2,[(0,48)]],'R1':[2,[(48,60)]]},frames=['rim'])
    assert evaluate(data,[None,None,np.array(mesh)],lib,CASE)==[('R1','1','post')]


def test_preplaced_and_rejection():
    cfg=json.loads((DEMO/'profile.json').read_text())
    board=k.LoadBoard(str(DEMO/'divider.kicad_pcb'))
    cap=board.FindFootprintByReference('C1')
    cfg['auto_sides']=True
    assert optimize(board,cfg)=={}
    cap.SetPosition(k.VECTOR2I(k.FromMM(135),k.FromMM(60)))
    original=cap.GetPosition()
    cfg['enclosure']=dict(bounds=[95,45,130,70],top=.01,bottom=.01,posts=[])
    with pytest.raises(ValueError,match='no placement'):
        optimize(board,cfg)
    assert cap.GetPosition()==original and not cap.IsFlipped()
    board.Add(k.PCB_TRACK(board))
    with pytest.raises(ValueError,match='without tracks'):
        optimize(board,cfg)


def test_symmetric_cost_retains_initial_side():
    cfg=json.loads((DEMO/'profile.json').read_text())
    board=k.LoadBoard(str(DEMO/'divider.kicad_pcb'))
    cap=board.FindFootprintByReference('C1')
    cap.SetPosition(k.VECTOR2I(k.FromMM(135),k.FromMM(60)))
    cfg['auto_sides']=True
    optimize(board,cfg)
    decision=cfg['side_choices']['C1']
    assert decision['options']['F']['score']==decision['options']['B']['score']
    assert decision['selected']=='F'


def test_obstacle_on_one_side():
    from collision import fits
    validate(CASE)
    assert not fits(CASE,'F',[4,4,6,6],2)
    assert fits(CASE,'B',[4,4,6,6],2)
    assert fits(CASE,'F',[4,4,6,6],.5)
    assert not fits(CASE,'B',[-1,4,6,6],2)
