"""Widths of the net classes in the desktop app: settings on their way to the run, what the window shows, what is kept."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pcbnew as k
import pytest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
pytest.importorskip('PyQt6')
from PyQt6.QtWidgets import QApplication

import contacts
import run_history
import run_workspace
from grid_rules import class_widths as enabled
from settings_editor import Settings
from test_class_widths import POWER, board, pad
from test_settings import board as parts
from test_spokes import mm

ROOT = Path(__file__).resolve().parents[1]
RAW = {'contact_refs':['J1']}


@pytest.fixture(scope='module')
def app():
    return QApplication.instance() or QApplication([])


def window(tmp_path, code, *args):
    subprocess.run([sys.executable,'-B','-c',"""
import json,os,sys,time
from pathlib import Path
from gui import QApplication,Window
app=QApplication([])
def wait(fn):
    limit=time.monotonic()+240  # a loaded computer needs several times the usual 40 seconds
    while not fn():
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()<limit
"""+code,*map(str,args)],cwd=ROOT,check=True,timeout=270,
        env=dict(os.environ,QT_QPA_PLATFORM='offscreen',HOME=str(tmp_path),XDG_CONFIG_HOME=str(tmp_path)))


def test_wizard_leaves_the_widths_to_the_net_classes(tmp_path):
    window(tmp_path,"""
from grid_rules import settings
import roles
from wizard_gui import Wizard
roles.approved_profile=lambda cfg,*a:cfg
profile=Path('examples/divider/profile.json')
w=Window('examples/divider/divider.kicad_pcb')
wait(lambda:w.proc is None)
sent=[]
w.start=lambda **kw:sent.append(w.rule_set['grid'])
for raw in ({},dict(gap_mm=.15),dict(width_mm=.1),dict(class_widths=True)):
    path=Path(sys.argv[1])/'rules.json'
    path.write_text(json.dumps(raw))
    w.files['grid']=str(path)
    for proposal in (False,True):
        w.files['profile']='' if proposal else str(profile)
        d=Wizard(w)
        wait(lambda:d.baseline is not None)
        d.action.addItem('','place')  # without a profile offered only for parts outside the board
        d.action.setCurrentIndex(d.action.findData('place'))
        if proposal:
            d.preview_grid,d.proposal=settings(raw),json.loads(profile.read_text())
        else:
            d.approved={'R1':'any block'}
        d.refresh()
        assert d.go.isEnabled(),d.error.text()
        assert d.grid['width_mm']==.1
        d.run()
        assert sent.pop()==raw,(raw,proposal)
        assert w.rule_set is None
        d.reject()
w.close()
""",tmp_path)


@pytest.mark.parametrize('raw',[{},{'class_widths':True},{'class_widths':False},{'width_mm':.2}])
@pytest.mark.parametrize('typed',['','0.1','0,10','0.15'])
def test_typed_width_is_kept_with_the_box_on(app, raw, typed):
    dialog = Settings(None,parts(),{},raw,False,'EN')
    dialog.grid.classes.setChecked(True)
    dialog.grid.fields['width_mm'].setText(typed)
    grid = dialog.values()[1]
    assert enabled(grid) and grid.get('width_mm')==(float(typed.replace(',','.')) if typed else None)
    again = Settings(None,parts(),{},grid,False,'EN')
    assert again.grid.classes.isChecked() and again.values()[1]==grid
    again.grid.classes.setChecked(False)
    assert not enabled(again.values()[1])


def test_window_follows_the_second_try_and_the_widening(tmp_path):
    window(tmp_path,"""
w=Window('examples/divider/divider.kicad_pcb')
wait(lambda:w.proc is None)
class Busy:
    pass
root=Path(sys.argv[1])/'run'
(root/'route/width-try-1').mkdir(parents=True)
w.root=root
w.job=dict(route=True)
w.initial_copper={k:w.active[k] for k in ('traces','vias','via_sizes','length')}
w.proc,w.previewing=Busy(),False
w.receive(dict(event='route',limit=350,seed=7,attempt=1,total=3))
log,paths=root/'route/passes.log',root/'route/paths'
log.write_text(''.join(f'{i} 400 90\\n' for i in range(60)))
paths.touch()
w.poll_paths()
w.active.update(live=dict(step=60),length=99)
w.stats()
assert len(w.chart.values)==60 and w.phase=='audit' and not w.pause_btn.isEnabled()
for path in (log,paths):
    path.rename(root/'route/width-try-1'/path.name)
for passes in (1,59,60):  # 60 as before, all of them new
    log.write_text(''.join(f'{i} {60-i} 5\\n' for i in range(passes)))
    w.poll_paths()
    w.stats()
    assert w.chart.values==[60-i for i in range(passes)] and w.phase=='route' and w.pause_btn.isEnabled()
    assert 'live' not in w.active and w.active['length']==w.initial_copper['length']
for name,length in (('route',1),('detour',2)):
    (root/name/'report').mkdir(parents=True)
    (root/name/'report/metrics.json').write_text(json.dumps(dict(active=dict(w.base,length=length))))
w.receive(dict(event='optimize',stages=['baseline','final']))
assert w.active['length']==1
w.receive(dict(event='optimize',stages=['baseline','width','necks','final'],folder='detour/report'))
assert w.active['length']==2
w.proc=None
w.close()
""",tmp_path)


def test_files_of_the_rejected_tries(tmp_path):
    work = tmp_path/'work'
    waste = ('input','spokes','spokes.map','paths','paths.raw','paths.rejected')
    kept = ('passes.log','grid2.json','a.kicad_pcb')
    routes = ('route','failed-1-seed-7','trials/7/route')
    for route in routes:
        for folder in (route,route+'/width-try-1'):
            (work/folder).mkdir(parents=True)
            for name in (*waste,*kept):
                (work/folder/name).touch()
    folders = [route+tail for route in routes for tail in ('','/width-try-1')]
    assert run_history.candidates(work,'done').keys()=={f'{folder}/{name}' for folder in folders for name in waste}
    run_workspace.publish(work,tmp_path/'done')
    assert {str(p.relative_to(tmp_path/'done')) for p in (tmp_path/'done').rglob('*') if p.is_file()}=={
        f'{folder}/{name}' for folder in folders for name in kept}


def test_a_paused_run_keeps_them(tmp_path, monkeypatch):
    import run_state
    monkeypatch.setattr(run_state,'verify',lambda root:None)
    (tmp_path/'work/route/width-try-1').mkdir(parents=True)
    for name in ('paused.json','route/input','route/width-try-1/input','route/width-try-1/paths'):
        (tmp_path/'work'/name).touch()
    run_workspace.publish(tmp_path/'work',tmp_path/'paused')
    assert (tmp_path/'paused/route/width-try-1/paths').is_file()
    assert not run_history.candidates(tmp_path/'paused','done')


def track(b, net, points, width):
    for a,c in zip(points,points[1:]):
        t = k.PCB_TRACK(b)
        t.SetStart(mm(*a))
        t.SetEnd(mm(*c))
        t.SetWidth(k.FromMM(width))
        t.SetLayer(k.F_Cu)
        t.SetNet(b.FindNet(net))
        b.Add(t)


@pytest.fixture
def routed(tmp_path):
    """Two exits of 0.2 mm in a contact window, as routed with net classes. GND is poured on both sides, P and N are open."""
    path = board(tmp_path/'src',[POWER,dict(POWER,name='Pair',track_width=.15,clearance=.1)],[('Pair','[PN]')])
    b = k.BOARD()
    source = k.LoadBoard(str(path))
    for d in source.GetDrawings():
        b.Add(d.Duplicate())
    nets = {}
    for name in ('SIG','VCC','GND','P','N'):
        nets[name] = k.NETINFO_ITEM(b,name)
        b.Add(nets[name])
    for ref,net,x,y in (('A','SIG',9,10),('B','VCC',11,10),('G1','GND',2,2),('G2','GND',18,2)):
        pad(b,ref,nets[net],x,y,1,1)
    def smd(ref, spots, size):
        f = k.FOOTPRINT(b)
        f.SetReference(ref)
        b.Add(f)
        for n,(net,x,y) in enumerate(spots,1):
            p = k.PAD(f)
            p.SetAttribute(k.PAD_ATTRIB_SMD)
            p.SetShape(k.PAD_SHAPE_RECTANGLE)
            p.SetSize(mm(*size))
            p.SetLayerSet(k.PAD.SMDMask())
            p.SetNumber(str(n))
            p.SetPosition(mm(x,y))
            p.SetNet(nets[net])
            f.Add(p)
        return f
    f = smd('J1',[('SIG',9,14),('VCC',11,14)],(.6,1.5))
    s = k.PCB_SHAPE(f,k.SHAPE_T_RECT)
    s.SetLayer(k.F_Mask)
    s.SetStart(mm(8,13))
    s.SetEnd(mm(12,15))
    s.SetWidth(0)
    s.SetFilled(True)
    f.Add(s)
    f.SetAllowSolderMaskBridges(True)  # KiCad names other items of the same bridge each time
    smd('J2',[(net,x,y) for y in (17,19) for net,x in (('P',5),('N',5.325))],(.15,.15))
    for net,x in (('SIG',9),('VCC',11)):
        track(b,net,[(x,10),(x,14)],.2)
    for layer in (k.F_Cu,k.B_Cu):
        z = k.ZONE(b)
        z.SetLayer(layer)
        z.SetNet(nets['GND'])
        z.Outline().NewOutline()
        for x,y in ((1,1),(19,1),(19,8),(1,8)):
            z.Outline().Append(mm(x,y))
        b.Add(z)
    k.ZONE_FILLER(b).Fill(b.Zones())
    result = path.with_name('b.kicad_pcb')
    k.SaveBoard(str(result),b,True)
    result.with_suffix('.kicad_pro').write_bytes(path.with_suffix('.kicad_pro').read_bytes())
    return result


def exits(path):
    rows = json.loads(path.read_text())
    return [sorted(row['exits']) for row in rows if not row['foreign_tracks']]


def test_stitching_beside_a_contact_window(routed, tmp_path):
    import stitch
    profile = dict(signal_check=dict(ground=['GND'],analog=['SIG'],digital=[],return_mm=3))
    b = k.LoadBoard(str(routed))
    b.Delete(b.FindFootprintByReference('J2'))  # stitching wants no open nets
    k.SaveBoard(str(routed),b,True)
    b = k.LoadBoard(str(routed))
    stitch.run(routed,tmp_path/'out',{},RAW,profile,{},lambda *a,**kw:None,b)
    assert json.loads((tmp_path/'out/summary.json').read_text())['reason']=='added'
    assert exits(tmp_path/'out/contacts.json')==[['SIG','VCC']]


def test_pair_beside_a_contact_window(routed, tmp_path):
    import diffpair
    b = k.LoadBoard(str(routed))
    # The pair is narrower than the routed exits.
    diffpair.run(routed,tmp_path/'out',dict(plus='P',minus='N',layer='F.Cu'),RAW,{},{},lambda *a,**kw:None,b)
    assert exits(tmp_path/'out/contacts.json')==[['SIG','VCC']]
    assert json.loads((tmp_path/'out/report/grid2.json').read_text())==RAW


@pytest.mark.parametrize('noted',[True,False])
def test_steps_after_a_narrower_pair(routed, tmp_path, noted):
    """The pair of 0.15 mm lies elsewhere. The exits in the window still have the 0.2 mm they were routed with."""
    import diffpair
    import finish
    from class_widths import NOTE
    from stitch import window_rules
    if noted:
        routed.with_name(NOTE).write_text(json.dumps(dict(width_mm=.2,source='net classes',reserved=0,tries=[])))
    diffpair.run(routed,tmp_path/'out',dict(plus='P',minus='N',layer='F.Cu'),RAW,{},{},lambda *a,**kw:None,
                 k.LoadBoard(str(routed)))
    result = tmp_path/'out/report'/routed.name
    b = k.LoadBoard(str(result))
    assert {t.GetWidth() for t in b.GetTracks()}=={150000,200000}
    assert result.with_name(NOTE).is_file()==noted
    contacts.audit(b,window_rules(b,RAW),tmp_path/'after.json')
    assert exits(tmp_path/'after.json')==[['SIG','VCC']]
    finish.Finish(result,tmp_path/'finish',dict(grid=RAW))
    assert exits(tmp_path/'finish/contacts-before.json')==[['SIG','VCC']]


@pytest.mark.parametrize('noted',[True,False])
@pytest.mark.parametrize('net,points,width',[
    ('SIG',[(9,14),(9,12.5)],.4),      # wider than the exits
    ('SIG',[(9,14),(9.6,14)],.2),      # out of its lane
    ('GND',[(10,12.5),(10,15.5)],.1),  # foreign
])
def test_extra_copper_in_a_window_is_still_found(routed, tmp_path, noted, net, points, width):
    from class_widths import NOTE
    from stitch import window_rules
    if noted:
        routed.with_name(NOTE).write_text(json.dumps(dict(width_mm=.2,source='net classes',reserved=0,tries=[])))
    b = k.LoadBoard(str(routed))
    track(b,'VCC',[(15,10),(16,10)],.15)
    track(b,net,points,width)
    with pytest.raises(ValueError,match='Copper in contact window'):
        contacts.audit(b,window_rules(b,RAW),tmp_path/'extra.json')


def test_audit_of_a_routed_board_with_a_contact_window(routed, tmp_path):
    run = tmp_path/'run'
    run.mkdir()
    off = dict.fromkeys(('escape','place','rotate','route','reroute','optimize'),False)
    (run/'job.json').write_text(json.dumps(dict(off,board=str(routed),grid='',profile='',critical='',seed=7,layers=2,
                                                settings=dict(profile={},grid=RAW))))
    done = subprocess.run([sys.executable,'-B',ROOT/'src/gui_worker.py','run',run],capture_output=True,text=True,timeout=100)
    assert done.returncode==0,done.stdout+done.stderr
    assert exits(run/'contacts.json')==[['SIG','VCC']]
    # A width set by hand still counts.
    from stitch import window_rules
    b = k.LoadBoard(str(routed))
    with pytest.raises(ValueError):
        contacts.audit(b,window_rules(b,dict(RAW,width_mm=.1)),tmp_path/'narrow.json')
