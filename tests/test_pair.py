import math
import pytest
from pair_route import solve,settings


def search(a,b,blocked=False):
    return solve(a,b,settings(dict(plus='P',minus='N',layer='F.Cu',width_mm=.15,gap_mm=.175)),
                 lambda i,x,y:not blocked)


def test_direct():
    path=search(((0,0),(325000,0)),((0,6000000),(325000,6000000)))[0]
    assert path['coupled_mm']==pytest.approx(6)
    assert path['gap_mm']==pytest.approx(.175)
    assert path['skew_mm']==0


def test_blocked_and_crossed():
    assert not search(((0,0),(325000,0)),((0,6000000),(325000,6000000)),True)
    assert not search(((0,0),(325000,0)),((325000,6000000),(0,6000000)))


@pytest.mark.parametrize('bad',[dict(plus='N'),dict(width_mm=0),dict(gap_mm=float('nan')),
                                 dict(skew_mm=-1),dict(min_percent=101),dict(seed=1)])
def test_limits(bad):
    with pytest.raises(ValueError):
        settings(dict(dict(plus='P',minus='N',layer='F.Cu'),**bad))


def test_diagonal_and_turns():
    result=search(((0,0),(600000,0)),((1100000,4000000),(1425000,4000000)))
    assert result
    for row in result:
        assert row['gap_mm']>=.175-1e-8 and row['skew_mm']<=.5
        assert row['percent']>=75
        for path in row['paths']:
            for a,b in zip(path,path[1:]):
                x,y=[abs(i-j) for i,j in zip(a,b)]
                assert (x or y) and (not x or not y or x==y)


def test_two_layer_pads():
    import pcbnew as k
    from diffpair import search as route
    b=k.BOARD()
    fp=k.FOOTPRINT(b)
    b.Add(fp)
    for name,x in [('P',0),('N',325000)]:
        n=k.NETINFO_ITEM(b,name)
        b.Add(n)
        for y in [0,5000000]:
            p=k.PAD(fp)
            p.SetNet(n)
            p.SetAttribute(k.PAD_ATTRIB_SMD)
            p.SetLayerSet(k.PAD.SMDMask())
            p.SetPosition(k.VECTOR2I(x,y))
            p.SetSize(k.VECTOR2I(150000,150000))
            fp.Add(p)
    cfg=settings(dict(plus='P',minus='N',layer='F.Cu'))
    assert route(b,cfg,{})[0]['coupled_mm']==5
    with pytest.raises(ValueError):
        route(b,dict(cfg,layer='In2.Cu'),{})


def test_dialog():
    from PyQt6.QtWidgets import QApplication,QWidget
    from types import SimpleNamespace
    from pair_dialog import PairDialog
    app=QApplication.instance() or QApplication([])
    w=QWidget()
    w.t=lambda ru,en:en
    w.canvas=SimpleNamespace(exact='',layer='B.Cu')
    dlg=PairDialog(w,dict(parts={},nets={'/USB_DP':[],'/USB_DM':[]},stack=['F.Cu','B.Cu']))
    raw=dlg.values()
    assert raw['minus']=='/USB_DM' and raw['plus']=='/USB_DP' and raw['layer']=='B.Cu'


def test_reject_frozen(tmp_path,monkeypatch):
    import diffpair
    monkeypatch.setattr(diffpair,'verify',lambda b,f:None)
    with pytest.raises(ValueError,match='frozen'):
        diffpair.run(None,tmp_path/'trial',dict(plus='P',minus='N',layer='F.Cu'),{}, {},
                     {'copper':{'P':[]}},None,None)
    assert not (tmp_path/'trial').exists()
