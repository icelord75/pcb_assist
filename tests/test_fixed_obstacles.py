"""Route small boards around keepouts and fixed copper, then let KiCad DRC judge the result."""
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import pcbnew as k
import pytest
import area
import board_rules
from freeze import capture
import grid
import grid2
import multilayer

ROOT=Path(__file__).resolve().parents[1]
FRONT=(k.F_Cu,k.F_Mask,k.F_Paste)
OUTER=['F.Cu','B.Cu']
KEYS='power digital sensitive pair partial mounts connected start'.split()
PARTIAL=[]
STACKS=[('classic',4),('outer',4)]


@pytest.fixture(scope='module')
def engines(tmp_path_factory):
    root=tmp_path_factory.mktemp('obstacles')
    for name in ('grid','grid2'):
        subprocess.run(['g++','-O3','-std=c++17',ROOT/f'native/{name}.cpp','-o',root/name],check=True)
    return root


def at(x,y):
    return k.VECTOR2I(k.FromMM(x),k.FromMM(y))


def rect(x,y,u,v):
    return [(x,y),(u,y),(u,v),(x,v)]


def layer_set(*layers):
    result=k.LSET()
    for layer in layers:
        result.AddLayer(layer)
    return result


def net(board,name):
    found=board.FindNet(name)
    if not found or not found.GetNetCode():
        found=k.NETINFO_ITEM(board,name)
        board.Add(found)
    return found


def footprint(board,ref,x,y):
    fp=k.FOOTPRINT(board)
    fp.SetReference(ref)
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)
    fp.SetPosition(at(x,y))
    board.Add(fp)
    return fp


def pad(board,fp,x,y,name='',size=(1,1),layers=FRONT,drill=0,shape=k.PAD_SHAPE_RECT,offset=(0,0),number='1'):
    p=k.PAD(fp)
    p.SetNumber(number)
    p.SetAttribute(k.PAD_ATTRIB_PTH if drill else k.PAD_ATTRIB_SMD)
    p.SetShape(k.F_Cu,shape)
    p.SetSize(k.F_Cu,at(*size))
    p.SetOffset(k.F_Cu,at(*offset))
    if drill:
        p.SetDrillSize(at(drill,drill))
    p.SetLayerSet(k.LSET.AllCuMask() if drill else layer_set(*layers))
    fp.Add(p)
    p.SetPosition(at(x,y))
    if name:
        p.SetNet(net(board,name))
    return p


def outline(zone,ring,hole=()):
    zone.Outline().NewOutline()
    for x,y in ring:
        zone.Outline().Append(k.FromMM(x),k.FromMM(y))
    if hole:
        zone.Outline().NewHole()
        for x,y in hole:
            zone.Outline().Append(k.FromMM(x),k.FromMM(y),-1,0)


def keepout(board,ring,layers,tracks=True,vias=True,fills=False,hole=(),parent=None):
    zone=k.ZONE(parent or board)
    zone.SetIsRuleArea(True)
    zone.SetLayerSet(layer_set(*layers))
    zone.SetDoNotAllowTracks(tracks)
    zone.SetDoNotAllowVias(vias)
    zone.SetDoNotAllowZoneFills(fills)
    zone.SetDoNotAllowPads(False)
    zone.SetDoNotAllowFootprints(False)
    outline(zone,ring,hole)
    (parent or board).Add(zone)


def pour(board,ring,name,layer,priority=0):
    zone=k.ZONE(board)
    zone.SetLayer(layer)
    zone.SetNet(net(board,name))
    zone.SetAssignedPriority(priority)
    zone.SetPadConnection(k.ZONE_CONNECTION_FULL)
    outline(zone,ring)
    board.Add(zone)


def line(owner,x,y,u,v,layer,width=1):
    shape=k.PCB_SHAPE(owner)
    shape.SetShape(k.SHAPE_T_SEGMENT)
    shape.SetLayer(layer)
    shape.SetStart(at(x,y))
    shape.SetEnd(at(u,v))
    shape.SetWidth(k.FromMM(width))
    owner.Add(shape)


def text(board,layer,x=10,y=5,size=(3,3)):
    item=k.PCB_TEXT(board)
    item.SetText('LOGO')
    item.SetLayer(layer)
    item.SetTextSize(at(*size))
    item.SetTextThickness(k.FromMM(.4))
    item.SetPosition(at(x,y))
    board.Add(item)


def pair(board,name='A',y=5,**kw):
    for index,x in enumerate((2,18)):
        fp=footprint(board,name+str(index+1),x,y)
        pad(board,fp,x,y,name,**kw)


def blank(layers=4,plane=True,pads=True):
    board=k.BOARD()
    board.SetCopperLayerCount(layers)
    ring=rect(0,0,20,10)
    for a,b in zip(ring,ring[1:]+ring[:1]):
        line(board,*a,*b,k.Edge_Cuts,.05)
    if plane and layers>2:
        pour(board,rect(.3,.3,19.7,9.7),'GND',k.In1_Cu)
    if pads:
        pair(board)
    return board


def route(engines,folder,board,stack='classic'):
    """Return the routed board and its DRC report, or the message of a refusal."""
    source=folder/'source.kicad_pcb'
    k.SaveBoard(str(source),board)
    board=k.LoadBoard(str(source))
    data=StringIO()
    if board.GetCopperLayerCount()==2:
        cfg=grid2.settings({})
        cfg.update(board_rules.resolve(board,cfg,2))
        grid2.export(board,cfg,data)
        command=[engines/'grid2',folder/'paths','7',str(round(cfg['width_mm']*1000)),
                 *[str(cfg[key]) for key in ('gap_mm','via_mm','drill_mm','edge_mm','passes')]]
    else:
        cfg=dict({key:[] for key in KEYS},partial=PARTIAL)
        if stack=='outer':
            cfg['signal_layers']=list(OUTER)
        grid.export(board,cfg,data)
        command=[engines/'grid',folder/'paths','42']
    run=subprocess.run(command,input=data.getvalue(),text=True,capture_output=True)
    if run.returncode:
        assert run.returncode in (1,2),run.stderr
        return None,run.stderr
    lines=(folder/'paths').read_text().splitlines()
    if board.GetCopperLayerCount()==2:
        grid2.apply(board,cfg,lines)
    else:
        grid.apply(board,cfg['origin'],lines,cfg)
    saved=folder/'routed.kicad_pcb'
    k.SaveBoard(str(saved),board,True)
    subprocess.run(['kicad-cli','pcb','drc','--refill-zones','--all-track-errors','--format','json',
                    '-o',folder/'drc.json',saved],check=True,capture_output=True)
    return board,json.loads((folder/'drc.json').read_text())


def clean(engines,folder,board,stack='classic'):
    routed,report=route(engines,folder,board,stack)
    assert routed is not None,report
    assert not report['unconnected_items']
    assert not [v for v in report['violations'] if v['severity']=='error']
    return routed


def tracks(board):
    return {k.LayerName(t.GetLayer()) for t in board.GetTracks() if t.GetClass()!='PCB_VIA'}


def front_wall(board):
    keepout(board,rect(9,-1,11,11),[k.F_Cu])


def footprint_keepout(board):
    fp=footprint(board,'K1',10,5)
    keepout(board,rect(9,2,11,8),[k.F_Cu,k.In2_Cu,k.B_Cu],parent=fp)
    fp.SetOrientationDegrees(30)


def ring_keepout(board):
    # A1 stands inside the hole of the area and leaves through B.Cu.
    keepout(board,rect(.5,.5,6,9),[k.F_Cu],vias=False,hole=rect(1,1,5.5,8.5))


def bent_keepout(board):
    # The bounding box covers A2, the area itself does not.
    keepout(board,[(1,1),(1.3,1),(1.3,8),(19,8),(19,9),(1,9)],[k.F_Cu,k.In2_Cu,k.B_Cu])


@pytest.mark.parametrize('stack,layers',STACKS)
@pytest.mark.parametrize('change',[front_wall,footprint_keepout,ring_keepout,bent_keepout])
def test_keepouts(engines,tmp_path,change,stack,layers):
    board=blank(layers)
    change(board)
    clean(engines,tmp_path,board,stack)


@pytest.mark.parametrize('stack,layers',STACKS)
def test_via_keepout_on_one_inner_layer(engines,tmp_path,stack,layers):
    board=blank(layers)
    front_wall(board)
    # The only via-free gap in this area is a strip at the right of A1.
    keepout(board,rect(.3,.3,6,9.7),[k.In2_Cu],tracks=False)
    routed=clean(engines,tmp_path,board,stack)
    assert min(k.ToMM(t.GetPosition().x) for t in routed.GetTracks() if t.GetClass()=='PCB_VIA')>6


@pytest.mark.parametrize('stack,layers',STACKS)
def test_plated_pad_below_front_keepout(engines,tmp_path,stack,layers):
    board=blank(layers,pads=False)
    pair(board,size=(1.6,1.6),drill=.8)
    keepout(board,rect(.5,3,4,7),[k.F_Cu])
    clean(engines,tmp_path,board,stack)


def test_barrel_does_not_leave_through_a_keepout(engines,tmp_path):
    # The anchor of the plated pad touches the forbidden area on layer 0, the next cell does not.
    data='0 20 0 10\nkeep 0 1 0 0 0 100 200\nn 1 0 A\np 101 100 3 A.1\np 300 100 0 A.2\n'
    subprocess.run([engines/'grid',tmp_path/'paths','42'],input=data,text=True,check=True,capture_output=True)
    points=(tmp_path/'paths').read_text().split()[2:]
    assert ['101','100','0'] not in [points[i:i+3] for i in range(0,len(points),3)]


@pytest.mark.parametrize('change',['fills','zone','partial'])
def test_ground_via_reaches_filled_plane(engines,tmp_path,change):
    board=blank(plane=False)
    if change=='partial':
        pour(board,rect(10,.3,19.7,9.7),'GND',k.In1_Cu)
    else:
        pour(board,rect(.3,.3,19.7,9.7),'GND',k.In1_Cu)
    if change=='fills':
        keepout(board,rect(2.5,1,5.5,5.5),[k.In1_Cu],tracks=False,vias=False,fills=True)
    if change=='zone':
        pour(board,rect(2.5,1,5.5,5.5),'V',k.In1_Cu,5)
    for ref,x in (('G1',4),('G2',16)):
        pad(board,footprint(board,ref,x,3),x,3,'GND')
    clean(engines,tmp_path,board)


def test_fully_cut_ground_plane_is_refused(engines,tmp_path):
    board=blank()
    keepout(board,rect(0,0,20,10),[k.In1_Cu],tracks=False,vias=False,fills=True)
    with pytest.raises(ValueError,match='Empty GND plane'):
        route(engines,tmp_path,board)


OPENINGS=[(k.F_Paste,),(k.F_Paste,k.F_Mask),(k.F_Mask,),(k.B_Paste,)]


@pytest.mark.parametrize('stack,layers',[*STACKS,('two',2)])
@pytest.mark.parametrize('name',['','A'])
@pytest.mark.parametrize('opening',OPENINGS)
def test_openings_inside_thermal_pad(engines,tmp_path,opening,name,stack,layers):
    board=blank(layers,pads=False)
    pair(board,size=(3,3),layers=(k.F_Cu,k.F_Mask))
    for fp in list(board.GetFootprints()):
        x,y=k.ToMM(fp.GetPosition())
        pad(board,fp,x,y,name,layers=opening)
    routed=clean(engines,tmp_path,board,stack)
    assert tracks(routed)=={'F.Cu'}


@pytest.mark.parametrize('stack,layers',[*STACKS,('two',2)])
def test_mask_opening_never_bridges_two_nets(engines,tmp_path,stack,layers):
    board=blank(layers)
    pair(board,'B',7)
    pad(board,footprint(board,'X1',10,6),10,6,size=(2,7.9),layers=(k.F_Mask,))
    clean(engines,tmp_path,board,stack)


@pytest.mark.parametrize('stack,layers',STACKS)
@pytest.mark.parametrize('change',['both','offset','plated'])
def test_pad_copper(engines,tmp_path,change,stack,layers):
    board=blank(layers)
    fp=footprint(board,'X1',10,5)
    if change=='both':
        pad(board,fp,10,5,size=(2,8),layers=(k.F_Cu,k.B_Cu))
    elif change=='offset':
        pad(board,fp,10,8,'B',size=(3,3),shape=k.PAD_SHAPE_CIRCLE,offset=(0,-3))
    else:
        pad(board,fp,10,6.05,'B',size=(3.2,3.2),shape=k.PAD_SHAPE_CIRCLE,offset=(0,-1.05),drill=.8)
    clean(engines,tmp_path,board,stack)


@pytest.mark.parametrize('stack,layers',STACKS)
def test_pad_inside_open_custom_shape(engines,tmp_path,stack,layers):
    board=blank(layers)
    p=pad(board,footprint(board,'E1',4,5),4,5,'B',size=(.5,.5),layers=(k.F_Cu,k.F_Mask),shape=k.PAD_SHAPE_CUSTOM)
    poly=k.SHAPE_POLY_SET()
    poly.NewOutline()
    for x,y in [(4,5.3),(4,7),(.8,7),(.8,2),(4,2),(4,2.4),(1.2,2.4),(1.2,6.6),(3.75,6.6),(3.75,4.75),(4.25,4.75),(4.25,5.3)]:
        poly.Append(k.FromMM(x-4),k.FromMM(y-5))
    p.AddPrimitivePoly(k.F_Cu,poly,0,True)
    clean(engines,tmp_path,board,stack)


@pytest.mark.parametrize('stack,layers',[*STACKS,('two',2)])
@pytest.mark.parametrize('change',['text','dimension','barcode','footprint','shared'])
def test_copper_graphics(engines,tmp_path,change,stack,layers):
    board=blank(layers)
    if change=='text':
        text(board,k.F_Cu)
    elif change=='dimension':
        item=k.PCB_DIM_ALIGNED(board)
        item.SetLayer(k.F_Cu)
        item.SetStart(at(10,2))
        item.SetEnd(at(10,8))
        item.SetHeight(k.FromMM(1))
        item.SetLineThickness(k.FromMM(.2))
        item.Update()
        board.Add(item)
    elif change=='barcode':
        item=k.PCB_BARCODE(board)
        item.SetLayer(k.F_Cu)
        item.SetText('HELLO')
        item.SetShowText(False)
        item.SetWidth(k.FromMM(3))
        item.SetHeight(k.FromMM(3))
        item.SetPosition(at(10,5))
        item.AssembleBarcode()
        board.Add(item)
    elif change=='footprint':
        line(footprint(board,'L1',10,5),10,2,10,8,k.F_Cu)
    else:
        # KiCad gives a bare line the net that touches it, so only one net may.
        pair(board,'B',7)
        line(board,10,2,10,8.5,k.F_Cu)
    clean(engines,tmp_path,board,stack)


@pytest.mark.parametrize('change',['pad','text'])
def test_copper_on_inner_signal_layer(engines,tmp_path,change):
    board=blank(6,plane=False)
    for layer in board.GetEnabledLayers().CuStack():
        if layer!=k.In2_Cu:
            keepout(board,rect(8,-1,8.5,11),[layer],vias=False)
    if change=='pad':
        pad(board,footprint(board,'X1',8.2,5),8.2,5,size=(1,6),layers=(k.In2_Cu,))
    else:
        text(board,k.In2_Cu,8,5,(2.5,3))
    assert 'In2.Cu' in tracks(clean(engines,tmp_path,board))


def test_text_on_plane_stops_vias_only(engines,tmp_path):
    board=blank()
    front_wall(board)
    text(board,k.In1_Cu,5,5,(2.5,5))
    clean(engines,tmp_path,board)


@pytest.mark.parametrize('stack,layers',STACKS)
def test_net_tie_keeps_its_pads(engines,tmp_path,stack,layers):
    board=blank(layers,pads=False)
    fp=footprint(board,'NT1',10,5)
    pad(board,fp,9,5,'A',layers=(k.F_Cu,))
    pad(board,fp,11,5,'B',layers=(k.F_Cu,),number='2')
    line(fp,9,5,11,5,k.F_Cu,.5)
    fp.AddNetTiePadGroup('1,2')
    pad(board,footprint(board,'A1',2,5),2,5,'A')
    pad(board,footprint(board,'B1',18,5),18,5,'B')
    clean(engines,tmp_path,board,stack)


@pytest.mark.parametrize('stack,layers',STACKS)
def test_locked_via_uses_widest_layer(engines,tmp_path,stack,layers):
    board=blank(layers,pads=False)
    for index,x in enumerate((7,13)):
        pad(board,footprint(board,f'A{index}',x,5),x,5,'A',layers=(k.B_Cu,))
    via=k.PCB_VIA(board)
    via.SetPosition(at(10,5))
    via.SetDrill(k.FromMM(.3))
    via.Padstack().SetMode(k.PADSTACK.MODE_CUSTOM)
    for layer,width in ((k.F_Cu,.6),(k.In1_Cu,.6),(k.In2_Cu,3),(k.B_Cu,3)):
        via.SetWidth(layer,k.FromMM(width))
    via.SetNet(net(board,'B'))
    via.SetLocked(True)
    board.Add(via)
    pad(board,footprint(board,'X1',10,5),10,5,'B',size=(.6,.6),layers=(k.F_Cu,))
    clean(engines,tmp_path,board,stack)


@pytest.mark.parametrize('through',[True,False])
def test_partial_net_starts_at_through_via(engines,tmp_path,monkeypatch,through):
    monkeypatch.setitem(globals(),'PARTIAL',['A'])
    board=blank(pads=False)
    via=k.PCB_VIA(board)
    via.SetPosition(at(5,5))
    if not through:
        via.SetViaType(k.VIATYPE_BLIND)
        via.SetLayerPair(k.F_Cu,k.In1_Cu)
    via.SetWidth(k.FromMM(.6))
    via.SetDrill(k.FromMM(.3))
    via.SetNet(net(board,'A'))
    via.SetLocked(True)
    board.Add(via)
    pad(board,footprint(board,'A1',15,5),15,5,'A',layers=(k.B_Cu,))
    if through:
        clean(engines,tmp_path,board)
    else:
        with pytest.raises(ValueError,match='through via: A'):
            route(engines,tmp_path,board)


@pytest.mark.parametrize('stack,layers',STACKS)
def test_diagonal_track_passes_a_sharp_corner(engines,tmp_path,stack,layers):
    board=blank(layers,pads=False)
    for index,(x,y) in enumerate(((2,2),(8,8))):
        pad(board,footprint(board,f'A{index}',x,y),x,y,'A')
    # The corner is .096 mm from the diagonal, half way between two grid points.
    c,h=5.025,.096/2**.5
    keepout(board,[(c+h,c-h),(c+h+4,c-h-.1),(c+h+.1,c-h-4)],[k.F_Cu],vias=False)
    clean(engines,tmp_path,board,stack)


def middle_wall(board):
    keepout(board,rect(9,-1,10,11),[k.F_Cu,k.In2_Cu,k.B_Cu])


def ground_pads(board,**kw):
    for index,(x,y) in enumerate(((4,3),(4,7),(16,3),(16,7))):
        pad(board,footprint(board,f'G{index}',x,y),x,y,'GND',**kw)


@pytest.mark.parametrize('kw',[{},dict(size=(1.6,1.6),drill=.8)])
@pytest.mark.parametrize('cut',['zones','foreign'])
def test_outer_pour_joins_a_divided_plane(engines,tmp_path,cut,kw):
    board=blank(plane=cut=='foreign',pads=False)
    if cut=='zones':
        pour(board,rect(.3,.3,9,9.7),'GND',k.In1_Cu)
        pour(board,rect(10,.3,19.7,9.7),'GND',k.In1_Cu)
    else:
        pour(board,rect(9,.3,10,9.7),'V',k.In1_Cu,5)
    pour(board,rect(.3,.3,19.7,9.7),'GND',k.B_Cu)
    middle_wall(board)
    ground_pads(board,**kw)
    routed=clean(engines,tmp_path,board)
    if kw:
        assert not list(routed.GetTracks())


def test_planned_pour_joins_a_divided_plane(tmp_path):
    """The router must know the pour that routing.json adds to its result."""
    board=blank(pads=False)
    pour(board,rect(9,.3,10,9.7),'V',k.In1_Cu,5)
    middle_wall(board)
    ground_pads(board)
    source=tmp_path/'source.kicad_pcb'
    k.SaveBoard(str(source),board)
    for name,data in dict(grid={key:[] for key in KEYS},profile={},critical=capture(board,[]),
            routing=dict(pour=dict(layer='B.Cu',net='GND',gap=.2,min_width=.2,margin=.3))).items():
        (tmp_path/f'{name}.json').write_text(json.dumps(data))
    # The exit code also covers the schematic, and this board has none.
    run=subprocess.run([sys.executable,'-B',ROOT/'src/grid.py',source,tmp_path/'out','--seed','42'],
                       text=True,capture_output=True)
    assert (tmp_path/'out/refill.json').exists(),run.stderr
    report=json.loads((tmp_path/'out/refill.json').read_text())
    assert not report['unconnected_items']
    assert not [v for v in report['violations'] if v['severity']=='error']


@pytest.mark.parametrize('y',[3,7])
def test_small_pour_joins_only_where_barrels_meet_it(engines,tmp_path,y):
    """The bridge on B.Cu covers two pads or none of them."""
    board=blank(plane=False,pads=False)
    pour(board,rect(.3,.3,9,9.7),'GND',k.In1_Cu)
    pour(board,rect(10,.3,19.7,9.7),'GND',k.In1_Cu)
    pour(board,rect(3,1,17,5),'GND',k.B_Cu)
    for index,(x,v) in enumerate(((4,y),(16,y),(16,8))):
        pad(board,footprint(board,f'G{index}',x,v),x,v,'GND')
    clean(engines,tmp_path,board)


def test_divided_plane_without_a_pour_uses_tracks(engines,tmp_path):
    board=blank(pads=False)
    pour(board,rect(9,.3,10,9.7),'V',k.In1_Cu,5)
    ground_pads(board)
    assert tracks(clean(engines,tmp_path,board))


def test_empty_larger_part_is_not_the_common_ground(engines,tmp_path):
    board=blank(pads=False)
    pour(board,rect(9,.3,10,9.7),'V',k.In1_Cu,5)
    middle_wall(board)
    for index,y in enumerate((3,7)):
        pad(board,footprint(board,f'G{index}',4,y),4,y,'GND')
    clean(engines,tmp_path,board)


def blind(board,x,y,bottom,name):
    via=k.PCB_VIA(board)
    via.SetPosition(at(x,y))
    via.SetViaType(k.VIATYPE_BLIND)
    via.SetLayerPair(k.F_Cu,bottom)
    via.SetWidth(k.FromMM(.6))
    via.SetDrill(k.FromMM(.3))
    via.SetNet(net(board,name))
    via.SetLocked(True)
    board.Add(via)


@pytest.mark.parametrize('bottom',[k.In1_Cu,k.In2_Cu])
def test_blind_ground_via_on_the_plane(engines,tmp_path,monkeypatch,bottom):
    monkeypatch.setitem(globals(),'PARTIAL',['GND'])
    board=blank()
    for index,x in enumerate((4,16)):
        pad(board,footprint(board,f'G{index}',x,3),x,3,'GND')
    blind(board,4,3,bottom,'GND')
    routed=clean(engines,tmp_path,board)
    # The pad above the via needs nothing more.
    assert not [t for t in routed.GetTracks() if t.GetNetname()=='GND'
                and t.GetStart().x<k.FromMM(10) and not t.IsLocked()]


def test_blind_ground_via_outside_the_plane_is_refused(engines,tmp_path,monkeypatch):
    monkeypatch.setitem(globals(),'PARTIAL',['GND'])
    board=blank(plane=False)
    pour(board,rect(8,.3,19.7,9.7),'GND',k.In1_Cu)
    pad(board,footprint(board,'G1',4,3),4,3,'GND')
    blind(board,4,3,k.In1_Cu,'GND')
    with pytest.raises(ValueError,match='through via: GND'):
        route(engines,tmp_path,board)


@pytest.mark.parametrize('stack,layers',STACKS)
@pytest.mark.parametrize('name',['Z','GND'])
def test_inner_pad_that_needs_no_track(engines,tmp_path,name,stack,layers):
    board=blank(layers)
    pad(board,footprint(board,'I1',10,2),10,2,name,size=(1.4,1),layers=(k.In1_Cu,))
    clean(engines,tmp_path,board,stack)


@pytest.mark.parametrize('stack,layers',STACKS)
def test_inner_pad_that_needs_a_track_is_refused(engines,tmp_path,stack,layers):
    board=blank(layers)
    pad(board,footprint(board,'I1',10,2),10,2,'A',size=(1.4,1),layers=(k.In1_Cu,))
    with pytest.raises(ValueError,match='Internal-only pad: I1.1'):
        route(engines,tmp_path,board,stack)


@pytest.mark.parametrize('stack,layers',STACKS)
@pytest.mark.parametrize('layer',[k.F_SilkS,k.F_Mask,k.In5_Cu])
def test_keepout_without_board_copper_is_ignored(engines,tmp_path,layer,stack,layers):
    board=blank(layers)
    front_wall(board)
    keepout(board,rect(.3,.3,19.7,9.7),[layer])
    clean(engines,tmp_path,board,stack)


def test_area_with_outer_signals(engines,tmp_path):
    """Local rerouting must use the same layer numbers as the configured stack."""
    board=blank()
    cfg=dict({key:[] for key in KEYS},signal_layers=list(OUTER),origin=[0,0])
    cfg.update(board_rules.resolve(board,cfg,4))
    points=[(2,5),(2,5.6),(5,5.6),(5,3),(8,3),(8,7),(12,7),(12,5),(18,5)]
    for index,(a,b) in enumerate(zip(points,points[1:])):
        track=k.PCB_TRACK(board)
        track.SetStart(at(*a))
        track.SetEnd(at(*b))
        track.SetWidth(k.FromMM(cfg['width_mm']))
        track.SetLayer(k.B_Cu if 2<=index<=5 else k.F_Cu)
        track.SetNet(net(board,'A'))
        board.Add(track)
    for point in ((5,5.6),(12,7)):
        via=k.PCB_VIA(board)
        via.SetPosition(at(*point))
        via.SetWidth(k.FromMM(cfg['via_mm']))
        via.SetDrill(k.FromMM(cfg['drill_mm']))
        via.SetNet(net(board,'A'))
        board.Add(via)
    source=tmp_path/'board.kicad_pcb'
    k.SaveBoard(str(source),board)
    board=k.LoadBoard(str(source))
    selection=area.bounds([4,1,17,9])
    base=area.header(source,cfg,selection,True)
    plan,=area.plans(board,selection,cfg,set(),set())
    paths=area.search(board,engines/'grid',base,cfg,True,plan,tmp_path,1)
    assert paths and area.attempt(board,plan,paths,cfg,True,selection)=='changed'
    assert tracks(board)==set(OUTER)


def test_strips_follow_outline():
    poly=k.SHAPE_POLY_SET()
    poly.NewOutline()
    for x,y in [(0,0),(4,0),(4,4),(0,4)]:
        poly.Append(k.FromMM(x),k.FromMM(y))
    assert list(multilayer.strips(poly))==[((0,0),(4,4))]
    poly.NewHole()
    for x,y in [(1,2),(2,1),(3,2),(2,3)]:
        poly.Append(k.FromMM(x),k.FromMM(y),-1,0)
    boxes=list(multilayer.strips(poly))
    def covered(x,y):
        return any(a<=x<=c and b<=y<=d for (a,b),(c,d) in boxes)
    for i in range(41):
        for j in range(41):
            x,y=i/10,j/10
            depth=1-abs(x-2)-abs(y-2)
            assert covered(x,y) or depth>0
            assert not (covered(x,y) and depth>.05)
