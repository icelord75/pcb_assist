import subprocess
from pathlib import Path

def test_escape(tmp_path):
    exe = tmp_path/'probe'
    subprocess.run(['g++','-std=c++17','-O2',Path(__file__).resolve().parents[1]/'native/grid2.cpp','-o',exe],check=True)
    # One pad inside a four-sided cage on F.Cu. No room for a via.
    def check(y, layer=0):
        data = f"""0 10 0 10
s 1 0 0 96 96 104 104 0 1 0
s 2 0 0 80 80 90 120 0 1 0
s 2 0 0 110 80 120 120 0 1 0
s 2 0 0 90 110 110 120 0 1 0
s 2 0 {layer} 90 {y-10} 110 {y} 0 1 0
n 1 0 SIG
p 100 100 0 IC3.8
p 100 40 0 R1.1
"""
        return subprocess.run([exe,'--escape','7','100','.2','.5','.2','.24','1'],
                              input=data,text=True,capture_output=True,check=True,cwd=tmp_path).stdout
    assert 'IC3.8' in check(90)
    assert not check(68)
    assert not check(90,2)


def test_probe_placement():
    import json
    import pcbnew as k
    from place import optimize, xy
    demo = Path(__file__).resolve().parents[1]/'examples'/'contours'
    cfg = json.loads((demo/'profile.json').read_text())
    cfg['escape'] = {}
    board = k.LoadBoard(str(demo/'divider.kicad_pcb'))
    fixed = xy(board.FindFootprintByReference('J1'))
    assert set(optimize(board, cfg)) == {'C1'}
    assert xy(board.FindFootprintByReference('J1')) == fixed


def test_order():
    from place import rows
    import math
    got = [v for v, _ in rows([0,0,6,6],(-1,-1,1,1),(2.3,3.7),1,90,3)]
    expected = sorted((math.hypot(i-2.3,j-3.7),i,j,90)
                      for i in range(1,6) for j in range(1,6)
                      if math.hypot(i-2.3,j-3.7)<=3)
    assert got == expected


def test_reject_unsupported():
    import pytest
    import pcbnew as k
    from place import optimize
    board = k.BOARD()
    board.SetCopperLayerCount(2)
    with pytest.raises(ValueError, match='no_vias'):
        optimize(board, {'escape':{}, 'no_vias':[['R1','1']]})
    board.SetCopperLayerCount(10)
    with pytest.raises(ValueError, match='2/4/6/8 copper'):
        optimize(board, {'escape':{}})
