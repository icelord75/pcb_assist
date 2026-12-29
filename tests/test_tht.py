"""THT opt-in, reverse clearance, rotation and real KiCad round trips."""
from pathlib import Path
import json
import pytest
from place import k, box, optimize, position, xy, envelope, validate_part
from auto_profile import propose


def fixture():
    board=k.LoadBoard(str(Path('examples/divider/divider.kicad_pcb').resolve()))
    fp=board.FindFootprintByReference('R1')
    for p in fp.Pads():
        p.SetAttribute(k.PAD_ATTRIB_PTH)
        p.SetLayerSet(k.LSET.AllCuMask())
        p.SetDrillSize(k.VECTOR2I(400000,400000))
    position(fp,160,80,0)
    return board,fp


def signature(board):
    return sorted((f.GetReference(),p.GetNumber(),p.GetNetname(),tuple(k.ToMM(p.GetDrillSize())))
                  for f in board.GetFootprints() for p in f.Pads())


def test_roundtrip(tmp_path):
    b,f=fixture()
    before=signature(b)
    with pytest.raises(ValueError,match='through-hole'):
        propose(b)
    cfg=json.loads(json.dumps(propose(b,tht=True)))
    assert tuple(xy(f))==(160,80)
    cfg['auto_sides']=True
    optimize(b,cfg)
    pose=tuple(xy(f)),f.GetOrientationDegrees(),f.GetLayer()
    assert pose[0][0]<120 and pose[2]==k.F_Cu
    path=str(tmp_path/'test.kicad_pcb')
    k.SaveBoard(path,b,True)
    loaded=k.LoadBoard(path)
    fp=loaded.FindFootprintByReference('R1')
    assert (tuple(xy(fp)),fp.GetOrientationDegrees(),fp.GetLayer())==pose
    assert signature(loaded)==before


@pytest.mark.parametrize('back',[True,False])
@pytest.mark.parametrize('probe',[True,False])
def test_reverse_collision_before_probe(back,probe):
    b,f=fixture()
    obstacle=b.FindFootprintByReference('C1')
    flip=f if back else obstacle
    flip.Flip(flip.GetPosition(),k.FLIP_DIRECTION_LEFT_RIGHT)
    position(obstacle,110,55,0)
    position(f,110,55,90)
    area=[a+d for a,d in zip(envelope(f),[-.01,-.01,.01,.01])]
    position(f,160,80,0)
    cfg=dict(allow_tht=True,auto_sides=True,gap=.2,step=.5,
             place=dict(R1=dict(pair=['1','J1','1'],area=area,angles=[90],max_mm=15,
                                side='B' if back else 'F')))
    seen=[]
    check=seen.append if probe else None
    with pytest.raises(ValueError,match='no placement'):
        optimize.__wrapped__(b,cfg,check)
    assert not seen
    position(obstacle,116,60,0)
    position(f,160,80,0)
    optimize.__wrapped__(b,cfg,check)
    assert tuple(xy(f))==(110,55) and f.IsFlipped()==back and f.GetOrientationDegrees()==90
    assert len(seen)==int(probe)


def test_protect_port_and_mixed():
    b,f=fixture()
    with pytest.raises(ValueError,match='ports'):
        validate_part(b.FindFootprintByReference('J1'),True)
    next(iter(f.Pads())).SetAttribute(k.PAD_ATTRIB_NPTH)
    with pytest.raises(ValueError,match='mixed'):
        propose(b,tht=True)


def test_reverse_keepout():
    b,f=fixture()
    cfg=propose(b,tht=True)
    cfg['keepout']={'B':[cfg['place']['R1']['area']]}
    with pytest.raises(ValueError,match='no placement'):
        optimize(b,cfg)


def test_text_fallback_preserves_spacing_and_source():
    b,f=fixture()
    before=tuple(xy(f))
    plain=propose(b,tht=True)
    note=k.PCB_TEXT(b)
    note.SetText('TEST')
    note.SetTextSize(k.VECTOR2I(30000000,30000000))
    note.SetLayer(k.F_SilkS)
    note.SetPosition(k.VECTOR2I(110000000,57000000))
    b.Add(note)
    assert propose(b,tht=True)==dict(plain,review_silkscreen=True)
    assert tuple(xy(f))==before


def test_preview_matches_cli(tmp_path):
    import subprocess
    import sys
    from wizard import tht_preview
    b,f=fixture()
    path=tmp_path/'parked.kicad_pcb'
    k.SaveBoard(str(path),b,True)
    before=path.read_bytes()
    preview=tht_preview(path)
    assert preview['rows'][0][:3]==['R1','THT','F']
    for lang in ['ru','en','de','zh']:
        out=tmp_path/(lang+'.json')
        subprocess.run([sys.executable,'-B','src/auto_profile.py',path,out,'--tht','--lang',lang],
                       check=True,timeout=20)
        assert json.loads(out.read_text())==preview['profile']
    assert path.read_bytes()==before


def cooled_fixture():
    """R1 with a pad on both sides in its middle and a thermal via in it, as under a QFN."""
    board=k.LoadBoard(str(Path('examples/divider/divider.kicad_pcb').resolve()))
    fp=board.FindFootprintByReference('R1')
    for layers,attribute,size,drill in (([k.F_Cu],k.PAD_ATTRIB_SMD,600000,0),([k.B_Cu],k.PAD_ATTRIB_SMD,600000,0),
                                        (None,k.PAD_ATTRIB_PTH,500000,200000)):
        pad=k.PAD(fp)
        pad.SetNumber('3')
        pad.SetAttribute(attribute)
        if layers:
            only=k.LSET()
            only.AddLayer(layers[0])
            pad.SetLayerSet(only)
        else:
            pad.SetLayerSet(k.LSET.AllCuMask())
        pad.SetSize(k.VECTOR2I(size,size))
        pad.SetDrillSize(k.VECTOR2I(drill,drill))
        pad.SetPosition(fp.GetPosition())
        pad.SetNet(next(iter(fp.Pads())).GetNet())
        fp.Add(pad)
    return board,fp


@pytest.mark.parametrize('probe',[True,False])
def test_thermal_vias_leave_a_part_smd(probe):
    b,f=cooled_fixture()
    validate_part(f,False)
    below=b.FindFootprintByReference('C1')
    below.Flip(below.GetPosition(),k.FLIP_DIRECTION_LEFT_RIGHT)
    position(f,110,55,0)
    area=[v+d for v,d in zip(box(f),[-.01,-.01,.01,.01])]
    position(f,160,80,0)
    cfg=dict(gap=.2,step=.5,auto_sides=True,place=dict(R1=dict(pair=['1','J1','1'],area=area,angles=[0],max_mm=15,side='F')))
    seen=[]
    check=seen.append if probe else None
    position(below,110,55,0)  # on the other side, right below the vias
    with pytest.raises(ValueError,match='no placement'):
        optimize.__wrapped__(b,cfg,check)
    assert not seen
    # Beside the vias there is room below the body.
    position(below,110,57,0)
    optimize.__wrapped__(b,cfg,check)
    assert tuple(xy(f))==(110,55) and not f.IsFlipped()


def test_part_keeps_off_the_pads_of_the_other_side():
    b,f=cooled_fixture()
    position(f,110,55,0)
    c=b.FindFootprintByReference('C1')
    c.Flip(c.GetPosition(),k.FLIP_DIRECTION_LEFT_RIGHT)
    position(c,110,55,0)
    area=[v+d for v,d in zip(box(c),[-.01,-.01,.01,.01])]
    position(c,160,80,0)
    cfg=dict(gap=.2,step=.5,place=dict(C1=dict(pair=['1','J1','1'],area=area,angles=[0],max_mm=15,side='B')))
    with pytest.raises(ValueError,match='no placement'):
        optimize.__wrapped__(b,cfg)


@pytest.mark.parametrize('change',['net','outside','number','npth'])
def test_other_holes_make_a_part_through_hole(change):
    b,f=cooled_fixture()
    hole=next(p for p in f.Pads() if p.GetDrillSize().x)
    if change=='net':
        hole.SetNet(next(p.GetNet() for p in f.Pads() if p.GetNetname()!=hole.GetNetname()))
    elif change=='outside':
        hole.SetPosition(hole.GetPosition()+k.VECTOR2I(300000,0))
    elif change=='number':
        hole.SetNumber('4')
    else:
        hole.SetAttribute(k.PAD_ATTRIB_NPTH)
    with pytest.raises(ValueError,match='not an SMD'):
        validate_part(f,False)
