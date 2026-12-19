from pathlib import Path
import json

import pytest

from assist import view, snapshot
from mechanics import inspect, via_keepouts
from place import k, xy, position, optimize, overlap
from refine import tree, refine

DEMO = Path(__file__).resolve().parents[1] / 'examples' / 'divider'


def sample():
    b = k.BOARD()
    net = k.NETINFO_ITEM(b, 'Signal')
    b.Add(net)
    for name,x in [('R1',5),('R2',12)]:
        f = k.FootprintLoad('/usr/share/kicad/footprints/Resistor_SMD.pretty', 'R_0603_1608Metric')
        f.SetReference(name)
        position(f,x,5,0)
        b.Add(f)
        for pad in f.Pads():
            if pad.GetNumber()=='1':
                pad.SetNet(net)
    cfg = dict(gap=.15,step=.25,place={'R1':dict(pair=[1,'R2',1],side='F',
               max_mm=3,area=[2,4,10,6])})
    return b,cfg


def test_search_and_rotation():
    b,cfg = sample()
    options=optimize(b,cfg)
    f=b.FindFootprintByReference('R1')
    assert f.GetOrientationDegrees()%360==180
    assert options['R1']['180'] < options['R1']['0']
    assert not view(b,cfg)['issues']


def test_wrong_net_locked_and_no_space():
    board,cfg=sample()
    cfg['place']['R1']['pair'][2]=2
    with pytest.raises(ValueError,match='different nets'):
        optimize(board,cfg)
    cfg['place']['R1']['pair'][2]=1
    cfg['keepout']={'F':[[0,0,20,20]]}
    with pytest.raises(ValueError,match='no placement'):
        optimize(board,cfg)
    board.FindFootprintByReference('R1').SetLocked(True)
    with pytest.raises(ValueError,match='locked'):
        optimize(board,cfg)


def test_equal_slots_and_protected_parts():
    b,cfg=sample()
    assert refine(b,{'groups':[['R1','R2']]})
    with pytest.raises(ValueError):
        refine(b,dict(cfg,groups=[['R1']]))
    assert tree([(0,0),(3,0),(3,4)])==7
    assert not overlap([0,0,1,1],[1.5,0,2,1],.5)
    assert overlap([0,0,1,1],[1.5,0,2,1],.51)


def test_refuse_foreign_output(tmp_path):
    with pytest.raises(ValueError):
        snapshot(tmp_path/'bad.txt',tmp_path)


def test_cable_and_connector_rotation(tmp_path):
    cfg = json.loads((DEMO / 'profile.json').read_text())
    cfg['fixed']['J1']['cable'] = [100, 58, 104, 62]
    cfg['no_vias'] = [['R1', '1'], ['R1', '2'], ['R2', '1'], ['R2', '2']]
    board = k.LoadBoard(str(snapshot(DEMO / 'divider.kicad_pcb', tmp_path)))
    assert not inspect(board, cfg)
    fp = board.FindFootprintByReference('J1')
    fp.SetOrientationDegrees(180)
    assert any('J1' in issue for issue in inspect(board, cfg))
    fp.SetOrientationDegrees(0)
    position(board.FindFootprintByReference('C1'), 102, 60, 0)
    assert 'C1 перекрывает кабель J1' in inspect(board, cfg)
    via_keepouts(board, cfg)
    assert sum(z.GetIsRuleArea() and z.GetDoNotAllowVias() for z in board.Zones()) == 4


def test_path_and_rank():
    from paths import path_between
    from place import pad
    from compare import rank
    b,_=sample()
    a=pad(b.FindFootprintByReference('R1'),1)
    d=pad(b.FindFootprintByReference('R2'),1)
    assert path_between(b,a,d) is None
    t=k.PCB_TRACK(b)
    t.SetNet(a.GetNet())
    t.SetLayer(k.F_Cu)
    t.SetStart(a.GetPosition())
    t.SetEnd(d.GetPosition())
    t.SetWidth(k.FromMM(.2))
    b.Add(t)
    assert path_between(b,a,d)==[7,0]
    item={'active':view(b,{}),'watch':['Signal']}
    item['active']['drc']=dict(errors=0,opens=0,parity=0)
    valid=rank(item)
    item['active']['length']=0
    item['active']['drc']['opens']=1
    assert valid<rank(item)


def test_mechanical_and_electrical_restrictions():
    board,cfg=sample()
    cfg['fixed']={'R1':dict(xy=[5,5],side='F',angle=0)}
    with pytest.raises(ValueError,match='fixed'):
        optimize(board,cfg)
    assert not inspect(board,cfg)
    cfg['fixed']['R1']['pins']={'1':'other net'}
    assert inspect(board,cfg)
    cfg['no_vias']=[['R2','1']]
    via_keepouts(board,cfg)
    assert board.Zones()[0].GetDoNotAllowVias()


def test_frozen_critical_routes(tmp_path):
    from freeze import capture, install, verify, check_connections
    b, _ = sample()
    fp = b.FindFootprintByReference('R1')
    a, d = [p for f in b.GetFootprints() for p in f.Pads() if p.GetNetname()=='Signal']
    track=k.PCB_TRACK(b)
    track.SetLayer(k.F_Cu)
    track.SetNet(a.GetNet())
    track.SetStart(a.GetPosition())
    track.SetEnd(d.GetPosition())
    track.SetWidth(k.FromMM(.15))
    b.Add(track)
    snap=capture(b,['Signal'])
    with pytest.raises(ValueError, match='unlocked'):
        verify(b,snap)
    track.SetLocked(True)
    verify(b,snap)
    with pytest.raises(ValueError, match='missing'):
        capture(b,['Unknown'])
    with pytest.raises(ValueError, match='Open frozen'):
        check_connections(b,['Signal'],{'unconnected_items':[{'items':[{'uuid':a.m_Uuid.AsString()}]}]})
    track.SetWidth(k.FromMM(.14))
    with pytest.raises(ValueError, match='changed'):
        verify(b,snap)
    fresh,_=sample()
    install(fresh,snap)
    verify(fresh,snap)
    with pytest.raises(ValueError, match='existing routing'):
        install(fresh,snap)
    position(fresh.FindFootprintByReference('R1'),7,5,0)
    with pytest.raises(ValueError,match='changed'):
        verify(fresh,snap)


def test_via_lock_and_duplicate():
    from freeze import capture, verify, install
    b,_=sample()
    v=k.PCB_VIA(b)
    v.SetNet(b.FindNet('Signal'))
    v.SetPosition(k.VECTOR2I(4000000,4500000))
    v.SetWidth(450000)
    v.SetDrill(200000)
    v.SetLocked(True)
    b.Add(v)
    snap=capture(b,['Signal'],True)
    other,_=sample()
    install(other,snap)
    verify(other,snap)
    v.SetDrill(250000)
    with pytest.raises(ValueError,match='changed'):
        verify(b,snap)
    v.SetDrill(200000)
    b.Add(v.Duplicate())
    with pytest.raises(ValueError,match='changed'):
        verify(b,snap)
