"""Boards where a track cannot leave the bounding box of a pad or its centre, and the tries that help them."""
from io import StringIO
import json

import pcbnew as k
import pytest

import class_widths
import exact_pads
import grid2
import run_state
from board_rules import rule_gap
from grid_rules import settings
from test_class_widths import FULL, POWER, binary, board, read, route  # noqa: F401
from test_spokes import mm

FAILED = 'unreachable'


def smd(b, ref, net, x, y, w, h, angle=0, number='1', fp=None):
    if fp is None:
        fp = k.FOOTPRINT(b)
        fp.SetReference(ref)
        fp.SetPosition(mm(x,y))
        b.Add(fp)
    p = k.PAD(fp)
    p.SetAttribute(k.PAD_ATTRIB_SMD)
    p.SetShape(k.PAD_SHAPE_RECTANGLE)
    p.SetSize(mm(w,h))
    p.SetLayerSet(k.PAD.SMDMask())
    p.SetNumber(number)
    p.SetPosition(mm(x,y))
    p.SetOrientation(k.EDA_ANGLE(angle,k.DEGREES_T))
    if net:
        p.SetNet(b.FindNet(net))
    fp.Add(p)
    return p


def edit(path, change, clearance=None):
    """The board of test_class_widths with other pads."""
    b = k.LoadBoard(str(path.with_name('draft.kicad_pcb')))  # pcbnew keeps the project of a path that it has loaded
    change(b)
    project = path.with_suffix('.kicad_pro')
    data = json.loads(project.read_text())
    if clearance:
        data['net_settings']['classes'][0]['clearance'] = clearance
    k.SaveBoard(str(path),b,True)
    project.write_text(json.dumps(data))
    return path


def tilted(b):
    """Three pins of a package at 45 degrees. 0.5 mm apart, but their bounding boxes lie on each other."""
    fp = None
    for n,net in enumerate(('SIG','VCC','ALONE')):
        shift = (n-1)*.5/2**.5
        p = smd(b,'U1',net,10+shift,6+shift,1.5,.25,45,str(n+1),fp)
        fp = p.GetParentFootprint()


def hooked(b):
    """The box of the custom pad covers the pad of VCC, its copper does not."""
    p = smd(b,'J1','SIG',10,5,.5,.5)
    p.SetShape(k.PAD_SHAPE_CUSTOM)
    p.SetAnchorPadShape(k.F_Cu,k.PAD_SHAPE_RECTANGLE)
    bar = k.VECTOR_VECTOR2I()
    for x,y in ((0,-.25),(3,-.25),(3,3),(2.5,3),(2.5,.25),(0,.25)):
        bar.append(mm(x,y))
    p.AddPrimitivePoly(k.F_Cu,bar,0,True)
    smd(b,'J2','VCC',11,7,.6,.6)


def rounded(b):
    """The centre is 0.25 mm from the pad of VCC, enough for 0.1 mm. Rounded to the grid it is only 0.23 mm away."""
    smd(b,'J1','SIG',10,5.02,2,.1)
    smd(b,'J2','VCC',10,4.47,.4,.6)


def crossed(b):
    """A pad of SIG lies on the plated pin of VCC, as when two footprints are drawn for one place."""
    smd(b,'R1','SIG',3,4,.7,.7)


def slot(b):
    """SIG leaves through 0.44 mm between two pads. 0.1 mm wide needs 0.5 mm with the default gap, 0.4 mm with 0.15 mm."""
    smd(b,'J1','SIG',10,6,.1,.2)
    for ref,x,y,w,h in (('W1',9.03,6.5,1.5,3),('W2',10.97,6.5,1.5,3),('W3',10,4.25,3.44,1.2)):
        smd(b,ref,None,x,y,w,h)
    back = k.LSET()
    back.AddLayer(k.B_Cu)
    smd(b,'W4',None,10,6.5,4,4).SetLayerSet(back)


def tries(out):
    return [(t['width_mm'],t.get('exact_pads',False),t.get('gap_mm'),t.get('failed')) for t in read(out/'routed-width.json')['tries']]


def clean(out):
    active = read(out/'report/metrics.json')['active']['drc']
    return active['errors'],active['opens']


@pytest.mark.parametrize('change',[tilted,hooked,rounded])
def test_pads_that_only_looked_blocked(route, tmp_path, change, capfd):
    src = edit(board(tmp_path/'a'),change)
    out = route(src)
    assert tries(out)==[(.2,False,None,FAILED),(.1,False,None,FAILED),(.1,False,None,FAILED),(.2,True,None,None)]
    assert clean(out)==(0,0)
    assert read(out/'grid2.json')['exact_pads'] is True and read(out/'grid2.json')['gap_mm']<.21
    assert 'real pad outlines' in capfd.readouterr().out


def test_a_pad_on_another_one_is_left_out(route, tmp_path, capfd):
    src = edit(board(tmp_path/'a'),crossed)
    b = k.LoadBoard(str(src))
    assert [f'{a.GetNetname()} {c.GetNetname()}' for a,c in exact_pads.overlaps(b)] in (['SIG VCC'],['VCC SIG'])
    out = route(src)
    assert read(out/'routed-width.json')['tries'][-1]['skipped']==['R1.1 (SIG)']
    assert clean(out)[1]==1 and {'SIG','VCC'}=={t.GetNetname() for t in k.LoadBoard(str(out/src.name)).GetTracks()}
    said = capfd.readouterr().out
    assert 'R1.1 (SIG)' in said and 'C.1 (VCC)' in said and 'left without a track' in said


def test_net_ties_and_the_same_net_are_no_overlap(tmp_path):
    b = k.LoadBoard(str(board(tmp_path/'a')))
    smd(b,'R1','VCC',3,4,.7,.7)
    assert exact_pads.overlaps(b)==[]
    tie = smd(b,'T1','SIG',10,15,1,1).GetParentFootprint()
    smd(b,'T1','VCC',10.5,15,1,1,number='2',fp=tie)
    assert len(exact_pads.overlaps(b))==1
    tie.AddNetTiePadGroup('1,2')
    assert exact_pads.overlaps(b)==[]


def test_clearance_of_the_board_rules(route, tmp_path):
    src = edit(board(tmp_path/'a',default=.1),slot,.15)
    assert rule_gap(k.LoadBoard(str(src)))==.15
    out = route(src)
    assert tries(out)==[(.1,False,None,FAILED),(.1,True,None,FAILED),(.1,True,.15,None)]
    assert .15<=read(out/'grid2.json')['gap_mm']<.2 and clean(out)==(0,0)
    # A gap set by hand stays.
    with pytest.raises(ValueError,match='J1.1'):
        route(src,dict(gap_mm=.2),name='typed')
    assert len(read(tmp_path/'typed/routed-width.json')['tries'])==1  # and the last one, no third with a smaller gap


def test_no_smaller_clearance_without_a_rule(route, tmp_path):
    src = edit(board(tmp_path/'a',default=.1),slot)
    assert rule_gap(k.LoadBoard(str(src)))==.2
    with pytest.raises(ValueError,match=r'Routing failed \(2\)'):
        route(src)


def test_only_after_every_width_and_only_for_a_blocked_pad(tmp_path):
    b = k.LoadBoard(str(board(tmp_path/'a')))
    cfg = settings({})
    bad,exact = dict(failed=FAILED),dict(failed=FAILED,exact_pads=True)
    more = lambda *rows,own=False,**kw:grid2.further(b,{**cfg,**kw},list(rows),own)
    assert more(bad,bad)==dict(exact_pads=True)
    assert more(bad,dict(failed='passes')) is None and more(dict(problems=3),bad) is None and more({},bad) is None
    assert more(bad,exact) is None  # the class asks for the 0.2 mm that were tried
    assert more(bad,exact,gap_mm=.3)==dict(exact_pads=True,gap_mm=.2)
    assert more(bad,exact,own=True,gap_mm=.3) is None
    assert more(bad,dict(exact,gap_mm=.2),gap_mm=.3) is None


def test_a_pause_in_an_added_try(route, tmp_path, monkeypatch):
    src = edit(board(tmp_path/'a'),rounded)
    real = run_state.engine
    def pause(command,out,limit=7200,**extra):
        if 'alt ' in (out/'input').read_text():
            raise SystemExit(run_state.PAUSED)
        return real(command,out,limit,**extra)
    monkeypatch.setattr(run_state,'engine',pause)
    with pytest.raises(SystemExit):
        route(src,name='paused')
    seen = []
    def go(command,out,limit=7200,**extra):
        seen.append((command[3],'alt ' in (out/'input').read_text()))
        monkeypatch.delenv('PCB_PREVIOUS')
        return real(command,out,limit,**extra)
    monkeypatch.setattr(run_state,'engine',go)
    monkeypatch.setenv('PCB_PREVIOUS',str(tmp_path/'paused'))
    out = route(src,name='resumed')
    assert seen==[('200',True)] and len(tries(out))==4 and clean(out)==(0,0)


def rows(b, **cfg):
    stream = StringIO()
    grid2.export(b,settings(cfg),stream)
    return stream.getvalue().splitlines()


def test_ordinary_input_is_unchanged(tmp_path):
    """Boxes of the pads and one node each, as before."""
    b = k.LoadBoard(str(edit(board(tmp_path/'a'),tilted)))
    usual = rows(b)
    assert usual==rows(b,exact_pads=False) and not any(row.startswith(('alt','crossed')) for row in usual)
    assert sum(row.startswith('s ') for row in usual)==len(b.GetPads())
    exact = rows(b,exact_pads=True)
    assert [row for row in exact if row.startswith(('n ','p '))]==[row for row in usual if row.startswith(('n ','p '))]
    assert sum(row.startswith('alt ') for row in exact)==sum(row.startswith('p ') for row in exact)


def test_outlines_cover_the_copper(tmp_path):
    """No strip may leave copper out, and a round pad keeps its size."""
    b = k.LoadBoard(str(board(tmp_path/'a')))
    ticks = lambda at:[v*20 for v in at]
    for shape in (k.PAD_SHAPE_RECTANGLE,k.PAD_SHAPE_ROUNDRECT,k.PAD_SHAPE_OVAL,k.PAD_SHAPE_CIRCLE):
        for angle in (0,30,45):
            p = smd(b,f'T{shape}{angle}','SIG',10,10,1.5,.6,angle)
            p.SetShape(shape)
            cover = k.SHAPE_POLY_SET()
            found = []
            exact_pads.emit_pad(p,0,ticks,lambda *row:found.append(row))
            for _,_,_,_,x,y,u,v,r,rect,mark in found:
                if not rect:
                    assert (x,y,r,mark)==(200,200,.75,2)
                    continue
                cover.NewOutline()
                for a,c in ((x,y),(u,y),(u,v),(x,v)):
                    cover.Append(mm(a/20,c/20))
            if cover.OutlineCount():
                cover.Simplify()
                left = exact_pads.outline_of(p,k.F_Cu)
                left.BooleanSubtract(cover)
                assert left.Area()<1e6
                extra = cover.Area()-exact_pads.outline_of(p,k.F_Cu).Area()
                assert extra<.12e12


def through(b, ref, net, x, y, size, drill=.4):
    p = smd(b,ref,net,x,y,size,size)
    p.SetAttribute(k.PAD_ATTRIB_PTH)
    p.SetShape(k.PAD_SHAPE_CIRCLE)
    p.SetDrillSize(mm(drill,drill))
    p.SetLayerSet(k.PAD.PTHMask())
    return p


def emitted(pad):
    found = []
    exact_pads.emit_pad(pad,3,lambda at:[v*20 for v in at],lambda *row:found.append(row))
    return found


def test_a_pad_that_is_larger_on_the_back(tmp_path):
    b = k.LoadBoard(str(board(tmp_path/'a')))
    p = through(b,'T1','SIG',10,10,1)
    p.Padstack().SetMode(k.PADSTACK.MODE_FRONT_INNER_BACK)
    p.SetSize(k.F_Cu,mm(1,1))
    p.SetSize(k.B_Cu,mm(4,4))
    rows = emitted(p)
    low,high = min(row[4] for row in rows),max(row[6] for row in rows)
    assert low<=160 and high>=240  # 2 mm to each side
    ends = exact_pads.nodes(p,(0,0),(200,200))
    assert ends and max(abs(x-200) for x,_ in ends)<=10  # but a track may end only where both sides have copper


def test_a_circle_larger_than_the_router_takes(route, tmp_path):
    def change(b):
        rounded(b)
        smd(b,'BT1','ALONE',14.4,14.6,10.2,10.2).SetShape(k.PAD_SHAPE_CIRCLE)
        b.FindFootprintByReference('B').SetPosition(mm(18.5,8))
    src = edit(board(tmp_path/'a'),change)
    assert clean(route(src))==(0,0)


def test_a_slot_without_copper_keeps_its_box(tmp_path):
    b = k.LoadBoard(str(board(tmp_path/'a')))
    p = smd(b,'H1',None,10,10,3,1,30)
    p.SetAttribute(k.PAD_ATTRIB_NPTH)
    p.SetShape(k.PAD_SHAPE_OVAL)
    p.SetDrillShape(k.PAD_DRILL_SHAPE_OBLONG)
    p.SetDrillSize(mm(3,1))
    mask = k.LSET()
    mask.AddLayer(k.F_Mask)
    p.SetLayerSet(mask)
    assert len(emitted(p))==1 and emitted(p)[0][-2]==1


FINE = dict(FULL,name='Fine',clearance=.1,track_width=.1,priority=0)


def test_copper_without_a_net_belongs_to_default(route, tmp_path):
    src = edit(board(tmp_path/'a',[FINE],[('Fine','*')],default=.1),slot)
    assert rule_gap(k.LoadBoard(str(src)))==.2
    with pytest.raises(ValueError,match='J1.1'):
        route(src)


@pytest.mark.parametrize('rule,gap',[
    ('(constraint clearance (min 0.19mm)) (condition "A.NetName==\'SIG\'")',0),
    ('(constraint hole_clearance (min 0.19mm)) (condition "A.NetName==\'SIG\'")',0),
    ('(constraint physical_clearance (min 0.19mm))',0),
    ('(constraint clearance (min 0.17mm))',.17),
    ('(constraint edge_clearance (min 0.3mm)) (condition "A.NetName==\'SIG\'")',.15)])
def test_a_rule_that_is_not_understood_keeps_the_gap(tmp_path, rule, gap):
    src = edit(board(tmp_path/'a',default=.1),slot,.15)
    src.with_suffix('.kicad_dru').write_text(f'(version 1)\n(rule "HV" {rule})\n')
    assert rule_gap(k.LoadBoard(str(src)))==gap


def test_a_broken_rule_file_keeps_the_gap(tmp_path):
    src = edit(board(tmp_path/'a',default=.1),slot,.15)
    src.with_suffix('.kicad_dru').write_text('(version 1)\n(rule "HV" (constraint')
    assert rule_gap(k.LoadBoard(str(src)))==0


def test_a_try_with_tracks_too_close_is_no_result(route, tmp_path, monkeypatch):
    src = edit(board(tmp_path/'a',default=.1),slot,.15)
    src.with_suffix('.kicad_dru').write_text('(version 1)\n(rule "HV" (constraint clearance (min 0.19mm)) (condition "A.NetName==\'SIG\'"))\n')
    monkeypatch.setattr(grid2,'rule_gap',lambda board:.15)
    with pytest.raises(ValueError,match='too close to other copper'):
        route(src)


@pytest.mark.parametrize('own',[.3,.6])
def test_a_pad_with_its_own_clearance(route, tmp_path, own):
    """0.3 mm leaves the far end of the next pin, 0.6 mm covers it whole."""
    def change(b):
        tilted(b)
        b.FindFootprintByReference('U1').Pads()[2].SetLocalClearance(k.FromMM(own))
    src = edit(board(tmp_path/'a'),change)
    if own==.6:
        with pytest.raises(ValueError,match='Blocked pad anchor U1.2'):
            route(src)
        return
    out = route(src)
    assert class_widths.too_close(out/src.name,out/'refill.json')==0 and clean(out)[1]==0


def test_a_pad_left_out_is_blocked_for_the_placement(tmp_path):
    import escape_check
    b = k.LoadBoard(str(edit(board(tmp_path/'a'),crossed)))
    for exact in (False,True):
        with_probe = escape_check.make_probe(b,dict(escape=dict(exact_pads=exact)),tmp_path)
        assert 'R1.1 blocked' in with_probe()


def test_a_pause_repeats_no_pad_that_was_left_out(tmp_path):
    (tmp_path/'passes.log').write_text(2*'grid 1 x 1 ticks\n@skipped SIG R1.1 5 5\n@skipped SIG R1.1 5 9\n')
    assert grid2.said(tmp_path,'@skipped ')==['@skipped SIG R1.1 5 5','@skipped SIG R1.1 5 9']


def test_only_opens_of_pads_left_out_are_forgiven(tmp_path):
    b = k.LoadBoard(str(board(tmp_path/'a')))
    ids = {fp.GetReference():fp.Pads()[0].m_Uuid.AsString() for fp in b.GetFootprints()}
    report = tmp_path/'r.json'
    report.write_text(json.dumps(dict(violations=[],unconnected_items=[
        dict(type='unconnected_items',severity='error',items=[dict(uuid=ids[a]),dict(uuid=ids[c])]) for a,c in ('AB','CD')])))
    A,B,C = ('A.1',mm(4,10),k.F_Cu),('B.1',mm(16,10),k.F_Cu),('C.1',mm(3,4),k.F_Cu)
    count = lambda *pads:class_widths.problems(tmp_path/'a/a.kicad_pcb',report,True,pads)
    assert count()==2 and count(A)==1 and count(A,B)==1 and count(A,C)==0


def test_only_one_of_two_pads_with_the_same_number_is_forgiven(tmp_path):
    src = board(tmp_path/'a')
    b = k.LoadBoard(str(src))
    first = smd(b,'R1','SIG',10,4,.5,.5)
    second = smd(b,'R1','SIG',10,6,.5,.5,fp=first.GetParentFootprint())
    k.SaveBoard(str(tmp_path/'two.kicad_pcb'),b,True)
    report = tmp_path/'r.json'
    report.write_text(json.dumps(dict(violations=[],unconnected_items=[
        dict(type='unconnected_items',severity='error',items=[dict(uuid=p.m_Uuid.AsString())]) for p in (first,second)])))
    assert class_widths.problems(tmp_path/'two.kicad_pcb',report,True,[('R1.1',mm(10.02,5.99),k.F_Cu)])==1
    # The same place on the back, and copper that is shifted away from the place of the pad.
    second.SetPosition(mm(10,4))
    back = k.LSET()
    for layer in (k.B_Cu,k.B_Mask):
        back.AddLayer(layer)
    second.SetLayerSet(back)
    second.SetOffset(mm(3,0))
    k.SaveBoard(str(tmp_path/'back.kicad_pcb'),b,True)
    data = json.loads(report.read_text())
    data['unconnected_items'].pop()
    report.write_text(json.dumps(data))
    left = lambda layer:class_widths.problems(tmp_path/'back.kicad_pcb',report,True,[('R1.1',mm(10,4),layer)])
    assert left(k.F_Cu)==0 and left(k.B_Cu)==1


def test_a_gap_beyond_the_pad_left_out_is_not_forgiven(tmp_path):
    """KiCad draws A-R1 and R1-B if A and B are apart."""
    b = k.LoadBoard(str(board(tmp_path/'a')))
    smd(b,'R1','SIG',10,10,.5,.5)
    k.SaveBoard(str(tmp_path/'mid.kicad_pcb'),b,True)
    ids = {fp.GetReference():fp.Pads()[0].m_Uuid.AsString() for fp in b.GetFootprints()}
    report = tmp_path/'r.json'
    report.write_text(json.dumps(dict(violations=[],unconnected_items=[
        dict(type='unconnected_items',severity='error',items=[dict(uuid=ids[a]),dict(uuid=ids['R1'])]) for a in 'AB'])))
    assert class_widths.problems(tmp_path/'mid.kicad_pcb',report,True,[('R1.1',mm(10,10),k.F_Cu)])==1


def test_the_next_route_forgets_what_the_program_chose(route, tmp_path):
    src = edit(board(tmp_path/'a',default=.1),slot,.15)
    out = route(src)
    saved = read(out/'grid2.json')
    assert read(out/'routed-width.json')['chosen']==dict(exact_pads=True,gap_mm=saved['gap_mm'])
    rules = class_widths.typed(out/src.name,saved)
    assert not {'width_mm','gap_mm','exact_pads'}&rules.keys()
    assert class_widths.typed(out/src.name,dict(saved,gap_mm=.25))['gap_mm']==.25
    # A file of the user counts unless it is the one of the result.
    assert class_widths.typed(out/src.name,dict(gap_mm=saved['gap_mm']),True)==dict(gap_mm=saved['gap_mm'])
    assert 'gap_mm' not in class_widths.typed(out/src.name,saved,True)
    by_hand = route(edit(board(tmp_path/'b'),rounded),dict(exact_pads=True,gap_mm=.2),name='by-hand')
    assert 'chosen' not in read(by_hand/'routed-width.json')


def test_the_next_route_forgets_the_default_gap(route, tmp_path):
    """A pad that needs the clearance of the board may be added to a routed board."""
    out = route(board(tmp_path/'a'))
    assert 'gap_mm' in read(out/'grid2.json') and 'gap_mm' not in class_widths.typed(out/'a.kicad_pcb',read(out/'grid2.json'))


def test_real_outlines_set_by_hand_stay(route, tmp_path):
    out = route(edit(board(tmp_path/'a',default=.1),slot,.15),dict(exact_pads=True))
    assert class_widths.typed(out/'a.kicad_pcb',read(out/'grid2.json')).get('exact_pads') is True
    assert 'gap_mm' not in class_widths.typed(out/'a.kicad_pcb',read(out/'grid2.json'))


def test_pads_on_other_ones_in_pockets_are_left_out(route, tmp_path):
    """R1.1 and R3.1 have a free point beside the pads of VCC, but the neighbours close them in. The other two have none."""
    def change(b):
        for n,y in enumerate((5,14)):
            smd(b,f'R{2*n+1}','SIG',10,y,1.6,.4)
            smd(b,f'R{2*n+2}','VCC',9.4,y,.6,.6)
            for m,(x,v,w,h) in enumerate(((10.4,-.6,2.4,.3),(10.4,.6,2.4,.3),(11.4,0,.3,1.4))):
                smd(b,f'W{n}{m}',None,x,y+v,w,h)
            back = k.LSET()
            back.AddLayer(k.B_Cu)
            smd(b,f'V{n}',None,10,y,4,4).SetLayerSet(back)
    out = route(edit(board(tmp_path/'a'),change))
    assert sorted(read(out/'routed-width.json')['tries'][-1]['skipped'])==[
        'R1.1 (SIG)','R2.1 (VCC)','R3.1 (SIG)','R4.1 (VCC)'] and clean(out)[1]==4


def test_slow_tries_are_not_tried_with_real_outlines_either(route, tmp_path, monkeypatch):
    """A slow try says nothing about pads. The last width does, and its next try has the time of a last one."""
    src = edit(board(tmp_path/'a',[POWER],[('Power','VCC')]),tilted)
    real,seen = run_state.engine,[]
    def engine(command,out,limit=7200,watch=None,**extra):
        seen.append((command[3],limit))
        if len(seen)==1:
            raise run_state.GivenUp('slow')
        return real(command,out,limit,watch,**extra)
    monkeypatch.setattr(run_state,'engine',engine)
    out = route(src)
    assert seen==[('200',3600),('100',7200),('100',7200)]
    assert tries(out)==[(.2,False,None,'slow'),(.1,False,None,'slow'),(.1,False,None,FAILED),
                        (.2,True,None,'slow'),(.1,True,None,'slow'),(.1,True,None,None)]
    assert clean(out)==(0,0)


def test_pads_that_fill_a_list_do_not_stop_the_route(route, tmp_path):
    """They have a clearance of their own, so the second run of KiCad cannot leave them out."""
    def crowded(b):
        tilted(b)
        for i in range(17):
            for j in range(17):
                name = f'Z{i}_{j}'
                b.Add(k.NETINFO_ITEM(b,name))
                p = smd(b,name,name,6+i*.4,12+j*.4,.2,.2)
                p.SetLocalClearance(k.FromMM(.25))
                p.SetLocalSolderMaskMargin(0)
    out = route(edit(board(tmp_path/'a'),crowded))
    assert tries(out)[-1][-1] is None
    drc = read(out/'report/metrics.json')['active']['drc']
    assert drc['opens']==0 and drc['limited']['hidden']==['clearance']
