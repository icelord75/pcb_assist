import math
from pathlib import Path
import importlib.util

import pcbnew as k
import pytest
import grid

spec = importlib.util.spec_from_file_location('suite_runner', Path(__file__).with_name('run.py'))
suite = importlib.util.module_from_spec(spec)
spec.loader.exec_module(suite)


def test_pins(tmp_path,monkeypatch):
    monkeypatch.setattr(suite,'HERE',tmp_path)
    folder = tmp_path/'sample'
    folder.mkdir()
    pcb = folder/'a.kicad_pcb'
    pcb.write_bytes(b'')
    (tmp_path/'inputs.sha256').write_text(suite.hashlib.sha256(b'').hexdigest()+'  ./sample/a.kicad_pcb\n')
    suite.verify(tmp_path,['sample'])
    pcb.write_bytes(b'x')
    with pytest.raises(ValueError,match='checksum'):
        suite.verify(tmp_path,['sample'])
    (folder/'a.kicad_dru').touch()
    with pytest.raises(ValueError,match='input list'):
        suite.verify(tmp_path,['sample'])


@pytest.mark.parametrize('name',['/CPU IO/SD0','/Вход 1', '@hex:4142','GND'])
def test_net_round_trip(name):
    b = k.BOARD()
    b.SetCopperLayerCount(4)
    net = k.NETINFO_ITEM(b,name)
    b.Add(net)
    token = grid.net_token(name)
    assert token.split()==[token]
    grid.apply(b,[0,0],[f'{token} 100 0 0 0 10 0 0'])
    assert next(iter(b.GetTracks())).GetNetname()==name


@pytest.mark.parametrize('angle',[45,225,11,-19,89.9])
def test_outer_cover(angle):
    boxes = list(grid.angled_boxes((0,0),(1.55,.3),angle))
    a = math.radians(-angle)
    for i in range(-10,11):
        for j in range(-10,11):
            x,y = .0775*i,.015*j
            u,v = x*math.cos(a)-y*math.sin(a), x*math.sin(a)+y*math.cos(a)
            assert any(x0-1e-9<=u<=x1+1e-9 and y0-1e-9<=v<=y1+1e-9
                       for (x0,y0),(x1,y1) in boxes)
    # Adjacent U2 pad center must remain outside the 0.30 mm inflated obstacle.
    u,v = -.5*math.sin(a),.5*math.cos(a)
    assert min(math.hypot(max(0,x0-u,u-x1),max(0,y0-v,v-y1))
               for (x0,y0),(x1,y1) in boxes)>.30


def test_baseline_and_delta():
    after = dict(opens=0,errors=5,parity=0,vias=33)
    row = dict(after=after,added=0,added_parity=0,issues=[])
    assert suite.status(row)=='BASE'
    assert suite.status(dict(row,added=1))=='CHECK'
    assert suite.status(dict(row,added_parity=1))=='CHECK'
    assert suite.status(dict(row,after=dict(after,opens=1)))=='CHECK'
    assert suite.status(dict(row,after=dict(after,errors=0)))=='OK'
    assert suite.status(dict(row,failure='no audit'))=='FAILED'
    assert suite.status(dict(probe=True))=='PROBE'
    assert suite.compare(dict(row,after=dict(after,vias=32)),row)['vias']==-1
    assert suite.regression({'delta':{'vias':1}})
    assert not suite.regression({'delta':{'vias':-1,'seconds':200}})


def test_known_and_new_violations():
    after = dict(opens=0,errors=5,parity=0,vias=33,tracks_hash='same',types={'clearance':5})
    row = dict(after=after,added=5,added_parity=0,issues=[])
    assert suite.failed(row,None)
    assert not suite.failed(row,row)
    assert suite.failed(dict(row,after=dict(after,tracks_hash='different')),row)
    assert suite.failed(dict(row,after=dict(after,types={'hole_clearance':5})),row)
    assert suite.failed(dict(row,failure='missing'),row)
    assert not suite.failed(dict(row,added=0,after=dict(after,errors=0)),row)
