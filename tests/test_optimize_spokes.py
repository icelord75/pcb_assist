"""optimize.py must not straighten a track across the last thermal spokes. KiCad does not report such a pad."""
from collections import defaultdict
import json
import math
import re
from pathlib import Path
import subprocess
import sys

import pcbnew as k
import pytest

import optimize
from freeze import capture
import spoke_guard
import spokes
from test_spokes import SIDES, load, make, mm, pad, starved

SCRIPT = Path(optimize.__file__)
# Two tracks go round the left and the right spoke, the shortest way is across them. FREE is far from the pad.
RIGHT = [(11.5,3),(11.5,6),(14,8.5),(14,11.5),(11.5,14),(11.5,17)]
LEFT = [(20-x,y) for x,y in RIGHT]
FREE = [(2.5,3),(2.5,6),(4,7.5),(4,9),(2.5,10.5),(2.5,17)]


def lines(*paths):
    return [seg for path in paths for seg in zip(path,path[1:])]


def track(b, net, a, c, layer=k.F_Cu):
    t = k.PCB_TRACK(b)
    t.SetLayer(layer)
    t.SetWidth(k.FromMM(.2))
    t.SetStart(mm(*a))
    t.SetEnd(mm(*c))
    t.SetNet(net)
    b.Add(t)


def board(path, stubs=SIDES[2:], ways=dict(RIGHT=RIGHT,LEFT=LEFT,FREE=FREE), wall=(), solid=False):
    """The pad of test_spokes.py. Stubs have cut two of its four spokes, every way is a net of its own.

    The pad also reaches the pour through B.Cu and a via, so nothing is open without the spokes.
    """
    b = make(path,stubs,apart=True)
    gnd = pad(b).GetNet()
    via = k.PCB_VIA(b)
    via.SetPosition(mm(17,10))
    via.SetWidth(k.FromMM(.8))
    via.SetDrill(k.FromMM(.4))
    via.SetNet(gnd)
    b.Add(via)
    track(b,gnd,(10,10),(17,10),k.B_Cu)
    if solid:
        b.Zones()[0].SetPadConnection(k.ZONE_CONNECTION_FULL)
    for name,way in {'WALL':wall,**ways}.items():
        net = k.NETINFO_ITEM(b,name)
        b.Add(net)
        for a,c in lines(way):
            track(b,net,a,c)
        if name=='WALL':
            for t in b.GetTracks():
                t.SetLocked(True)
    k.ZONE_FILLER(b).Fill(b.Zones())
    k.SaveBoard(str(path),b)
    return load(path)


def run(folder, pcb, *options, **profile):
    for name,data in (('profile',profile),('protected',capture(k.LoadBoard(str(pcb)),[])),('grid2',{})):
        (folder/f'{name}.json').write_text(json.dumps(data))
    done = subprocess.run([sys.executable,'-B',SCRIPT,pcb,folder/'out','--profile',folder/'profile.json',
                           '--frozen',folder/'protected.json','--grid2',folder/'grid2.json',*options],capture_output=True,text=True)
    assert done.returncode in (0,2),done.stdout+done.stderr
    return folder/'out/report'/pcb.name,done.stdout


def length(b, net):
    return sum(t.GetLength() for t in b.GetTracks() if t.GetNetname()==net)/1e6


def whole(way):
    return sum(math.dist(*seg) for seg in lines(way))


def test_last_spokes_stay_and_the_rest_is_straightened(tmp_path):
    pcb = tmp_path/'a.kicad_pcb'
    before = board(pcb)
    assert spokes.count(before,pad(before),k.F_Cu)==(2,2,2)
    final,_ = run(tmp_path,pcb)
    after = load(final)
    assert starved(final)[0]==[]  # KiCad has nothing to say in either case
    assert not spokes.lost(before,after) and not spokes.cut_off(after)
    assert length(after,'FREE')==pytest.approx(14)
    assert length(after,'RIGHT')<=whole(RIGHT)+1e-6 and length(after,'LEFT')<=whole(LEFT)+1e-6


def test_track_that_closes_the_pocket_behind_the_spokes(tmp_path):
    """The short way of GATE touches no spoke, but the pour around the pad then leads nowhere.

    KiCad reports this one, and the whole mode used to be given up for it.
    """
    pcb = tmp_path/'a.kicad_pcb'
    gate = [(13,3),(13,5.5),(15,7.5),(15,12.5),(13,14.5),(13,17)]
    before = board(pcb,(),dict(GATE=gate,FREE=FREE),wall=[(12.5,7),(7,7),(7,13),(12.5,13)])
    assert spokes.count(before,pad(before),k.F_Cu)==(4,4,4)
    final,log = run(tmp_path,pcb)
    after = load(final)
    assert starved(final)[0]==[] and not spokes.lost(before,after)
    assert length(after,'GATE')>14.1 and length(after,'FREE')==pytest.approx(14)
    assert 'rejected: thermal spokes' not in log  # only GATE is left alone, not the whole mode


@pytest.mark.parametrize('why',['solid','rules'])
def test_nothing_to_guard_changes_nothing(tmp_path,why):
    pcb = tmp_path/'a.kicad_pcb'
    b = board(pcb,solid=why=='solid')
    if why=='rules':
        pcb.with_suffix('.kicad_dru').write_text(
            '(version 1)\n(rule relief (constraint thermal_relief_gap (min 0.5mm)))\n')
    guard = spoke_guard.Guard(pcb,b)
    assert guard.rays==[] and guard.worse(b)==[]
    after = load(run(tmp_path,pcb)[0])
    assert [length(after,n) for n in ('RIGHT','LEFT','FREE')]==pytest.approx([14]*3)


def test_wider_track_keeps_the_spoke(tmp_path):
    pcb = tmp_path/'a.kicad_pcb'
    ways = dict(NEAR=[(12,6),(12,14)],FAR=[(3,3),(3,17)])
    board(pcb,SIDES[1:],ways)
    found = {}
    for guarded in (True,False):
        b = load(pcb)
        guard = spoke_guard.Guard(pcb,b)
        optimize.process(b,{},set(),dict(NEAR=1.4,FAR=1.4),'width',grid=dict(gap_mm=.2,edge_mm=.5),
                         rays=guard.rays if guarded else ())
        k.ZONE_FILLER(b).Fill(b.Zones())
        found[guarded] = bool(guard.worse(b)),*(t.GetWidth()/1e6 for t in b.GetTracks() if t.GetNetname() in ways)
    assert found[False]==(True,1.4,1.4)
    assert found[True][0] is False and .2<=found[True][1]<1.4 and found[True][2]==1.4


def test_what_the_next_try_leaves_alone(tmp_path):
    """First the pad whose own track has moved, then the nets beside it, then nothing is left."""
    pcb = tmp_path/'a.kicad_pcb'
    board(pcb)
    b = load(pcb)
    track(b,pad(b).GetNet(),(10,10),(12,12))
    track(b,b.FindNet('RIGHT'),(11.5,6),(11.5,14))
    skip,obstacles,protected = set(),{},set()
    hurt = [(pad(b),k.F_Cu)]
    assert optimize.avoid(b,pcb,hurt,skip,obstacles,protected)
    assert not skip and set(obstacles)=={(spokes.uid(pad(b)),k.F_Cu)} and protected
    assert optimize.avoid(b,pcb,hurt,skip,obstacles,protected) and skip=={'RIGHT'}
    assert not optimize.avoid(b,pcb,hurt,skip,obstacles,protected)


def test_neighbours_widen_away_from_the_spared_pad(tmp_path):
    pcb = tmp_path/'a.kicad_pcb'
    board(pcb,SIDES[1:],dict(NEAR=[(12,2),(12,18)]))
    b = load(pcb)
    obstacles = {}
    assert optimize.spare(b,[(pad(b),k.F_Cu)],obstacles) and not optimize.spare(b,[(pad(b),k.F_Cu)],obstacles)
    optimize.process(b,{},set(),dict(NEAR=1),'necks',obstacles,dict(gap_mm=.2,edge_mm=.5))
    found = {(t.GetWidth()/1e6,abs((t.GetStart().y+t.GetEnd().y)/2e6-10)<2) for t in b.GetTracks() if t.GetNetname()=='NEAR'}
    assert {near for width,near in found if width==1}=={False} and any(near and width<1 for width,near in found)


WALL = [(12.5,7),(7,7),(7,13),(12.5,13)]
GATE = [(12.7,3.5),(13.7,4),(13.7,16),(12.7,16.5)]  # KiCad reports the loose ends, and what it reports is left alone


NEAR = [(8.4,11.6),(8,11.2),(8,8.8),(8.4,8.4)]  # beside the pad, room for 0.4 mm
FAR = [(3.5,3),(2.5,4),(2.5,16),(3.5,17)]


def narrow(b, net, wide):
    """(length at full width, [(y, y) of the narrow parts]) of GATE between its ends in mm"""
    tracks = [t for t in b.GetTracks() if t.GetNetname()==net and t.GetStart().x==t.GetEnd().x]
    return (sum(t.GetLength() for t in tracks if t.GetWidth()==k.FromMM(wide))/1e6,
            [tuple(sorted((t.GetStart().y/1e6,t.GetEnd().y/1e6))) for t in tracks if t.GetWidth()<k.FromMM(wide)])


def widen(folder, power, net='GATE', **kw):
    """(length at full width, narrow parts, log) of the net after a run in which no spoke was lost"""
    pcb = folder/'a.kicad_pcb'
    before = load(pcb)
    assert spokes.count(before,pad(before),k.F_Cu)==(4,4,4)
    final,log = run(folder,pcb,'--class-widths',power_widths=power)
    after = load(final)
    assert starved(final)[0]==[] and not spokes.lost(before,after) and not spokes.cut_off(after)
    return *narrow(after,net,power[net]),log


def ends_only(full, thin):
    """Wide but for two short places at the ends of WALL"""
    return 9<full<12 and len(thin)==2 and all(6<a<b<8 or 12<a<b<14 for a,b in thin)


def test_only_the_place_that_closes_the_pour_stays_narrow(tmp_path):
    """The pour around the pad leads out between the ends of WALL and GATE. A wide GATE closes both ways, far from the pad."""
    board(tmp_path/'a.kicad_pcb',(),dict(GATE=GATE),wall=WALL)
    full,thin,log = widen(tmp_path,dict(GATE=1))
    assert ends_only(full,thin),(full,thin)
    assert 'keeps its width' not in log


def test_zones_with_one_uuid(tmp_path):
    """Old boards have them, also on different layers."""
    pcb = tmp_path/'a.kicad_pcb'
    b = board(pcb,(),dict(GATE=GATE),wall=WALL)
    zone = b.Zones()[0]
    back = zone.Duplicate(False).Cast()
    back.SetLayer(k.B_Cu)
    b.Add(back)
    k.ZONE_FILLER(b).Fill(b.Zones())
    k.SaveBoard(str(pcb),b)
    text = pcb.read_text()
    for z in load(pcb).Zones():
        text = text.replace(z.m_Uuid.AsString(),'00000000-0000-0000-0000-000000000000')
    pcb.write_text(text)
    assert len({spokes.uid(z) for z in load(pcb).Zones()})==1 and len(load(pcb).Zones())==2
    full,thin,_ = widen(tmp_path,dict(GATE=1))
    assert ends_only(full,thin),(full,thin)


def test_a_zone_with_a_new_uuid_at_every_load(tmp_path):
    pcb = tmp_path/'a.kicad_pcb'
    board(pcb,(),dict(GATE=GATE),wall=WALL)
    pcb.write_text(re.sub(r'\(uuid "?'+load(pcb).Zones()[0].m_Uuid.AsString()+r'"?\)','',pcb.read_text()))
    assert spokes.uid(load(pcb).Zones()[0])!=spokes.uid(load(pcb).Zones()[0])
    full,thin,_ = widen(tmp_path,dict(GATE=1))
    assert ends_only(full,thin),(full,thin)


def test_the_net_class_keeps_the_pour_away(tmp_path):
    """The zone asks for no clearance of its own, the net class for 0.4 mm."""
    pcb = tmp_path/'a.kicad_pcb'
    b = board(tmp_path/'plain.kicad_pcb',(),dict(GATE=[(x+.1,y) for x,y in GATE]),wall=WALL)
    b.Zones()[0].SetLocalClearance(0)
    k.SaveBoard(str(pcb),b)
    default = dict(name='Default',clearance=.4,track_width=.2,via_diameter=.8,via_drill=.4)
    pcb.with_suffix('.kicad_pro').write_text(json.dumps(dict(net_settings=dict(classes=[default]))))
    fill = 'import sys,pcbnew as k;b=k.LoadBoard(sys.argv[1]);k.ZONE_FILLER(b).Fill(b.Zones());k.SaveBoard(sys.argv[1],b)'
    subprocess.run([sys.executable,'-c',fill,pcb],check=True)  # only a new process reads the project
    full,thin,_ = widen(tmp_path,dict(GATE=.35))
    assert ends_only(full,thin),(full,thin)
    found = json.loads((tmp_path/'out/report/base/drc.json').read_text())['violations']
    assert 'clearance' not in {v['type'] for v in found}


def test_the_pour_has_lost_a_whole_piece(tmp_path):
    """Between OUTER and WALL the pour reaches nothing after GATE is wide, so KiCad removes that piece."""
    outer = [(12.5,5),(5,5),(5,15),(12.5,15)]
    board(tmp_path/'a.kicad_pcb',(),dict(GATE=GATE,OUTER=outer),wall=WALL)
    full,thin,_ = widen(tmp_path,dict(GATE=1))
    assert full>7 and len(thin)==4,(full,thin)


def test_a_net_beside_the_pad_widens_when_the_way_is_closed_elsewhere(tmp_path):
    board(tmp_path/'a.kicad_pcb',(),dict(GATE=GATE,NEAR=NEAR),wall=WALL)
    full,thin,_ = widen(tmp_path,dict(GATE=1,NEAR=.4),'NEAR')
    assert (full,thin)==(pytest.approx(2.4),[])


def test_the_way_is_closed_in_two_places(tmp_path):
    """GATE closes the inner ring, OUT the outer one. NEAR closes nothing."""
    ways = dict(RIM=[(14.9,2.6),(5,2.6),(5,17.4),(14.9,17.4)],OUT=[(14.8,1.6),(15.8,2),(15.8,18),(14.8,18.4)],GATE=GATE,NEAR=NEAR)
    board(tmp_path/'a.kicad_pcb',(),ways,wall=WALL)
    full,thin,log = widen(tmp_path,dict(GATE=1,OUT=.8,NEAR=.4),'NEAR')
    assert (full,thin)==(pytest.approx(2.4),[]) and 'keeps its width' not in log,log


def test_a_net_that_a_rule_keeps_narrow_is_not_put_down_to_the_pad(tmp_path):
    pcb = tmp_path/'a.kicad_pcb'
    board(pcb,(),dict(GATE=GATE,NEAR=NEAR),wall=WALL)
    pcb.with_suffix('.kicad_dru').write_text(
        "(version 1)\n(rule thin (condition \"A.NetName=='NEAR'\") (constraint track_width (max 0.2mm)))\n")
    full,_,log = widen(tmp_path,dict(GATE=1,NEAR=.4),'NEAR')
    assert full==0 and "rejected 1 ['NEAR'] track_width" in log and 'keeps its width' not in log,log


def test_a_net_that_the_room_for_the_pad_stops_is_named(tmp_path):
    pcb = tmp_path/'a.kicad_pcb'
    b = board(pcb,(),dict(SIDE=[(12.7,13.3),(12.05,12.45),(12.45,12.05),(13.3,12.7)]))
    rooms = {}
    assert optimize.spare(b,[(pad(b),k.F_Cu)],rooms)
    found = lambda **power: optimize.crowded_out(b,{room:['J1.1'] for room in rooms.values()},power)
    assert found(SIDE=.5)=={'SIDE':{'J1.1'}}
    assert not found(SIDE=.2) and not found(OTHER=1)
    for t in b.GetTracks():
        if t.GetNetname()=='SIDE':
            t.SetLayer(k.B_Cu)
    assert not found(SIDE=.5)


def test_each_net_names_its_own_pad(tmp_path):
    """The board twice, side by side: GATE has nothing to do with J2."""
    pcb = tmp_path/'a.kicad_pcb'
    b = board(pcb,(),dict(GATE=GATE),wall=WALL)
    ground = [t for t in b.GetTracks() if t.GetNetname()=='GND']
    copies = [i.Duplicate() for i in (*b.GetDrawings(),*ground)]+[i.Duplicate(False) for i in (b.Zones()[0],pad(b).GetParentFootprint())]
    for item in copies:
        item = item.Cast()
        item.Move(mm(25,0))
        if item.GetClass()=='FOOTPRINT':
            item.SetReference('J2')
        b.Add(item)
    for name,way in dict(GATE2=GATE,WALL2=WALL).items():
        net = k.NETINFO_ITEM(b,name)
        b.Add(net)
        for a,c in lines([(x+25,y) for x,y in way]):
            track(b,net,a,c)
    k.ZONE_FILLER(b).Fill(b.Zones())
    k.SaveBoard(str(pcb),b)
    before,b = load(pcb),load(pcb)
    for t in b.GetTracks():
        if t.GetNetname().startswith('GATE'):
            t.SetWidth(k.FromMM(1))
    k.ZONE_FILLER(b).Fill(b.Zones())
    hurt,why = spoke_guard.Guard(pcb,before).worse(b),defaultdict(set)
    assert len(hurt)==2 and optimize.closers(load(pcb),b,hurt,set(),why=why)
    assert why=={'GATE':{'J1.1'},'GATE2':{'J2.1'}}


def test_a_net_that_cannot_widen_in_part_is_named(tmp_path):
    """The rule allows no two narrow pieces instead of one, so nothing of GATE gets wider."""
    pcb = tmp_path/'a.kicad_pcb'
    board(pcb,(),dict(GATE=GATE),wall=WALL)
    pcb.with_suffix('.kicad_dru').write_text('(version 1)\n(rule wide (constraint track_width (min 0.3mm)))\n')
    full,_,log = widen(tmp_path,dict(GATE=1))
    assert full==0 and 'GATE keeps its width, else the pour would lose J1.1' in log,log


def test_which_parts_close_the_pour(tmp_path):
    pcb = tmp_path/'a.kicad_pcb'
    before = board(pcb,(),dict(GATE=GATE,FREE=[(17.5,2),(17.5,18)]),wall=WALL)
    b = load(pcb)
    for t in b.GetTracks():
        if t.GetNetname() in ('GATE','FREE'):
            t.SetWidth(k.FromMM(1))
    k.ZONE_FILLER(b).Fill(b.Zones())
    hurt = spoke_guard.Guard(pcb,before).worse(b)
    assert [l for _,l in hurt]==[k.F_Cu]
    ahead = load(pcb)
    first = optimize.closers(ahead,b,hurt,set())
    places = {(net,abs(y/1e6-10)) for net,_,*ends in first for _,y in ends}
    assert {net for net,_ in places}=={'GATE'} and all(1.5<=away<5 for _,away in places)     # the two ends of WALL, not all of GATE
    second = optimize.closers(ahead,b,hurt,first)
    assert second and not second & first and {net for net,*_ in second}=={'GATE'}
    held = first|second
    while more := optimize.closers(ahead,b,hurt,held):
        assert not more & held
        held |= more
    assert not optimize.closers(b,b,hurt,set())     # nothing got wider


def test_a_net_that_is_given_up_is_named(tmp_path, monkeypatch, capfd):
    pcb = tmp_path/'a.kicad_pcb'
    before = board(pcb,(),dict(GATE=GATE,FREE=FAR),wall=WALL)
    for name,data in (('p',dict(power_widths=dict(GATE=1,FREE=1))),('f',capture(k.LoadBoard(str(pcb)),[])),('g',{})):
        (tmp_path/name).write_text(json.dumps(data))
    monkeypatch.setattr(optimize,'closers',lambda *a,**kw:set())
    monkeypatch.setattr(sys,'argv',['optimize.py',str(pcb),str(tmp_path/'out'),'--class-widths','--profile',str(tmp_path/'p'),
                                    '--frozen',str(tmp_path/'f'),'--grid2',str(tmp_path/'g')])
    try:
        optimize.main()
    except SystemExit as stop:
        assert stop.code==2
    after = load(tmp_path/'out/report'/pcb.name)
    assert narrow(after,'GATE',1)[0]==0 and not spokes.lost(before,after)
    assert narrow(after,'FREE',1)==(12,[])
    said = capfd.readouterr().out
    assert [l for l in said.splitlines() if 'keeps its width' in l]==['GATE keeps its width, else the pour would lose J1.1'],said


def test_names_survive_a_board_without_stable_uuids(tmp_path):
    """KiCad 4 boards get new pad UUIDs at every load."""
    free,cut = board(tmp_path/'a.kicad_pcb',()),board(tmp_path/'b.kicad_pcb',SIDES)
    assert spokes.uid(pad(free))!=spokes.uid(pad(cut))
    guard = spoke_guard.Guard(tmp_path/'a.kicad_pcb',free)
    assert [(p.GetNumber(),l) for p,l in guard.worse(cut)]==[('1',k.F_Cu)]
    guard.accept()
    assert guard.worse(cut)==[] and guard.worse(free)==[]


def test_local_straightening_keeps_the_spokes(tmp_path):
    import straighten
    pcb = tmp_path/'a.kicad_pcb'
    before = board(pcb)
    _,final = straighten.run(pcb,tmp_path/'out',{},{},{},{},lambda *a,**kw:None,k.LoadBoard(str(pcb)))
    after = load(final)
    assert starved(final)[0]==[] and not spokes.lost(before,after)
    assert length(after,'FREE')==pytest.approx(14)


def test_pieces_of_a_pour_are_compared_quickly():
    """KiCad compares every line of one outline with every line of the other. On a board with a pour of 7500 points that took an hour."""
    import math, random, time
    from optimize import meets
    def ring(x, y, r, n, wave=0):
        chain = k.SHAPE_LINE_CHAIN()
        for i in range(n):
            a, s = 2*math.pi*i/n, r*(1+wave*(i % 2))
            chain.Append(round(x+s*math.cos(a)), round(y+s*math.sin(a)))
        chain.SetClosed(True)
        return k.SHAPE_POLY_SET(chain)
    dice = random.Random(3)
    spots = [ring(dice.randrange(10**7), dice.randrange(10**7), dice.randrange(2*10**5, 2*10**6), dice.randrange(3, 30)) for _ in range(60)]
    seen = {meets(a, [b]) for a in spots for b in spots}
    assert seen == {True, False} and all(meets(a, [b]) == a.Collide(b, 0) for a in spots for b in spots)
    assert not meets(spots[0], [])
    big, moved = ring(0, 0, 5*10**7, 8000, .01), ring(1000, 0, 5*10**7, 8000, .01)
    start = time.process_time()
    assert meets(big, [spots[0], moved])
    assert time.process_time()-start < 2


def test_a_pour_in_many_findings_is_looked_at_once(tmp_path, monkeypatch):
    """KiCad reports each of 350 loose pieces on its own, with the same pour. Every finding cost another 17 seconds."""
    def drawn(width):
        b = k.BOARD()
        for name in ('GND', 'SIG'):
            b.Add(k.NETINFO_ITEM(b, name))
        t = k.PCB_TRACK(b)
        t.SetLayer(k.F_Cu)
        t.SetWidth(k.FromMM(width))
        t.SetStart(k.VECTOR2I_MM(0, 5))
        t.SetEnd(k.VECTOR2I_MM(20, 5))
        t.SetNet(b.FindNet('SIG'))
        b.Add(t)
        z = k.ZONE(b)
        z.SetLayer(k.F_Cu)
        z.SetNet(b.FindNet('GND'))
        z.AddPolygon(k.VECTOR_VECTOR2I([k.VECTOR2I_MM(*p) for p in ((1, 1), (19, 1), (19, 12), (1, 12))]))
        b.Add(z)
        k.SaveBoard(str(tmp_path/'b.kicad_pcb'), b)
        b = k.LoadBoard(str(tmp_path/'b.kicad_pcb'))
        k.ZONE_FILLER(b).Fill(b.Zones())
        return b
    before, after = drawn(.2), drawn(.8)
    row = dict(type='unconnected_items', items=[dict(uuid='pour')])
    # drawn() gives new IDs, the step under test meets the same zone on both boards
    monkeypatch.setattr(optimize, 'uid', lambda i: 'pour' if i.GetClass() == 'ZONE' else i.m_Uuid.AsString())
    looked, real = [], optimize.spokes.outlines
    monkeypatch.setattr(optimize.spokes, 'outlines', lambda *a: looked.append(1) or real(*a))
    one = optimize.blame(before, after, [row])
    count = len(looked)
    assert one == {('SIG', k.F_Cu, (0, 5000000), (20000000, 5000000))}
    assert optimize.blame(before, after, [row]*300) == one and len(looked) == 2*count
