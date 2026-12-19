import pytest
pytest.importorskip('PyQt6')
from gui import paths_frame


def test_live_snapshots():
    text='D 150 20 40 0 40 40 0\n'
    frame=paths_frame(text+'!live frame 3 1 -1 D\n',[-1,2])
    assert frame.pop('live')==dict(step=3,routed=1,total=-1,net='D',hits=[])
    assert frame==paths_frame(text,[-1,2])
    hits=''.join(f'!live hit 20 40 {i}\n' for i in range(4))
    data=paths_frame(text+'!live frame 3 12 4 \n'+hits,[-1,2])
    assert data['live']['hits']==[(0,4,z) for z in ('F.Cu','In2.Cu','B.Cu','via')]
    assert data['live']['total']==4
    assert data['length']==1
    assert paths_frame('!live 100 0 0 0 1 0 0',[0,0])['traces'][0][0]=='!live'
    with pytest.raises(ValueError):
        paths_frame(hits,[0,0])
