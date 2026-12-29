"""Pads that starve because a track has closed their pour."""
import json
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pcbnew as k
import pytest

ROOT = Path(__file__).parents[1]
sys.path[:0] = [str(ROOT/'src')]
import barriers
import desktop_runtime
import grid2
import pour_ways
import spokes
import thermal_guard
from finish import audit
from project_paths import NATIVE

CFG = {**grid2.settings(dict(width_mm=.2,gap_mm=.2,edge_mm=.3,via_mm=.6,drill_mm=.3)),'origin':[0,0]}
# From one SIG pad at the left edge close around J1 to the other one. The straight way between them is free.
LOOP = [(1.5,8.8),(11.2,8.8),(11.2,11.2),(1.5,11.2)]


def mm(*v):
    return k.VECTOR2I(*[k.FromMM(a) for a in v])


@pytest.fixture(scope='module')
def binary(tmp_path_factory):
    return desktop_runtime.program(NATIVE/'grid2.cpp',tmp_path_factory.mktemp('router')/'router')


def board(folder, loop=LOOP, width=.2, locked=(), below=False, area=(1,1,19,19), branch=(), pins=((1.5,8.8),(1.5,11.2)), fixed=False):
    """J1 (GND) at 10,10 inside the loop of SIG, J2 (GND) at 17,17 outside it, joined by a track on B.Cu. below: a second pour there."""
    b = k.BOARD()
    nets = {n:k.NETINFO_ITEM(b,n) for n in ('GND','SIG','OTHER')}
    for n in nets.values():
        b.Add(n)
    edge = k.PCB_SHAPE(b,k.SHAPE_T_RECT)
    edge.SetLayer(k.Edge_Cuts)
    edge.SetStart(mm(0,0))
    edge.SetEnd(mm(20,20))
    b.Add(edge)
    for ref,net,at in (('J1','GND',(10,10)),('J2','GND',(17,17)),*((f'S{n}','SIG',at) for n,at in enumerate(pins,1))):
        f = k.FOOTPRINT(b)
        f.SetReference(ref)
        f.SetPosition(mm(*at))
        b.Add(f)
        p = k.PAD(f)
        p.SetAttribute(k.PAD_ATTRIB_PTH)
        p.SetSize(mm(1.6,1.6) if net=='GND' else mm(.8,.8))
        p.SetDrillSize(mm(.8,.8) if net=='GND' else mm(.4,.4))
        p.SetLayerSet(k.PAD.PTHMask())
        p.SetNumber('1')
        p.SetThermalSpokeAngleDegrees(90)
        p.SetPosition(mm(*at))
        p.SetNet(nets[net])
        f.Add(p)
        f.SetLocked(ref in locked)
    for net,layer,w,path in (('SIG',k.F_Cu,width,loop),('GND',k.B_Cu,.3,[(10,10),(17,17)]),('SIG',k.F_Cu,width,branch)):
        for a,c in zip(path,path[1:]):
            t = k.PCB_TRACK(b)
            t.SetLayer(layer)
            t.SetWidth(k.FromMM(w))
            t.SetStart(mm(*a))
            t.SetEnd(mm(*c))
            t.SetNet(nets[net])
            t.SetLocked(fixed and net=='SIG')
            b.Add(t)
    for layer in (k.F_Cu,k.B_Cu)[:1+below]:
        z = k.ZONE(b)
        z.SetLayer(layer)
        z.SetNet(nets['GND'])
        z.SetPadConnection(k.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(k.FromMM(.5))
        z.SetThermalReliefSpokeWidth(k.FromMM(.5))
        z.SetLocalClearance(k.FromMM(.3))
        z.SetMinThickness(k.FromMM(.25))
        x,y,u,v = area
        z.AddPolygon(k.VECTOR_VECTOR2I([mm(x,y),mm(u,y),mm(u,v),mm(x,v)]))
        b.Add(z)
    folder.mkdir()
    path = folder/'a.kicad_pcb'
    k.SaveBoard(str(path),b)
    (folder/'refill.json').write_text(json.dumps(audit(path)))
    return path


def load(path):
    b = k.LoadBoard(str(path))
    k.ZONE_FILLER(b).Fill(b.Zones())
    return b


def pad(b, ref='J1'):
    return next(p for p in b.GetPads() if p.GetParentFootprint().GetReference()==ref)


def job(b):
    return spokes.uid(pad(b)),k.F_Cu,spokes.key(next(z for z in b.Zones() if z.IsOnLayer(k.F_Cu)))


def guard(path, binary, **options):
    shutil.copy2(binary,path.parent/'router')
    thermal_guard.protect(path,CFG,**options)
    return json.loads((path.parent/'thermal/summary.json').read_text())


def errors(path):
    return [v['type'] for v in json.loads((path.parent/'refill.json').read_text())['violations'] if v['severity']=='error']


def tracks(b, net):
    return [t for t in b.GetTracks() if t.GetNetname()==net and t.GetClass()=='PCB_TRACK']


def length(b, net):
    return sum(t.GetLength() for t in tracks(b,net))/1e6


@pytest.mark.parametrize('locked',[(),('J1',)])
def test_closing_track_gives_way(tmp_path,binary,capsys,locked):
    """Also at a locked part: it stays as it is."""
    path = board(tmp_path/'a',locked=locked)
    before = load(path)
    assert spokes.count(before,pad(before),k.F_Cu)==(0,0,0) and errors(path)==['starved_thermal']
    log = guard(path,binary)
    done = [h for h in log['history'] if h['accepted']]
    assert (log['after'],log['left'],[h['stage'] for h in done])==(0,[],['detour'])
    assert done[0]['nets']==['SIG'] and done[0]['longer_mm']<0 and 'tried' not in done[0]
    b = load(path)
    assert spokes.count(b,pad(b),k.F_Cu)[0]>=2 and errors(path)==[]
    assert not any(t.GetClass()=='PCB_VIA' for t in b.GetTracks())
    assert length(b,'SIG')<length(before,'SIG') and {t.GetWidth() for t in tracks(b,'SIG')}=={200000}
    assert pad(b).GetParentFootprint().IsLocked()==bool(locked)
    assert 'still has too few spokes' not in capsys.readouterr().out


def test_track_keeps_its_own_width(tmp_path,binary):
    path = board(tmp_path/'a',width=.4)
    copy = shutil.copy2(path,tmp_path/'copy.kicad_pcb')
    found = pour_ways.detour(copy,job(load(path)),CFG,binary)
    assert found['nets']==['SIG'] and {t.GetWidth() for t in tracks(load(copy),'SIG')}=={400000}


def test_next_solution(tmp_path,binary):
    """KiCad may refuse a solution. With its chains in tried another one is looked for."""
    path = board(tmp_path/'a')
    first,second = (shutil.copy2(path,tmp_path/f'{n}.kicad_pcb') for n in 'ab')
    found = pour_ways.detour(first,job(load(path)),CFG,binary)
    assert found['tried'] and 'why' not in found
    assert pour_ways.detour(second,job(load(path)),CFG,binary,tried=found['tried'])=={'why':'no track can give way'}


@pytest.mark.parametrize('how',['skip','fixed','locked','branch'])
def test_track_that_must_stay(tmp_path,binary,how):
    """Protected nets and tracks, locked ones and a chain without which a branch would hang in the air."""
    path = board(tmp_path/'a',fixed=how=='locked')
    b = load(path)
    if how=='branch':  # touches the long side between its ends, off the raster of its corners
        t = k.PCB_TRACK(b)
        t.SetLayer(k.F_Cu)
        t.SetWidth(200000)
        t.SetStart(mm(11.2,9.93))
        t.SetEnd(mm(14,9.93))
        t.SetNet(b.FindNet('SIG'))
        b.Add(t)
        k.SaveBoard(str(path),b)
        b = load(path)
    options = dict(skip={'SIG'}) if how=='skip' else dict(fixed={spokes.uid(t) for t in tracks(b,'SIG')}) if how=='fixed' else {}
    before = path.read_bytes()
    assert pour_ways.detour(path,job(b),CFG,binary,**options)=={'why':'no track can give way'}
    assert path.read_bytes()==before


def test_chain_ends_at_a_pad_off_the_raster():
    b = k.BOARD()
    net = k.NETINFO_ITEM(b,'SIG')
    b.Add(net)
    f = k.FOOTPRINT(b)
    b.Add(f)
    p = k.PAD(f)
    p.SetAttribute(k.PAD_ATTRIB_SMD)
    p.SetSize(mm(1,.3))
    p.SetLayerSet(k.PAD.SMDMask())
    p.SetPosition(mm(5,5.013))
    p.SetNet(net)
    f.Add(p)
    path = [tuple(mm(*a)) for a in ((1,5),(5,5),(8,5),(9,6))]
    group = []
    for a,c in zip(path,path[1:]):
        t = k.PCB_TRACK(b)
        t.SetStart(k.VECTOR2I(*a))
        t.SetEnd(k.VECTOR2I(*c))
        t.SetNet(net)
        b.Add(t)
        group.append(t)
    assert [part for _,part in pour_ways.split(group,path,[p])]==[path[:2],path[1:]]
    assert [part for _,part in pour_ways.split(group,path,[])]==[path]


def test_via_joins_the_closed_pour(tmp_path,binary):
    """The track cannot give way, the pour below is whole."""
    path = board(tmp_path/'a',locked=('J1',),below=True,fixed=True)
    log = guard(path,binary)
    done = [h for h in log['history'] if h['accepted']]
    assert (log['after'],[h['stage'] for h in done],len(done[0]['vias']))==(0,['link'],1) and len(done[0]['xy_mm'])==1
    b = load(path)
    vias = [t for t in b.GetTracks() if t.GetClass()=='PCB_VIA']
    assert len(vias)==1 and vias[0].GetNetname()=='GND' and vias[0].GetWidth(k.F_Cu)==600000
    assert spokes.sound(b,pad(b),spokes.joins(b,pad(b))) and errors(path)==[]


@pytest.mark.parametrize('options,cfg',[(dict(via_limit=0),{}),({},dict(side='top'))])
def test_no_via_against_the_rules(tmp_path,binary,options,cfg):
    path = board(tmp_path/'a',locked=('J1',),below=True,fixed=True)
    shutil.copy2(binary,path.parent/'router')
    before = path.read_bytes()
    thermal_guard.protect(path,{**CFG,**cfg},**options)
    log = json.loads((path.parent/'thermal/summary.json').read_text())
    assert not any(h['accepted'] for h in log['history']) and path.read_bytes()==before
    assert [(row['pad'],row['net'],row['layer']) for row in log['left']]==[('J1.1','GND','F.Cu')]


def test_via_with_a_short_track(tmp_path):
    path = board(tmp_path/'a',below=True,fixed=True)
    found = pour_ways.link(path,job(load(path)),CFG,1,200000,True)
    b = load(path)
    assert len(found['vias'])==1 and len(tracks(b,'GND'))==2
    assert spokes.count(b,pad(b),k.F_Cu)[1]==1+spokes.count(b,pad(b),k.F_Cu)[0]


def test_wide_gap_is_kept(tmp_path,binary,monkeypatch):
    path = board(tmp_path/'a')
    before = path.read_bytes()
    asked = []
    monkeypatch.setattr(barriers,'intruders',lambda source,b:asked.append(source) or {'x':'SIG'})
    log = guard(path,binary)
    assert log['after']==1 and path.read_bytes()==before
    assert [h.get('rejected') for h in log['history'] if h['stage']=='detour'][:1]==['a wide gap between nets would shrink']
    assert log['left'][0]['why']=='closed by SIG, a wide gap between nets would shrink'
    assert set(asked)=={path}   # the note lies beside the routed board


@pytest.mark.parametrize('area,why',[((1,1,19,19),'no repair found'),((7,9.6,10.9,10.4),'the board leaves it no room even without tracks')])
def test_what_is_left_is_named(tmp_path,binary,capsys,area,why):
    path = board(tmp_path/'a',fixed=True,area=area)
    log = guard(path,binary)
    assert log['left']==[dict(pad='J1.1',net='GND',layer='F.Cu',why=why)]
    assert f'J1.1 (GND, F.Cu) still has too few spokes: {why}' in capsys.readouterr().out


def extend(path, pads=(), lines=(), edit=None):
    """More copper on a saved board: pads (net, at), lines (net, layer, locked, points)."""
    b = k.LoadBoard(str(path))
    def net(name):
        found = b.FindNet(name)
        if not found or not found.GetNetCode():
            found = k.NETINFO_ITEM(b,name)
            b.Add(found)
        return found
    for name,at in pads:
        f = k.FOOTPRINT(b)
        f.SetReference(f'X{len(b.GetFootprints())}')
        f.SetPosition(mm(*at))
        b.Add(f)
        p = k.PAD(f)
        p.SetAttribute(k.PAD_ATTRIB_PTH)
        p.SetSize(mm(.8,.8))
        p.SetDrillSize(mm(.4,.4))
        p.SetLayerSet(k.PAD.PTHMask())
        p.SetNumber('1')
        p.SetPosition(mm(*at))
        p.SetNet(net(name))
        f.Add(p)
    for name,layer,fixed,points in lines:
        for a,c in zip(points,points[1:]):
            t = k.PCB_TRACK(b)
            t.SetLayer(layer)
            t.SetWidth(200000)
            t.SetStart(mm(*a))
            t.SetEnd(mm(*c))
            t.SetNet(net(name))
            t.SetLocked(fixed)
            b.Add(t)
    if edit:
        edit(b)
    k.SaveBoard(str(path),b)
    (path.parent/'refill.json').write_text(json.dumps(audit(path)))
    return path


def keepout(b, layers, x, y, u, v, fills=False, vias=False):
    z = k.ZONE(b)
    z.SetIsRuleArea(True)
    z.SetDoNotAllowZoneFills(fills)
    z.SetDoNotAllowVias(vias)
    for name in ('Tracks','Pads','Footprints'):
        getattr(z,f'SetDoNotAllow{name}')(False)
    on = k.LSET()
    for l in layers:
        on.AddLayer(l)
    z.SetLayerSet(on)
    z.AddPolygon(k.VECTOR_VECTOR2I([mm(x,y),mm(u,y),mm(u,v),mm(x,v)]))
    b.Add(z)


def without_ground_tracks(b):
    for t in list(b.GetTracks()):
        if t.GetNetname()=='GND':
            b.Delete(t)


def test_both_sides_of_one_pad(tmp_path,binary):
    """Two errors, two repairs. The second error must not hide that the first one is gone."""
    path = extend(board(tmp_path/'a',below=True),[('OTHER',(18.5,8.8)),('OTHER',(18.5,11.2))],
                  [('OTHER',k.B_Cu,False,[(18.5,8.8),(8.8,8.8),(8.8,11.2),(18.5,11.2)])],without_ground_tracks)
    assert errors(path)==['starved_thermal']*2
    log = guard(path,binary)
    done = [h for h in log['history'] if h['accepted']]
    assert [(h['stage'],h['after']) for h in done]==[('detour',1),('detour',0)]
    assert {h['layer'] for h in done}=={'F.Cu','B.Cu'} and errors(path)==[]


def test_net_name_with_a_blank(tmp_path,binary):
    path = board(tmp_path/'a')
    path.write_text(path.read_text().replace('"SIG"','"/Fan 1/SIG"'))
    found = pour_ways.detour(path,job(load(path)),CFG,binary)
    b = load(path)
    assert found['nets']==['/Fan 1/SIG'] and spokes.sound(b,pad(b),spokes.joins(b,pad(b)))


def test_two_pads_with_one_id(tmp_path,binary):
    """KiCad keeps such pads of copied parts. Only one of them is in the pour."""
    path = board(tmp_path/'a')
    b = k.LoadBoard(str(path))
    want = job(load(path))
    path.write_text(path.read_text().replace(spokes.uid(pad(b,'S1')),want[0]))
    b = load(path)
    assert [spokes.uid(p) for p in b.GetPads()].count(want[0])==2
    assert pour_ways.detour(path,want,CFG,binary)['nets']==['SIG']
    assert pour_ways.link(path,(*want[:2],(9,9,9,9,9)),CFG,1,200000)=={'why':'the pad has no such pour'}


@pytest.mark.parametrize('first',['J1','J2'])
def test_two_pads_with_one_id_in_one_pour(tmp_path,binary,first):
    """J2 is sound. Whatever the order in the file, J1 is the one to repair and to name."""
    path = board(tmp_path/'a')
    b = k.LoadBoard(str(path))
    want,text = job(load(path)),path.read_text().replace(spokes.uid(pad(b,'J2')),spokes.uid(pad(b)))
    for f in b.GetFootprints():
        if f.GetReference() in ('J1','J2'):
            text = text.replace(f.m_Uuid.AsString(),('0' if f.GetReference()==first else 'f')*8+'-0000-4000-8000-000000000000')
    path.write_text(text)
    k.SaveBoard(str(path),k.LoadBoard(str(path)))   # KiCad sorts by the ID of the part
    (path.parent/'refill.json').write_text(json.dumps(audit(path)))
    assert [p.GetParentFootprint().GetReference() for p in load(path).GetPads() if spokes.uid(p)==want[0]]==sorted(['J1','J2'],reverse=first=='J2')
    copy = shutil.copy2(path,tmp_path/'copy.kicad_pcb')
    assert pour_ways.detour(copy,want,CFG,binary)['nets']==['SIG']
    assert [row['pad'] for row in guard(path,binary,skip={'SIG'})['left']]==['J1.1']


def test_failure_of_a_repair_does_not_cost_the_route(tmp_path,binary,monkeypatch):
    path = board(tmp_path/'a')
    before = path.read_bytes()
    monkeypatch.setattr(pour_ways,'detour',broken)
    log = guard(path,binary)
    assert path.read_bytes()==before and log['after']==1
    assert [h['fill_error'] for h in log['history'] if h['stage']=='detour']==['KeyError: 1']


def broken(*args):
    raise KeyError(1)


def test_corner_on_the_other_side_is_no_branch(tmp_path,binary):
    path = extend(board(tmp_path/'a'),lines=[('SIG',k.B_Cu,False,[(1.5,11.2),(1.5,14),(8,14),(8,8.8),(6,7),(1.5,8.8)])])
    assert pour_ways.detour(path,job(load(path)),CFG,binary)['nets']==['SIG']


def test_protected_track_behind_the_nearest(tmp_path,binary):
    """The first ring may give way, the second one may not. Then nothing is taken from the second one."""
    corners = [(7.6,12.4),(7.6,7.6),(12.4,7.6),(12.4,12.4),(8.6,12.4),(8.6,15.5),(15.5,15.5),(15.5,4),(4,4),(4,15.5),(7.6,15.5)]
    ring = corners[:1]
    for a,c in zip(corners,corners[1:]):
        n = max(1,round(max(abs(a[0]-c[0]),abs(a[1]-c[1]))/.8))
        ring += [tuple(round(round((a[m]+(c[m]-a[m])*i/n)*20)/20,2) for m in (0,1)) for i in range(1,n+1)]
    path = extend(board(tmp_path/'a',loop=ring,pins=((7.6,12.4),(7.6,15.5))),lines=[('OTHER',k.F_Cu,False,[(5,5.5),(6,5.5),(7,5.5)])])
    b = load(path)
    x = k.FromMM(15.5)
    fixed = {spokes.uid(t) for t in tracks(b,'SIG') if t.GetStart().x==x==t.GetEnd().x}
    pour_ways.detour(path,job(b),CFG,binary,fixed=fixed)
    assert len(fixed)>9 and fixed<={spokes.uid(t) for t in load(path).GetTracks()}


def test_only_what_closes_the_pour_gives_way(tmp_path,binary):
    """OTHER runs beside the pad as well, but the pour does not need its place."""
    path = extend(board(tmp_path/'a'),[('OTHER',(12.2,5)),('OTHER',(12.2,15))],[('OTHER',k.F_Cu,False,[(12.2,5),(12.2,15)])])
    old = {spokes.uid(t) for t in tracks(load(path),'OTHER')}
    assert pour_ways.detour(path,job(load(path)),CFG,binary)['nets']==['SIG']
    assert {spokes.uid(t) for t in tracks(load(path),'OTHER')}==old


def test_new_track_leaves_the_pour_a_way(tmp_path,binary,monkeypatch):
    """J1 stands in a bay of OTHER, SIG crosses the mouth. The straight way would close it again, so SIG has to go round the bay."""
    pins = (12.4,8),(12.4,12)
    path = extend(board(tmp_path/'a',loop=pins,pins=pins),lines=[('OTHER',k.F_Cu,True,[(11.4,8),(7.6,8),(7.6,12),(11.4,12)])])
    b = load(path)
    want = job(b)
    assert not spokes.sound(b,pad(b),{want[1:]})
    first,second = (shutil.copy2(path,tmp_path/f'{n}.kicad_pcb') for n in 'ab')
    found = pour_ways.detour(first,want,CFG,binary)
    assert found['nets']==['SIG'] and 5<found['longer_mm']<20
    b = load(first)
    assert spokes.sound(b,pad(b),{want[1:]})
    monkeypatch.setattr(pour_ways,'room',lambda *a:([],[]))
    assert pour_ways.detour(second,want,CFG,binary)['why']=='no other way for the tracks'


@pytest.mark.parametrize('how',['side','length'])
def test_no_other_side_and_no_long_way(tmp_path,binary,monkeypatch,how):
    """OTHER bars the way on this side. On the other side it is free, but there the track has no business."""
    path = board(tmp_path/'a')
    if how=='side':
        extend(path,[('OTHER',(1.5,10)),('OTHER',(8.3,10))],[('OTHER',k.F_Cu,True,[(.6,10),(8.3,10)])])
    else:
        monkeypatch.setattr(pour_ways,'LONGER',-30*pour_ways.NM)
    before = path.read_bytes()
    found = pour_ways.detour(path,job(load(path)),CFG,binary)
    assert (found['why'],found['nets'])==('no other way for the tracks',['SIG']) and path.read_bytes()==before


def test_protected_net_stays(tmp_path,binary):
    path = board(tmp_path/'a')
    before = path.read_bytes()
    log = guard(path,binary,skip={'SIG'})
    assert log['after']==1 and path.read_bytes()==before
    assert [h['why'] for h in log['history'] if h['stage']=='detour']==['no track can give way']


def test_two_vias_for_two_pieces(tmp_path):
    """The pour is closed on the left and on the right of J1, each piece has one spoke."""
    path = board(tmp_path/'a',loop=[(1.5,8.8),(18,8.8),(18,11.2),(1.5,11.2)],below=True,fixed=True)
    want,before = job(load(path)),path.read_bytes()
    assert pour_ways.link(path,want,CFG,1,200000)['why']=='a via in the closed pour is not enough' and path.read_bytes()==before
    found = pour_ways.link(path,want,CFG,2,200000)
    b = load(path)
    assert len(found['vias'])==2 and spokes.sound(b,pad(b),{want[1:]})
    left,right = sorted(x for x,_ in found['xy_mm'])
    assert left<8.7 and right>11.3


def test_no_via_in_a_keepout(tmp_path,binary):
    """The nearest place is forbidden, another one in the same closed pour is not."""
    path = extend(board(tmp_path/'a',below=True,fixed=True),edit=lambda b:keepout(b,(k.F_Cu,k.B_Cu),6,8,9,12,vias=True))
    log = guard(path,binary)
    done = [h for h in log['history'] if h['accepted']]
    assert (log['after'],[h['stage'] for h in done],errors(path))==(0,['link'],[]) and not 5.7<done[0]['xy_mm'][0][0]<9.3


def test_next_place_for_a_via(tmp_path):
    path = board(tmp_path/'a',below=True,fixed=True)
    first,second = (shutil.copy2(path,tmp_path/f'{n}.kicad_pcb') for n in 'ab')
    found = pour_ways.link(first,job(load(path)),CFG,1,200000,True)['xy_mm']
    other = pour_ways.link(second,job(load(path)),CFG,1,200000,True,[found])
    assert other['xy_mm']!=found and len(other['vias'])==1


def test_wide_gap_is_kept_by_every_repair(tmp_path,binary):
    """A track beside a locked part may be bent, but not into the gap that the note beside the board asks for."""
    path = extend(board(tmp_path/'a',loop=[(11.5,4),(11.5,16)],pins=((11.5,4),(11.5,16)),locked=('J1',)),
                  [('OTHER',(8.8,14)),('OTHER',(10.4,7.6)),('HV',(14,4)),('HV',(14,16))],
                  [('OTHER',k.F_Cu,True,[(8.8,14),(8.8,8.6),(10.4,8.6),(10.4,7.6)]),('HV',k.F_Cu,False,[(14,4),(14,16)])],without_ground_tracks)
    assert 'starved_thermal' in errors(path)
    free = shutil.copytree(path.parent,tmp_path/'free')/path.name
    assert [h['stage'] for h in guard(free,binary)['history'] if h['accepted']]==['route']
    barriers.remember(dict(groups=[['SIG'],['HV']],gaps=[[0,1,2.3,'SIG','HV']],areas=[]),path)
    old = shutil.copytree(path.parent,tmp_path/'old')/path.name
    log = guard(path,binary)
    assert 'a wide gap between nets would shrink' in [h.get('rejected') for h in log['history'] if h['stage']=='route']
    assert barriers.intruders(old,k.LoadBoard(str(path)))=={}


def test_wide_gap_is_measured_to_the_new_pour(tmp_path,binary):
    """The pour itself keeps the gap. Where the new track runs the old pour still lies, the new one will draw back."""
    path = extend(board(tmp_path/'a',loop=[(1.5,6.6),(13.4,6.6),(13.4,13.4),(1.5,13.4)],pins=((1.5,6.6),(1.5,13.4))),
                  edit=lambda b:[z.SetLocalClearance(k.FromMM(2.5)) for z in b.Zones()])
    assert errors(path)==['starved_thermal']
    kept = barriers.kept(path)
    assert {n for row in kept['groups'] for n in row}>={'GND','SIG'}
    barriers.remember(kept,path)
    log = guard(path,binary)
    assert (log['after'],[h['stage'] for h in log['history'] if h['accepted']],errors(path))==(0,['detour'],[])


def test_no_second_call_without_a_place_for_a_via(tmp_path,binary):
    path = board(tmp_path/'a',fixed=True)
    assert [h['why'] for h in guard(path,binary)['history'] if h['stage']=='link']==['no room for a via in the closed pour']


def test_time_runs_out_in_the_middle_of_a_pad(tmp_path,binary,monkeypatch):
    """The via that would help has not had its turn."""
    path = board(tmp_path/'a',locked=('J1',),below=True,fixed=True)
    clock,run = [0],thermal_guard.limited.run
    def slow(function,*args,**options):
        if function is pour_ways.detour:
            clock[0] = 1e6
        return run(function,*args,**options)
    monkeypatch.setattr(thermal_guard.limited,'run',slow)
    monkeypatch.setattr(thermal_guard,'time',SimpleNamespace(monotonic=lambda:clock[0]))
    log = guard(path,binary)
    assert [h['stage'] for h in log['history'] if h['stage'] in ('detour','link')]==['detour']
    assert log['left'][0]['why']=='no repair found, out of time'


def test_ground_vias_of_the_board_count(tmp_path):
    """Only the locked track is to blame: J1 stands in a piece of the pour that a via of its own joins to the other side."""
    def edit(b):
        keepout(b,(k.F_Cu,),12,0,12.6,20,fills=True)
        keepout(b,(k.F_Cu,),0,0,7,20,fills=True)
        v = k.PCB_VIA(b)
        v.SetPosition(mm(9,4))
        v.SetWidth(600000)
        v.SetDrill(300000)
        v.SetNet(b.FindNet('GND'))
        b.Add(v)
    path = extend(board(tmp_path/'a',below=True,fixed=True),edit=edit)
    b = load(path)
    on = next(z for z in b.Zones() if z.IsOnLayer(k.F_Cu) and not z.GetIsRuleArea())
    want = spokes.uid(pad(b)),k.F_Cu,spokes.key(on)
    assert not spokes.sound(b,pad(b),{want[1:]}) and pour_ways.bare(path,[(*want,'GND')])==[]


@pytest.mark.parametrize('how,why',[('net','not tried, GND has locked tracks'),('pour','not tried, its pour is locked'),
                                    ('skip','not tried, GND is to stay as it is'),('time','not tried, the time is over')])
def test_what_was_not_tried_is_said(tmp_path,binary,monkeypatch,how,why):
    def edit(b):
        if how=='net':
            next(t for t in b.GetTracks() if t.GetNetname()=='GND').SetLocked(True)
        elif how=='pour':
            b.Zones()[0].SetLocked(True)
    path = extend(board(tmp_path/'a'),edit=edit)
    if how=='time':
        monkeypatch.setattr(thermal_guard,'LAST',-1)
    assert [row['why'] for row in guard(path,binary,skip={'GND'} if how=='skip' else ())['left']]==[why]


def test_time_is_limited(tmp_path,binary):
    path = board(tmp_path/'a')
    assert pour_ways.detour(path,job(load(path)),CFG,binary,seconds=0)['why']=='out of time'
