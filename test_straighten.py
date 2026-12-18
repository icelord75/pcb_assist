import pcbnew as k
import pytest
import area
from straighten import apply,better,clean,patches,score,uid

PATH=[(0,0),(1000000,0),(1300000,300000),(1600000,300000),(1900000,600000),(2900000,600000)]

class Free:
    def clear(self,*args): return True
    def insert(self,*args): pass


def sample():
    b=k.BOARD()
    b.Add(k.NETINFO_ITEM(b,'DATA'))
    apply(b,[dict(net='DATA',layer=k.F_Cu,width=150000,remove=[],add=list(zip(PATH,PATH[1:])))])
    return b


def test_straighten():
    result=clean(PATH,lambda a,b:True)
    assert result[::len(result)-1]==[PATH[0],PATH[-1]]
    assert better(score(result),score(PATH))
    assert score(result)[0]==0
    assert clean(PATH,lambda a,b:False)==PATH


@pytest.mark.parametrize('new',[(0,3,1,2),(0,6,0,2),(0,3,0,4),(1,5,0,2)])
def test_no_tradeoffs(new):
    assert not better(new,(1,5,0,3))


def test_selection():
    board=sample()
    assert not list(patches(board,Free(),set(),set(),None,'OTHER'))
    assert not list(patches(board,Free(),set(),{'DATA'},None,None))
    assert not list(patches(board,Free(),{uid(t) for t in board.GetTracks()},set(),None,None))
    plans=list(patches(board,Free(),set(),set(),None,'DATA'))
    assert len(plans)==1
    apply(board,plans)
    assert all(t.GetNetname()=='DATA' and t.GetWidth()==150000 and t.GetLayer()==k.F_Cu for t in board.GetTracks())


def test_boundary():
    board=sample()
    rect=(500000,-1000000,2300000,1500000)
    keep={uid(t) for t in board.GetTracks() if not area.inside(t,rect)}
    assert len(keep)==2
    before=area.records(board)
    plans=list(patches(board,Free(),set(),set(),rect,None))
    assert plans
    apply(board,plans)
    after=area.records(board)
    assert all(after[i]==before[i] for i in keep)


def test_incomplete_report(tmp_path,monkeypatch):
    import straighten
    from types import SimpleNamespace
    report=tmp_path/'report'
    calls=[]
    def attempt(cmd):
        calls.append(cmd)
        report.mkdir()
        (report/'drc.json').touch()
        if len(calls)==1:
            return SimpleNamespace(returncode=1)
        (report/'index.html').touch()
        (report/'metrics.json').touch()
        return SimpleNamespace(returncode=2)
    monkeypatch.setattr(straighten.subprocess,'run',attempt)
    straighten.build_report(['assist.py'],report)
    assert len(calls)==2 and (tmp_path/'incomplete-report/drc.json').exists()
