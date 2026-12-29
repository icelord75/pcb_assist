"""Boards that repeat a reference or leave it empty."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from assist import view
from place import k, optimize, position, xy
from references import check_refs, display_refs, repeats

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT/'examples/divider'
LIB = '/usr/share/kicad/footprints/'


def add(board, ref, name, x, y, net='', lib='MountingHole', angle=0):
    fp = k.FootprintLoad(LIB+lib+'.pretty', name)
    fp.SetReference(ref)
    position(fp,x,y,angle)
    board.Add(fp)
    for pad in fp.Pads():
        if net:
            pad.SetNet(board.FindNet(net))
    return fp


def project(folder, *extra):
    """The divider without its schematic on a taller board, with more footprints below."""
    folder.mkdir()
    for ext in ('.kicad_pcb','.kicad_pro'):
        shutil.copy2(DEMO/('divider'+ext),folder)
    shutil.copy2(DEMO/'grid2.json',folder)
    pcb = folder/'divider.kicad_pcb'
    board = k.LoadBoard(str(pcb))
    for item in list(board.GetDrawings()):
        if item.GetLayer()==k.Edge_Cuts:
            board.Delete(item)
    edge = k.PCB_SHAPE(board,k.SHAPE_T_RECT)
    edge.SetLayer(k.Edge_Cuts)
    edge.SetStart(k.VECTOR2I_MM(100,50))
    edge.SetEnd(k.VECTOR2I_MM(120,80))
    board.Add(edge)
    for args in extra:
        add(board,*args)
    k.SaveBoard(str(pcb),board)
    return pcb


HOLES = [(ref,'MountingHole_2.2mm_M2',x,y) for ref,y in (('REF**',77),('',72)) for x in (117,103)]
PINS = [('J8','PinHeader_1x01_P2.54mm_Vertical',x,66,'/MID','Connector_PinHeader_2.54mm') for x in (104,116)]


def test_holes_and_marks_are_ordinary(tmp_path):
    board = k.LoadBoard(str(project(tmp_path/'p',*HOLES)))
    data = view(board,{})
    assert {ref for ref in data['parts'] if '#' in ref}=={'REF**#1','REF**#2','#1','#2'}
    assert {'R1','R2','C1','J1'}<data['parts'].keys() and len(data['parts'])==8
    # Reading order, whatever the order in the file.
    assert data['parts']['#1']['xy']==(103,72) and data['parts']['REF**#2']['xy']==(117,77)
    assert 'repeats' not in data and not data['issues']
    assert {'#1','REF**#2'}<set(data['preplaced'])


def test_a_real_reference_keeps_its_name(tmp_path):
    board = k.LoadBoard(str(project(tmp_path/'p',*HOLES,('REF**#1','MountingHole_2.2mm_M2',110,73))))
    parts = view(board,{})['parts']
    assert parts['REF**#1']['xy']==(110,73) and {'REF**#2','REF**#3'}<parts.keys()


def test_electrical_repeats_are_named(tmp_path):
    board = k.LoadBoard(str(project(tmp_path/'p',*HOLES,*PINS)))
    assert repeats(board)==[dict(ref='J8',parts=['J8#1','J8#2'],nets=['/MID'])]
    data = view(board,{})
    assert data['repeats']==repeats(board) and not data['issues']
    # Without a reference or with a single pin only the part with a net counts.
    add(board,'H1','MountingHole_2.2mm_M2_Pad',112,58)
    add(board,'H1','MountingHole_2.2mm_M2_Pad',107,58)
    add(board,'R1','R_0603_1608Metric',110,62,'','Resistor_SMD')
    add(board,'REF**','PinHeader_1x01_P2.54mm_Vertical',110,75,'/VIN','Connector_PinHeader_2.54mm')
    for fp in board.GetFootprints():
        if fp.GetReference()=='J8':
            for pad in fp.Pads():
                pad.SetNetCode(0)
    rows = repeats(board)
    assert [(row['ref'],row['parts']) for row in rows]==[('R1',['R1#1','R1#2']),('REF**',['REF**#1'])]
    assert rows[1]['nets']==['/VIN']


OLD = """(kicad_pcb (version 20171130) (host pcbnew 5.1.9)
 (general (thickness 1.6)) (page A4)
 (layers (0 F.Cu signal) (31 B.Cu signal) (44 Edge.Cuts user) (49 F.Fab user))
 (net 0 "") (net 1 GND)
 %s
 (gr_line (start 0 0) (end 40 0) (layer Edge.Cuts) (width 0.1))
 (gr_line (start 40 0) (end 40 20) (layer Edge.Cuts) (width 0.1))
 (gr_line (start 40 20) (end 0 20) (layer Edge.Cuts) (width 0.1))
 (gr_line (start 0 20) (end 0 0) (layer Edge.Cuts) (width 0.1))
)"""


def test_kicad5_without_ids(tmp_path):
    """New UUIDs at every load and another order after saving, but the same names."""
    pcb = tmp_path/'old.kicad_pcb'
    pcb.write_text(OLD % '\n '.join(
        f'(module Hole{n} (layer F.Cu) (at {x} {y}) (fp_text reference REF** (at 0 0) (layer F.Fab))'
        f' (pad 1 thru_hole circle (at 0 0) (size 2 2) (drill 1) (layers *.Cu) {net}))'
        for n,(x,y,net) in enumerate([(30,15,''),(5,5,'(net 1 GND)'),(30,5,''),(5,15,'(net 1 GND)'),(18,9,''),(12,9,'')])))
    one,two = (k.LoadBoard(str(pcb)) for _ in range(2))
    ids = [{fp.m_Uuid.AsString() for fp in b.GetFootprints()} for b in (one,two)]
    assert not ids[0]&ids[1]
    first = view(one,{})
    assert first['parts']['REF**#1']['xy']==(5,5) and first['repeats'][0]['nets']==['GND']
    copy = tmp_path/'copy.kicad_pcb'
    k.SaveBoard(str(copy),two)
    for board in (two,k.LoadBoard(str(copy))):
        data = view(board,{})
        assert all(data[key]==first[key] for key in ('parts','pad_shapes','repeats'))
        assert sorted(data['preplaced'])==first['preplaced']


@pytest.mark.parametrize('cfg',[
    {'place':{'J8':{'pair':['1','R1','1']}}}, {'place':{'R1':{'pair':['1','J8','1']}}},
    {'fixed':{'J8':{}}}, {'pads_only':['J8#1']}, {'contact_refs':['J8']}, {'groups':[['R1','J8']]},
    {'no_vias':[['J8','1']]}, {'access':{'ports':{'J8':{}}}},
    {'decoupling':{'pairs':{'C1':['1','J8','1']}}}, {'decoupling':{'pairs':{'J8':['1','R1','1']}}},
    {'offsets':{'J8.1':[0,0]}}, {'connected':['J8.1']}, {'mounts':['J8.1']},
    {'escape':{'offsets':{'J8.1':[0,0]}}}, {'fixed':{'J8#1':{}}}, {'offsets':{'J8#2.1':[0,0]}},
])
def test_ambiguous_names_are_refused(tmp_path,cfg):
    board = k.LoadBoard(str(project(tmp_path/'p',*HOLES,*PINS)))
    with pytest.raises(ValueError,match='Ambiguous reference: J8'):
        check_refs(board,{},cfg)
    # The same settings with a unique part pass on the same board.
    check_refs(board,json.loads(json.dumps(cfg).replace('J8#1','J1').replace('J8#2','J1').replace('J8','J1')))


def test_placement_avoids_every_repeat(tmp_path):
    cfg = json.loads((DEMO/'profile.json').read_text())
    pcb = project(tmp_path/'p')
    board = k.LoadBoard(str(pcb))
    c1 = board.FindFootprintByReference('C1')
    position(c1,150,60,0)
    k.SaveBoard(str(pcb),board)
    optimize(board,cfg)
    spot = xy(c1)
    crowded = k.LoadBoard(str(pcb))
    # The first of two holes stands where the capacitor would go, the last one far away.
    for x,y in (spot,(110,75)):
        add(crowded,'REF**','MountingHole_2.2mm_M2',x,y)
    cfg['place']['C1'].update(area=[100.1,50.1,119.9,79.9],max_mm=30)
    optimize(crowded,cfg)
    assert xy(crowded.FindFootprintByReference('C1'))!=spot
    cfg['place']['C1']['pair'][1] = 'REF**'
    with pytest.raises(ValueError,match='Ambiguous'):
        view(crowded,cfg)


def test_pads_only_covers_every_repeat(tmp_path):
    from mechanics import inspect
    cfg = json.loads((DEMO/'profile.json').read_text())
    board = k.LoadBoard(str(project(tmp_path/'p')))
    c1 = board.FindFootprintByReference('C1')
    position(c1,150,60,0)
    optimize(board,cfg)
    spot = xy(c1)
    position(c1,150,60,0)
    for x,w in ((spot[0],12),(150,1)):
        logo = k.FOOTPRINT(board)
        logo.SetReference('G***')
        logo.SetPosition(k.VECTOR2I_MM(x,spot[1]))
        for text in (logo.Reference(),logo.Value()):
            text.SetVisible(False)
        art = k.PCB_SHAPE(logo,k.SHAPE_T_RECT)
        art.SetLayer(k.F_SilkS)
        art.SetStart(k.VECTOR2I_MM(x-w/2,spot[1]-3))
        art.SetEnd(k.VECTOR2I_MM(x+w/2,spot[1]+3))
        logo.Add(art)
        board.Add(logo)
    cfg['pads_only'] = ['G***']
    optimize(board,cfg)
    assert xy(c1)==spot
    # The cable check follows the same rule.
    x,y = xy(board.FindFootprintByReference('J1'))
    cable = [spot[0]-1,spot[1]-1,spot[0]+1,spot[1]+1]
    rule = dict(xy=[x,y],angle=board.FindFootprintByReference('J1').GetOrientationDegrees(),side='F',cable=cable)
    crossing = [issue for only in ([],['G***']) for issue in inspect(board,dict(fixed={'J1':rule},pads_only=only)) if 'G***' in issue]
    assert len(crossing)==1
    assert not any('G***' in issue for issue in view(board,cfg)['issues'])


def test_automatic_profile(tmp_path):
    from auto_profile import propose
    from tht_text import diagnostic
    board = k.LoadBoard(str(project(tmp_path/'p',*HOLES,*PINS)))
    position(board.FindFootprintByReference('C1'),150,60,0)
    cfg = propose(board)
    assert set(cfg['place'])=={'C1'} and '#' not in cfg['place']['C1']['pair'][1]
    next(fp for ref,fp in display_refs(board) if ref=='J8#2').SetPosition(k.VECTOR2I_MM(170,60))
    with pytest.raises(ValueError,match='Repeated references.*J8#') as error:
        propose(board)
    assert diagnostic('RU',str(error.value))=='Сначала разместите вручную · J8#1'  # Numbers follow the position.


def test_opened_board(tmp_path):
    from dc import network, stack_info
    from gui_worker import preview_data
    pcb = project(tmp_path/'p',*HOLES,*PINS)
    data = preview_data(pcb)
    assert set(data['repeated_refs'])=={'J8#1','J8#2','REF**#1','REF**#2','#1','#2'}
    assert set(data['repeated_refs'])<=set(data['protected_refs'])
    # The pads of two J8 are two terminals of the direct current analysis.
    options = dict(net='/MID',temp_c=20,wall_um=20,source='J8#1.1',loads={'J8#2.1':.1})
    with pytest.raises(ValueError,match='Disconnected'):  # Both are found, only the tracks are missing.
        network(k.LoadBoard(str(pcb)),stack_info(pcb),options)
    with pytest.raises(ValueError,match='missing pad'):
        network(k.LoadBoard(str(pcb)),stack_info(pcb),dict(options,source='J8.1'))


def grid2(pcb,out,*args):
    return subprocess.run([sys.executable,'-B',ROOT/'grid2.py',pcb,out,*args],capture_output=True,text=True,timeout=100)


@pytest.mark.skipif(not shutil.which('kicad-cli'),reason='Needs KiCad CLI')
def test_a_plane_connects_only_its_own_pads(tmp_path):
    """REF**.1 on the plane must not hide REF**.1 of another net from the router."""
    from route_placement import plane_connections
    pcb = project(tmp_path/'p')
    board = k.LoadBoard(str(pcb))
    board.SetCopperLayerCount(4)
    zone = k.ZONE(board)
    zone.SetLayer(k.In1_Cu)
    zone.SetNet(board.FindNet('/RET'))
    outline = zone.Outline()
    outline.NewOutline()
    for x,y in ((101,51),(119,51),(119,79),(101,79)):
        outline.Append(k.FromMM(x),k.FromMM(y))
    board.Add(zone)
    for fp in list(board.GetFootprints()):
        if fp.GetReference()!='J1':
            board.Delete(fp)
    pin,lib = 'PinHeader_1x01_P2.54mm_Vertical','Connector_PinHeader_2.54mm'
    for ref,x,net in (('J5',105,'/RET'),('REF**',110,'/RET'),('REF**',115,'/VIN')):
        add(board,ref,pin,x,70,net,lib)
    cfg = {'connected':[]}
    plane_connections(board,cfg,tmp_path/'planes')
    assert 'J5.1' in cfg['connected'] and 'REF**.1' not in cfg['connected']


@pytest.mark.skipif(not shutil.which('g++') or not shutil.which('kicad-cli'),reason='Needs g++ and KiCad CLI')
def test_grid2_from_end_to_end(tmp_path):
    pcb = project(tmp_path/'p',*HOLES,*PINS)
    raw = pcb.read_bytes()
    profile = tmp_path/'profile.json'
    profile.write_text(json.dumps({'fixed':{'J8':dict(xy=[104,66],side='F',angle=0)}}))
    refused = grid2(pcb,tmp_path/'no','--profile',profile)
    assert refused.returncode==1 and 'Ambiguous reference: J8' in refused.stderr
    assert not (tmp_path/'no/passes.log').exists()  # Before the routing, not after it.
    run = grid2(pcb,tmp_path/'out')
    assert run.returncode==0, run.stdout+run.stderr
    assert 'Repeated reference J8: J8#1, J8#2' in run.stdout and raw==pcb.read_bytes()
    data = json.loads((tmp_path/'out/report/metrics.json').read_text())
    active,base = data['active'],data['base']
    assert active['parts']==base['parts'] and active['repeats']==base['repeats'] and not active['issues']
    assert active['drc']['opens']==active['drc']['errors']==0
    html = (tmp_path/'out/report/index.html').read_text()
    assert 'Mehrfach vergebene Bezeichner' in html and html.count('</script>')==1
    saved = k.LoadBoard(str(tmp_path/'out'/pcb.name))
    assert sorted(fp.GetReference() for fp in saved.GetFootprints())==sorted(
        fp.GetReference() for fp in k.LoadBoard(str(pcb)).GetFootprints())


def test_report_of_other_boards_is_unchanged():
    from html_ui import repeats_note
    html = (ROOT/'assets/report.html').read_text()
    assert 'Repeated references' not in html and 'Repeated references' in repeats_note(html)


@pytest.mark.skipif(not shutil.which('kicad-cli') or not Path('/usr/share/kicad/3dmodels').is_dir(),
                    reason='Needs KiCad CLI and 3D models')
def test_models_of_repeats(tmp_path):
    from board3d import read_glb
    rows = [(ref,'R_0603_1608Metric',x,74,'','Resistor_SMD',90) for ref,x in
            (('J8',116),('J8',104),('',112),('',108))]
    pcb = project(tmp_path/'p',*rows)
    board = k.LoadBoard(str(pcb))
    glb = tmp_path/'x.glb'
    subprocess.run(['kicad-cli','pcb','export','glb','--subst-models','-o',glb,pcb],check=True,capture_output=True)
    parts = dict(display_refs(board))
    meshes,found = read_glb(glb,parts)
    assert {'J8#1','J8#2','#1','#2','R1'}<=found.keys()
    for ref in ('J8#1','J8#2','#1','#2','R1'):
        points = [v for a,b in found[ref] for v in meshes[1][a:b,:9].reshape(-1,3)]
        assert abs(sum(p[0] for p in points)/len(points)-xy(parts[ref])[0])<1, ref


@pytest.mark.skipif(not shutil.which('kicad-cli') or not Path('/usr/share/kicad/3dmodels').is_dir(),
                    reason='Needs KiCad CLI and 3D models')
def test_model_with_a_node_named_like_its_footprint(tmp_path):
    from board3d import read_glb
    name = 'L_Wurth_WE-LQSH-2010'
    parts = (('L1',104),('L2',110),('',116))
    pcb = project(tmp_path/'p',*((ref,name,x,74,'','Inductor_SMD_Wurth') for ref,x in parts))
    glb = tmp_path/'x.glb'
    subprocess.run(['kicad-cli','pcb','export','glb','--subst-models','-o',glb,pcb],check=True,capture_output=True)
    # The node of the part without a reference has the same name as a node inside each model.
    assert glb.read_bytes().count(json.dumps(name).encode())>=4
    meshes,found = read_glb(glb,dict(display_refs(k.LoadBoard(str(pcb)))))
    for ref,x in parts:
        assert all(abs(p[0]-x)<2 for a,b in found[ref] for p in meshes[1][a:b,:9].reshape(-1,3)), ref


@pytest.mark.skipif(not shutil.which('g++') or not shutil.which('kicad-cli'),reason='Needs g++ and KiCad CLI')
def test_desktop(tmp_path):
    """Open, route, optimize and show in 3D."""
    import os
    pytest.importorskip('PyQt6')
    pcb = project(tmp_path/'p',*HOLES,*PINS)
    subprocess.run([sys.executable,'-B','-c',"""
import sys,time
from pathlib import Path
from gui import Window,QApplication
from viewer3d import Viewer
app=QApplication([])
w=Window(sys.argv[1])
w.show()
def wait(busy):
    end=time.monotonic()+80
    while busy() and time.monotonic()<end:
        app.processEvents()
        time.sleep(.02)
    assert not busy(),w.log.toPlainText()
wait(lambda:w.proc)
w.output=Path(sys.argv[2])
assert w.phase=='ready' and 'J8 ×2' in w.log.toPlainText(),w.log.toPlainText()
assert 'REF**' not in w.log.toPlainText()
assert w.canvas.reason('J8#1') and w.canvas.reason('#2') and not w.canvas.reason('R1')
w.route.setChecked(True)
w.optimize.setChecked(True)
w.go.click()
wait(lambda:w.proc)
assert w.phase=='done' and w.active['drc']['opens']==0,w.log.toPlainText()
rows=[w.issues.item(i).text() for i in range(w.issues.count())]
row=next(i for i,text in enumerate(rows) if 'J8 ×2' in text)
w.locate(row)
assert [tuple(p) for p in w.canvas.mark]==[(104,66),(116,66)]
w.canvas.grab()
v=Viewer(w)
v.show()
wait(lambda:v.scene is None and not v.failed)
assert not v.failed,v.status.text()
v.close()
w.close()
""",str(pcb),str(tmp_path)],cwd=ROOT,check=True,timeout=100,
        env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)))
