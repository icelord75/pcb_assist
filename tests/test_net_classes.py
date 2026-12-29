"""A net class may leave fields out. KiCad then calls it 'Power,Default' and takes them from the next class."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pcbnew as k
import pytest

import net_classes
from test_optimize_spokes import board, run

# KiCad joins the names as soon as any field is missing.
FULL = dict(name='Default',clearance=.2,track_width=.2,via_diameter=.6,via_drill=.3,priority=2147483647,
            microvia_diameter=.3,microvia_drill=.1,diff_pair_width=.2,diff_pair_gap=.25,diff_pair_via_gap=.25,
            wire_width=6,bus_width=12,line_style=0,tuning_profile='',
            pcb_color='rgba(0, 0, 0, 0.000)',schematic_color='rgba(0, 0, 0, 0.000)')


def with_classes(path, *extra, patterns=()):
    """The board of test_optimize_spokes.py with three signal nets."""
    draft = path.with_name('draft.kicad_pcb')
    board(draft)  # pcbnew remembers the project of a path that it has loaded
    path.write_bytes(draft.read_bytes())
    path.with_suffix('.kicad_pro').write_text(json.dumps(dict(net_settings=dict(
        classes=[FULL,*extra],meta=dict(version=4),
        netclass_patterns=[dict(netclass=c,pattern=n) for c,n in patterns]))))
    return k.LoadBoard(str(path))


def names(b):
    return {t.GetNetname():str(t.GetNetClassName()) for t in b.GetTracks()}


def test_fields_come_from_the_class_that_has_them(tmp_path):
    pcb = tmp_path/'a.kicad_pcb'
    b = with_classes(pcb,dict(name='Power',track_width=.5,priority=0),dict(name='HV',clearance=.45,priority=1),
                     dict(name='Idle',priority=2),patterns=[('Power','LEFT'),('HV','RIGHT')])
    assert names(b)['LEFT']=='Power,Default' and names(b)['RIGHT']=='HV,Default'
    rows = net_classes.table(b,pcb.with_suffix('.kicad_pro'))
    get = lambda name:(rows[name]['clearance'],rows[name]['track_width'])
    assert get('Power,Default')==(.2,.5)
    assert get('HV,Default')==(.45,.2)
    assert get('Default')==get('Idle')==(.2,.2)
    from optimize import Space
    space = Space(b,rows)
    gaps = {entry[0]:entry[4] for entries in space.index.values() for entry in entries}
    assert gaps['RIGHT']==k.FromMM(.45) and gaps['LEFT']==k.FromMM(.2)
    assert space.gap>=k.FromMM(.45)


def test_complete_classes_stay_as_written(tmp_path):
    pcb = tmp_path/'a.kicad_pcb'
    power = dict(FULL,name='Power',clearance=.3,track_width=.8,priority=0)
    b = with_classes(pcb,power,patterns=[('Power','LEFT')])
    rows = net_classes.table(b,pcb.with_suffix('.kicad_pro'))
    assert names(b)['LEFT']=='Power'
    assert rows=={'Default':FULL,'Power':power}


@pytest.mark.parametrize('project',[None,{},{'net_settings':{'classes':None}}])
def test_project_without_classes(tmp_path, project):
    pcb = tmp_path/'a.kicad_pcb'
    board(pcb)
    file = pcb.with_suffix('.kicad_pro')
    file.unlink(missing_ok=True)
    if project is not None:
        file.write_text(json.dumps(project))
    rows = net_classes.table(k.LoadBoard(str(pcb)),file)
    assert rows=={} if project is None else rows['Default']['clearance']==.2


def test_empty_values(tmp_path):
    pcb = tmp_path/'a.kicad_pcb'
    b = with_classes(pcb,dict(name='Power',clearance=None,track_width=.5,priority=0),patterns=[('Power','LEFT')])
    rows = net_classes.table(b,pcb.with_suffix('.kicad_pro'))
    assert (rows['Power,Default']['clearance'],rows['Power']['clearance'])==(.2,.2)
    assert all(row['clearance']>=0 and row['track_width']>=0 for row in rows.values())


def test_supply_dialog_knows_composite_classes(tmp_path):
    from signal_check import suggest
    assert suggest({'A1':'HV,Analog','A2':'Bus,Default','A3':'Default'},{})['analog']==['A1']
    script = '''
from PyQt6.QtWidgets import QApplication,QWidget
from power_dialog import PowerDialog
app=QApplication([])
w=QWidget(); w.t=lambda *a:a[-1]
trace=lambda n:[n,'F.Cu',0,0,1,0,.2]
frame=dict(traces=[trace('X'),trace('Y')],net_classes={'X':'HV,Power','Y':'Default'},class_widths={'HV,Power':1.5,'Power':.2})
d=PowerDialog(w,frame,{},[])
assert d.selected()=={'X':1.5},d.selected()
'''
    subprocess.run([sys.executable,'-B','-c',script],check=True,cwd=Path(net_classes.__file__).parent,
                   env=dict(os.environ,QT_QPA_PLATFORM='offscreen'))


def test_member():
    assert net_classes.member('Power',{'Power'}) and net_classes.member('HV,Power,Default',{'Power'})
    assert not net_classes.member('PowerX,Default',{'Power'})
    assert net_classes.main('Power,Default')=='Power' and net_classes.main('Default')=='Default'


def test_optimizer_runs_with_a_partial_class(tmp_path):
    pcb = tmp_path/'a.kicad_pcb'
    before = with_classes(pcb,dict(name='Power',track_width=.5,priority=0),patterns=[('Power','LEFT')])
    out,log = run(tmp_path,pcb)
    after = k.LoadBoard(str(out))
    assert names(before)['LEFT']=='Power,Default'
    count = lambda b,net:sum(t.GetNetname()==net for t in b.GetTracks())
    assert count(after,'FREE')<count(before,'FREE'),log
