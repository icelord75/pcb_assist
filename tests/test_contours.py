"""Exercise the example's rounded corner, notch and 1.4 mm circular cutout."""
import io
import json
import math
import subprocess
from pathlib import Path

import pytest
import grid
import grid2
from assist import view
from board_outline import Outline, protected
from place import k, optimize, position
from refine import refine
from router import pour
from test_grid_field import engine

DEMO = Path(__file__).resolve().parents[1]/'examples'/'contours'


@pytest.fixture
def board():
    return k.LoadBoard(str(DEMO/'divider.kicad_pcb'))


def profile():
    return json.loads((DEMO/'profile.json').read_text())


def test_material(board):
    o = Outline(board).require()
    assert len(o.rings) == 2 and o.error > 0
    assert not o.fits((119,50.1,119.8,50.5),0)
    assert not o.fits((110,52,115,56),0)
    assert not o.fits((111,62.5,113,63),0)
    assert o.fits((111,60,113,61.9),0)
    assert not o.fits((111,60,113,61.9),.2)
    pour(board, dict(layer='B.Cu', net='/RET', margin=.15, gap=.2, min_width=.2))
    z = list(board.Zones())[-1]
    assert z.Outline().HoleCount(0)==1
    assert not z.Outline().Contains(k.VECTOR2I(112500000,54000000))


def test_open_arc(board):
    arc = next(t for t in board.GetDrawings() if t.GetShape()==k.SHAPE_T_ARC)
    board.Delete(arc)
    with pytest.raises(ValueError):
        Outline(board).require()


def test_placed(board):
    cfg = profile()
    start = view(board,cfg)
    assert start['preplaced']==['J1','R1','R2']
    assert set(optimize(board,cfg)) == {'C1'}
    after = view(board,cfg)
    for name in start['preplaced']:
        assert after['parts'][name] == start['parts'][name]
    cfg['groups'] = [['R1','R2']]
    assert not optimize(board,cfg)
    assert not refine(board,cfg)
    assert after['parts'] == view(board,cfg)['parts']


def test_edge_and_lock(board):
    c = board.FindFootprintByReference('C1')
    o = Outline(board)
    c.SetLocked(True)
    assert not optimize(board,profile())
    c.SetLocked(False)
    assert 'C1' in protected(board,{'fixed':{'C1':{}}},o)
    position(c,120.2,60,0)
    assert o.preplaced(c)
    assert not optimize(board,profile())


def test_detour(engine,board,tmp_path):
    optimize(board,profile())
    data = io.StringIO()
    if engine.name == 'grid':
        board.SetCopperLayerCount(4)
        net = k.NETINFO_ITEM(board,'GND')
        board.Add(net)
        zone = k.ZONE(board)
        zone.SetLayer(k.In1_Cu)
        zone.SetNet(net)
        board.Add(zone)
        cfg = {key:[] for key in 'power digital sensitive pair mounts partial connected start'.split()}
        grid.export(board,cfg,data)
        edge,via = .25,.225
    else:
        grid2.export(board,grid2.settings({}),data)
        edge,via = .50,.30
    paths = tmp_path/'paths'
    args = [engine,paths,"7"]
    if engine.name == "grid2":
        args.extend(["200",".2",".6",".3",".5","100"])
    result = subprocess.run(args,input=data.getvalue(),capture_output=True,text=True,timeout=30)
    assert result.returncode==0, result.stderr
    rows = paths.read_text().splitlines()
    assert any(row.startswith('/MID ') for row in rows)
    for row in rows:
        _,width,*points = row.split()
        it = iter(map(int,points))
        prev = None
        for x,y,z in zip(it,it,it):
            # Relative to the actual circle centre, in mm.
            x,y = x*.05-12.5,y*.05-4
            if z==3:
                assert math.hypot(x,y) >= .7+edge+via
            if prev:
                a,b = prev
                dx,dy = x-a,y-b
                if dx or dy:
                    u = min(1,max(0,-(a*dx+b*dy)/(dx*dx+dy*dy)))
                    assert math.hypot(a+u*dx,b+u*dy) >= .7+edge+float(width)/2000
            prev = x,y


def test_multiple_cutouts(board):
    for x in (106,110):
        circle = k.PCB_SHAPE(board)
        circle.SetShape(k.SHAPE_T_CIRCLE)
        circle.SetLayer(k.Edge_Cuts)
        circle.SetCenter(k.VECTOR2I(k.FromMM(x),58000000))
        circle.SetEnd(k.VECTOR2I(k.FromMM(x+1),58000000))
        board.Add(circle)
    outline = Outline(board)
    assert len(outline.rings)==4
    for x in (106,110):
        assert not outline.fits((x-.2,57.8,x+.2,58.2),0)
