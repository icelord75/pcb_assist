from pathlib import Path
import pcbnew as k
import grid, grid2
import multilayer
import pytest

def sample():
    return k.LoadBoard(str(Path(__file__).resolve().parents[1]/'examples/divider/divider.kicad_pcb'))

def test_outer_mapping():
    b=sample()
    b.SetCopperLayerCount(4)
    cfg={'signal_layers':['F.Cu','B.Cu']}
    assert multilayer.layer_map(b,cfg)==[k.F_Cu,k.B_Cu]
    assert cfg['reserved_layers']==['In1.Cu','In2.Cu']
    with pytest.raises(ValueError):
        multilayer.layer_map(b,{'signal_layers':['F.Cu','In1.Cu','B.Cu']})

def test_whitespace():
    b=sample()
    n=k.NETINFO_ITEM(b,'/CPU registers/A 1')
    b.Add(n)
    grid2.apply(b,{'origin':[0,0]},[grid.net_token(n.GetNetname())+' 200 1 2 0 4 5 0'])
    assert list(b.GetTracks())[-1].GetNetname()==n.GetNetname()

def test_quality_guard():
    from route_placement import acceptable
    a=dict(opens=0,errors=0,parity=0,vias=3,mm=100,bends=10)
    b=dict(a,vias=2,mm=102)
    assert acceptable(a,b,[],[])
    for key,value in [('opens',1),('mm',102.01),('errors',1),('parity',1)]:
        assert not acceptable(a,dict(b,**{key:value}),[],[])
    assert not acceptable(a,b,['clearance'],[])
    assert not acceptable(a,b,[],['net_conflict'])
    assert not acceptable(a,a,[],[])

def test_crossing():
    from route_placement import crosses
    assert crosses(((0,0),(1,1)),((0,1),(1,0)))
    assert not crosses(((0,0),(1,1)),((1,1),(2,2)))

def test_lock_restore():
    from route_placement import moved, pose
    b=sample()
    fp=next(iter(b.GetFootprints()))
    fp.SetLocked(True)
    old=pose(fp)
    with pytest.raises(ValueError):
        with moved(fp,[11,12,90],False):
            pass
    with pytest.raises(RuntimeError):
        with moved(fp,[11,12,90],True):
            assert not fp.IsLocked()
            raise RuntimeError()
    assert pose(fp)==old and fp.IsLocked()


def fixture(tmp_path):
    from place import position
    b=sample()
    f=k.FOOTPRINT(b)
    f.SetReference('U1')
    f.SetValue('74HC04')
    f.SetFPID(k.LIB_ID('Package_DIP','DIP-6'))
    b.Add(f)
    position(f,111,55,0)
    for i in range(6):
        pad=k.PAD(f)
        pad.SetNumber(str(i+1))
        pad.SetShape(k.PAD_SHAPE_CIRCLE)
        pad.SetAttribute(k.PAD_ATTRIB_PTH)
        pad.SetLayerSet(k.LSET.AllCuMask())
        pad.SetDrillSize(k.VECTOR2I(400000,400000))
        pad.SetSize(k.VECTOR2I(850000,850000))
        pad.SetPosition(k.VECTOR2I(k.FromMM(111+3*(i//3)),k.FromMM(55+1.5*(i%3))))
        f.Add(pad)
        if i==0:
            pad.SetNet(b.FindNet('/VIN'))
    f.SetLocked(True)
    src=tmp_path/'src'/'dip.kicad_pcb'
    src.parent.mkdir()
    k.SaveBoard(str(src),b,True)
    return src


def test_selection(tmp_path):
    from route_placement import shortlist, geometry
    src=fixture(tmp_path)
    b=k.LoadBoard(str(src))
    initial=geometry(b)
    for name in ('U1','J1','absent'):
        with pytest.raises(ValueError):
            shortlist(b,{name},set(),.25)
    moves=shortlist(b,{'U1'},{'U1'},.25)
    assert moves and all(m['unlock'] for m in moves)
    assert geometry(b)==initial


def test_compare(tmp_path):
    from route_placement import compare
    src=fixture(tmp_path)
    original=src.read_bytes()
    result=compare(src,tmp_path/'results',{'U1'},{'U1'},seconds=60,step=.25,limit=1)
    assert result['control']['code']==result['candidate']['code']==0
    assert result['status'] in ('diagnostic','rejected')
    assert result['best']=='original'
    assert original==src.read_bytes()


def test_recheck(tmp_path):
    from route_placement import verify_move,geometry,pose
    b=k.LoadBoard(str(fixture(tmp_path)))
    old=geometry(b)
    fp=b.FindFootprintByReference('U1')
    fp.SetLocked(False)
    with pytest.raises(ValueError):
        verify_move(old,b,None)
    verify_move(old,b,dict(ref='U1',target=pose(fp)))
    b.FindFootprintByReference('J1').SetPosition(fp.GetPosition())
    with pytest.raises(ValueError):
        verify_move(old,b,dict(ref='U1',target=pose(fp)))


def test_unfinished_report(tmp_path):
    from placement_report import render
    data=dict(status='incomplete',best='original',seed=7,original=None,
              control=dict(passes=2,conflicts=9,code='timeout'),
              candidate=None,move=None)
    html=render({'<board>':data})
    assert '&lt;board&gt;' in html and '<board>' not in html
    assert 'timeout' in html and 'incomplete' in html


def test_new_warning_is_diagnostic(tmp_path):
    from route_placement import decide, dump
    a,b,c=[tmp_path/x for x in ('original','control','candidate')]
    for folder in (a,b,c):
        folder.mkdir()
        dump(folder/'metrics.json',dict(vias=1 if folder==c else 2,mm=15,bends=2,
                                        opens=0,parity=0,errors=0,warnings=1))
        issue='silk_overlap' if folder==c else 'silk_over_copper'
        dump(folder/'audit.json',dict(violations=[dict(type=issue,severity='warning')]))
    assert decide(a,b,c)=='diagnostic'
