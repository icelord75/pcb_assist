import math
import pcbnew as k
import pytest
import board_rules as rules


def test_unsampled_diagonal():
    assert math.hypot(.15,.20)==.25
    assert 7*.05/math.sqrt(2)<.25
    assert rules.diagonal_gap(.15,.10)==.16
    for gap,width in [(.11,.1),(.2,.1),(.2,.2),(.254,.204),(.16,.1)]:
        assert rules.diagonal_gap(gap,width)==gap


def test_drill_envelope():
    assert rules.via_floor(.45,.30,.20,.30,.30)==.60
    assert rules.via_floor(.45,.20,.11,.20,.25)==.45
    assert rules.via_floor(.45,.2,.2,.2,.4)>=.6


def test_slot_and_npth():
    p=k.PAD(None)
    p.SetAttribute(k.PAD_ATTRIB_NPTH)
    p.SetDrillShape(k.PAD_DRILL_SHAPE_OBLONG)
    p.SetDrillSize(k.VECTOR2I(k.FromMM(4.572),k.FromMM(1)))
    p.SetOrientationDegrees(90)
    a,b,r=rules.drill_segment(p)
    assert a[0]==b[0] and abs(b[1]-a[1])==pytest.approx(3.572)
    assert r==.5


def test_nested_sheets_are_local_and_cycles_stop(tmp_path):
    from assist import snapshot
    src=tmp_path/'board'
    sub=src/'sub'
    sub.mkdir(parents=True)
    out=tmp_path/'copy'
    out.mkdir()
    (tmp_path/'private.kicad_sch').write_text('outside')
    (src/'main.kicad_pcb').touch()
    (src/'main.kicad_sch').write_text('(property "Sheetfile" "sub/io.kicad_sch")')
    (sub/'io.kicad_sch').write_text('(property "Sheetfile" "../main.kicad_sch")'
                                   '(property "Sheetfile" "../../private.kicad_sch")')
    snapshot(src/'main.kicad_pcb',out)
    assert (out/'sub/io.kicad_sch').exists()
    assert len(list(out.rglob('*.kicad_sch')))==2


def test_thermal_guard_rollback():
    from thermal_guard import acceptable
    def report(*places):
        return dict(violations=[dict(type='starved_thermal',severity='error',
                     items=[dict(pos={'x':x},description='pad')]) for x in places])
    assert acceptable(report(1,2),report(1))
    assert not acceptable(report(1,2),report(3))
    assert not acceptable(report(1,2),report(1,2))
    assert not acceptable(report(1,2),dict(report(1),unconnected_items=[
        dict(type='unconnected_items',severity='error',items=[])]))


def test_detour_preserves_ends():
    from thermal_guard import dogleg
    path=dogleg((0,0),(0,5000000),(100000,2000000),300000)
    assert path[0]==(0,0) and path[-1]==(0,5000000)
    assert min(p[0] for p in path)==-300000
    assert not dogleg((0,0),(500000,0),(250000,100000),300000)


def test_pad_override_preserved():
    from finish_ground import thermal_text
    pad='\t\t(pad "1" thru_hole circle\n\t\t\t(uuid "a")\n\t\t)'
    edit=thermal_text(pad,['a'],.32,0,.35)
    assert '(thermal_bridge_angle 0)' in edit and '(thermal_gap 0.35)' in edit
    assert thermal_text(edit,['a'],.26,45)==edit


@pytest.mark.parametrize('layers',[2,4])
def test_native_holes(tmp_path,layers):
    from pathlib import Path
    import subprocess
    src=Path(__file__).resolve().parents[1]/'native'
    binary=tmp_path/'route'
    subprocess.run(['g++','-std=c++17',src/('grid.cpp' if layers==4 else 'grid2.cpp'),
                    '-o',binary],check=True)
    args=[binary,tmp_path/'paths','7']
    if layers==2:
        args.extend(['100','.2','.5','.2','.2','1'])
    def run(owner,margin):
        # A slot normal to the track. The anchor is 0.25 mm from the cut edge.
        data=(f'0 10 0 10\nhole {owner} 40 115 40 130 0.5 {margin} .25\n'
              'n 1 0 SIG\np 40 100 0 A.1\np 140 100 0 B.2\n')
        return subprocess.run(args,input=data,text=True,capture_output=True).returncode
    assert run(-1,.15)==0
    assert run(-1,.3)==2
    assert run(2,.3)==2
    assert run(1,.3)==0


def test_shared_zone_is_not_a_pair():
    from finish_ground import via_sites
    b=k.BOARD()
    net=k.NETINFO_ITEM(b,'GND')
    b.Add(net)
    for multilayer in (True,False):
        z=k.ZONE(b)
        layers=k.LSET()
        layers.AddLayer(k.F_Cu)
        if multilayer:
            layers.AddLayer(k.B_Cu)
        z.SetLayerSet(layers)
        z.SetNet(net)
        b.Add(z)
    assert via_sites(b,{}, {},1)==[]


def test_thermal_angle_only_override():
    from finish_ground import thermal_text
    pad='\t\t(pad "1" smd rect\n\t\t\t(thermal_bridge_angle 0)\n\t\t\t(uuid "a")\n\t\t)'
    assert thermal_text(pad,['a'],.3)==pad
    adjusted=thermal_text(pad,['a'],.2,45,.2)
    assert adjusted.count('(thermal_bridge_angle')==1
    assert '(thermal_bridge_angle 45)' in adjusted
    assert thermal_text(adjusted,['a'],.25,0,.25)==adjusted


def test_independent_spoke_width_preserves_gap():
    from thermal_guard import parameters
    board = k.BOARD()
    board.GetDesignSettings().m_TrackMinWidth = k.FromMM(.2)
    zone = k.ZONE(board)
    zone.SetMinThickness(k.FromMM(.254))
    zone.SetThermalReliefGap(k.FromMM(.508))
    zone.SetThermalReliefSpokeWidth(k.FromMM(.508))
    pairs = [(k.PAD(None), zone)]
    cfg = {'width_mm':.204, 'gap_mm':.254}
    assert list(parameters(board,pairs,cfg,75,None).values()) == [(.254,75,.508)]
    assert not parameters(board,pairs,dict(cfg,gap_mm=.51),75,None)
    assert not parameters(board,pairs,dict(cfg,width_mm=.51),75,None)
