import math
import pytest
from signal_check import parallel,validate

cfg=validate(dict(analog=['A'],digital=['D'],parallel_mm=1))
a=('A','F',(0,0),(5,0),.2)

def test_split_and_reverse():
    d=('D','F',(2,.3),(1.3,.3),.1)
    r,=parallel([a,d,d,('D','F',(1,.3),(1.3,.3),.1)],cfg)
    assert r['gap']==pytest.approx(.15)
    assert r['mm']==pytest.approx(1)
    assert r['ratio']==pytest.approx(1/.15)


@pytest.mark.parametrize('d',[('F',(3,-2),(3,2)),('B',(1,.2),(4,.2)),('F',(5,.3),(9,.3)),
                               ('F',(1,.7),(4,.7)),('F',(1,.3),(1.9,.3))])
def test_exclusions(d):
    assert not parallel([a,('D',*d,.2)],cfg)


def test_diagonal():
    r,=parallel([('A','F',(-1,-1),(4,4),.1),('D','F',(1,1.5),(0,.5),.1)],cfg)
    assert r['mm']==pytest.approx(math.sqrt(2))
    assert r['gap']==pytest.approx(.5/math.sqrt(2)-.1)


def test_gap():
    assert not parallel([a,('D','F',(1,.3),(1.9,.3),.1),('D','F',(2,.3),(2.9,.3),.1)],cfg)
