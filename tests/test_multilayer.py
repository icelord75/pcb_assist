from pathlib import Path
from io import StringIO
import shutil
import subprocess
import json
import pytest
import pcbnew as k
import grid
from board_rules import FOUR
from multilayer import layer_map
from gui import paths_frame
from live_race import heat_frame

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def router(tmp_path_factory):
    path=tmp_path_factory.mktemp('multi')/'router'
    subprocess.run(['g++','-O3','-std=c++17',ROOT/'native/grid.cpp','-o',path],check=True)
    return path


@pytest.mark.parametrize('count',[6,8])
def test_inner(count,router,tmp_path):
    board=k.LoadBoard(str(ROOT/'examples/divider/divider.kicad_pcb'))
    board.SetCopperLayerCount(count)
    names=['F.Cu',*[f'In{i}.Cu' for i in range(2,count-1)],'B.Cu']
    cfg={'signal_layers':names}
    assert [k.LayerName(x) for x in layer_map(board,cfg)]==names
    via=len(names)
    target=via-2
    # A wall on every other signal layer forces a plated transition in both directions.
    data=['0 20 0 10',f'!stack {via} 0']
    data.extend(f's -1 0 {i} 200 0 200 200 .2 0 0' for i in range(via) if i!=target)
    data+=['n 1 0 /VIN','p 50 100 0 A','p 350 100 0 B']
    file=tmp_path/'paths'
    subprocess.run([router,file,'42'],input='\n'.join(data)+'\n',text=True,check=True)
    text=file.read_text()
    live=paths_frame(text,[100,50],layers=names)
    assert len(live['vias'])==2
    assert {x[1] for x in live['traces']}=={'F.Cu',names[target]}
    assert heat_frame(f'1 1\n2 3 {via} 1',[0,0],names)['cells'][0][2]=='via'
    grid.apply(board,[100,50],text.splitlines(),cfg)
    saved=tmp_path/'test.kicad_pcb'
    k.SaveBoard(str(saved),board,True)
    b=k.LoadBoard(str(saved))
    assert any(k.LayerName(t.GetLayer())==f'In{count-2}.Cu' for t in b.GetTracks())
    assert b.GetCopperLayerCount()==count


def test_reject_maps():
    b=k.LoadBoard(str(ROOT/'examples/divider/divider.kicad_pcb'))
    b.SetCopperLayerCount(6)
    for layers in [['B.Cu'],['F.Cu','In5.Cu','B.Cu'],['F.Cu','F.Cu','B.Cu']]:
        with pytest.raises(ValueError):
            layer_map(b,dict(signal_layers=layers))


@pytest.mark.parametrize('count',[6,8])
def test_keepout_roundtrip(count,router,tmp_path):
    """Force the last inner layer and ask KiCad to verify all the actual copper."""
    src=ROOT/'examples/divider/divider.kicad_pcb'
    dest=tmp_path/src.name
    for ext in ('.kicad_pro','.kicad_sch','.kicad_pcb'):
        shutil.copyfile(src.with_suffix(ext),dest.with_suffix(ext))
    b=k.LoadBoard(str(dest))
    b.SetCopperLayerCount(count)
    target=f'In{count-2}.Cu'
    for layer in b.GetEnabledLayers().CuStack():
        if k.LayerName(layer)==target:
            continue
        zone=k.ZONE(b)
        zone.SetIsRuleArea(True)
        zone.SetLayer(layer)
        zone.SetDoNotAllowTracks(True)
        zone.SetDoNotAllowVias(False)
        zone.SetDoNotAllowPads(False)
        zone.SetDoNotAllowFootprints(False)
        zone.SetDoNotAllowZoneFills(False)
        outline=zone.Outline()
        outline.NewOutline()
        for x,y in [(112,50),(113,50),(113,64),(112,64)]:
            outline.Append(k.FromMM(x),k.FromMM(y))
        b.Add(zone)
    cfg={key:[] for key in 'power digital sensitive pair partial mounts connected start'.split()}
    data=StringIO()
    grid.export(b,cfg,data)
    assert len(cfg['signal_layers'])==count
    paths=tmp_path/'paths'
    subprocess.run([router,paths,'42'],input=data.getvalue(),text=True,check=True)
    grid.apply(b,cfg['origin'],paths.read_text().splitlines(),cfg)
    assert any(t.GetClass()=='PCB_TRACK' and k.LayerName(t.GetLayer())==target for t in b.GetTracks())
    saved=tmp_path/'routed.kicad_pcb'
    k.SaveBoard(str(saved),b,True)
    for ext in ('.kicad_pro','.kicad_sch'):
        shutil.copyfile(src.with_suffix(ext),saved.with_suffix(ext))
    report=tmp_path/'drc.json'
    subprocess.run(['kicad-cli','pcb','drc','--refill-zones','--schematic-parity',
                    '--format','json','-o',report,saved],check=True)
    audit=json.loads(report.read_text())
    assert not audit['unconnected_items'] and not audit['schematic_parity']
    assert not [v for v in audit['violations'] if v['severity']=='error']


def test_outside_ground_ring(router,tmp_path):
    data='0 20 0 10\n!stack 4 1\nplane 0 4 -100 -200 600 -200 600 400 -100 400\nn 1 0 GND\np 50 100 0 A\n'
    out=tmp_path/'paths'
    subprocess.run([router,out,'42'],input=data,text=True,check=True)
    assert paths_frame(out.read_text(),[0,0],layers=['F.Cu','In2.Cu','In3.Cu','B.Cu'])['vias']


def test_plane_and_via_guard():
    import multilayer
    b=k.LoadBoard(str(ROOT/'examples/divider/divider.kicad_pcb'))
    b.SetCopperLayerCount(8)
    zone=k.ZONE(b)
    zone.SetLayer(k.In4_Cu)
    zone.SetNet(b.FindNet('/VIN'))
    b.Add(zone)
    cfg=multilayer.inspect(b)
    assert 'In4.Cu' not in cfg['signal_layers']
    assert cfg['planes']=={'In4.Cu':['/VIN']}
    via=k.PCB_VIA(b)
    via.SetViaType(k.VIATYPE_BLIND)
    via.SetLayerPair(k.F_Cu,k.In1_Cu)
    b.Add(via)
    with pytest.raises(ValueError,match='through vias'):
        multilayer.check_vias(b)
