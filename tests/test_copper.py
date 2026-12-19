from copper import segment_gap, audit
from test_assist import sample
from place import k, pad


def test_segments():
    a = ((0, 0), (2, 0), .05)
    assert segment_gap(a, ((1, -1), (1, 2), .05)) < 0
    assert abs(segment_gap(a, ((1, .5), (1, .5), .225)) - .225) < 1e-8
    assert abs(segment_gap(a, ((0, .5), (1, .5), .05)) - .4) < 1e-8


def test_drill_edge():
    board, cfg = sample()
    cfg['no_smd_drill'] = True
    p = pad(board.FindFootprintByReference('R1'), 1)
    t = k.PCB_VIA(board)
    t.SetWidth(450000)
    t.SetDrill(200000)
    board.Add(t)
    t.SetPosition(p.GetPosition())
    assert len(audit(board, cfg)['drills']) == 1
    t.SetPosition(k.VECTOR2I(p.GetBoundingBox().GetRight()+50000, p.GetPosition().y))
    assert len(audit(board, cfg)['drills']) == 1
    t.SetPosition(k.VECTOR2I(0, 0))
    assert not audit(board, cfg)['drills']


def test_via_in_middle_of_track():
    from paths import path_between
    board, _ = sample()
    a, b = [pad(board.FindFootprintByReference(n), 1) for n in ('R1', 'R2')]
    layers = k.LSET()
    layers.AddLayer(k.B_Cu)
    b.SetLayerSet(layers)
    x = (a.GetPosition().x+b.GetPosition().x)//2
    middle = k.VECTOR2I(x, a.GetPosition().y)
    for start, end, layer in [(a.GetPosition(), k.VECTOR2I(x+500000,middle.y), k.F_Cu),
                              (middle, b.GetPosition(), k.B_Cu)]:
        t = k.PCB_TRACK(board)
        t.SetNet(a.GetNet())
        t.SetLayer(layer)
        t.SetStart(start)
        t.SetEnd(end)
        board.Add(t)
    via = k.PCB_VIA(board)
    via.SetNet(a.GetNet())
    via.SetPosition(middle)
    board.Add(via)
    assert path_between(board,a,b) == [7,1]


def test_separation_and_rule_generation():
    from copper import kicad_rules
    b, _ = sample()
    cfg = {'separation': [{'a':['Signal'], 'b':['Other'], 'mm':.25}]}
    other = k.NETINFO_ITEM(b, 'Other')
    b.Add(other)
    for net, y in [(b.FindNet('Signal'), 0), (other, 300000)]:
        t = k.PCB_TRACK(b)
        t.SetNet(net)
        t.SetLayer(k.F_Cu)
        t.SetWidth(100000)
        t.SetStart(k.VECTOR2I(0, y))
        t.SetEnd(k.VECTOR2I(1000000, y))
        b.Add(t)
    result = audit(b, cfg)
    assert result['gaps'][0]['mm'] == .2
    assert result['errors']
    assert '(min 0.25mm)' in kicad_rules(cfg)
    cfg['separation'][0]['mm'] = .2
    assert not audit(b, cfg)['errors']


def test_smd_guards(tmp_path):
    from router import protect_smd
    from assist import snapshot
    from test_assist import DEMO
    board = k.LoadBoard(str(snapshot(DEMO / 'divider.kicad_pcb', tmp_path)))
    protect_smd(board)
    dsn = tmp_path / 'guard.dsn'
    assert k.ExportSpecctraDSN(board, str(dsn))
    assert dsn.read_text().count('(via_keepout ') >= 6


def test_plane_escape_avoids_circular_testpoint(tmp_path):
    """The GND via must escape the round SMD even when the net matches."""
    from pathlib import Path
    import shutil
    import subprocess
    import pytest
    if not shutil.which('g++'):
        pytest.skip('g++ is only needed for the experimental grid router')
    binary = tmp_path/'grid'
    subprocess.run(['g++','-std=c++17',Path(__file__).resolve().parents[1]/'native/grid.cpp',
                    '-o',binary],check=True)
    job = ('0 10 0 10\ns 1 1 0 100 100 100 100 0.5 0 0\n'
           'n 1 1 GND\np 100 100 0 TP1.1\n')
    result = tmp_path/'paths'
    subprocess.run([binary,result,'61'],input=job,text=True,check=True,timeout=15)
    tokens = result.read_text().split()
    x,y,z = map(int,tokens[2:5])
    assert z==3 and ((x-100)**2+(y-100)**2)**.5 * .05 >= .685
