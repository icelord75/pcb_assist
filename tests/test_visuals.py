from visuals import category, sheet_flow, track_flow


def test_categories():
    rows={'U1':dict(role='mcu',pins={'1':['USB_DP']}),
          'U2':dict(role='amplifier'),'C1':dict(role='cap',block='U2'),
          'U3':dict(role='buck'),'R1':dict(role='resistor',block='U3'),
          'J1':dict(role='connector',pins={'1':['/USB_DM']}),
          'J2':dict(role='connector',status='mismatch',pins={'1':['USB_DP']})}
    assert [category(k,rows) for k in rows]==['digital','analog','analog','power','power','usb','other']
    assert category('unknown',rows)=='other'


def test_track_direction():
    edge=dict(kind='track',layer='F.Cu',start=[1,2],end=[2,3],amps=-1)
    assert track_flow([edge,dict(edge,kind='via'),dict(edge,amps=0)],1e-9)=={'F.Cu':[[[2,3],[1,2]]]}


def test_mesh_direction():
    import numpy as np
    from dc import mesh_edges
    idx=np.array([[0,1,2,-1],[3,-1,-1,4],[5,6,7,8]])
    meta=dict(step=.1,origin=[0,0],offset=1)
    for reverse in [True,False]:
        currents=np.full(12,-1. if reverse else 1.)
        paths=sheet_flow(meta,idx,currents,mesh_edges,reverse,1e-8)
        assert paths
        for path in paths:
            for a,b in zip(path,path[1:]):
                x,y=[int(v*10) for v in a]
                u,v=[int(q*10) for q in b]
                assert idx[y,x]>=0 and idx[v,u]>=0
                assert (u-x,v-y) in [(1,0),(0,1)]
