"""Route past pads with their own clearance, then let KiCad DRC judge the copper."""
from io import StringIO
import pcbnew as k
import pytest
import board_rules
import grid
import grid2
import pad_clearance
from board_outline import Outline
import test_fixed_obstacles
from test_fixed_obstacles import (KEYS,OUTER,STACKS,at,blank,clean,engines,footprint,  # noqa: F401
                                  keepout,net,pad,pair,rect,route,tracks)

BOARDS=[('two',2),*STACKS]
boards=pytest.mark.parametrize('stack,layers',BOARDS)


def exported(board,stack):
    data=StringIO()
    if board.GetCopperLayerCount()==2:
        cfg=grid2.settings({})
        cfg.update(board_rules.resolve(board,cfg,2))
        grid2.export(board,cfg,data)
    else:
        cfg={key:[] for key in KEYS}
        if stack=='outer':
            cfg['signal_layers']=list(OUTER)
        grid.export(board,cfg,data)
    return data.getvalue()


def errors(report):
    return [v for v in report['violations'] if v['severity']=='error']


def beside(board,mm,owner='pad',x=10,y=6.1,name='H',**kw):
    """The straight track of net A at y=5 passes .5 mm from this pad."""
    fp=footprint(board,'H'+str(len(list(board.GetFootprints()))),x,y)
    p=pad(board,fp,x,y,name,**kw)
    (p if owner=='pad' else fp).SetLocalClearance(k.FromMM(mm))
    return p


def smd(board):
    beside(board,1.7)


def of_footprint(board):
    beside(board,1.7,'footprint')


def turned(board):
    beside(board,1.7).SetOrientationDegrees(30)


def round_plated(board):
    beside(board,1.7,drill=.6,shape=k.PAD_SHAPE_CIRCLE)


def bare_hole(board):
    beside(board,1.7,name='',drill=1,shape=k.PAD_SHAPE_CIRCLE).SetAttribute(k.PAD_ATTRIB_NPTH)


def hole_outside_copper(board):
    beside(board,1.7,drill=.6,y=6,offset=(0,1.2))


@boards
@pytest.mark.parametrize('change',[smd,of_footprint,turned,round_plated,bare_hole,hole_outside_copper])
def test_foreign_track_keeps_the_clearance_of_a_pad(engines,tmp_path,change,stack,layers):
    board=blank(layers)
    change(board)
    routed,report=route(engines,tmp_path,board,stack)
    assert routed is not None,report
    assert not report['unconnected_items']
    # The ring of the shifted hole is an error of the source board.
    assert {v['type'] for v in errors(report)}<=({'annular_width'} if change is hole_outside_copper else set())


@boards
def test_plated_pad_is_kept_clear_on_the_back(engines,tmp_path,stack,layers):
    board=blank(layers,pads=False)
    pair(board,layers=(k.B_Cu,k.B_Mask))
    beside(board,1.7,drill=.6)
    keepout(board,rect(6,-1,14,11),[k.F_Cu,k.In2_Cu],vias=False) if layers>2 else None
    assert 'B.Cu' in tracks(clean(engines,tmp_path,board,stack))


@boards
def test_smd_pad_leaves_the_other_side_free(engines,tmp_path,stack,layers):
    board=blank(layers,pads=False)
    pair(board,layers=(k.B_Cu,k.B_Mask))
    beside(board,1.7)
    routed=clean(engines,tmp_path,board,stack)
    assert {k.ToMM(p.y) for t in routed.GetTracks() for p in (t.GetStart(),t.GetEnd())}=={5}


def via_window(board,y,v):
    """Vias are allowed only between these heights around x=10."""
    for ring in (rect(-1,-1,9.4,11),rect(10.6,-1,21,11),rect(9,-1,11,y),rect(9,v,11,11)):
        keepout(board,ring,[k.F_Cu],tracks=False)


@pytest.mark.parametrize('stack,layers',STACKS)  # Grid 2 has no keepouts.
def test_foreign_via_keeps_the_clearance_of_a_pad(engines,tmp_path,stack,layers):
    board=blank(layers,pads=False)
    pad(board,footprint(board,'A1',2,5),2,5,'A')
    pad(board,footprint(board,'A2',18,5),18,5,'A',layers=(k.B_Cu,k.B_Mask))
    via_window(board,1,7)
    beside(board,1.5,y=6.5)
    routed=clean(engines,tmp_path,board,stack)
    assert any(t.GetClass()=='PCB_VIA' for t in routed.GetTracks())


@boards
@pytest.mark.parametrize('drill',[0,.6])
def test_own_net_reaches_the_pad(engines,tmp_path,drill,stack,layers):
    board=blank(layers)
    beside(board,3,name='A',y=5,drill=drill)
    routed=clean(engines,tmp_path,board,stack)
    assert {k.ToMM(p.y) for t in routed.GetTracks() for p in (t.GetStart(),t.GetEnd())}=={5}


@pytest.mark.parametrize('stack,layers',STACKS)
def test_own_via_may_stand_inside_the_clearance(engines,tmp_path,stack,layers):
    board=blank(layers,pads=False)
    beside(board,3,name='A',x=8,y=5)
    pad(board,footprint(board,'A2',18,5),18,5,'A',layers=(k.B_Cu,k.B_Mask))
    via_window(board,4,6)
    clean(engines,tmp_path,board,stack)


@boards
def test_dense_header_stays_routable(engines,tmp_path,stack,layers):
    # Every pin stands inside the clearance of its neighbours, so KiCad reports the source board too.
    board=blank(layers,pads=False)
    fp=footprint(board,'J1',5,5)
    for row in range(3):
        for column in range(3):
            pad(board,fp,2.46+2.54*column,2.46+2.54*row,f'N{row}{column}',size=(1.7,1.7),drill=1,
                shape=k.PAD_SHAPE_CIRCLE,number=f'{row}{column}')
    fp.SetLocalClearance(k.FromMM(1))
    for row in range(3):
        for column in range(3):
            y=1+.9*(3*row+column)
            pad(board,footprint(board,f'R{row}{column}',18,y),18,y,f'N{row}{column}',size=(1,.4))
    routed,report=route(engines,tmp_path,board,stack)
    assert routed is not None,report
    assert not report['unconnected_items']


@boards
def test_close_neighbour_leaves_the_far_side_protected(engines,tmp_path,stack,layers):
    board=blank(layers)
    beside(board,1)
    pad(board,footprint(board,'B1',10,7.2),10,7.2,'B',size=(1,.4))
    pad(board,footprint(board,'B2',18,8),18,8,'B')
    routed,report=route(engines,tmp_path,board,stack)
    assert routed is not None,report
    assert not report['unconnected_items']
    # B1 stands .4 mm from the pad and has to start there. Net A has room.
    assert all('[A]' not in item['description'] for v in errors(report) for item in v['items'])


@boards
def test_fine_pitch_row_leaves_forwards(engines,tmp_path,stack,layers):
    board=blank(layers,pads=False)
    fp=footprint(board,'U1',4,5)
    for i in range(6):
        pad(board,fp,4,3.75+.5*i,f'N{i}',size=(1.5,.25),number=str(i))
        pad(board,footprint(board,f'R{i}',16,1.5+1.4*i),16,1.5+1.4*i,f'N{i}',size=(1,.6))
    fp.SetLocalClearance(k.FromMM(.27))  # The pads are .25 mm apart. A track in the middle keeps .275 mm.
    routed,report=route(engines,tmp_path,board,stack)
    assert routed is not None,report
    assert not report['unconnected_items']
    assert all(all('U1' in item['description'] for item in v['items']) for v in errors(report)),errors(report)


def header(board,columns,rows,pitch,size,drill,mm,x=4,y=5,name='J1'):
    """Pins whose footprint asks for more room than there is between them."""
    fp=footprint(board,name,x,y)
    for row in range(rows):
        for column in range(columns):
            pad(board,fp,x+pitch*column,y+pitch*row,f'N{row}{column}',size=(size,size),drill=drill,
                shape=k.PAD_SHAPE_CIRCLE,number=f'{row}{column}')
    fp.SetLocalClearance(k.FromMM(mm))


def connected(engines,folder,board,stack):
    routed,report=route(engines,folder,board,stack)
    assert routed is not None,report
    assert not report['unconnected_items']
    return report


def about(report,name):
    """DRC errors of the tracks and pads of a net."""
    return [v for v in errors(report) if any(f'[{name}]' in item['description'] for item in v['items'])]


@boards
@pytest.mark.parametrize('columns,rows,pitch,size,drill,mm',[
    (3,1,5.08,2.5,1.3,3),(3,1,5.08,2.5,1.3,4),(4,1,2.54,1.7,1,2),(4,2,2.54,1.7,1,2),(4,1,2,1.35,.8,2)])
def test_header_with_more_clearance_than_pitch(engines,tmp_path,columns,rows,pitch,size,drill,mm,stack,layers):
    board=blank(layers,pads=False)
    header(board,columns,rows,pitch,size,drill,mm,y=5-(rows-1)*pitch/2)
    for row in range(rows):
        for column in range(columns):
            x,y=2+2*(columns*row+column),.8 if row<rows-1 else 9.2
            pad(board,footprint(board,f'R{row}{column}',x,y),x,y,f'N{row}{column}',size=(.8,.8))
    connected(engines,tmp_path,board,stack)


@boards
def test_header_near_the_edge_reaches_the_board(engines,tmp_path,stack,layers):
    # Its clearance meets the board edge above and below. The strip on the left is a dead end.
    board=blank(layers,pads=False)
    header(board,2,3,2,1.3,.8,2,x=4.5,y=3)
    for i,name in enumerate(('N00','N10','N20')):
        pad(board,footprint(board,f'R{i}',15,2.5+2.5*i),15,2.5+2.5*i,name)
    connected(engines,tmp_path,board,stack)


@boards
@pytest.mark.parametrize('mm',[.9,1.2])
def test_pad_between_two_pegs(engines,tmp_path,mm,stack,layers):
    board=blank(layers,pads=False)
    for x in (8.6,11.4):
        peg=beside(board,mm,name='',x=x,y=5,size=(1.6,1.6),drill=1.6,shape=k.PAD_SHAPE_CIRCLE)
        peg.SetAttribute(k.PAD_ATTRIB_NPTH)
    pad(board,footprint(board,'A1',10,5),10,5,'A',size=(.6,1))
    pad(board,footprint(board,'A2',2,5),2,5,'A')
    connected(engines,tmp_path,board,stack)


@boards
def test_pad_among_four_wide_ones(engines,tmp_path,stack,layers):
    board=blank(layers,pads=False)
    pad(board,footprint(board,'A1',10,5),10,5,'A')
    pad(board,footprint(board,'A2',2,5),2,5,'A')
    for x,y in ((10,3.5),(10,6.5),(8.5,5),(11.5,5)):
        beside(board,1,x=x,y=y,name=f'W{x}{y}')
    connected(engines,tmp_path,board,stack)


@pytest.mark.parametrize('stack,layers',STACKS)
def test_locked_via_inside_the_clearance_stays_a_root(engines,tmp_path,monkeypatch,stack,layers):
    monkeypatch.setattr(test_fixed_obstacles,'PARTIAL',['V'])
    board=blank(layers,pads=False)
    pair(board,'V')
    beside(board,1.7,y=6.7,drill=.6)
    via=k.PCB_VIA(board)
    via.SetPosition(at(10,5))
    via.SetWidth(k.FromMM(.45))
    via.SetDrill(k.FromMM(.2))
    via.SetNet(net(board,'V'))
    via.SetLocked(True)
    board.Add(via)
    connected(engines,tmp_path,board,stack)


@boards
@pytest.mark.parametrize('name,length',[('unconnected-(N1-Pad1)',3),('B',3),('B',10)])
def test_neighbour_at_one_end_keeps_the_rest_protected(engines,tmp_path,name,length,stack,layers):
    board=blank(layers)
    beside(board,1.7,y=6.7,size=(length,1))
    x=10.7+length/2
    for i,y in enumerate((6.7,9) if name=='B' else (6.7,)):
        pad(board,footprint(board,f'N{i}',x,y),x,y,name,size=(.5,.5))
    assert not about(connected(engines,tmp_path,board,stack),'A')


@boards
def test_dense_array_relaxes_only_itself(engines,tmp_path,stack,layers):
    board=blank(layers,pads=False)
    for i,y in enumerate((2,8)):
        pad(board,footprint(board,f'A{i}',3,y),3,y,'A')
    for x in (1.5,4.5):
        beside(board,1.1,x=x,y=5,name=f'H{x}',size=(2,1))
    header(board,3,3,2.54,1.7,1,1,x=12,y=2.46)
    assert not about(connected(engines,tmp_path,board,stack),'A')


def test_offset_towards_the_pad(engines,tmp_path,monkeypatch):
    settings=grid2.settings
    monkeypatch.setattr(grid2,'settings',lambda cfg: settings(dict(cfg,offsets={'A1.1':[.3,0]})))
    board=blank(2,pads=False)
    beside(board,1,x=10,y=5)
    pad(board,footprint(board,'A1',8.6,5),8.6,5,'A')
    pad(board,footprint(board,'A2',2,5),2,5,'A')
    connected(engines,tmp_path,board,'two')


@boards
@pytest.mark.parametrize('mm',[.02,.1])
def test_smaller_local_clearance_changes_nothing(mm,stack,layers):
    board=blank(layers)
    p=beside(board,1.7)
    p.SetLocalClearance(k.FromMM(mm))
    narrow=exported(board,stack)
    p.SetLocalClearance(None)
    assert exported(board,stack)==narrow
    p.SetLocalClearance(k.FromMM(1.7))
    assert exported(board,stack).startswith(narrow.split('\nn ')[0])


@pytest.mark.parametrize('mm,kind,radius',[(.13,0,.02),(.15,1,0),(.3,1,.15),(8,1,5)])
def test_widening_starts_at_the_gap_of_the_kind(mm,kind,radius):
    board=blank(2,pads=False)
    p=beside(board,mm)
    rows=[]
    pad_clearance.emit_clearances([p],[],[],Outline(board),.25,{k.F_Cu:0,k.B_Cu:1},[.11,.15,.11],.1,
                                  lambda v:v,lambda *row:rows.append(row))
    assert len(rows)==4 and {(row[1],row[2],row[3]) for row in rows}=={(p.GetNetCode(),kind,0)}
    assert all(radius<=row[8]<=radius+.004 for row in rows)
