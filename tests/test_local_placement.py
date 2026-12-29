from pathlib import Path
import pytest
from test_route_placement import fixture
from route_placement import k, geometry
from local_placement import proposals, compatible, eligible, changed, assess


def test_rollback(tmp_path):
    b=k.LoadBoard(str(fixture(tmp_path)))
    before=geometry(b)
    with pytest.raises(ValueError):
        eligible(b,{'U1'},set(),[])
    plans=proposals(b,{'U1'},{'U1'},[],.25)
    assert plans
    with pytest.raises(RuntimeError):
        with changed(b,plans[0]):
            assert geometry(b)!=before
            raise RuntimeError
    assert geometry(b)==before


def test_group_constraints(tmp_path):
    b=k.LoadBoard(str(fixture(tmp_path)))
    with pytest.raises(ValueError):
        eligible(b,{'U1'},{'U1'},[['U1','U1']])
    with pytest.raises(ValueError):
        eligible(b,{'U1'},{'U1'},[['U1','J1']])


def test_no_trade():
    a=dict(opens=0,vias=5,mm=100,bends=20)
    assert assess(a,a,dict(a,vias=4),[0,0,0])
    assert not assess(a,a,dict(a,vias=4,mm=103),[0,0,0])
    assert not assess(a,a,dict(a,vias=4),[0,0,1])
    assert not assess(a,a,dict(a,vias=4,opens=1),[0,0,0])


def test_anchor_rounding():
    from placement_patch import terminal
    assert terminal((5_024_000,2_003_000),0,100000)==(100,40,0)
    with pytest.raises(ValueError):
        terminal((5_024_000,2_003_000),0,40000)


def test_elastic():
    from placement_patch import elbow
    for a,b in [((12,12),(27,9)),((30,9),(21,1)),((100,5),(50,5))]:
        p=elbow(a,b)
        for start,end in ((a,p),(p,b)):
            dx,dy=[abs(x-y) for x,y in zip(start,end)]
            assert dx==dy or not dx or not dy


def test_segment_distance():
    from placement_patch import distance
    assert distance((0,0),(0,3),(4,0))==pytest.approx(2.4)
    assert distance((0,0),(0,3),(0,3))==3
    assert distance((-1,3),(0,3),(0,8))==1


def training_board(tmp_path):
    b=k.BOARD()
    b.SetCopperLayerCount(2)
    def point(x,y):
        return k.VECTOR2I(k.FromMM(x),k.FromMM(y))
    corners=[(0,0),(45,0),(45,30),(0,30)]
    for a,c in zip(corners,corners[1:]+corners[:1]):
        s=k.PCB_SHAPE(b)
        s.SetShape(k.SHAPE_T_SEGMENT)
        s.SetLayer(k.Edge_Cuts)
        s.SetStart(point(*a))
        s.SetEnd(point(*c))
        b.Add(s)
    net=k.NETINFO_ITEM(b,'DATA0')
    b.Add(net)
    for ref,x in [('U1',8),('U2',25)]:
        f=k.FOOTPRINT(b)
        f.SetReference(ref)
        f.SetValue('DIP')
        f.SetFPID(k.LIB_ID('Package_DIP','DIP-6'))
        b.Add(f)
        f.SetPosition(point(x,10))
        for i in range(6):
            pad=k.PAD(f)
            pad.SetNumber(str(i+1))
            pad.SetShape(k.PAD_SHAPE_CIRCLE)
            pad.SetAttribute(k.PAD_ATTRIB_PTH)
            pad.SetLayerSet(k.LSET.AllCuMask())
            pad.SetDrillSize(point(.7,.7))
            pad.SetSize(point(1.4,1.4))
            pad.SetPosition(point(x+7*(i//3),10+2.54*(i%3)))
            f.Add(pad)
            if i==(3 if ref=='U1' else 0):
                pad.SetNet(net)
    t=k.PCB_TRACK(b)
    t.SetStart(point(15,10))
    t.SetEnd(point(25,10))
    t.SetWidth(k.FromMM(.25))
    t.SetLayer(k.F_Cu)
    t.SetNet(net)
    b.Add(t)
    src=tmp_path/'src'/'demo.kicad_pcb'
    src.parent.mkdir()
    k.SaveBoard(str(src),b,True)
    return src


def test_two_real_iterations(tmp_path):
    from local_placement import run
    src=training_board(tmp_path)
    before=src.read_bytes()
    r=run(src,tmp_path/'out',{'U1'},set(),[],rounds=2,breadth=1,margin=13,step=.25)
    assert [row['accepted'] for row in r['history']]==[True,True],r
    assert r['metrics']['mm']==9 and not r['metrics']['opens']
    assert (tmp_path/'out'/r['best']).exists()
    assert src.read_bytes()==before


def test_real_swap_and_group(tmp_path):
    src=training_board(tmp_path)
    b=k.LoadBoard(str(src))
    allow={'U1','U2'}
    poses=geometry(b)
    assert compatible(*list(b.GetFootprints()))
    swap=next(p for p in proposals(b,allow,set(),[],.25) if p['kind']=='swap')
    with changed(b,swap):
        assert geometry(b)[0][1][0]==poses[1][1][0]
    group=proposals(b,allow,set(),[['U1','U2']],.25)
    assert len(group)==4 and all(p['kind']=='group' for p in group)
    with changed(b,group[0]):
        assert geometry(b)[1][1][0]-geometry(b)[0][1][0]==17
    assert poses==geometry(b)


def test_window_reroute(tmp_path):
    import desktop_runtime
    from project_paths import NATIVE
    from local_placement import attempt, audit
    src=training_board(tmp_path)
    b=k.LoadBoard(str(src))
    plan=next(p for p in proposals(b,{'U1','U2'},set(),[],.25) if p['kind']=='swap')
    exe=desktop_runtime.program(NATIVE/'grid2.cpp',tmp_path/'router')
    metrics=audit(src)
    outcome,dest=attempt(src,plan,tmp_path/'patch',exe,7,6,30,metrics,metrics)
    assert outcome['metrics']['opens']==0 and outcome['metrics']['errors']==0
    assert outcome['removed']==1 and not outcome['accepted']
    assert dest.is_file()


def test_profile_survives_iterations(tmp_path):
    from local_placement import project
    src=Path(fixture(tmp_path))
    profile=src.with_name('grid2.json')
    profile.write_text('{"clearance":0.24}')
    best=project(project(src,tmp_path/'first'),tmp_path/'second')
    assert best.with_name(profile.name).read_bytes()==profile.read_bytes()


def test_fill_rounding_is_bounded():
    from local_placement import fill_delta
    from contacts import rectangle
    def poly(w=100000,h=100000):
        return {'copper':rectangle(0,0,w,h)}
    assert fill_delta(poly(),poly())==0
    assert fill_delta(poly(),poly(100001))==100000
    assert fill_delta(poly(),poly(100005)) is None
    assert fill_delta(poly(h=2000000),poly(100001,2000000)) is None
    assert fill_delta(poly(),{}) is None


@pytest.mark.parametrize('protection',['none','lock','cross','branch'])
def test_release_neighbors(tmp_path,protection):
    from placement_patch import release_neighbors
    from collections import defaultdict
    b=k.LoadBoard(str(training_board(tmp_path)))
    track=next(iter(b.GetTracks()))
    if protection=='lock':
        track.SetLocked(True)
    if protection=='branch':
        branch=k.PCB_TRACK(b)
        branch.SetNet(track.GetNet())
        branch.SetLayer(track.GetLayer())
        branch.SetWidth(track.GetWidth())
        branch.SetStart(k.VECTOR2I(20000000,10000000))
        branch.SetEnd(k.VECTOR2I(20000000,14000000))
        branch.SetLocked(True)
        b.Add(branch)
    ports=defaultdict(set,{'OTHER':{(400,200,0)}})
    widths={'OTHER':250000}
    freed=release_neighbors(b,(0,0,23000000 if protection=='cross' else 40000000,30000000),
                            ports,widths,.2)
    assert bool(freed)==(protection=='none')
    if freed:
        assert ports['DATA0']=={(300,200,0),(500,200,0)}
        assert widths['DATA0']==250000


def test_extend_stops_at_locked_segment(tmp_path):
    from placement_patch import extend_ports
    from optimize import uid
    board=k.LoadBoard(str(training_board(tmp_path)))
    held=next(iter(board.GetTracks()))
    held.SetLocked(True)
    held.SetStart(k.VECTOR2I(21000000,10000000))
    stub=k.PCB_TRACK(board)
    stub.SetNet(held.GetNet())
    stub.SetLayer(k.F_Cu)
    stub.SetWidth(held.GetWidth())
    stub.SetStart(k.VECTOR2I(19000000,10000000))
    stub.SetEnd(held.GetStart())
    board.Add(stub)
    key=uid(stub)
    ports={'DATA0':{(380,200,0)}}
    assert extend_ports(board,ports,{'DATA0':250000},(0,0,40000000,30000000))=={key}
    assert ports['DATA0']=={(420,200,0)}
    assert held.IsLocked() and len(board.GetTracks())==1


def test_expanded_success_uses_second_copy(tmp_path,monkeypatch):
    import local_placement as local
    src=training_board(tmp_path)
    real=local.attempt
    def retry(*args):
        if not args[-2]:
            args[2].mkdir()
            raise ValueError('Local router exit 2')
        return real(*args[:-2],False,args[-1])
    monkeypatch.setattr(local,'attempt',retry)
    r=local.run(src,tmp_path/'out',{'U1'},set(),[],rounds=1,breadth=1,margin=7,step=.25)
    assert r['history'][0]['selected_pass']==1
    assert r['best'].startswith('try-001/expanded/check/')
    assert r['metrics']['mm']==9.5


def test_neighbor_reconnected_and_cost_checked(tmp_path):
    import desktop_runtime
    from project_paths import NATIVE
    from local_placement import attempt, audit
    src=training_board(tmp_path)
    b=k.LoadBoard(str(src))
    net=k.NETINFO_ITEM(b,'SIDE')
    b.Add(net)
    def point(x,y):return k.VECTOR2I(k.FromMM(x),k.FromMM(y))
    for ref,y in [('J1',5),('J2',18)]:
        fp=k.FOOTPRINT(b)
        fp.SetReference(ref)
        fp.SetPosition(point(13,y))
        b.Add(fp)
        pad=k.PAD(fp)
        pad.SetNumber('1')
        pad.SetShape(k.PAD_SHAPE_CIRCLE)
        pad.SetAttribute(k.PAD_ATTRIB_PTH)
        pad.SetLayerSet(k.LSET.AllCuMask())
        pad.SetDrillSize(point(.7,.7))
        pad.SetSize(point(1.4,1.4))
        pad.SetPosition(point(13,y))
        pad.SetNet(net)
        fp.Add(pad)
    t=k.PCB_TRACK(b)
    t.SetNet(net)
    t.SetLayer(k.F_Cu)
    t.SetWidth(k.FromMM(.25))
    t.SetStart(point(13,5))
    t.SetEnd(point(13,18))
    b.Add(t)
    k.SaveBoard(str(src),b,True)
    plan={'moves':{'U1':{'start':[8,10,0],'target':[6,10,0],'unlock':False}}}
    exe=desktop_runtime.program(NATIVE/'grid2.cpp',tmp_path/'router')
    baseline=audit(src)
    details={}
    outcome,_=attempt(src,plan,tmp_path/'patch',exe,7,14,30,baseline,baseline,True,details)
    assert len(details['released'])==1
    assert outcome['metrics']['opens']==outcome['metrics']['errors']==0
    assert outcome['metrics']['mm']>baseline['mm']
    assert not outcome['accepted'] and outcome['reason']=='cost'
