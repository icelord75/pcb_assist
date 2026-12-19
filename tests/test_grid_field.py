"""Grid extents, coordinate round trips and resource checks for both routers."""
import io
from pathlib import Path
import re
import shutil
import subprocess

import pytest

import grid
import grid2
from place import k

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module', params=['grid', 'grid2'])
def engine(request, tmp_path_factory):
    if not shutil.which('g++'):
        pytest.skip('needs g++')
    binary = tmp_path_factory.mktemp('field')/request.param
    subprocess.run(['g++', '-std=c++17', '-O2', ROOT/'native'/(request.param+'.cpp'),
                    '-o', binary], check=True)
    return binary


def run(engine, dest, data):
    args = [engine, dest, '7']
    if engine.name == 'grid2':
        args.extend(['100', '.2', '.5', '.2', '.2', '10'])
    return subprocess.run(args, input=data, capture_output=True, text=True, timeout=30)


@pytest.mark.parametrize('width,height', [(310, 8), (8, 310)])
def test_long_route_and_remote_origin(engine, tmp_path, width, height):
    sizes = set()
    for left, top in [(0, 0), (-1050, 1080), (800, -710)]:
        right, bottom = left+width, top+height
        start = ((left+1)*20, (top+1)*20)
        end = ((right-1)*20, (bottom-1)*20)
        data = f'{left} {right} {top} {bottom}\n'
        for x,y in (start,end):
            data += f's 1 0 0 {x-4} {y-4} {x+4} {y+4} 0 1 0\n'
        data += f'n 1 0 CLK\np {start[0]} {start[1]} 0 A\np {end[0]} {end[1]} 0 B\n'
        dest = tmp_path/str(left)
        result = run(engine, dest, data)
        assert result.returncode == 0, result.stderr
        sizes.add(re.search(r'grid (\d+) x (\d+)', result.stderr).groups())
        pts = list(map(int, dest.read_text().split()[2:]))
        assert {tuple(pts[:2]),tuple(pts[-3:-1])} == {start,end}
        assert all(left*20 < i < right*20 for i in pts[::3])
        assert all(top*20 < i < bottom*20 for i in pts[1::3])
    assert len(sizes) == 1
    x,y = map(int, sizes.pop())
    assert (x > y) == (width > height)


def test_unsafe_bounds(engine, tmp_path):
    for data in ['0 0 0 1', '0 2000 0 2000']:
        result = run(engine, tmp_path/'bad', data+'\n')
        assert result.returncode == 3 and 'Grid:' in result.stderr
        assert not (tmp_path/'bad').exists()


@pytest.mark.parametrize('layers', [2,4])
def test_auto_origin_from_edges(tmp_path, layers):
    path = tmp_path/'wide.kicad_pcb'
    shutil.copy2(ROOT/'examples/divider/divider.kicad_pcb',path)
    board = k.LoadBoard(str(path))
    for obj in [*board.GetDrawings(), *board.GetFootprints()]:
        obj.Move(k.VECTOR2I(-153123000, -78789000))
    for edge in board.GetDrawings():
        for get, put in [(edge.GetStart,edge.SetStart),(edge.GetEnd,edge.SetEnd)]:
            q = get()
            if q.x > -40000000:
                put(k.VECTOR2I(q.x+125000000,q.y))
    data = io.StringIO()
    if layers == 4:
        board.SetCopperLayerCount(4)
        zone = k.ZONE(board)
        zone.SetLayer(k.In1_Cu)
        net = k.NETINFO_ITEM(board, 'GND')
        board.Add(net)
        zone.SetNet(net)
        board.Add(zone)
        cfg = {key:[] for key in 'power digital sensitive pair mounts partial connected start'.split()}
        grid.export(board,cfg,data)
    else:
        cfg = grid2.settings({})
        grid2.export(board,cfg,data)
    assert cfg['origin'] == [-53.15,-28.8]
    assert list(map(float,data.getvalue().splitlines()[0].split())) == [.027,145.027,.011,14.011]


def test_memory_preflight(engine, tmp_path):
    # Limit only the child process. The input would need > 400 MiB in arrays.
    import resource
    cap = 128 * 1024**2
    args = [engine, tmp_path/'paths', '7']
    if engine.name == 'grid2':
        args.extend(['100', '.2', '.5', '.2', '.2', '10'])
    result = subprocess.run(args, input='0 100 0 100\n', capture_output=True,
                            text=True, timeout=10,
                            preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_AS, (cap,cap)))
    assert result.returncode == 3
    assert 'Not enough available memory' in result.stderr
    assert not (tmp_path/'paths').exists()
