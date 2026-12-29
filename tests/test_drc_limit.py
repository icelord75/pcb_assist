"""KiCad lists at most 199 findings of one type. Errors of new tracks must be seen behind the errors of the pads."""
from collections import Counter
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pcbnew as k
import pytest

import class_widths
import drc_key
from grid2 import diagnostics

PROJECT = Path(__file__).resolve().parents[1]/'examples/divider/divider.kicad_pro'
ALL = ('--severity-all','--all-track-errors')
mm = k.VECTOR2I_MM


def pad(board, x, y, net, size=1.2, drill=.8, fp=None, npth=False):
    if fp is None:
        fp = k.FOOTPRINT(board)
        fp.Reference().SetVisible(False)
        board.Add(fp)
    p = k.PAD(fp)
    p.SetNumber(str(len(list(fp.Pads()))+1))
    p.SetShape(k.PAD_SHAPE_CIRCLE)
    p.SetPosition(mm(x,y))
    p.SetSize(mm(size,size))
    p.SetDrillSize(mm(drill,drill))
    p.SetAttribute(k.PAD_ATTRIB_NPTH if npth else k.PAD_ATTRIB_PTH)
    p.SetLayerSet(p.UnplatedHoleMask() if npth else p.PTHMask())
    if not npth:
        p.SetNet(board.FindNet(net) or add(board,k.NETINFO_ITEM(board,net)))
    fp.Add(p)
    return p


def add(board, item):
    board.Add(item)
    return item


def track(board, a, b, net, mid=None, layer=k.F_Cu):
    t = k.PCB_ARC(board) if mid else k.PCB_TRACK(board)
    t.SetStart(mm(*a))
    t.SetEnd(mm(*b))
    if mid:
        t.SetMid(mm(*mid))
    t.SetWidth(200000)
    t.SetLayer(layer)
    t.SetNet(board.FindNet(net))
    return add(board,t)


def via(board, x, y, net, size=.6, drill=.3):
    v = k.PCB_VIA(board)
    v.SetPosition(mm(x,y))
    v.SetWidth(k.FromMM(size))
    v.SetDrill(k.FromMM(drill))
    v.SetNet(board.FindNet(net))
    return add(board,v)


def zone(board, x, y, u, v, net=None):
    z = k.ZONE(board)
    z.SetLayer(k.F_Cu)
    if net:
        z.SetNet(board.FindNet(net))
        z.SetLocalClearance(50000)
        z.SetPadConnection(k.ZONE_CONNECTION_FULL)
    else:
        z.SetIsRuleArea(True)
        z.SetDoNotAllowTracks(True)
        z.SetDoNotAllowPads(True)
    z.Outline().NewOutline()
    for p in ((x,y),(u,y),(u,v),(x,v)):
        z.Outline().Append(mm(*p))
    return add(board,z)


def crowd(pairs, gap=.1, reverse=False, **options):
    """A board with so many pairs of pads, each with two holes too close to the other pad. No net has two pads."""
    b = k.BOARD()
    edge = k.PCB_SHAPE(b,k.SHAPE_T_RECT)
    edge.SetLayer(k.Edge_Cuts)
    edge.SetStart(mm(0,0))
    edge.SetEnd(mm(120,100))
    add(b,edge)
    for i in sorted(range(pairs),reverse=reverse):
        x,y = 3+i%40*2.8,3+i//40*2.8
        first = pad(b,x,y,f'A{i}',**options)
        pad(b,x+1.2+gap,y,f'B{i}',fp=first.GetParentFootprint(),**options)
    return b


def save(board, folder, rules=None, dru=None, change=None):
    folder.mkdir(parents=True)
    pcb = folder/'a.kicad_pcb'
    k.SaveBoard(str(pcb),board)
    data = json.loads(PROJECT.read_text())
    settings = data['board']['design_settings']
    settings['rules'].update(dict(min_hole_clearance=.5,min_clearance=0,solder_mask_to_copper_clearance=0),**(rules or {}))
    data['net_settings']['classes'][0]['clearance'] = .05
    if change:
        change(settings)
    pcb.with_suffix('.kicad_pro').write_text(json.dumps(data))
    if dru:
        pcb.with_suffix('.kicad_dru').write_text(dru)
    return pcb


def plain(pcb, *args):
    """What kicad-cli alone says."""
    out = pcb.with_name('plain.json')
    subprocess.run(['kicad-cli','pcb','drc',*args,'--format','json','-o',out,pcb],check=True,capture_output=True)
    return json.loads(out.read_text())


def drc(pcb, *args, **options):
    out = pcb.with_name('drc.json')
    drc_key.run(['kicad-cli','pcb','drc',*args,'--format','json','-o',out,pcb],capture_output=True,**options)
    return drc_key.load(out)


def count(report, name):
    return sum(v['type']==name for v in report['violations'])


def copper(report, name):
    return [v for v in report['violations'] if v['type']==name and not v.get('fixed')]


def names(rows):
    return {i['uuid'] for v in rows for i in v['items']}


@pytest.fixture
def runs(monkeypatch):
    """Counts the runs of KiCad."""
    calls,real = [],subprocess.run
    def run(command,*args,**kwargs):
        calls.append(command)
        return real(command,*args,**kwargs)
    monkeypatch.setattr(subprocess,'run',run)
    return calls


@pytest.mark.parametrize('lang,args',[('C',ALL),('ru_RU.UTF-8',ALL),('ru_RU.UTF-8',ALL[:1])])
def test_errors_of_copper_behind_a_full_list(tmp_path, monkeypatch, lang, args):
    monkeypatch.setenv('LANG',lang)
    monkeypatch.setenv('LC_ALL',lang)
    b = crowd(300)
    pad(b,5,90,'N')
    zone(b,3,88,90,98,'N')
    k.ZONE_FILLER(b).Fill(b.Zones())
    # The fill is older than these pads. Which of the errors KiCad lists is a matter of luck, so there are many.
    late = {pad(b,10+3*i,93,'P').m_Uuid.AsString() for i in range(25)}
    pcb = save(b,tmp_path/'a')
    alone = [v for v in plain(pcb,*args)['violations'] if v['type']=='hole_clearance']
    assert len(alone)==199 and late-names(alone),'KiCad has listed them all, the test shows nothing'
    raw = pcb.read_bytes()
    report = drc(pcb,*args)
    rows = copper(report,'hole_clearance')
    assert len(rows)==25 and late<=names(rows) and pcb.read_bytes()==raw
    assert count(report,'hole_clearance')>199 and report['limited']==dict(types=['hole_clearance'],hidden=[])
    assert not drc_key.hidden(report)


def test_report_with_room_is_left_alone(tmp_path, runs):
    pcb = save(crowd(99),tmp_path/'a')
    report = drc(pcb,*ALL)
    assert len(runs)==1 and 'limited' not in report and diagnostics(report)==diagnostics(plain(pcb,*ALL))
    # Lists about parts and texts are full on many boards. They tell nothing about tracks.
    row = dict(type='lib_footprint_issues',severity='warning',items=[])
    assert drc_key.limited(dict(violations=[row]*199)) is None
    assert drc_key.limited(dict(violations=[dict(row,type='silk_over_copper')]*199)) is None


def test_comparison_with_a_full_list(tmp_path):
    """The same pads in another order: KiCad lists other 199 pairs, which are no new errors."""
    whole,less = save(crowd(300),tmp_path/'a'),save(crowd(99),tmp_path/'c')
    b = crowd(300,reverse=True)
    pad(b,5,90,'T',.6,.3)
    pad(b,5,97,'T',.6,.3)
    track(b,(5,90),(5,97),'T')
    old,now = drc(whole,*ALL),drc(save(b,tmp_path/'b'),*ALL)
    assert diagnostics(now)-diagnostics(old),'KiCad has listed the same pairs, the test shows nothing'
    assert not drc_key.extra(now,old,diagnostics) and not drc_key.extra(old,now,diagnostics)
    # 198 errors of pads fit into the list, two more for a track that is too close do not.
    b = crowd(99)
    pad(b,5,90,'T',.6,.3)
    pad(b,5,97,'T',.6,.3)
    track(b,(5,90),(5,97),'T')
    pad(b,5.8,93,'M')
    few,many = drc(less,*ALL),drc(save(b,tmp_path/'d'),*ALL)
    assert 'limited' not in few and 'limited' in many
    found = drc_key.extra(many,few,diagnostics)
    assert {key[0] for key in found}=={'hole_clearance'} and sum(found.values())==len(copper(many,'hole_clearance'))
    assert not drc_key.extra(few,many,diagnostics)


def near(b):
    pad(b,5,94,'T',.6,.3)
    return via(b,5,90,'T')


def by_drill(b):
    return near(b),dict(min_through_hole_diameter=.85)


def by_ring(b):
    for i in range(300):
        pad(b,3+i%40*2.8,45+i//40*2.8,f'C{i}',.9,.8)
    return via(b,5,90,'T',.35,.3),dict(min_via_annular_width=.1)


def by_edge(b):
    for i in range(210):
        x,y = 3+i%40*2.8,45+i//40*2.8
        pad(b,x,y,f'C{i}',1,.6)
        line(b,(x+.55,y-.4),(x+.55,y+.4),k.Edge_Cuts)
    t = near(b)
    line(b,(5.4,89),(5.4,91),k.Edge_Cuts)
    return t,dict(min_copper_edge_clearance=.3)


def by_holes(b):
    for i in range(210):
        x,y = 3+i%40*2.8,45+i//40*2.8
        pad(b,x,y,f'C{i}',1,.6,fp=pad(b,x+.7,y,f'C{i}',1,.6).GetParentFootprint())
    t = near(b)
    via(b,5.4,90,'T')
    return t,dict(min_hole_to_hole=.25)


def by_keepout(b):
    zone(b,1,1,119,95)
    return near(b),{}


def by_mask(b):
    for fp in b.GetFootprints():
        for p in fp.Pads():
            p.SetLocalSolderMaskMargin(100000)
    pad(b,5.7,90,'M',.6,.3).SetLocalSolderMaskMargin(200000)
    return near(b),{}


def line(b, start, end, layer):
    s = k.PCB_SHAPE(b,k.SHAPE_T_SEGMENT)
    s.SetStart(mm(*start))
    s.SetEnd(mm(*end))
    s.SetWidth(50000)
    s.SetLayer(layer)
    return add(b,s)


@pytest.mark.parametrize('name,make',[('drill_out_of_range',by_drill),('annular_width',by_ring),('copper_edge_clearance',by_edge),
                                      ('hole_to_hole',by_holes),('items_not_allowed',by_keepout),('solder_mask_bridge',by_mask)])
def test_other_types(tmp_path, name, make):
    b = crowd(300)
    v,rules = make(b)
    if name=='items_not_allowed':
        for z in b.Zones():
            z.SetDoNotAllowVias(True)
    pcb = save(b,tmp_path/'a',rules)
    assert count(plain(pcb,*ALL),name)==199
    report = drc(pcb,*ALL)
    assert v.m_Uuid.AsString() in names(copper(report,name)) and name in report['limited']['types']
    assert not drc_key.hidden(report) and sum(bool(x.get('fixed')) for x in report['violations'] if x['type']==name)>=190


def test_shorts_between_pads(tmp_path):
    """A pad on another pad is a short and no clearance error. Without a clearance KiCad looks for neither."""
    b = crowd(300,gap=-.3)
    pad(b,5,90,'T',.6,.3)
    track(b,(5,90),(9,90),'T')
    pad(b,9,90,'M',.6,.3)
    report = drc(save(b,tmp_path/'a'),*ALL)
    assert count(report,'shorting_items')>=199 and copper(report,'shorting_items')
    assert 'shorting_items' not in drc_key.hidden(report)


def test_rules_of_the_project_stay(tmp_path):
    """KiCad judges tracks by the custom rules of the board in the second run as well."""
    own = """(version 1)
(rule "Wide" (severity warning) (condition "A.Type == 'Via' && B.Type == 'Via'") (constraint clearance (min 3mm)))
(rule "Pads" (condition "A.Type == 'Pad' && B.Type == 'Pad'") (constraint clearance (min 0.4mm)))
# no newline after this"""
    b = crowd(600)
    pad(b,5,97,'T',.6,.3)
    pad(b,8,97,'M',.6,.3)
    via(b,5,90,'T')
    via(b,7,90,'M')
    report = drc(save(b,tmp_path/'a',dru=own),*ALL)
    assert count(report,'clearance')>=499
    rows = copper(report,'clearance')  # one for each layer
    assert {v['severity'] for v in rows}=={'warning'} and all('Wide' in v['description'] for v in rows)
    assert not drc_key.hidden(report)


def test_physical_clearance(tmp_path):
    own = '(version 1)(rule "Far" (constraint physical_clearance (min 0.4mm)))'
    b = crowd(600)
    v = near(b)
    pad(b,5.8,90,'M',.6,.3)
    report = drc(save(b,tmp_path/'a',dict(min_hole_clearance=0),own),*ALL)
    assert v.m_Uuid.AsString() in names(copper(report,'clearance')) and not drc_key.hidden(report)


@pytest.mark.parametrize('own',['(version 1)(rule "Open" (constraint clearance (min 0.4mm))',
                                '(version 1)(rule "Typo" (constraint clearence (min 0.4mm)))'])
def test_unreadable_rules_accept_nothing(tmp_path, own):
    """KiCad drops the whole file in silence, and our rules with it."""
    pcb = save(crowd(300),tmp_path/'a',dru=own)
    report = drc(pcb,*ALL)
    assert drc_key.hidden(report)==['hole_clearance'] and drc_key.limited(report)['hidden']
    assert list(drc_key.extra(report,report,diagnostics))==[('hole_clearance','error','KiCad list is full')]
    assert not drc_key.new(report,report,diagnostics)


def test_own_clearance_of_pads(tmp_path):
    """The clearance of a pad beats every rule."""
    b = crowd(600)
    for fp in b.GetFootprints():
        for p in fp.Pads():
            p.SetLocalClearance(300000)
    assert drc_key.hidden(drc(save(b,tmp_path/'a',dict(min_hole_clearance=0)),*ALL))==['clearance']


@pytest.mark.parametrize('fault',[subprocess.TimeoutExpired('kicad-cli',1),subprocess.CalledProcessError(-11,'kicad-cli'),None])
def test_second_run_fails(tmp_path, monkeypatch, fault):
    pcb = save(crowd(300),tmp_path/'a')
    real = subprocess.run
    def run(command,**options):
        if Path(command[-1]).parent!=pcb.parent:
            assert options['timeout']==77
            if fault:
                raise fault
            return
        return real(command,**options)
    monkeypatch.setattr(subprocess,'run',run)
    report = drc(pcb,*ALL,timeout=77)
    assert drc_key.hidden(report)==['hole_clearance'] and count(report,'hole_clearance')==199


def test_no_room_for_the_copy(tmp_path, monkeypatch):
    pcb = save(crowd(300),tmp_path/'a')
    def full(*args,**options):
        raise OSError(28,'No space left on device')
    monkeypatch.setattr(drc_key.tempfile,'TemporaryDirectory',full)
    assert drc_key.hidden(drc(pcb,*ALL))==['hole_clearance']


def test_ignored_check_stays_ignored(tmp_path, runs):
    b = crowd(300)
    pad(b,5.9,90,'M')
    near(b)
    report = drc(save(b,tmp_path/'a',change=lambda s:s['rule_severities'].update(hole_clearance='ignore')),*ALL)
    assert not count(report,'hole_clearance') and len(runs)==1


def test_exclusions_of_the_project_stay(tmp_path):
    b,marks = crowd(300),[]
    for i in range(40):
        x,y = 5+i%20*4,90-i//20*40
        hole = pad(b,x,y,f'N{i}')
        for end in (y-8,y+7):
            pad(b,x+.9,end,f'T{i}',.6,.3)
        t = track(b,(x+.9,y-8),(x+.9,y+7),f'T{i}')
        marks.append([f'hole_clearance|{round((x+.9)*1e6)}|{y}000000|{t.m_Uuid.AsString()}|{hole.m_Uuid.AsString()}','agreed'])
    pcb = save(b,tmp_path/'a',change=lambda s:s.update(drc_exclusions=marks[:20]))
    report = drc(pcb,*ALL)
    assert Counter(v.get('excluded') for v in copper(report,'hole_clearance'))=={True:20,None:20}
    assert report['limited']==dict(types=['hole_clearance'],hidden=[])


def test_the_judged_fill(tmp_path, runs):
    """Neither the board nor its fill may differ because of the second run."""
    b = crowd(300)
    pad(b,40,90,'N')
    zone(b,38,88,50,98,'N')
    k.ZONE_FILLER(b).Fill(b.Zones())
    pad(b,45,93,'P')
    pcb = save(b,tmp_path/'a')
    raw = pcb.read_bytes()
    assert copper(drc(pcb,*ALL),'hole_clearance') and not copper(drc(pcb,*ALL,'--refill-zones'),'hole_clearance')
    assert pcb.read_bytes()==raw and '--refill-zones' in runs[-1] and len(runs)==4
    assert not copper(drc(pcb,*ALL,'--refill-zones','--save-board'),'hole_clearance')
    assert not {'--refill-zones','--save-board'}&set(runs[-1])
    text = pcb.read_text()
    assert text.encode()!=raw and '(allow_soldermask_bridges_in_footprints no)' in text and not pcb.with_suffix('.kicad_dru').exists()


def test_types_that_nothing_silences():
    """Full of tracks or fills: the report cannot say whether one more is new."""
    def report(name, severity='error', n=199):
        return dict(violations=[dict(type=name,severity=severity,description=str(i),items=[]) for i in range(n)],unconnected_items=[])
    for name in ('tracks_crossing','starved_thermal','track_width','items_not_allowed'):
        assert drc_key.hidden(report(name))==[name] and drc_key.hidden(report(name,n=198))==[]
        assert drc_key.extra(report(name),report(name),diagnostics) and not drc_key.extra(report(name,n=198),report(name),diagnostics)
    assert drc_key.hidden(report('clearance',n=498))==[] and drc_key.hidden(report('clearance',n=499))
    assert drc_key.hidden(report('isolated_copper','warning'))==[] and drc_key.hidden(report('isolated_copper'))==['isolated_copper']
    # The same board twice, and KiCad lists other findings. That is no change, but no proof for new copper either.
    one,two = report('track_width'),report('track_width')
    two['violations'][0]['description'] = 'another'
    two['violations'][0]['items'] = [dict(uuid='x')]
    assert not drc_key.new(two,one,diagnostics) and len(drc_key.extra(two,one,diagnostics))==2
    opens = dict(report('x',n=0),unconnected_items=report('unconnected_items',n=499)['violations'])
    assert drc_key.hidden(opens)==['unconnected_items']
    # The outlines of zones do not depend on tracks.
    assert drc_key.hidden(report('zones_intersect'))==[]
    # New errors of a type that was not full before remain new.
    assert drc_key.new(report('courtyards_overlap'),report('courtyards_overlap',n=1),diagnostics)


def test_objects_of_a_board():
    text = '''(kicad_pcb (net 1 "odd (via (uuid ") (footprint "x (segment" (tstamp 613917E7)
 (fp_poly (pts (arc (start 0 0) (mid 1 1) (end 2 0))) (width 0.1) (uuid "aaaaaaaa-0000-0000-0000-000000000001"))
 (pad "1" smd custom (primitives (gr_arc (start 0 0) (mid 1 1) (end 2 0) (width 0.1))) (uuid "aaaaaaaa-0000-0000-0000-000000000002")))
 (segment (start 0 0) (end 1 1) (width 0.2) (net "a)") (uuid "bbbbbbbb-0000-0000-0000-000000000001"))
 (arc locked (start 0 0) (mid 1 1) (end 2 0) (width 0.2) (tstamp bbbbbbbb-0000-0000-0000-000000000002))
 (via blind (at 1 1) (uuid "bbbbbbbb-0000-0000-0000-000000000003"))
 (zone (net 1) (uuid "bbbbbbbb-0000-0000-0000-000000000004") (polygon (pts (xy 0 0))))
 (zone (net 0) (uuid "aaaaaaaa-0000-0000-0000-000000000003") (keepout (tracks not_allowed)) (polygon))
 (gr_line (start 0 0) (end 1 1) (uuid "aaaaaaaa-0000-0000-0000-000000000004")))'''
    every,moving = drc_key.objects(text)
    assert len(every)==9 and every[0]=='00000000-0000-0000-0000-0000613917e7'
    assert sorted(moving)==sorted(i for i in every if i[0]=='b') and len(moving)==4


@pytest.mark.parametrize('raw,smooth,accepted',[(94,85,True),(85,94,False)])
def test_smoothing_behind_a_full_list(tmp_path, raw, smooth, accepted):
    """If smoothing removes an error of a track, KiCad lists one more of the old errors of the pads in its place."""
    from grid2 import select_paths
    b = crowd(300)
    for x,y,net in ((5,90,'T'),(5,97,'T'),(5.35,93.5,'M')):
        pad(b,x,y,net,.6,.3)
    src = save(b,tmp_path/'src')
    out = tmp_path/'out'
    out.mkdir()
    pcb = Path(shutil.copy(src,out))
    shutil.copy(src.with_suffix('.kicad_pro'),out)
    # In steps of 0.05 mm. The pad M is at 107.
    files = {name:f'T 200 100 1800 0 {x} 1820 0 {x} 1920 0 100 1940 0\n' for name,x in (('paths.raw',raw),('paths',smooth))}
    for name,text in files.items():
        (out/name).write_text(text)
    select_paths(src,out,pcb,k.LoadBoard(str(pcb)),dict(origin=[0,0],via_mm=.6,drill_mm=.3,contact_refs=[]))
    assert json.loads((out/'smoothing.json').read_text())['accepted']==accepted
    assert json.loads((out/'refill.json').read_text())['limited']['types']==['hole_clearance']
    assert (out/'paths').read_text()==files['paths' if accepted else 'paths.raw']


def opening(b, kind):
    """A pad S with a larger opening in the mask, which has no copper of its own."""
    s = pad(b,7,93.5,'S',1,.5)
    fp = s.GetParentFootprint()
    if kind=='pad':
        o = pad(b,8,93.5,'',fp=fp)
        o.SetAttribute(k.PAD_ATTRIB_SMD)
        o.SetShape(k.PAD_SHAPE_RECTANGLE)
        o.SetSize(mm(4,2))
    elif kind=='text':
        o = k.PCB_TEXT(fp)
        o.SetText('HHHH')
        o.SetTextSize(mm(2,2))
        o.SetPosition(mm(8.5,93.5))
        fp.Add(o)
    else:
        owner = fp if kind=='graphic' else b
        o = k.PCB_SHAPE(owner,k.SHAPE_T_RECT)
        o.SetFilled(True)
        o.SetWidth(0)
        o.SetStart(mm(6,92.5))
        o.SetEnd(mm(10,94.5))
        owner.Add(o)
    if kind=='pad':
        layers = k.LSET()
        layers.AddLayer(k.F_Mask)
        o.SetLayerSet(layers)
    else:
        o.SetLayer(k.F_Mask)
    return s,o


@pytest.mark.parametrize('kind,pairs',[('graphic',20),('graphic',300),('text',300),('pad',300),('board',300)])
def test_smoothing_over_an_opening_in_the_mask(tmp_path, kind, pairs):
    """The second run says nothing about an opening in a footprint, and names the wrong objects for others."""
    from grid2 import select_paths
    b = crowd(pairs)
    for p in b.GetPads():
        p.SetLocalSolderMaskMargin(100000)
    opening(b,kind)
    pad(b,12,90,'T',.6,.3)
    pad(b,12,97,'T',.6,.3)
    src = save(b,tmp_path/'src',dict(min_hole_clearance=0))
    out = tmp_path/'out'
    out.mkdir()
    pcb = Path(shutil.copy(src,out))
    shutil.copy(src.with_suffix('.kicad_pro'),out)
    files = {name:f'T 200 240 1800 0 {x} 1810 0 {x} 1930 0 240 1940 0\n' for name,x in (('paths.raw',235),('paths',180))}
    for name,text in files.items():
        (out/name).write_text(text)
    select_paths(src,out,pcb,k.LoadBoard(str(pcb)),dict(origin=[0,0],via_mm=.6,drill_mm=.3,contact_refs=[]))
    assert json.loads((out/'smoothing.json').read_text())==dict(accepted=False,new_checks=['solder_mask_bridge'])
    assert (out/'paths').read_text()==files['paths.raw']
    lost = ['solder_mask_bridge']
    assert json.loads((out/'refill.json').read_text()).get('limited')==(dict(types=lost,hidden=lost) if pairs==300 else None)


def window(b, x, y, u, v):
    """An opening in the mask that is drawn on the board."""
    o = k.PCB_SHAPE(b,k.SHAPE_T_RECT)
    o.SetFilled(True)
    o.SetWidth(0)
    o.SetStart(mm(x,y))
    o.SetEnd(mm(u,v))
    o.SetLayer(k.F_Mask)
    return add(b,o)


def under_a_window(pairs):
    """So many pairs of tracks of different nets under one opening. KiCad finds fault with each of them."""
    b = crowd(1)
    for p in b.GetPads():
        p.SetLocalSolderMaskMargin(-100000)
    for i in range(2*pairs):
        x,y = 3+i%60*1.8,20+i//60*4
        add(b,k.NETINFO_ITEM(b,f'W{i}'))
        track(b,(x,y),(x,y+3),f'W{i}')
    o = window(b,2,19,112,20+2*pairs//60*4+4)
    return b,o


def whole(*openings):
    found = drc_key.Openings({o.m_Uuid.AsString():None for o in openings})
    found.whole = True
    return found


def test_errors_behind_the_list_about_an_opening(tmp_path, runs):
    """A run without the openings shows what the others do not: a pad whose own opening reaches a track."""
    b,o = under_a_window(120)
    pad(b,30,90,'T',1,.5).SetLocalSolderMaskMargin(300000)
    add(b,k.NETINFO_ITEM(b,'U'))
    near = track(b,(30.75,85),(30.75,95),'U')
    pcb = save(b,tmp_path/'src',dict(min_hole_clearance=0))
    report = drc(pcb)
    assert len(runs)==3 and report['apart']==['solder_mask_bridge']
    assert drc_key.hidden(report)==['solder_mask_bridge']
    assert near.m_Uuid.AsString() in names(copper(report,'solder_mask_bridge'))
    ids = whole(o)
    clear = drc_key.outside(report,ids)
    assert not drc_key.hidden(clear) and drc_key.hidden(report)
    assert [near.m_Uuid.AsString() in names([v]) for v in clear['violations'] if v['type']=='solder_mask_bridge']==[True]


def test_a_new_error_is_seen_beside_a_full_list_about_an_opening(tmp_path):
    """Only with the openings named by the caller, and only when the report before could be told apart."""
    def report(x):
        b,o = under_a_window(120)
        pad(b,30,90,'T',1,.5).SetLocalSolderMaskMargin(300000)
        add(b,k.NETINFO_ITEM(b,'U'))
        track(b,(x,85),(x,95),'U')
        return drc(save(b,tmp_path/str(x),dict(min_hole_clearance=0))),whole(o)
    checks = lambda r:Counter(v['type'] for v in r['violations'] if v['severity']=='error')
    far,ids = report(32)
    near,more = report(30.75)
    ids.update(more)
    part = drc_key.Openings(ids)
    assert not drc_key.extra(far,far,checks,ids)
    assert drc_key.extra(near,far,checks,ids)==Counter(solder_mask_bridge=1)
    assert not drc_key.extra(far,near,checks,ids)
    assert drc_key.extra(far,far,checks) and drc_key.extra(far,far,checks,part)          # nothing known about the openings, or not all
    blind = {key:value for key,value in far.items() if key!='apart'}
    assert drc_key.extra(far,blind,checks,ids)
    assert drc_key.extra(blind,far,checks,ids)


@pytest.mark.parametrize('pairs',[20,120])
def test_copper_is_optimized_beside_an_opening(tmp_path, pairs):
    """A large opening fills the list of KiCad. Tracks beside it still get straight, those in it stay as they are."""
    import optimize
    from freeze import capture
    b,o = under_a_window(pairs)
    steps = [(20,80),(21,80),(21,81),(22,81),(22,82),(23,82),(23,83),(24,83),(24,84),(30,84)]
    for net,up in (('T',0),('N',-16)):                        # N lies in an opening of its own
        for x,y in (steps[0],steps[-1]):
            pad(b,x,y+up,net,.8,.4)
        for start,end in zip(steps,steps[1:]):
            track(b,(start[0],start[1]+up),(end[0],end[1]+up),net)
    window(b,18,62,32,70)
    pcb = save(b,tmp_path/'src',dict(min_hole_clearance=0))
    (tmp_path/'profile.json').write_text('{}')
    (tmp_path/'frozen.json').write_text(json.dumps(capture(b,[])))
    done = subprocess.run([sys.executable,'-B',optimize.__file__,pcb,tmp_path/'out','--profile',tmp_path/'profile.json',
                           '--frozen',tmp_path/'frozen.json'],text=True,capture_output=True,timeout=300)
    assert done.returncode in (0,2),done.stdout+done.stderr
    result = k.LoadBoard(str(tmp_path/'out/report'/pcb.name))
    def path(board,net):
        return sorted(sorted(((t.GetStart().x,t.GetStart().y),(t.GetEnd().x,t.GetEnd().y))) for t in board.GetTracks() if t.GetNetname()==net)
    assert len(path(result,'T'))<=3,done.stdout
    if pairs==120:                                            # else KiCad has listed all, and nothing about that opening
        assert path(result,'N')==path(b,'N')
    assert not drc_key.new(plain(tmp_path/'out/report'/pcb.name,*ALL),plain(pcb,*ALL),lambda r:Counter(v['type'] for v in r['violations']))


def mask_errors(pcb, folder, big):
    """What KiCad says about the mask without the large opening that fills its list."""
    b = k.LoadBoard(str(pcb))
    for g in list(b.GetDrawings()):
        if g.m_Uuid.AsString()==big:
            b.Delete(g)
    folder.mkdir()
    k.SaveBoard(str(folder/'a.kicad_pcb'),b)
    shutil.copy(pcb.with_suffix('.kicad_pro'),folder)
    return copper(plain(folder/'a.kicad_pcb',*ALL),'solder_mask_bridge')


def optimized(pcb, folder, *args, power=None):
    import optimize
    from freeze import capture
    (folder/'profile.json').write_text(json.dumps(dict(power_widths=power) if power else {}))
    (folder/'frozen.json').write_text(json.dumps(capture(k.LoadBoard(str(pcb)),[])))
    done = subprocess.run([sys.executable,'-B',optimize.__file__,pcb,folder/'out','--profile',folder/'profile.json',
                           '--frozen',folder/'frozen.json',*args],text=True,capture_output=True,timeout=300)
    assert done.returncode in (0,2),done.stdout+done.stderr
    return folder/'out/report'/pcb.name


@pytest.mark.parametrize('mode',['own','repeated','empty'])
def test_openings_with_the_same_id_are_all_guarded(tmp_path, mode):
    """Boards of KiCad 5 repeat IDs. A track must not enter the opening whose ID another one has as well."""
    b,o = under_a_window(120)
    add(b,k.NETINFO_ITEM(b,'Q'))
    track(b,(25,79),(25,80.5),'Q')
    for x,y in ((20,80),(30,84)):
        pad(b,x,y,'T',.8,.4)
    around = [(20,80),(20,83),(21,83),(21,84),(30,84)]
    for start,end in zip(around,around[1:]):
        track(b,start,end,'T')
    ids = [window(b,*box).m_Uuid.AsString() for box in ((21.5,79.8,25.2,82.5),(60,90,62,92))]
    pcb = save(b,tmp_path/'src',dict(min_hole_clearance=0))
    text = pcb.read_text()
    for name in ids if mode!='own' else ():
        text = text.replace(name,ids[0] if mode=='repeated' else drc_key.EMPTY)
    pcb.write_text(text)
    big = o.m_Uuid.AsString()
    assert not mask_errors(pcb,tmp_path/'before',big)
    assert not mask_errors(optimized(pcb,tmp_path),tmp_path/'after',big)


def test_a_pour_does_not_grow_towards_an_opening(tmp_path):
    """With a distance between mask and copper in the rules KiCad finds fault before the pour reaches the opening."""
    b,o = under_a_window(120)
    add(b,k.NETINFO_ITEM(b,'Q'))
    track(b,(15,80.5),(15,81.5),'Q')
    for x in (8,22):
        pad(b,x,88,'T',.8,.4)
    around = [(8,88),(8,82.5),(22,82.5),(22,88)]
    for start,end in zip(around,around[1:]):
        track(b,start,end,'T')
    pad(b,30,85,'GND',1,.5)
    window(b,10,80,20,82)
    zone(b,5,82.08,35,95,'GND').SetLocalClearance(200000)
    k.ZONE_FILLER(b).Fill(b.Zones())
    pcb = save(b,tmp_path/'src',dict(min_hole_clearance=0,solder_mask_to_copper_clearance=.1))
    big = o.m_Uuid.AsString()
    assert not mask_errors(pcb,tmp_path/'before',big)
    assert not mask_errors(optimized(pcb,tmp_path),tmp_path/'after',big)


def test_names_of_openings(tmp_path):
    """No finding about copper may pass for one about an opening, and every opening keeps its place."""
    from optimize import bad_masks
    b = k.BOARD()
    p = pad(b,30,30,'P')
    ids = [window(b,x,1,x+1,2).m_Uuid.AsString() for x in (1,3,5,7,9)]
    pcb = save(b,tmp_path/'src')
    text = pcb.read_text()
    for i,name in ((1,ids[0]),(2,p.m_Uuid.AsString()),(3,drc_key.EMPTY)):
        text = text.replace(ids[i],name)
    pcb.write_text(text)
    full = dict(violations=[],apart=['solder_mask_bridge'])
    found = bad_masks(k.LoadBoard(str(pcb)),full)
    assert found.whole and len(found)==5
    assert {name for name in found if ' ' not in name}=={ids[0],ids[4]}
    boxes = dict(found)
    found.join({ids[0]:(k.F_Cu,0,0,1,1),'new':(k.F_Cu,0,0,2,2)}).join({ids[0]:(k.F_Cu,0,0,3,3)})
    assert len(found)==8 and boxes.items()<=found.items() and 'new' not in found    # areas of contacts replace nothing
    assert not bad_masks(k.LoadBoard(str(pcb)),dict(violations=[]))


def test_place_of_openings():
    from optimize import bad_masks
    full = dict(violations=[],apart=['solder_mask_bridge'])
    def found(b):
        rows = bad_masks(b,full)
        return rows.whole,[tuple(v/1e6 for v in row[1:]) for row in rows.values()]
    b = k.BOARD()
    window(b,10,10,12,12)
    rules = b.GetDesignSettings()
    rules.m_SolderMaskToCopperClearance,rules.m_SolderMaskMinWidth,rules.m_SolderMaskExpansion = 100000,200000,300000
    (known,(box,)) = found(b)
    assert known and box[0]<=9.4 and box[3]>=12.6
    b = k.BOARD()
    t = k.PCB_TEXTBOX(b)                                      # its text is longer than the frame
    t.SetLayer(k.F_Mask)
    t.SetStart(mm(60,62))
    t.SetEnd(mm(66,64))
    t.SetTextSize(mm(1.5,1.5))
    t.SetText('HHHH\n'*6)
    add(b,t)
    (known,(box,)) = found(b)
    assert known and box[1]<57 and box[3]>69
    table = k.PCB_TABLE(b,100000)                             # nobody knows its size
    table.SetLayer(k.F_Mask)
    add(b,table)
    assert not found(b)[0]


def test_an_opening_beside_a_diagonal(tmp_path):
    """An opening in the box around a track, but far from the track, does not stop the work on the board."""
    b,o = under_a_window(120)
    steps = [(20+i//2+i%2,70+i//2) for i in range(31)]
    for x,y in (steps[0],steps[-1]):
        pad(b,x,y,'T',.8,.4)
    for start,end in zip(steps,steps[1:]):
        track(b,start,end,'T')
    window(b,32,71,33,72)
    pcb = save(b,tmp_path/'src',dict(min_hole_clearance=0))
    result = k.LoadBoard(str(optimized(pcb,tmp_path)))
    assert sum(t.GetNetname()=='T' for t in result.GetTracks())<=3


def test_contact_areas_replace_no_opening(tmp_path):
    """The stored area of a contact has the ID of its opening, but is smaller than what must be watched."""
    import contacts
    b,o = under_a_window(120)
    add(b,k.NETINFO_ITEM(b,'Q'))
    track(b,(15,80.5),(15,81.5),'Q')
    for x in (8,22):
        pad(b,x,88,'T',.8,.4)
    around = [(8,88),(8,82.6),(22,82.6),(22,88)]
    for start,end in zip(around,around[1:]):
        track(b,start,end,'T')
    pad(b,30,85,'GND',1,.5)
    w = window(b,10,80,20,82)
    area = zone(b,9.95,79.95,20.05,82.05)
    area.SetZoneName(contacts.PREFIX+w.m_Uuid.AsString())
    area.SetDoNotAllowTracks(False)
    area.SetDoNotAllowPads(False)
    area.SetDoNotAllowVias(True)
    area.SetDoNotAllowZoneFills(True)
    zone(b,5,82.08,35,95,'GND').SetLocalClearance(200000)
    k.ZONE_FILLER(b).Fill(b.Zones())
    pcb = save(b,tmp_path/'src',dict(min_hole_clearance=0,solder_mask_to_copper_clearance=.1))
    big = o.m_Uuid.AsString()
    assert not mask_errors(pcb,tmp_path/'before',big)
    assert not mask_errors(optimized(pcb,tmp_path),tmp_path/'after',big)


@pytest.mark.parametrize('open',[False,True])
def test_an_open_track_does_not_widen_into_an_opening(tmp_path, open):
    """The opening of a track grows with it. In a full list nobody would hear of the one it meets."""
    b,o = under_a_window(120)
    add(b,k.NETINFO_ITEM(b,'Q'))
    track(b,(24,80),(24.6,80),'Q')
    window(b,23.5,79.8,25.1,80.3)
    for x,y in ((20,80),(30,84)):
        pad(b,x,y,'T',.8,.4)
    around = [(20,80),(20,82),(30,82),(30,84)]
    for start,end in zip(around,around[1:]):
        t = track(b,start,end,'T')
        t.SetHasSolderMask(open)
        if open:
            t.SetLocalSolderMaskMargin(1300000)
    pcb = save(b,tmp_path/'src',dict(min_hole_clearance=0))
    big = o.m_Uuid.AsString()
    assert not mask_errors(pcb,tmp_path/'before',big)
    result = optimized(pcb,tmp_path,'--class-widths',power=dict(T=1.))
    assert not mask_errors(result,tmp_path/'after',big)
    assert {t.GetWidth() for t in k.LoadBoard(str(result)).GetTracks() if t.GetNetname()=='T'}=={200000 if open else 1000000}


def test_repeated_ids_without_a_full_list(tmp_path):
    from optimize import bad_masks
    b = k.BOARD()
    ids = [window(b,x,1,x+1,2).m_Uuid.AsString() for x in (1,3)]
    pcb = save(b,tmp_path/'src')
    pcb.write_text(pcb.read_text().replace(ids[1],ids[0]))
    found = bad_masks(k.LoadBoard(str(pcb)),dict(violations=[dict(type='solder_mask_bridge',items=[dict(uuid=ids[0])])]))
    boxes = dict(found)
    assert not found.whole and sorted(round(row[1]/1e6) for row in boxes.values())==[1,3]
    found.join({ids[0]:(k.F_Cu,0,0,1,1),'new':(k.F_Cu,0,0,2,2)})
    assert boxes.items()<=found.items() and 'new' in found


def test_an_open_power_track_on_four_layers(tmp_path):
    """Its width follows the class there, and it keeps its opening."""
    b = crowd(1)
    b.SetCopperLayerCount(4)
    for x in (20,50):
        pad(b,x,80,'+12V',1.6,.8)
    t = track(b,(20,80),(50,80),'+12V')
    t.SetWidth(400000)
    t.SetHasSolderMask(True)
    pcb = save(b,tmp_path/'src',dict(min_hole_clearance=0))
    data = json.loads(pcb.with_suffix('.kicad_pro').read_text())
    data['net_settings']['classes'].append(dict(data['net_settings']['classes'][0],name='Power',track_width=1.,priority=0))
    data['net_settings']['netclass_patterns'] = [dict(netclass='Power',pattern='+12V')]
    pcb.with_suffix('.kicad_pro').write_text(json.dumps(data))
    rows = [t for t in k.LoadBoard(str(optimized(pcb,tmp_path))).GetTracks()]
    assert rows and all(t.HasSolderMask() for t in rows)


def test_an_open_track_keeps_its_opening(tmp_path):
    b = crowd(1)
    steps = [(20,80),(21,80),(21,81),(22,81),(22,82),(30,82)]
    for x,y in (steps[0],steps[-1]):
        pad(b,x,y,'M',.8,.4)
    for start,end in zip(steps,steps[1:]):
        track(b,start,end,'M').SetHasSolderMask(True)
    pcb = save(b,tmp_path/'src',dict(min_hole_clearance=0))
    result = k.LoadBoard(str(optimized(pcb,tmp_path)))
    assert [t.HasSolderMask() for t in result.GetTracks()]==[True]*5


def test_smoothing_of_a_region_ends_beside_an_opening(tmp_path):
    """The check of the finished board sets aside the same findings as the one before it."""
    import straighten
    b,o = under_a_window(120)
    steps = [(20,80),(21,80),(21,81),(22,81),(22,82),(23,82),(23,83),(24,83),(24,84),(30,84)]
    for x,y in (steps[0],steps[-1]):
        pad(b,x,y,'T',.8,.4)
    for start,end in zip(steps,steps[1:]):
        track(b,start,end,'T')
    pcb = save(b,tmp_path/'src',dict(min_hole_clearance=0))
    out = tmp_path/'out'
    straighten.run(pcb,out,dict(net='T'),{},{},{},lambda *args,**options:None,k.LoadBoard(str(pcb)))
    assert json.loads((out/'summary.json').read_text())['accepted']


def test_ground_vias_beside_an_opening(tmp_path):
    import stitch
    b,o = under_a_window(120)
    pad(b,30,85,'GND',1,.5)
    for layer in (k.F_Cu,k.B_Cu):
        zone(b,5,75,60,95,'GND').SetLayer(layer)
    k.ZONE_FILLER(b).Fill(b.Zones())
    pcb = save(b,tmp_path/'src',dict(min_hole_clearance=0))
    out = tmp_path/'out'
    stitch.run(pcb,out,dict(limit=3,via_mm=.6,drill_mm=.3),{},dict(signal_check={}),{},lambda *args,**options:None,k.LoadBoard(str(pcb)))
    assert len(json.loads((out/'summary.json').read_text())['added'])==3
    assert not mask_errors(out/'report'/pcb.name,tmp_path/'after',o.m_Uuid.AsString())


def test_error_that_names_no_track(tmp_path):
    """KiCad may name an opening in the mask and a pad for an error that a track has caused."""
    b = crowd(1)
    first = [p.m_Uuid.AsString() for p in b.GetPads()]
    def report(folder, ids, n):
        row = dict(type='solder_mask_bridge',severity='error',description='bridge')
        rows = [dict(row,items=[dict(uuid=i,description=str(j)) for i in first]) for j in range(n)]
        rows.append(dict(row,items=[dict(uuid=i,description=i) for i in ids]))
        file = folder/'drc.json'
        file.write_text(json.dumps(dict(source='a.kicad_pcb',violations=rows,unconnected_items=[])))
        return drc_key.load(file)
    save(b,tmp_path/'plain')
    row = report(tmp_path/'plain',first,0)['violations'][0]
    assert row['fixed']
    for kind in ('graphic','text','pad','board'):
        s,o = opening(b,kind)
        save(b,tmp_path/kind)
        now = report(tmp_path/kind,[s.m_Uuid.AsString(),o.m_Uuid.AsString()],150)
        old = report(tmp_path/kind,first,198)
        assert not now['violations'][-1].get('fixed')
        assert ('solder_mask_bridge',) in {key[:1] for key in drc_key.extra(now,old,diagnostics)}
        assert not drc_key.hidden(now) and drc_key.hidden(old)


@pytest.mark.parametrize('text,found',[
    ('(fp_line (start 0 0) (end 1 1) (layer F.Mask) (width 0.1))',True),('(gr_text "x" (at 0 0) (layer "B.Mask" knockout)',True),
    ('(pad "" smd rect (at 0 0) (size 1 1) (layers "F.Paste" "F.Mask"))',True),
    ('(pad "1" thru_hole circle (at 0 0) (layers *.Cu *.Mask))',False),('(fp_rect (layers "F.Cu" "F.Mask"))',False),
    ('(1 "F.Mask" user) (stackup (layer "F.Mask" (type "Top Solder Mask") (thickness 0.01)))',False)])
def test_openings_in_the_text_of_a_board(text, found):
    assert bool(drc_key.OPENING.search(text))==found


def test_width_decisions(tmp_path):
    b = crowd(300)
    near(b)
    pcb = save(b,tmp_path/'a')
    report = drc(pcb,*ALL)
    file = pcb.with_name('drc.json')
    assert class_widths.too_close(pcb,file)==0
    base = class_widths.problems(pcb,file)
    report['limited']['hidden'] = ['hole_clearance']
    file.write_text(json.dumps(report))
    # The pads of the board alone may fill the list. That is no reason to give up a route.
    assert class_widths.too_close(pcb,file)==0 and class_widths.problems(pcb,file)==base
    # Other findings in the same full list must not decide between two widths.
    way = next(t.m_Uuid.AsString() for t in b.GetTracks())
    report['violations'] += [dict(type='hole_clearance',severity='error',description='',items=[dict(uuid=way)])]*7
    file.write_text(json.dumps(report))
    assert class_widths.problems(pcb,file)==base+199 and class_widths.too_close(pcb,file)==7


def test_tracks_below_a_minimum_fill_a_list():
    thin,wide = (dict(type='track_width',severity='error',description=f'({a} 0,5000 mm; {b} mm)',items=[dict(uuid=b)])
                 for a,b in (('min','0,2000'),('max','0,6000')))
    report = lambda *rows:dict(violations=list(rows),unconnected_items=[])
    assert not class_widths.hidden(report(*[thin]*199)) and class_widths.hidden(report(*[thin]*198,wide))==['track_width']
    cut = dict(report(*[thin]*199),limited=dict(types=['clearance','track_width'],hidden=['clearance','track_width']))
    assert class_widths.hidden(cut)==['clearance']


@pytest.mark.parametrize('told',[False,True])
def test_finishing_behind_a_full_list(tmp_path, monkeypatch, told):
    """A list that may hide errors of tracks forbids changes of copper only. told: a run without the opening names the rest."""
    from finish import Finish
    if not told:
        monkeypatch.setattr(drc_key,'quiet',lambda *args:None)
    b = crowd(300)
    for p in b.GetPads():
        p.SetLocalSolderMaskMargin(100000)
    opening(b,'board')
    text = k.PCB_TEXT(b)
    text.SetText('small')
    text.SetLayer(k.F_SilkS)
    text.SetPosition(mm(60,60))
    text.SetTextSize(mm(.6,.6))
    text.SetTextThickness(100000)
    b.Add(text)
    src = save(b,tmp_path/'src',dict(min_hole_clearance=0,min_text_height=.8))
    work = Finish(src,tmp_path/'out',dict(steps=['silk']))
    assert drc_key.hidden(work.report)==['solder_mask_bridge'] and work.now['types'].get('text_height')
    work.run(None)
    assert [(row['stage'],row['status']) for row in work.history if row['stage']=='text']==[('text','accepted')]
    assert not work.copper and (tmp_path/'out/result'/src.name).is_file()
    assert ('apart' in work.report)==told
    assert work.trial('thermals',lambda b,p:dict(text=True))[2]==([] if told else ['solder_mask_bridge'])


def test_placement_with_a_full_list():
    """Where parts move, errors between pads count, and a full list of them cannot be compared."""
    rows = [dict(type='hole_clearance',severity='error',fixed=True)]*199
    assert drc_key.cut_errors(dict(violations=rows,unconnected_items=[]))==['hole_clearance']
    assert not drc_key.cut_errors(dict(violations=rows[1:],unconnected_items=[]))
    assert not drc_key.cut_errors(dict(violations=[dict(type='silk_overlap',severity='warning')]*199,unconnected_items=[]))


def test_report_says_it(tmp_path):
    root = Path(__file__).resolve().parents[1]
    for name,pairs in (('full',300),('room',90)):
        pcb = save(crowd(pairs),tmp_path/name)
        run = subprocess.run([sys.executable,'-B',root/'src/assist.py',pcb,tmp_path/name/'report'],capture_output=True,text=True)
        assert run.returncode==2,run.stderr
        html = (tmp_path/name/'report/index.html').read_text()
        result = json.loads((tmp_path/name/'report/metrics.json').read_text())['active']['drc']
        assert ('KiCad listing may be capped' in html)==('KiCad listing may be capped: hole_clearance' in run.stdout)==(name=='full')
        assert result.get('limited')==(dict(types=['hole_clearance'],hidden=[]) if name=='full' else None)
        assert result['errors']>=min(2*pairs,199)
