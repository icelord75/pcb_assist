import pytest
import pcbnew as k
from optimize import process,uid,ends,guarded_process,mask_copper,interior_nodes
from via_search import Planar,finish


def sample(layers=2):
    b=k.BOARD()
    b.SetCopperLayerCount(layers)
    n=k.NETINFO_ITEM(b,'CLK')
    b.Add(n)
    def line(a,c,l=k.F_Cu):
        t=k.PCB_TRACK(b)
        t.SetNet(n)
        t.SetWidth(100000)
        t.SetLayer(l)
        t.SetStart(k.VECTOR2I(a,0))
        t.SetEnd(k.VECTOR2I(c,0))
        b.Add(t)
        return t
    def via(x):
        t=k.PCB_VIA(b)
        t.SetNet(n)
        t.SetPosition(k.VECTOR2I(x,0))
        t.SetWidth(500000)
        t.SetDrill(200000)
        b.Add(t)
        return t
    line(0,1000000)
    line(1000000,3000000,k.B_Cu)
    return b,n,line,via


@pytest.mark.parametrize('layers',[2,4])
def test_pth_shortcut(layers):
    b,n,line,via=sample(layers)
    via(1000000)
    f=k.FOOTPRINT(b)
    b.Add(f)
    pad=k.PAD(f)
    pad.SetAttribute(k.PAD_ATTRIB_PTH)
    pad.SetNet(n)
    pad.SetPosition(k.VECTOR2I(3000000,0))
    f.Add(pad)
    process(b,{},set(),{'Power'},'vias')
    assert b.GetTracks() and all(t.GetClass()=='PCB_TRACK' and t.GetLayer()==k.F_Cu
                                 and t.GetWidth()==100000 for t in b.GetTracks())


@pytest.mark.parametrize('stop',['locked','protected','branch','frozen','power'])
def test_keep_vias(stop):
    b,n,line,via=sample()
    a=via(1000000)
    via(3000000)
    line(3000000,4000000)
    if stop=='locked':
        a.SetLocked(True)
    if stop=='branch':
        line(900001,1100001)
        assert ('CLK',(1000000,0)) in set(interior_nodes(b))
    old={uid(t) for t in b.GetTracks()}
    guarded_process(b,{}, {'CLK'} if stop=='frozen' else set(),
                    {a.GetNetClassName()} if stop=='power' else set(),'vias',
                    {uid(a)} if stop=='protected' else set(),{},None)
    assert old=={uid(t) for t in b.GetTracks()}


def test_contact_margin():
    b,n,line,via=sample()
    a=via(1000000)
    masks={'window':(k.F_Cu,0,400000,2000000,800000)}
    assert uid(a) in mask_copper(b,masks,200000)[0]


def test_finish():
    path=[(0,0),(1000000,0),(1500000,500000)]
    end=(1512300,506100)
    assert finish(path,end,lambda a,b:True)[-1]==end
    assert not finish(path,end,lambda a,b:False)


def test_local_search(tmp_path):
    from optimize import Space
    b,n,line,via=sample()
    t=line(4000000,5000000)
    s=Space(b,{})
    for x in (1,2):
        s.index[k.F_Cu,(x,0)].append(('BLOCK',(1500000,-200000),(2500000,200000),0,200000,True))
    p=Planar(tmp_path/'probe')
    route=p(s,t,k.F_Cu,(0,0),(4000000,0))
    assert len(route)>2 and route[0]==(0,0) and route[-1]==(4000000,0)
    assert all(s.clear(t,k.F_Cu,a,c,100000) for a,c in zip(route,route[1:]))
