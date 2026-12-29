"""Real thermal connections against what KiCad reports."""
import json
import subprocess
import sys
from pathlib import Path

import pcbnew as k
import pytest

sys.path.insert(0,str(Path(__file__).parents[1]/'src'))
import spokes
import thermal_guard


def mm(*v):
    return k.VECTOR2I(*[k.FromMM(a) for a in v])


def make(path, walls=(), own=(), apart=False):
    """A GND through pad at 10,10 in a pour on F.Cu, plus tracks of SIG (apart: a net each) and of GND."""
    b = k.BOARD()
    nets = {}
    for name in ('GND','SIG',*[f'SIG{n}' for n in range(len(walls)*apart)]):
        nets[name] = k.NETINFO_ITEM(b,name)
        b.Add(nets[name])
    edge = k.PCB_SHAPE(b,k.SHAPE_T_RECT)
    edge.SetLayer(k.Edge_Cuts)
    edge.SetStart(mm(0,0))
    edge.SetEnd(mm(20,20))
    b.Add(edge)
    f = k.FOOTPRINT(b)
    f.SetReference('J1')
    f.SetPosition(mm(10,10))
    b.Add(f)
    p = k.PAD(f)
    p.SetAttribute(k.PAD_ATTRIB_PTH)
    p.SetShape(k.PAD_SHAPE_RECTANGLE)
    p.SetSize(mm(1.6,1.6))
    p.SetDrillSize(mm(.8,.8))
    p.SetLayerSet(k.PAD.PTHMask())
    p.SetNumber('1')
    p.SetThermalSpokeAngleDegrees(90)
    p.SetPosition(mm(10,10))
    p.SetNet(nets['GND'])
    f.Add(p)
    for net,rows in (('SIG',walls),('GND',own)):
        for n,(a,c) in enumerate(rows):
            t = k.PCB_TRACK(b)
            t.SetLayer(k.F_Cu)
            t.SetWidth(k.FromMM(.2))
            t.SetStart(mm(*a))
            t.SetEnd(mm(*c))
            t.SetNet(nets[f'SIG{n}' if apart and net=='SIG' else net])
            b.Add(t)
    z = k.ZONE(b)
    z.SetLayer(k.F_Cu)
    z.SetNet(nets['GND'])
    z.SetPadConnection(k.ZONE_CONNECTION_THERMAL)
    z.SetThermalReliefGap(k.FromMM(.5))
    z.SetThermalReliefSpokeWidth(k.FromMM(.5))
    z.SetLocalClearance(k.FromMM(.2))
    z.SetMinThickness(k.FromMM(.25))
    z.AddPolygon(k.VECTOR_VECTOR2I([mm(1,1),mm(19,1),mm(19,19),mm(1,19)]))
    b.Add(z)
    k.SaveBoard(str(path),b)
    return load(path)


def load(path):
    b = k.LoadBoard(str(path))
    k.ZONE_FILLER(b).Fill(b.Zones())
    return b


def pad(b):
    return next(iter(b.GetPads()))


def starved(path):
    out = path.with_suffix('.json')
    subprocess.run(['kicad-cli','pcb','drc','--refill-zones','--severity-all','--format','json','-o',out,path],
                   check=True,stdout=subprocess.DEVNULL)
    return thermal_guard.failed(json.loads(out.read_text())),json.loads(out.read_text())


# SIG pieces 1.15 mm from the centre stand in the way of straight spokes.
SIDES = [((11.15,9.8),(11.15,10.2)),((8.85,9.8),(8.85,10.2)),((9.8,11.15),(10.2,11.15)),((9.8,8.85),(10.2,8.85))]


def test_free_pad_has_four_spokes(tmp_path):
    b = make(tmp_path/'a.kicad_pcb')
    assert spokes.count(b,pad(b),k.F_Cu)==(4,4,4)
    assert spokes.count(b,pad(b),k.B_Cu) is None
    assert not spokes.cut_off(b) and spokes.required(b)==2


def test_kicad_is_silent_about_a_lost_pad(tmp_path):
    path = tmp_path/'a.kicad_pcb'
    b = make(path,SIDES[:3])
    assert spokes.count(b,pad(b),k.F_Cu)==(1,1,1)
    assert len(starved(path)[0])==1
    b = make(tmp_path/'b.kicad_pcb',SIDES)
    assert spokes.count(b,pad(b),k.F_Cu)==(0,0,0)
    assert starved(tmp_path/'b.kicad_pcb')[0]==[]
    assert not spokes.sound(b,pad(b),spokes.joins(b,pad(b))) and len(spokes.cut_off(b))==1


def test_track_inside_the_pad_is_no_spoke(tmp_path):
    path = tmp_path/'a.kicad_pcb'
    b = make(path,SIDES[:3],[((10,10),(10,9.4))])
    # The free spoke points up. The stub touches it inside the pad and satisfies KiCad.
    assert starved(path)[0]==[]
    assert spokes.count(b,pad(b),k.F_Cu)==(1,1,1)
    assert not spokes.sound(b,pad(b),spokes.joins(b,pad(b)))
    assert not spokes.leaves(pad(b),k.F_Cu,mm(10,10),mm(10,9.4),k.FromMM(.2))
    assert spokes.leaves(pad(b),k.F_Cu,mm(10,10),mm(10,8),k.FromMM(.2))


def test_real_track_is_a_connection(tmp_path):
    b = make(tmp_path/'a.kicad_pcb',SIDES[:3],[((10,10),(12,12))])
    assert spokes.count(b,pad(b),k.F_Cu)==(1,2,1)
    assert spokes.sound(b,pad(b),spokes.joins(b,pad(b)))


def test_rotation_restores_spokes_without_weakening(tmp_path):
    path = tmp_path/'a.kicad_pcb'
    b = make(path,SIDES[:3])
    rows,report = starved(path)
    wanted = spokes.marked(b,report)
    assert wanted=={spokes.uid(pad(b)):{(k.F_Cu,spokes.key(b.Zones()[0]))}}
    before = path.read_text()
    found = spokes.rotations(path,wanted,thermal_guard.override)
    assert path.read_text()==before
    (width,angle,gap), = found.values()
    assert width is gap is None and angle%90
    text = thermal_guard.override(before,found)
    assert f'(thermal_bridge_angle {angle})' in text and text.count('thermal_gap')==before.count('thermal_gap')
    path.write_text(text)
    b = load(path)
    assert spokes.relief(pad(b),b.Zones()[0],k.F_Cu)==(500000,500000)
    assert starved(path)[0]==[] and spokes.sound(b,pad(b),spokes.joins(b,pad(b)))


def change(path, edit):
    """Save the board with one more change and fill it again."""
    b = k.LoadBoard(str(path))
    edit(b)
    k.SaveBoard(str(path),b)
    return load(path)


@pytest.mark.parametrize('walls,left',[(3,1),(4,0)])
def test_connection_set_on_the_footprint(tmp_path,walls,left):
    path = tmp_path/'a.kicad_pcb'
    make(path,SIDES[:walls])
    def edit(b):
        b.Zones()[0].SetPadConnection(k.ZONE_CONNECTION_FULL)
        next(iter(b.GetFootprints())).SetLocalZoneConnection(k.ZONE_CONNECTION_THERMAL)
    b = change(path,edit)
    rows,report = starved(path)
    assert len(rows)==left and spokes.count(b,pad(b),k.F_Cu)[0]==left
    assert [{l for l,_ in v} for v in spokes.marked(b,report).values()]==[{k.F_Cu}]*left
    assert len(spokes.cut_off(b))==1-left


def test_pad_at_the_edge_of_a_pour(tmp_path):
    path = tmp_path/'a.kicad_pcb'
    make(path)
    def edit(b):
        z = b.Zones()[0]
        z.Outline().RemoveAllContours()
        z.AddPolygon(k.VECTOR_VECTOR2I([mm(10.3,1),mm(19,1),mm(19,19),mm(10.3,19)]))
    b = change(path,edit)
    rows,report = starved(path)
    assert not b.Zones()[0].Outline().Contains(pad(b).GetPosition())
    assert spokes.count(b,pad(b),k.F_Cu)[0]>=1
    for on in spokes.marked(b,report).values():
        assert {l for l,_ in on}=={k.F_Cu}


@pytest.mark.parametrize('size',[.25,.3,.35,.45])
def test_spokes_of_a_narrow_pad(tmp_path,size):
    path = tmp_path/'a.kicad_pcb'
    make(path)
    def edit(b):
        p = pad(b)
        p.SetAttribute(k.PAD_ATTRIB_SMD)
        p.SetLayerSet(k.PAD.SMDMask())
        p.SetDrillSize(mm(0,0))
        p.SetSize(mm(size,1.5))
    b = change(path,edit)
    assert starved(path)[0]==[]
    assert spokes.count(b,pad(b),k.F_Cu)==(4,4,4) and not spokes.cut_off(b)


@pytest.mark.parametrize('outer,inner',[(.5,.2),(.2,.5)])
@pytest.mark.parametrize('blocked',[0,3,4])
def test_each_zone_has_its_own_relief(tmp_path,outer,inner,blocked):
    path = tmp_path/'a.kicad_pcb'
    make(path,SIDES[:blocked])
    def edit(b):
        z = b.Zones()[0]
        n = k.ZONE(b)
        n.SetLayer(k.F_Cu)
        n.SetNet(z.GetNet())
        n.SetPadConnection(k.ZONE_CONNECTION_THERMAL)
        n.SetLocalClearance(k.FromMM(.2))
        n.SetMinThickness(k.FromMM(.15))
        n.SetAssignedPriority(1)
        n.AddPolygon(k.VECTOR_VECTOR2I([mm(7,7),mm(13,7),mm(13,13),mm(7,13)]))
        for zone,v in ((z,outer),(n,inner)):
            zone.SetThermalReliefGap(k.FromMM(v))
            zone.SetThermalReliefSpokeWidth(k.FromMM(v))
        b.Add(n)
    b = change(path,edit)
    rows,_ = starved(path)
    pocket = next(z for z in b.Zones() if z.GetAssignedPriority()==1)
    seen = spokes.around(b,pad(b),k.F_Cu,pocket)
    print(outer,inner,blocked,[spokes.around(b,pad(b),k.F_Cu,z) for z in b.Zones()],[r['description'] for r in rows])
    assert seen[0]==4-blocked
    assert len(rows)==(blocked==3)
    # The outer pour lies around the pocket and never reaches the pad. Only the pocket is judged.
    assert spokes.sound(b,pad(b),{(k.F_Cu,spokes.key(pocket))})==(blocked==0)


def test_width_is_measured_across_the_spoke(tmp_path):
    """A slanting spoke is longer along the pad edge than it is wide."""
    path = tmp_path/'a.kicad_pcb'
    make(path)
    seen = []
    for free in (.5,.3):
        def edit(b):
            z = b.Zones()[0]
            z.SetMinThickness(k.FromMM(.15))
            p = pad(b)
            p.SetSize(mm(1.6,4))
            p.SetThermalSpokeAngleDegrees(45)
            b.GetDesignSettings().m_CopperEdgeClearance = 0
        change(path,edit)
        text = path.read_text().replace('(thermal_bridge_width 0.5)',f'(thermal_bridge_width {free})')
        path.write_text(text)
        b = load(path)
        p = pad(b)
        real = spokes.relief
        spokes.relief = lambda *a:(500000,500000)
        try:
            seen.append(spokes.count(b,p,k.F_Cu)[0])
        finally:
            spokes.relief = real
    assert seen==[4,0]


def test_lost_pads_survive_import(tmp_path):
    a,b = make(tmp_path/'a.kicad_pcb',SIDES[:3]),make(tmp_path/'b.kicad_pcb',SIDES)
    assert spokes.lost(a,b)==[]
    free = make(tmp_path/'c.kicad_pcb')
    assert spokes.lost(free,a)==[['J1','1',0,'F.Cu',1]] and spokes.lost(free,b)==[['J1','1',0,'F.Cu',0]]
    assert spokes.lost(b,a)==spokes.lost(a,a)==spokes.lost(b,b)==[]


# Foreign tracks whose clearance ends the straight spokes between the middle and the edge of the gap.
SHORT = [((11.5,9.2),(11.5,10.8)),((8.5,9.2),(8.5,10.8)),((9.2,11.5),(10.8,11.5)),((9.2,8.5),(10.8,8.5))]


@pytest.mark.parametrize('stubs',[1,2,3,4])
def test_spoke_that_ends_in_the_gap(tmp_path,stubs):
    path = tmp_path/'a.kicad_pcb'
    b = make(path,SHORT[:stubs],apart=True)
    rows,_ = starved(path)
    assert spokes.count(b,pad(b),k.F_Cu)[0]==4-stubs
    assert spokes.sound(b,pad(b),spokes.joins(b,pad(b)))==(stubs<=2)
    assert bool(spokes.cut_off(b))==(stubs==4)
    print(stubs,len(rows))


def test_two_tracks_do_not_replace_the_spokes(tmp_path):
    path = tmp_path/'a.kicad_pcb'
    b = make(path,SIDES,[((10,10),(12.5,12.5)),((10,10),(7.5,7.5))],apart=True)
    assert starved(path)[0]==[]
    assert spokes.count(b,pad(b),k.F_Cu)==(0,2,0) and not spokes.sound(b,pad(b),spokes.joins(b,pad(b)))


def test_track_that_only_clips_the_gap(tmp_path):
    b = make(tmp_path/'a.kicad_pcb',SIDES[:3],[((10,10.5),(10.97,10.5))],apart=True)
    assert spokes.count(b,pad(b),k.F_Cu)==(1,1,1) and not spokes.sound(b,pad(b),spokes.joins(b,pad(b)))


def split(path, walls):
    """The pad stands across the gap between two pours of its net."""
    make(path,walls,apart=True)
    def edit(b):
        z = b.Zones()[0]
        z.Outline().RemoveAllContours()
        z.AddPolygon(k.VECTOR_VECTOR2I([mm(1,1),mm(9.35,1),mm(9.35,19),mm(1,19)]))
        n = k.ZONE(b)
        n.SetLayer(k.F_Cu)
        n.SetNet(z.GetNet())
        n.SetPadConnection(k.ZONE_CONNECTION_THERMAL)
        n.SetLocalClearance(k.FromMM(.2))
        n.SetMinThickness(k.FromMM(.25))
        n.SetThermalReliefGap(k.FromMM(.5))
        n.SetThermalReliefSpokeWidth(k.FromMM(.5))
        n.AddPolygon(k.VECTOR_VECTOR2I([mm(9.6,1),mm(19,1),mm(19,19),mm(9.6,19)]))
        b.Add(n)
    return change(path,edit)


def test_every_pour_is_judged_alone(tmp_path):
    free = split(tmp_path/'a.kicad_pcb',[])
    shut = split(tmp_path/'b.kicad_pcb',SIDES[1:2])
    whole,left = (spokes.survey(b)[spokes.uid(pad(b)),k.F_Cu] for b in (free,shut))
    assert whole.keys()==left.keys() and len(whole)==2 and all(r[0] for r in whole.values())
    assert [r[0]>0 for z,r in sorted(left.items(),key=lambda t:t[0][1])]==[False,True]
    # The other pour is fine, but the pad has left the first one.
    assert spokes.total(left)[0]>=2 and spokes.cut_off(shut) and not spokes.cut_off(free)
    before = {(spokes.uid(pad(shut)),k.F_Cu):whole}
    good = {(k.F_Cu,z) for z,r in left.items() if r[0]}
    assert spokes.sound(shut,pad(shut),good) and not spokes.sound(shut,pad(shut),good,before)
    assert not spokes.sound(shut,pad(shut),spokes.joins(shut,pad(shut)))


def test_good_pour_does_not_excuse_a_hidden_one(tmp_path):
    """A track over the last spoke to one pour silences KiCad. The other pour has enough spokes."""
    def turned(path,walls,own=()):
        split(path,walls)
        def edit(b):
            pad(b).SetThermalSpokeAngleDegrees(45)
            for a,c in own:
                t = k.PCB_TRACK(b)
                t.SetLayer(k.F_Cu)
                t.SetWidth(k.FromMM(.2))
                t.SetStart(mm(*a))
                t.SetEnd(mm(*c))
                t.SetNet(pad(b).GetNet())
                b.Add(t)
        return change(path,edit)
    free = turned(tmp_path/'a.kicad_pcb',[])
    weak = turned(tmp_path/'b.kicad_pcb',[((8.6,8.9),(8.9,8.6))])
    hidden = turned(tmp_path/'c.kicad_pcb',[((8.6,8.9),(8.9,8.6))],[((9.4,10.6),(8.6,11.4))])
    rows,report = starved(tmp_path/'b.kicad_pcb')
    assert len(rows)==1 and starved(tmp_path/'c.kicad_pcb')[0]==[]
    on, = spokes.marked(weak,report).values()
    (layer,zone), = on
    name = spokes.uid(pad(hidden)),layer
    assert spokes.survey(hidden)[name][zone][:2]==(1,1) and spokes.total(spokes.survey(hidden)[name])[1]>=2
    assert not spokes.sound(hidden,pad(hidden),on)
    kept = [{join[1:] for join in spokes.steady(spokes.survey(b),2)} for b in (free,hidden)]
    assert kept[0]-kept[1]=={(layer,zone)} and kept[1]
    assert spokes.lost(free,hidden)==[['J1','1',0,'F.Cu',1]]


def test_dead_spoke_inside_a_closed_pour(tmp_path):
    """Without a hole in the pad all spokes are one island. The ring of the pour must not cover the dead one."""
    def smd(path,walls):
        make(path,walls,apart=True)
        def edit(b):
            p,z = pad(b),b.Zones()[0]
            p.SetAttribute(k.PAD_ATTRIB_SMD)
            p.SetLayerSet(k.PAD.SMDMask())
            p.SetDrillSize(mm(0,0))
            p.SetSize(mm(1.2,1.2))
            z.SetThermalReliefSpokeWidth(k.FromMM(.3))
            for t in b.GetTracks():
                t.SetWidth(k.FromMM(.1))
        return change(path,edit)
    slit = [((11.08,10.29),(11.08,10.3)),((11.08,9.71),(11.08,9.7)),((9.8,10.95),(10.2,10.95)),((9.05,9.8),(9.05,10.2))]
    for n,(walls,left) in enumerate([([],4),(slit[2:],2),(slit,1),([*slit,((8,8),(8.9,8.9))],1)]):
        path = tmp_path/f'{n}.kicad_pcb'
        b = smd(path,walls)
        assert starved(path)[0]==[] or left<2
        assert spokes.count(b,pad(b),k.F_Cu)==(left,)*3
        assert spokes.sound(b,pad(b),spokes.joins(b,pad(b)))==(left>=2)


# A foreign track that closes a pocket of the pour on the right of the pad.
POCKET = [(.3,-1.15),(.3,-2.1),(2.1,-2.1),(2.1,2.1),(.3,2.1),(.3,1.15)]


def smooth(p):
    p.SetAttribute(k.PAD_ATTRIB_SMD)
    p.SetLayerSet(k.PAD.SMDMask())
    p.SetDrillSize(mm(0,0))


@pytest.mark.parametrize('smd',[False,True])
@pytest.mark.parametrize('exit',[False,True])
def test_spokes_into_a_closed_pocket(tmp_path,smd,exit):
    """KiCad is content with copper that leads nowhere. A via in the pocket makes it a real way out."""
    path = tmp_path/'a.kicad_pcb'
    points = [(10+x,10+y) for x,y in POCKET]
    make(path,[*SIDES[:1],*SIDES[2:],*zip(points,points[1:]),((8.6,8.9),(8.9,8.6))])
    def edit(b):
        pad(b).SetThermalSpokeAngleDegrees(45)
        if smd:
            smooth(pad(b))
        b.Zones()[0].SetThermalReliefSpokeWidth(k.FromMM(.32))
        if exit:
            v = k.PCB_VIA(b)
            v.SetPosition(mm(11.6,10))
            v.SetWidth(k.FromMM(.5))
            v.SetDrill(k.FromMM(.3))
            v.SetNet(pad(b).GetNet())
            b.Add(v)
    b = change(path,edit)
    assert starved(path)[0]==[]
    spokes_left,_,_ = spokes.count(b,pad(b),k.F_Cu)
    assert (spokes_left>=2)==exit and spokes_left>=1
    assert spokes.survey(b)[spokes.uid(pad(b)),k.F_Cu]=={spokes.key(b.Zones()[0]):spokes.count(b,pad(b),k.F_Cu)}
    assert spokes.sound(b,pad(b),spokes.joins(b,pad(b)))==exit


@pytest.mark.parametrize('kind',['via','straight','arc'])
def test_own_copper_is_no_way_out_of_a_pocket(tmp_path,kind):
    """All spokes end in a pocket. A via inside the pad or a stub into the pocket changes nothing."""
    path = tmp_path/'a.kicad_pcb'
    points = [(10+x,10+y) for x,y in POCKET]
    make(path,[*zip(points,points[1:]),((8.6,8.9),(8.9,8.6)),((8.6,11.1),(8.9,11.4))])
    def edit(b):
        smooth(pad(b))
        pad(b).SetThermalSpokeAngleDegrees(45)
        z = b.Zones()[0]
        z.SetThermalReliefSpokeWidth(k.FromMM(.32))
        if kind=='via':
            t = k.PCB_VIA(b)
            t.SetPosition(mm(10.4,10))
            t.SetWidth(k.FromMM(.5))
            t.SetDrill(k.FromMM(.3))
        else:
            t = (k.PCB_ARC if kind=='arc' else k.PCB_TRACK)(b)
            t.SetLayer(k.F_Cu)
            t.SetWidth(k.FromMM(.2))
            t.SetStart(mm(10.5,10))
            if kind=='arc':
                t.SetMid(mm(11,10.1))
            t.SetEnd(mm(11.5,10))
        t.SetNet(pad(b).GetNet())
        b.Add(t)
        # Another pad keeps the main pour, so the pocket is not the largest piece.
        f = k.FOOTPRINT(b)
        f.SetReference('J2')
        f.SetPosition(mm(4,4))
        q = k.PAD(f)
        q.SetNumber('1')
        q.SetPosition(mm(4,4))
        q.SetShape(k.PAD_SHAPE_RECTANGLE)
        q.SetSize(mm(1,1))
        smooth(q)
        q.SetNet(pad(b).GetNet())
        f.Add(q)
        b.Add(f)
    b = change(path,edit)
    p = next(p for p in b.GetPads() if p.GetParentFootprint().GetReference()=='J1')
    assert starved(path)[0]==[]
    assert spokes.count(b,p,k.F_Cu)[0]==0 and not spokes.sound(b,p,spokes.joins(b,p))


def test_pours_that_touch_are_one_copper(tmp_path):
    """A track cuts the inner pour. The part with the pad still joins the outer pour of its net."""
    path = tmp_path/'a.kicad_pcb'
    make(path,[((12,6.5),(12,13.5))])
    def edit(b):
        z = b.Zones()[0]
        n = k.ZONE(b)
        n.SetLayer(k.F_Cu)
        n.SetNet(z.GetNet())
        n.SetPadConnection(k.ZONE_CONNECTION_THERMAL)
        n.SetThermalReliefGap(k.FromMM(.5))
        n.SetThermalReliefSpokeWidth(k.FromMM(.5))
        n.SetMinThickness(k.FromMM(.25))
        n.SetLocalClearance(k.FromMM(.2))
        n.SetAssignedPriority(1)
        n.AddPolygon(k.VECTOR_VECTOR2I([mm(8,7),mm(18.5,7),mm(18.5,13),mm(8,13)]))
        b.Add(n)
    b = change(path,edit)
    inner = next(z for z in b.Zones() if z.GetAssignedPriority()==1)
    assert inner.GetFilledPolysList(k.F_Cu).OutlineCount()==2
    assert spokes.survey(b)[spokes.uid(pad(b)),k.F_Cu][spokes.key(inner)]==spokes.around(b,pad(b),k.F_Cu,inner)==(4,4,4)


@pytest.mark.parametrize('size,drill,gap,width',[(1.6,1.4,.15,.5),(1.2,.8,.15,.8),(1.6,.8,.5,.5)])
def test_narrow_ring_does_not_hide_spokes(tmp_path,size,drill,gap,width):
    path = tmp_path/'a.kicad_pcb'
    make(path)
    def edit(b):
        p,z = pad(b),b.Zones()[0]
        p.SetShape(k.PAD_SHAPE_CIRCLE)
        p.SetSize(mm(size,size))
        p.SetDrillSize(mm(drill,drill))
        z.SetThermalReliefGap(k.FromMM(gap))
        z.SetThermalReliefSpokeWidth(k.FromMM(width))
        z.SetLocalClearance(k.FromMM(.1))
    b = change(path,edit)
    assert starved(path)[0]==[] and spokes.count(b,pad(b),k.F_Cu)==(4,4,4)


def test_zones_with_one_uuid(tmp_path):
    """KiCad keeps the zero UUIDs of zones from old boards."""
    def same(path):
        text = path.read_text()
        for z in k.LoadBoard(str(path)).Zones():
            assert text.count(spokes.uid(z))==1
            text = text.replace(spokes.uid(z),'00000000-0000-0000-0000-000000000000')
        path.write_text(text)
        return load(path)
    for name,walls in (('a',[]),('b',[((8.6,8.9),(8.9,8.6)),((8.6,11.1),(8.9,11.4))])):
        path = tmp_path/f'{name}.kicad_pcb'
        split(path,walls)
        change(path,lambda b:pad(b).SetThermalSpokeAngleDegrees(45))
    free,shut = same(tmp_path/'a.kicad_pcb'),same(tmp_path/'b.kicad_pcb')
    assert len({spokes.uid(z) for z in free.Zones()})==1
    assert all(len(rows)==2 for b in (free,shut) for rows in spokes.survey(b).values())
    assert not spokes.cut_off(free) and len(spokes.cut_off(shut))==1
    assert spokes.lost(free,shut)==[['J1','1',0,'F.Cu',0]]


def test_pad_moved_out_of_an_inner_pour(tmp_path):
    def nested(path,walls,x):
        make(path,walls)
        def edit(b):
            z = b.Zones()[0]
            n = k.ZONE(b)
            n.SetLayer(k.F_Cu)
            n.SetNet(z.GetNet())
            n.SetPadConnection(k.ZONE_CONNECTION_THERMAL)
            n.SetThermalReliefGap(k.FromMM(.5))
            n.SetThermalReliefSpokeWidth(k.FromMM(.5))
            n.SetMinThickness(k.FromMM(.25))
            n.SetAssignedPriority(1)
            n.AddPolygon(k.VECTOR_VECTOR2I([mm(7,7),mm(13,7),mm(13,13),mm(7,13)]))
            b.Add(n)
            next(iter(b.GetFootprints())).SetPosition(mm(x,10))
        return change(path,edit)
    walls = [((a[0]-6,a[1]),(c[0]-6,c[1])) for a,c in SIDES]
    before = nested(tmp_path/'a.kicad_pcb',[],10)
    assert spokes.lost(before,nested(tmp_path/'b.kicad_pcb',walls,4))==[['J1','1',0,'F.Cu',0]]
    assert spokes.lost(before,nested(tmp_path/'c.kicad_pcb',[],4))==[]


@pytest.mark.parametrize('thickness,skip',[(.25,True),(.5,False)])
def test_finely_hatched_pour_is_not_measured(tmp_path,thickness,skip):
    path = tmp_path/'a.kicad_pcb'
    make(path)
    def edit(b):
        z = b.Zones()[0]
        z.SetMinThickness(k.FromMM(.15))
        z.SetFillMode(k.ZONE_FILL_MODE_HATCH_PATTERN)
        z.SetHatchThickness(k.FromMM(thickness))
        z.SetHatchGap(k.FromMM(.5))
    b = change(path,edit)
    assert spokes.hatched(b)==skip and bool(spokes.unmeasured(path))==skip
    if not skip:
        assert spokes.count(b,pad(b),k.F_Cu)[0]==4
        # The pad may ask for wider spokes than the zone.
        assert spokes.hatched(change(path,lambda b:pad(b).SetLocalThermalSpokeWidthOverride(k.FromMM(.7))))
    # A hatched pour that joins no pad does not matter.
    assert not spokes.hatched(change(path,lambda b:b.Zones()[0].SetPadConnection(k.ZONE_CONNECTION_FULL)))


def test_whole_board_equals_single_pads(tmp_path):
    """Cutting the fill down for many pads at once must not change the numbers."""
    path = tmp_path/'a.kicad_pcb'
    make(path)
    def edit(b):
        for n in range(15):
            f = k.FOOTPRINT(b)
            f.SetReference(f'P{n}')
            b.Add(f)
            p = k.PAD(f)
            p.SetAttribute(k.PAD_ATTRIB_PTH)
            p.SetShape(k.PAD_SHAPE_RECTANGLE)
            p.SetSize(mm(1.6,1.6))
            p.SetDrillSize(mm(.8,.8))
            p.SetLayerSet(k.PAD.PTHMask())
            p.SetNumber('1')
            p.SetPosition(mm(3+4*(n%4),3+4*(n//4)+.3))
            p.SetNet(b.FindNet('GND'))
            f.Add(p)
        net = b.FindNet('SIG')
        for n in range(40):
            t = k.PCB_TRACK(b)
            t.SetLayer(k.F_Cu)
            t.SetWidth(k.FromMM(.2))
            x,y = 1.8+(n*2.37)%16,1.8+(n*3.71)%16
            t.SetStart(mm(x,y))
            t.SetEnd(mm(x+.5,y+(n%3-1)*.5))
            t.SetNet(net)
            b.Add(t)
    b = change(path,edit)
    table = spokes.survey(b)
    assert len(table)==16
    assert {n:spokes.total(r) for n,r in table.items()}=={(spokes.uid(p),k.F_Cu):spokes.count(b,p,k.F_Cu) for p in b.GetPads()}
    assert len({spokes.total(r) for r in table.values()})>2


def test_rules_that_change_the_relief(tmp_path):
    from finish import audit
    folder = tmp_path/'board'
    folder.mkdir()
    path = folder/'a.kicad_pcb'
    make(path,SIDES[:3],apart=True)
    assert not spokes.custom(path)
    path.with_suffix('.kicad_dru').write_text('(version 1)\n(rule a (constraint clearance (min 0.1mm)))\n')
    assert not spokes.custom(path)
    path.with_suffix('.kicad_dru').write_text('(version 1)\n(rule a (constraint thermal_spoke_width (opt 0.5mm)))\n')
    assert spokes.custom(path)
    (folder/'refill.json').write_text(json.dumps(audit(path)))
    before = path.read_bytes()
    thermal_guard.protect(path,dict(width_mm=.2,gap_mm=.2,edge_mm=.3,via_mm=.6,drill_mm=.3))
    assert path.read_bytes()==before and not (folder/'thermal').exists()


def test_pads_with_one_uuid(tmp_path):
    """The worst of them counts, whatever their order in the file."""
    path = tmp_path/'a.kicad_pcb'
    make(path,SIDES[:3])
    def edit(b):
        f = k.FOOTPRINT(b)
        f.SetReference('J2')
        b.Add(f)
        p = k.PAD(f)
        p.SetAttribute(k.PAD_ATTRIB_PTH)
        p.SetShape(k.PAD_SHAPE_RECTANGLE)
        p.SetSize(mm(1.6,1.6))
        p.SetDrillSize(mm(.8,.8))
        p.SetLayerSet(k.PAD.PTHMask())
        p.SetNumber('1')
        p.SetPosition(mm(5,5))
        p.SetNet(b.FindNet('GND'))
        f.Add(p)
    b = change(path,edit)
    a,c = (spokes.uid(p) for p in b.GetPads())
    path.write_text(path.read_text().replace(a,c))
    b = load(path)
    assert {spokes.uid(p) for p in b.GetPads()}=={c}
    assert [spokes.total(r) for r in spokes.survey(b).values()]==[(1,1,1)]


def test_unmapped_pad_is_not_sound(tmp_path):
    b = make(tmp_path/'a.kicad_pcb')
    assert not spokes.sound(b,pad(b),set())


def test_rotation_refuses_a_closed_pad(tmp_path):
    path = tmp_path/'a.kicad_pcb'
    ring = [((8.8,8.8),(11.2,8.8)),((11.2,8.8),(11.2,11.2)),((11.2,11.2),(8.8,11.2)),((8.8,11.2),(8.8,8.8))]
    b = make(path,ring)
    assert not spokes.rotations(path,{spokes.uid(pad(b)):spokes.joins(b,pad(b))},thermal_guard.override)
    assert spokes.cut_off(load(path))


@pytest.mark.parametrize('walls,fixed',[(SIDES[:3],True),(SIDES[:2]+[((8.8,11.2),(11.2,11.2)),((11.2,8.8),(11.2,11.2)),((8.8,8.8),(8.8,11.2))],None)])
def test_guard_accepts_only_real_copper(tmp_path,walls,fixed):
    from finish import audit
    folder = tmp_path/'board'
    folder.mkdir()
    path = folder/'a.kicad_pcb'
    make(path,walls)
    (folder/'refill.json').write_text(json.dumps(audit(path)))
    cfg = dict(width_mm=.2,gap_mm=.2,edge_mm=.3,via_mm=.6,drill_mm=.3)
    thermal_guard.protect(path,cfg)
    b = load(path)
    log = json.loads((folder/'thermal/summary.json').read_text())
    if fixed:
        assert log['after']==0 and [h['stage'] for h in log['history'] if h['accepted']]==['rotate']
    # Never trade a visible error for a pad without connections.
    if log['after']<log['before']:
        assert spokes.sound(b,pad(b),spokes.joins(b,pad(b)))


@pytest.mark.parametrize('closed',[False,True])
def test_own_track_where_no_spoke_fits(tmp_path,closed):
    """A strip between two tracks takes one spoke. A short track is the second one, but not in a closed pocket."""
    from finish import audit
    folder = tmp_path/'board'
    folder.mkdir()
    path = folder/'a.kicad_pcb'
    make(path,[((4,8.8),(11.2,8.8)),((11.2,8.8),(11.2,11.2)),((11.2,11.2),(4,11.2))]+[((4,11.2),(4,8.8))]*closed)
    def edit(b):
        f = k.FOOTPRINT(b)
        f.SetReference('J2')
        b.Add(f)
        p = k.PAD(f)
        p.SetAttribute(k.PAD_ATTRIB_PTH)
        p.SetSize(mm(1.6,1.6))
        p.SetDrillSize(mm(.8,.8))
        p.SetLayerSet(k.PAD.PTHMask())
        p.SetNumber('1')
        p.SetPosition(mm(15,15))
        p.SetNet(b.FindNet('GND'))
        f.Add(p)
        t = k.PCB_TRACK(b)
        t.SetLayer(k.B_Cu)
        t.SetWidth(k.FromMM(.3))
        t.SetStart(mm(10,10))
        t.SetEnd(mm(15,15))
        t.SetNet(b.FindNet('GND'))
        b.Add(t)
    b = change(path,edit)
    one = next(p for p in b.GetPads() if p.GetParentFootprint().GetReference()=='J1')
    assert spokes.count(b,one,k.F_Cu)==((0,0,0) if closed else (1,1,1))
    (folder/'refill.json').write_text(json.dumps(audit(path)))
    thermal_guard.protect(path,dict(width_mm=.2,gap_mm=.2,edge_mm=.3,via_mm=.6,drill_mm=.3))
    log = json.loads((folder/'thermal/summary.json').read_text())
    done = [h['stage'] for h in log['history'] if h['accepted']]
    b = load(path)
    one = next(p for p in b.GetPads() if p.GetParentFootprint().GetReference()=='J1')
    if closed:  # the track would lead into the pocket only, so the error stays in the report
        assert (log['before'],log['after'],done)==(1,1,[]) and spokes.count(b,one,k.F_Cu)==(0,0,0)
        return
    assert (log['before'],log['after'],done)==(1,0,['stub']) and spokes.count(b,one,k.F_Cu)==(1,2,1)
    assert not {v['type'] for v in json.loads((folder/'refill.json').read_text())['violations'] if v['severity']=='error'}
