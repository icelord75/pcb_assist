import pytest
import numpy as np
from dc_solver import solve, copper, barrel


def test_split_and_energy():
    # two parallel paths, 2:1 conductance
    v,i,p=solve([0,0,1],[1,1,2],[.01,.02,.03],0,{1:.2,2:.1})
    assert i==pytest.approx([.2,.1,.1])
    assert v==pytest.approx([0,.002,.005])
    assert p==pytest.approx(.0009)


def test_disconnected():
    with pytest.raises(ValueError):
        solve([0,2],[1,3],[1.,1.],0,{3:.1})
    v,i,p=solve([0,2],[1,3],[1.,1.],0,{1:.1})
    assert i==pytest.approx([.1,0])
    assert np.isnan(v[2])


def test_dimensions():
    assert copper(20)*10/(.2*.035)==pytest.approx(.02463,rel=.001)
    assert barrel(.2,20)==pytest.approx(.013823,rel=.001)
    assert copper(60)>copper(20)


def test_uniform_sheet_and_cutout():
    from dc import field,mesh_edges
    # Equipotential bars at left and right. Each row is a parallel series chain.
    n=20
    grid=np.arange(n*n).reshape(n,n)
    grid[:,0]=0
    grid[:,-1]=n-1
    def measure():
        a,b,*_=zip(*mesh_edges(grid))
        a,b=np.concatenate(a),np.concatenate(b)
        r=np.full(len(a),copper(20)/.035)
        return solve(a,b,r,0,{n-1:1})
    v,i,p=measure()
    assert p==pytest.approx((n-1)/n*copper(20)/.035)
    density=field(dict(offset=0,step=.05,thickness=.035),grid,i)
    assert density[:,1:-1]==pytest.approx(1/(n*.05*.035))
    grid[4:16,8:12]=-1
    assert measure()[2]>p
    grid[:,9]=-1
    with pytest.raises(ValueError,match='Disconnected'):
        measure()


def test_via_series_and_thickness():
    from dc import geometry
    stack={'rows':[{'name':'F.Cu','um':35},{'name':'core','um':1530},{'name':'B.Cu','um':35}]}
    z,t=geometry(stack,{'copper_um':{'F.Cu':70}})
    r=[copper(20)*10/.2/t['F.Cu'],copper(20)*(z['B.Cu']-z['F.Cu'])/barrel(.2,20)]
    drops,amps,loss=solve([0,1],[1,2],r,0,{2:.1})
    assert drops[2]==pytest.approx(.1*sum(r))
    assert amps==pytest.approx([.1,.1])
    with pytest.raises(ValueError):
        geometry(stack,{'copper_um':{'F.Cu':0}})
    with pytest.raises(ValueError):
        solve([0],[1],[1],0,{1:-.1})
