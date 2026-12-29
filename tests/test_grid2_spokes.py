"""grid2.py itself keeps thermal spokes and never fails because of them."""
import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pcbnew as k
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/d) for d in ('tests','src')]
import desktop_runtime
import grid2
import spoke_plan
import spokes
from project_paths import NATIVE
from test_spokes import make, mm, pad

RULES = dict(width_mm=.2,gap_mm=.2,edge_mm=.3,via_mm=.6,drill_mm=.3,passes=50)


def board(folder, crossing=False):
    """A GND pad in a pour. Two bars take its side spokes, the shortest way of SIG takes the upper one."""
    folder.mkdir()
    path = folder/'a.kicad_pcb'
    b = make(path)
    rows = [('L',8.6,10,.2,2,None),('R',11.4,10,.2,2,None),('A',5,8.9,.6,.6,'SIG'),('B',15,8.9,.6,.6,'SIG')]
    if crossing:
        rows += [('C',13,15,.6,.6,'C'),('D',18,15,.6,.6,'C'),('E',15.5,12.5,.6,.6,'E'),('F',15.5,17.5,.6,.6,'E')]
    nets = {name:k.NETINFO_ITEM(b,name) for name in sorted({r[-1] for r in rows if r[-1]})}
    for net in nets.values():
        b.Add(net)
    for ref,x,y,w,h,net in rows:
        f = k.FOOTPRINT(b)
        f.SetReference(ref)
        f.SetPosition(mm(x,y))
        b.Add(f)
        p = k.PAD(f)
        p.SetAttribute(k.PAD_ATTRIB_SMD)
        p.SetShape(k.PAD_SHAPE_RECTANGLE)
        p.SetSize(mm(w,h))
        layers = k.LSET()
        layers.AddLayer(k.F_Cu)
        p.SetLayerSet(layers)
        p.SetNumber('1')
        p.SetPosition(mm(x,y))
        if net:
            p.SetNet(nets[net])
        f.Add(p)
    k.SaveBoard(str(path),b)
    (folder/'grid2.json').write_text(json.dumps(RULES))
    return path


@pytest.fixture(scope='module')
def binary(tmp_path_factory):
    return desktop_runtime.program(NATIVE/'grid2.cpp',tmp_path_factory.mktemp('router')/'router')


@pytest.fixture(scope='module')
def plain(tmp_path_factory):
    out = tmp_path_factory.mktemp('plain')/'router'
    subprocess.run(['g++','-O2','-std=c++17',NATIVE/'grid2.cpp','-o',out],check=True)
    return out


@pytest.fixture
def route(tmp_path, monkeypatch, binary):
    """Run route() with a router compiled once. Returns the result folder and what became of the spokes."""
    monkeypatch.setattr(desktop_runtime,'program',lambda source,output:shutil.copy2(binary,output))
    def run(name, config=None, src=None):
        src = src or board(tmp_path/name)
        (src.parent/'grid2.json').write_text(json.dumps({**RULES,**(config or {})}))
        out = tmp_path/(name+'-out')
        assert grid2.route(argparse.Namespace(board=src,out=out,config=None,profile=None,seed=7,reroute=False,smooth=True)) in (0,2)
        return out,json.loads((out/'spokes.json').read_text())
    return run


def kept(out):
    """Spokes in the fill of the routed board, before thermal_guard.py repairs anything."""
    path = next(out.glob('*.kicad_pcb.bak-*-before-thermal'),out/'a.kicad_pcb')
    b = k.LoadBoard(str(shutil.copy2(path,out/'counted.kicad_pcb')))
    k.ZONE_FILLER(b).Fill(b.Zones())
    return spokes.count(b,next(p for p in b.GetPads() if p.GetNetname()=='GND'),k.F_Cu)[0]


def test_keeps_a_spoke_and_can_be_turned_off(route):
    on,state = route('on')
    assert state['used'] and (state['pads'],state['damaged'],state['left'])==(1,1,0)
    off,state = route('off',config=dict(thermal_spokes=False))
    assert state==dict(used=False,reason='off in the settings')
    assert not (off/'spokes').exists()
    assert (kept(on),kept(off))==(2,1)


@pytest.mark.parametrize('script,reason',[
    ('import signal,time\nsignal.signal(signal.SIGTERM,signal.SIG_IGN)\ntime.sleep(600)\n','no fill of the bare board within 1 s'),
    ('raise SystemExit(5)\n','preparation failed (5), see spokes.log')])
def test_routes_when_the_preparation_hangs_or_fails(route,tmp_path,monkeypatch,script,reason):
    (tmp_path/'child.py').write_text(script)
    monkeypatch.setattr(spoke_plan,'__file__',str(tmp_path/'child.py'))
    monkeypatch.setattr(spoke_plan,'PREPARE',1 if 'sleep' in script else 60)
    started = []
    popen = subprocess.Popen
    monkeypatch.setattr(spoke_plan.subprocess,'Popen',lambda *a,**kw:started.append(popen(*a,**kw)) or started[-1])
    out,state = route('bare')
    assert state==dict(used=False,reason=reason)
    assert (out/'report/metrics.json').is_file() and kept(out)==1
    assert next(p for p in started if str(tmp_path/'child.py') in p.args).returncode is not None


def test_an_orphaned_preparation_ends_by_itself(tmp_path):
    """Its parent holds the limit and may be killed. The fake fill keeps the interpreter lock."""
    src = board(tmp_path/'a')
    (tmp_path/'child.py').write_text(
        'import ctypes,sys\nsys.path[:0]=sys.argv[5:]\nimport pcbnew,spoke_plan\n'
        'class Filler:\n    def __init__(self,b): pass\n    def Fill(self,z): ctypes.PyDLL(None).sleep(60)\n'
        'pcbnew.ZONE_FILLER=Filler\nspoke_plan.PREPARE=-7\nspoke_plan.main(*sys.argv[1:5])\n')
    (tmp_path/'rules').write_text(json.dumps(dict(RULES,origin=[0,0],contact_refs=[])))
    out = tmp_path/'spokes'
    done = subprocess.run([sys.executable,'-B',tmp_path/'child.py',src,tmp_path/'rules',out,tmp_path/'map',ROOT/'src'],
                          capture_output=True,text=True,timeout=30)
    assert done.returncode==1 and 'in Fill' in done.stderr and not out.exists()


def test_routes_again_without_a_plan_the_router_refuses(route,tmp_path,monkeypatch):
    (tmp_path/'child.py').write_text("import sys\nopen(sys.argv[3],'w').write('pad nonsense\\n')\n")
    monkeypatch.setattr(spoke_plan,'__file__',str(tmp_path/'child.py'))
    out,state = route('bad')
    assert not state['used'] and 'router exit 3' in state['reason']
    assert (out/'report/metrics.json').is_file() and kept(out)==1


def test_says_why_there_is_nothing_to_keep(tmp_path):
    src = board(tmp_path/'a')
    cfg = dict(RULES,origin=[0,0],contact_refs=[])
    def plan(name,**change):
        out = tmp_path/name
        out.mkdir()
        (out/'grid2.json').write_text(json.dumps(cfg))
        for f in src.parent.glob('a.kicad_*'):
            shutil.copy2(f,out)
        with spoke_plan.Plan(out/'a.kicad_pcb',{**cfg,**change},out) as p:
            return p.variables(),p.reason
    env,reason = plan('plain')
    assert reason is None and env['PCB_SPOKES']==str(tmp_path/'plain/spokes')
    assert len((tmp_path/'plain/spokes.map').read_text().splitlines())==4==(tmp_path/'plain/spokes').read_text().count('ray ')+2
    src.with_suffix('.kicad_dru').write_text('(version 1)\n(rule a (constraint zone_connection solid))\n')
    assert plan('custom')==({},'project rules change the thermal relief')
    src.with_suffix('.kicad_dru').unlink()
    b = k.LoadBoard(str(src))
    for z in b.Zones():
        z.SetFillMode(k.ZONE_FILL_MODE_HATCH_PATTERN)
        z.SetHatchThickness(k.FromMM(.3))
        z.SetHatchGap(k.FromMM(.3))
    k.SaveBoard(str(src),b)
    assert plan('hatched')==({},'a hatched pour is finer than its spokes')
    for z in b.Zones():
        z.SetFillMode(k.ZONE_FILL_MODE_POLYGONS)
        z.SetPadConnection(k.ZONE_CONNECTION_FULL)
    k.SaveBoard(str(src),b)
    assert plan('solid')==({},'no pads with thermal relief')


def test_pause_and_continue_with_the_same_plan(route,tmp_path,monkeypatch):
    src = board(tmp_path/'x',crossing=True)
    whole,state = route('whole',src=src)
    assert state['damaged']==1 and state['left']==0
    gate = tmp_path/'gate'
    gate.touch()
    monkeypatch.setenv('PCB_PAUSE',str(gate))
    with pytest.raises(SystemExit) as stop:
        route('paused',src=src)
    assert stop.value.code==75
    gate.unlink()
    monkeypatch.setenv('PCB_PREVIOUS',str(tmp_path/'paused-out'))
    monkeypatch.setattr(spoke_plan,'__file__','/nowhere')  # the plan is taken over, not made again
    frame = tmp_path/'live.paths'
    monkeypatch.setenv('PCB_ASSIST_FRAME',str(frame))
    resumed,again = route('resumed',src=src)
    assert again['used'] and again['left']==0
    for name in ('paths','paths.raw'):
        assert (resumed/name).read_bytes()==(whole/name).read_bytes()
    head, = [l for l in frame.read_text().splitlines() if l.startswith('!live frame')]
    assert head.split()[4:]==['-1','@spokes']


@pytest.mark.parametrize('args',[['50','--smooth'],['50','--branch'],['1','--escape']])
def test_other_callers_get_the_same_paths(tmp_path,binary,plain,args):
    """One build serves all. Without variables it must repeat the build without the spokes."""
    data = '0 12 0 12\nn 1 0 A\np 20 120 0 A\np 220 120 0 B\nn 2 0 B\np 120 20 0 C\np 120 220 3 D\nn 3 0 C\np 40 40 0 E\np 200 210 2 F\n'
    found = []
    for name,exe in (('new',binary),('old',plain)):
        out = tmp_path/name
        call = [exe,'--escape' if '--escape' in args else out,'7','100','.2','.5','.2','.2',*[a for a in args if a!='--escape']]
        r = subprocess.run(call,input=data,text=True,capture_output=True)
        # The arrays are larger, everything else is equal, the log included.
        log = [l for l in r.stderr.splitlines() if not l.startswith('Grid arrays')]
        found.append((r.returncode,r.stdout,log,[p.read_bytes() for p in sorted(tmp_path.glob(name+'*'))]))
    assert found[0]==found[1] and found[0][0]==0
