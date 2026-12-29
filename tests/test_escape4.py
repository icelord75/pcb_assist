from pathlib import Path
import subprocess
import pytest

@pytest.fixture(scope='module')
def probe(tmp_path_factory):
    root=tmp_path_factory.mktemp('escape4')
    exe=root/'probe'
    subprocess.run(['g++','-std=c++17','-O3',Path(__file__).resolve().parents[1]/'native/grid.cpp','-o',exe],check=True)
    def check(net, extra='', layer=0):
        data=f"""0 10 0 10
s 1 0 0 94 94 106 106 0 1 0
{extra}
n 1 {int(net=='GND')} {net}
p 100 100 {layer} U1.1
"""
        if net!='GND':
            data+='p 100 40 2 J1.1\n'
        res=subprocess.run([exe,'--escape','7'],input=data,text=True,capture_output=True,
                           check=True,cwd=root,timeout=10)
        assert not (root/'--escape').exists()
        return res.stdout
    return check

@pytest.mark.parametrize('name',['GND','SIG'])
def test_blocked_exit(probe,name):
    cage="""s 2 0 0 80 80 90 120 0 1 0
s 2 0 0 110 80 120 120 0 1 0
s 2 0 0 90 110 110 120 0 1 0
s 2 0 0 90 80 110 90 0 1 0"""
    assert 'U1.1' in probe(name,cage)
    assert not probe(name)
    assert not probe(name,cage,3)

def test_inner_signal(probe):
    barrier='\n'.join(f's 2 0 {l} 0 60 200 70 0 1 0' for l in (0,2))
    assert not probe('SIG',barrier)
    assert 'SIG' in probe('SIG',barrier+'\ns 2 0 1 0 60 200 70 0 1 0')


def test_plane_hole(probe):
    wall="""s 2 0 0 60 60 70 140 0 1 0
s 2 0 0 130 60 140 140 0 1 0
s 2 0 0 70 60 130 70 0 1 0
s 2 0 0 70 130 130 140 0 1 0
plane 0 4 0 0 200 0 200 200 0 200"""
    assert not probe('GND', wall)
    assert 'U1.1' in probe('GND',wall+'\nplane 0 4 60 60 140 60 140 140 60 140')


def test_missing_plane():
    import pcbnew as k
    import grid, io
    board=k.BOARD()
    board.SetCopperLayerCount(4)
    with pytest.raises(ValueError,match='ground plane'):
        grid.export(board,{},io.StringIO(),pending=())


def test_ground_barrel_outside_plane(probe):
    # Plane starts to the right of a closed F.Cu cage. A plated pad
    # can reach it on another routing layer, an SMD pad cannot.
    cage="""s 2 0 0 80 80 90 120 0 1 0
s 2 0 0 110 80 120 120 0 1 0
s 2 0 0 90 110 110 120 0 1 0
s 2 0 0 90 80 110 90 0 1 0
plane 0 4 140 0 200 0 200 200 140 200"""
    assert 'U1.1' in probe('GND', cage)
    assert not probe('GND', cage, 3)


def test_ground_plane_extends_beyond_outline(probe):
    # KiCad clips an oversized zone to the board. It is not an Edge.Cuts ring.
    assert not probe('GND','plane 0 4 -100 -100 300 -100 300 300 -100 300')
