"""Track widths from the KiCad net classes on two layers, and the way back when they do not fit."""
import argparse
from io import StringIO
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace

import pcbnew as k
import pytest

import class_widths
import desktop_runtime
import grid2
import run_state
from board_rules import STEP, resolve
from grid_rules import class_widths as enabled, settings
from project_paths import NATIVE
from test_board_rules import LEGACY
from test_net_classes import FULL
from test_spokes import mm

SRC = Path(grid2.__file__).parent


def pad(b, ref, net, x, y, w, h):
    f = k.FOOTPRINT(b)
    f.SetReference(ref)
    f.SetPosition(mm(x,y))
    b.Add(f)
    p = k.PAD(f)
    p.SetAttribute(k.PAD_ATTRIB_PTH)
    p.SetShape(k.PAD_SHAPE_RECTANGLE)
    p.SetSize(mm(w,h))
    p.SetDrillSize(mm(.5,.5))
    p.SetLayerSet(k.PAD.PTHMask())
    p.SetNumber('1')
    p.SetPosition(mm(x,y))
    if net:
        p.SetNet(net)
    f.Add(p)


def board(folder, classes=(), patterns=(), wall=False, default=.2, minimum=0):
    """SIG and VCC cross the board. The wall leaves a slot of 0.6 mm: 0.1 mm goes through, 0.4 mm does not."""
    folder.mkdir()
    draft,path = folder/'draft.kicad_pcb',folder/'a.kicad_pcb'
    b = k.BOARD()
    edge = k.PCB_SHAPE(b,k.SHAPE_T_RECT)
    edge.SetLayer(k.Edge_Cuts)
    edge.SetStart(mm(0,0))
    edge.SetEnd(mm(20,20))
    b.Add(edge)
    nets = {name:k.NETINFO_ITEM(b,name) for name in ('SIG','VCC','ALONE')}
    for net in nets.values():
        b.Add(net)
    for ref,net,x,y in (('A','SIG',4,10),('B','SIG',16,10),('C','VCC',3,4),('D','VCC',3,16),('E','ALONE',17,3)):
        pad(b,ref,nets[net],x,y,1,1)
    if wall:
        pad(b,'W1',None,10,5,1,9.4)
        pad(b,'W2',None,10,15,1,9.4)
    k.SaveBoard(str(draft),b,True)
    path.write_bytes(draft.read_bytes())  # pcbnew remembers the project of a path that it has loaded
    rules = dict(min_clearance=0,min_track_width=minimum,min_via_diameter=.5,min_through_hole_diameter=.2,
                 min_via_annular_width=.1,min_copper_edge_clearance=.2,min_hole_clearance=.2,min_hole_to_hole=.2)
    path.with_suffix('.kicad_pro').write_text(json.dumps(dict(board=dict(design_settings=dict(rules=rules)),
        net_settings=dict(classes=[dict(FULL,track_width=default),*classes],meta=dict(version=4),
                          netclass_patterns=[dict(netclass=c,pattern=n) for c,n in patterns]))))
    return path


POWER = dict(FULL,name='Power',track_width=.5,priority=0)


def plans(path, explicit=False, narrow=.1, chosen=None):
    return class_widths.plans(k.LoadBoard(str(path)),{},explicit,narrow,chosen)


def test_the_setting():
    assert enabled({}) and not enabled(dict(width_mm=.1)) and not enabled(dict(class_widths=False))
    assert enabled(dict(width_mm=.1,class_widths=True))
    with pytest.raises(ValueError):
        settings(dict(class_widths=1))
    assert settings({})==settings(settings({})) and 'class_widths' not in settings({})


def test_base_width_and_what_follows_it(tmp_path):
    path = board(tmp_path/'a',[POWER,dict(FULL,name='Thin',track_width=.12,priority=1)],[('Power','VCC'),('Thin','ALONE')])
    first,second,last = plans(path)
    # The thin class has a net of one pad, nothing to route.
    assert first==dict(width_mm=.2,source='net classes',wide=dict(VCC=500))
    assert second==dict(width_mm=.1,source='default',wide=dict(SIG=200,VCC=500))
    assert last==dict(width_mm=.1,source='default',wide={})
    # A higher minimum of the board, and a width set by hand.
    assert [(p['width_mm'],p['source'],p['wide']) for p in plans(path,narrow=.3)]==[
        (.3,'board minimum',dict(VCC=500)),(.3,'board minimum',{})]
    assert [(p['width_mm'],p['source'],p['wide']) for p in plans(path,True,.15)]==[
        (.15,'settings',dict(SIG=200,VCC=500)),(.15,'settings',{})]


def test_whole_micrometres_never_below_the_class(tmp_path):
    assert plans(board(tmp_path/'a',default=.1998))[0]['width_mm']==.2
    assert plans(board(tmp_path/'b',default=.2032))[0]['width_mm']==.204
    assert plans(board(tmp_path/'c',default=5))[0]['width_mm']==2


def test_boards_without_class_data_and_of_kicad_5(tmp_path):
    from assist import snapshot
    path = board(tmp_path/'a')
    path.with_suffix('.kicad_pro').unlink()
    bare = tmp_path/'bare.kicad_pcb'
    bare.write_bytes(path.read_bytes())
    assert class_widths.wanted(k.LoadBoard(str(bare)))=={}
    assert plans(bare)==[dict(width_mm=.1,source='default',wide={})]
    old = tmp_path/'old.kicad_pcb'
    old.write_text(LEGACY)
    out = tmp_path/'out'
    out.mkdir()
    assert class_widths.wanted(k.LoadBoard(str(snapshot(old,out))))=={'A':.25}


def test_the_router_hears_of_wider_nets_only(tmp_path):
    b = k.LoadBoard(str(board(tmp_path/'a')))
    cfg = settings(dict(first_nets=['VCC']))
    def text(**kw):
        stream = StringIO()
        grid2.export(b,cfg,stream,**kw)
        return stream.getvalue().splitlines()
    plain = text()
    assert not any(line.startswith('wide') for line in plain) and text(wide={})==plain
    rows = text(wide=dict(VCC=500))
    at = rows.index('wide 500')
    assert rows[at-2].split()[::3]==['n','VCC'] and rows[at-1]=='priority -1' and rows[at+1].startswith('p ')
    assert rows[:at]+rows[at+1:]==plain


def test_gap_beside_a_diagonal_track(tmp_path):
    """The router compares grid points. A via 0.201 mm from the points of a diagonal track is 0.199 mm from the track."""
    b = k.LoadBoard(str(board(tmp_path/'a')))
    cfg = settings(dict(width_mm=.254,via_mm=.55))
    assert resolve(b,cfg,2)['gap_mm']==.2
    gap = resolve(b,dict(cfg,class_widths=True),2)['gap_mm']
    assert .2<gap<=.203
    limit = gap+(.55+.254)/2
    for n in range(1,60,2):
        if math.hypot(n//2,n//2+1)*STEP>=limit:
            assert n*STEP/math.sqrt(2)>=.602-5e-4


@pytest.fixture(scope='module')
def binary(tmp_path_factory):
    return desktop_runtime.program(NATIVE/'grid2.cpp',tmp_path_factory.mktemp('router')/'router')


@pytest.fixture
def route(tmp_path, monkeypatch, binary):
    monkeypatch.setattr(desktop_runtime,'program',lambda source,output:shutil.copy2(binary,output))
    def run(src, config=None, profile=None, name='out', keep=False):
        (src.parent/'grid2.json').write_text(json.dumps(config or {}))
        (tmp_path/'user.json').write_text(json.dumps(profile or {}))
        out = tmp_path/name
        assert grid2.route(argparse.Namespace(board=src,out=out,config=None,profile=tmp_path/'user.json',seed=7,
                                              reroute=False,smooth=True,keep_width=keep)) in (0,2)
        return out
    return run


def widths(pcb, net):
    return {round(t.GetWidth()/1e6,3) for t in k.LoadBoard(str(pcb)).GetTracks() if t.GetNetname()==net and t.GetClass()!='PCB_VIA'}


def read(path):
    return json.loads(path.read_text())


def test_every_class_gets_its_width(route, tmp_path):
    src = board(tmp_path/'a',[POWER],[('Power','VCC')])
    out = route(src)
    note = read(out/'routed-width.json')
    assert (note['width_mm'],note['source'],note['reserved'])==(.2,'net classes',1) and len(note['tries'])==1
    assert read(out/'routing-rules.json')['width_source']=='net classes'
    assert widths(out/src.name,'SIG')=={.2} and widths(out/src.name,'VCC')=={.5}
    shown = read(out/'report/metrics.json')['active']['widths']
    assert shown==read(out/'report/widths.json') and shown['router']==note
    row = shown['classes']['Power']
    assert (row['target'],row['nets'],row['minimum'],row['below'])==(.5,1,.5,0) and row['full']==row['length']>10
    # The saved settings give the same start for later tools.
    saved = read(out/'grid2.json')
    assert saved['width_mm']==.2 and enabled(saved)
    # A width that the user gave one net comes first. A later step may ask to leave the widths alone.
    # A remark of the audit about the placement does not stop the widening.
    far = dict(D=dict(pair=['1','C','1'],side='F',max_mm=1))
    own = route(src,profile=dict(power_widths=dict(VCC=.35),place=far),name='own')
    assert widths(own/src.name,'VCC')=={.35}
    assert len(read(own/'report/metrics.json')['active']['issues'])==1
    left = route(src,name='left',keep=True)
    assert widths(left/src.name,'VCC')=={.2} and not (left/'widening').exists()


def test_a_width_set_by_hand_stays(route, tmp_path):
    src = board(tmp_path/'a',[POWER],[('Power','VCC')])
    out = route(src,dict(width_mm=.15))
    assert widths(out/src.name,'SIG')==widths(out/src.name,'VCC')=={.15}
    assert 'wide ' not in (out/'input').read_text() and read(out/'routed-width.json')['source']=='settings'
    out = route(src,dict(width_mm=.15,class_widths=True),name='both')
    assert read(out/'routed-width.json')['width_mm']==.15
    assert widths(out/src.name,'SIG')=={.2} and widths(out/src.name,'VCC')=={.5}


def test_falls_back_when_the_class_width_does_not_pass(route, tmp_path, capfd):
    src = board(tmp_path/'a',wall=True,default=.4)
    out = route(src)
    note = read(out/'routed-width.json')
    assert note['width_mm']==.1 and note['source']=='default'
    assert [(t['width_mm'],t.get('failed')) for t in note['tries']]==[(.4,'unreachable'),(.1,None)]
    assert (out/'width-try-1/input').is_file() and read(out/'width-try-1/grid2.json')['width_mm']==.4
    said = capfd.readouterr().out
    assert '0.4 mm · net classes' in said and 'trying again' in said and 'routed with 0.1 mm · default' in said
    # Wide again on both sides of the slot, narrow inside.
    row = read(out/'report/metrics.json')['active']['widths']['classes']['Default']
    assert row['minimum']<.3 and row['full']>10 and 0<row['below']<6
    assert read(out/'report/metrics.json')['active']['drc']['errors']==0


def test_goes_back_to_the_best_try(route, tmp_path, monkeypatch):
    """KiCad finds errors on every try, fewest on the first one."""
    src = board(tmp_path/'a',[POWER],[('Power','VCC')])
    found = iter([2,5,3])
    monkeypatch.setattr(class_widths,'problems',lambda *a:next(found,0))
    out = route(src,keep=True)
    note = read(out/'routed-width.json')
    assert note['width_mm']==.2 and [t['problems'] for t in note['tries']]==[2,5,3]
    assert widths(out/src.name,'SIG')=={.2} and read(out/'grid2.json')['width_mm']==.2
    assert not (out/'width-try-1/paths').exists() and (out/'width-try-3/paths').is_file()


@pytest.mark.parametrize('took,second',[(3600,1200),(1000,2600),(0,3600)])
def test_tries_with_a_way_back_share_an_hour(route, tmp_path, monkeypatch, took, second):
    src = board(tmp_path/'a',[POWER],[('Power','VCC')])
    real,seen,now = run_state.engine,[],[0]
    monkeypatch.setattr(grid2,'time',SimpleNamespace(monotonic=lambda:now[0]))
    def engine(command,out,limit=7200,**extra):
        seen.append((command[3],command[8],limit,'wide ' in (out/'input').read_text()))
        if len(seen)<3:
            now[0] += took
            raise subprocess.TimeoutExpired(command,limit)
        return real(command,out,limit,**extra)
    monkeypatch.setattr(run_state,'engine',engine)
    out = route(src)
    assert seen==[('200','120',3600,True),('100','120',second,True),('100','350',7200,False)]
    assert [t['seconds'] for t in read(out/'routed-width.json')['tries']]==[took,took,0]
    assert [t.get('failed') for t in read(out/'routed-width.json')['tries']]==['time','time',None]
    assert widths(out/src.name,'VCC')=={.5}


def test_a_paused_try_keeps_its_time(route, tmp_path, monkeypatch):
    src = board(tmp_path/'a',[POWER],[('Power','VCC')])
    real,seen,now = run_state.engine,[],[0]
    monkeypatch.setattr(grid2,'time',SimpleNamespace(monotonic=lambda:now[0]))
    def pause(command,out,limit=7200,**extra):
        seen.append(limit)
        now[0] += 1000
        raise SystemExit(run_state.PAUSED)
    monkeypatch.setattr(run_state,'engine',pause)
    for name in ('one','two'):
        with pytest.raises(SystemExit):
            route(src,name=name)
        monkeypatch.setenv('PCB_PREVIOUS',str(tmp_path/name))
    assert read(tmp_path/'two/routed-width.json')['paused']==2000
    def go(command,out,limit=7200,**extra):
        monkeypatch.delenv('PCB_PREVIOUS',raising=False)
        seen.append(limit)
        now[0] += 300
        if limit<7200:
            raise subprocess.TimeoutExpired(command,limit)
        return real(command,out,limit,**extra)
    monkeypatch.setattr(run_state,'engine',go)
    note = read(route(src,name='three')/'routed-width.json')
    assert seen==[3600,2600,1600,1300,7200]
    assert [t['seconds'] for t in note['tries']]==[2300,300,300] and 'paused' not in note


def test_a_try_that_stopped_getting_better_is_given_up(route, tmp_path, monkeypatch):
    log = tmp_path/'passes.log'
    def verdict(counts, tail=''):
        log.write_text('@spokes 1 2 3\n'+''.join(f'{i} {n} 9 VCC:3\n' for i,n in enumerate(counts))+tail)
        return class_widths.stalled(class_widths.conflicts(log))
    assert verdict([5000]+[1000]*11) and not verdict([5000]+[1000]*10)
    assert not verdict([5000]+[1000]*10,'11 1000 9')                  # a line still being written
    assert not verdict([int(5000*.95**i) for i in range(40)]) # slow, but it goes on
    assert not verdict([5000]+[299]*30)                               # the last few conflicts can take long
    assert not verdict([])
    src = board(tmp_path/'a',default=.4)
    real = run_state.engine
    def engine(command,out,limit=7200,watch=None,**extra):
        if watch:
            command = [sys.executable,'-c','import sys,time\nfor i in range(40):print(i,1000,9,file=sys.stderr,flush=True)\ntime.sleep(99)']
        return real(command,out,limit,watch,**extra)
    monkeypatch.setattr(run_state,'engine',engine)
    began = time.monotonic()
    out = route(src)
    assert [t.get('failed') for t in read(out/'routed-width.json')['tries']][:1]==['stalled'] and time.monotonic()-began<90
    assert (out/'width-try-1/passes.log').is_file()


# Seconds of each pass and what it left. The first board took 90 minutes without a limit, the second one 6 minutes.
SLOW = [(45,71212),(282,51893),(276,37447)]
FAST = [(11,18589),(35,11537),(31,7149),(30,5267),(28,3900)]
# This one was not done after 20 minutes. The next try, at a smaller width, took 8.
STUCK = [(109,9115),(120,6039),(95,5460),(85,3890),(81,3883),(72,3339),(75,3145),(64,2770),(42,2224),(45,1863),(36,1810),
         (43,1437),(36,1391),(36,1393),(29,1390),(31,1237),(27,1131)]


def looks(folder, rows, limit=1200, load=1, earlier=''):
    """What the watch says after each pass."""
    log,now = folder/'passes.log',[100.]
    log.write_text(earlier)
    say = class_widths.watch(log,limit,lambda:now[0])
    result,first = [say()],len(earlier.splitlines())
    for i,(seconds,left) in enumerate(rows,first):
        now[0] += seconds*load
        with log.open('a') as f:
            f.write(f'{i} {left}')
            assert say()==''  # the line is still being written
            f.flush()
            assert say()==''
            f.write(' 200\n')
        result.append(say())
    return result


def test_a_try_that_cannot_end_in_time_is_given_up(tmp_path):
    assert looks(tmp_path,SLOW)==['','','slow','slow']  # the first pass is no measure
    assert looks(tmp_path,FAST)==['']*6==looks(tmp_path,FAST,load=2)
    assert not any(looks(tmp_path,SLOW,7200))
    # With an hour it goes on for longer, but the next try would have only 20 minutes.
    assert looks(tmp_path,[*SLOW,*[(276,30000)]*6],3600)==['']*10
    assert looks(tmp_path,[*SLOW,*[(276,30000)]*7],3600)[-1]=='slow'
    # The time before a pause is no measure either, nor is the first pass after it.
    earlier = ''.join(f'{i} {n} 200\n' for i,(_,n) in enumerate(SLOW))
    assert looks(tmp_path,[(300,30000),(5,25000)],earlier=earlier)==['']*3
    assert looks(tmp_path,[(300,30000),(290,25000)],earlier=earlier)==['','','slow']
    # Several passes between two looks share the time.
    log,now = tmp_path/'passes.log',[0]
    log.write_text('')
    say = class_widths.watch(log,1200,lambda:now[0])
    for upto,seconds in ((1,10),(21,400)):
        now[0] = seconds
        log.write_text(''.join(f'{i} 30000 200\n' for i in range(upto)))
        assert say()!='slow'


def test_a_try_that_is_late_need_not_be_slow(tmp_path):
    assert looks(tmp_path,STUCK)==['']*18
    assert [x for x in looks(tmp_path,STUCK,load=1.2) if x][:1]==['late']
    assert not any('slow' in looks(tmp_path,STUCK,load=load) for load in (1.5,2,3,4))


@pytest.mark.parametrize('left',[0,40,5000])
def test_a_pass_that_ends_with_the_time_changes_nothing(tmp_path, left):
    """It is seen when the time is over. The timeout comes next."""
    assert looks(tmp_path,[(300,900),(300,700),(300,500),(300.1,left)])==['']*5


ROUTER = """import sys,time
for i in range(40):
    print(i,{left}-i,99,file=sys.stderr,flush=True)
    time.sleep(2.5)"""


def slow_router(monkeypatch, left=60000):
    """The router of every try with a limit, 12 seconds here, never ends in time. [(width, watched)] of all tries."""
    real,seen = run_state.engine,[]
    def engine(command,out,limit=7200,watch=None,**extra):
        seen.append((command[3],bool(watch)))
        if watch:
            command = [sys.executable,'-c',ROUTER.format(left=left)]
        return real(command,out,limit,watch,**extra)
    monkeypatch.setattr(run_state,'engine',engine)
    for name in ('SECONDS','LEAST'):
        monkeypatch.setattr(class_widths,name,12)
    return seen


def test_no_other_try_as_slow_comes_next(route, tmp_path, monkeypatch, capfd):
    src = board(tmp_path/'a',[POWER],[('Power','VCC')])
    seen = slow_router(monkeypatch)
    out = route(src)
    assert seen==[('200',True),('100',False)]
    tries = read(out/'routed-width.json')['tries']
    assert [(t['width_mm'],t['reserved'],t.get('failed')) for t in tries]==[(.2,1,'slow'),(.1,2,'slow'),(.1,0,None)]
    assert 'too slow for the conflicts to end' in tries[0]['reason'] and tries[1]['reason'].startswith('not tried')
    said = capfd.readouterr().out
    assert f"0.2 mm · {tries[0]['reason']} · trying again" in said and f"0.1 mm · {tries[1]['reason']}" in said
    assert (out/'width-try-1/passes.log').is_file() and not (out/'width-try-2').exists()
    assert widths(out/src.name,'VCC')=={.5}


def test_the_next_try_may_be_faster_than_a_late_one(route, tmp_path, monkeypatch, capfd):
    src = board(tmp_path/'a',[POWER],[('Power','VCC')])
    real = run_state.engine
    slow_router(monkeypatch,5000)
    slow,seen = run_state.engine,[]
    def engine(*a,**extra):
        seen.append(a[0][3])
        return (real if len(seen)>1 else slow)(*a,**extra)
    monkeypatch.setattr(run_state,'engine',engine)
    out = route(src)
    tries = read(out/'routed-width.json')['tries']
    assert [(t['width_mm'],t['reserved'],t.get('failed')) for t in tries]==[(.2,1,'late'),(.1,2,None)]
    assert seen==['200','100'] and f"0.2 mm · {tries[0]['reason']} · trying again" in capfd.readouterr().out


def test_a_pause_after_a_slow_try(route, tmp_path, monkeypatch):
    src = board(tmp_path/'a',[POWER],[('Power','VCC')])
    seen = slow_router(monkeypatch)
    slow = run_state.engine
    def pause(command,out,limit=7200,watch=None,**extra):
        if watch:
            return slow(command,out,limit,watch,**extra)
        raise SystemExit(run_state.PAUSED)
    monkeypatch.setattr(run_state,'engine',pause)
    with pytest.raises(SystemExit):
        route(src,name='paused')
    def go(*a,**extra):
        monkeypatch.delenv('PCB_PREVIOUS')
        return slow(*a,**extra)
    monkeypatch.setattr(run_state,'engine',go)
    monkeypatch.setenv('PCB_PREVIOUS',str(tmp_path/'paused'))
    out = route(src,name='resumed')
    assert seen==[('200',True),('100',False)]
    assert [t.get('failed') for t in read(out/'routed-width.json')['tries']]==['slow','slow',None]


@pytest.mark.parametrize('pace,ends',[(.05,0),(1.5,'slow')])
def test_the_watch_goes_on_after_a_pause(tmp_path, monkeypatch, pace, ends):
    """Six slow passes before the pause. The pace is that of the passes after it."""
    router = tmp_path/'router'
    router.write_text(f"""#!{sys.executable}
import os,sys,time
old = 'PCB_LOAD' in os.environ
for i in range(6,30) if old else range(6):
    print(i,30000-i if i<29 else 0,9,file=sys.stderr,flush=True)
    time.sleep({pace} if old else .6)
if not old:
    open(os.environ['PCB_SAVE'],'w').write('x')
    sys.exit({run_state.PAUSED})
""")
    router.chmod(0o755)
    for name in ('one','two'):
        (tmp_path/name).mkdir()
        (tmp_path/name/'input').write_text('x')
    monkeypatch.setattr(class_widths,'LEAST',7)
    monkeypatch.setattr(class_widths,'stalled',lambda left:False)
    monkeypatch.setenv('PCB_PAUSE','gate')
    with pytest.raises(SystemExit):
        run_state.engine([router,tmp_path/'one/paths','7'],tmp_path/'one',60,class_widths.watch)
    monkeypatch.setenv('PCB_PREVIOUS',str(tmp_path/'one'))
    go = lambda:run_state.engine([router,tmp_path/'two/paths','7'],tmp_path/'two',7,class_widths.watch)
    if ends:
        with pytest.raises(run_state.GivenUp,match=ends):
            go()
    else:
        assert go().returncode==0
    assert (tmp_path/'two/passes.log').read_text().startswith('0 30000 9\n')


def test_a_paused_try_goes_on(route, tmp_path, monkeypatch):
    src = board(tmp_path/'a',wall=True,default=.4)
    real = run_state.engine
    def pause(command,out,limit=7200,**extra):
        if command[3]=='400':
            return real(command,out,limit,**extra)
        raise SystemExit(run_state.PAUSED)
    monkeypatch.setattr(run_state,'engine',pause)
    with pytest.raises(SystemExit):
        route(src,name='paused')
    seen = []
    def go(command,out,limit=7200,**extra):
        seen.append(command[3])
        monkeypatch.delenv('PCB_PREVIOUS')
        return real(command,out,limit,**extra)
    monkeypatch.setattr(run_state,'engine',go)
    monkeypatch.setenv('PCB_PREVIOUS',str(tmp_path/'paused'))
    out = route(src,name='resumed')
    assert seen==['100']
    assert [t['width_mm'] for t in read(out/'routed-width.json')['tries']]==[.4,.1]


def test_a_pause_keeps_the_earlier_tries(route, tmp_path, monkeypatch):
    """The first try is the best one. The run is paused in the second and goes on."""
    src = board(tmp_path/'a',[POWER],[('Power','VCC')])
    real,count = run_state.engine,[]
    def pause(*a,**extra):
        count.append(1)
        if len(count)==2:
            raise SystemExit(run_state.PAUSED)
        return real(*a,**extra)
    found = iter([2,5,3])
    monkeypatch.setattr(class_widths,'problems',lambda *a:next(found,0))
    monkeypatch.setattr(run_state,'engine',pause)
    with pytest.raises(SystemExit):
        route(src,keep=True,name='paused')
    def go(*a,**extra):
        monkeypatch.delenv('PCB_PREVIOUS',raising=False)
        return real(*a,**extra)
    monkeypatch.setattr(run_state,'engine',go)
    monkeypatch.setenv('PCB_PREVIOUS',str(tmp_path/'paused'))
    out = route(src,keep=True,name='resumed')
    note = read(out/'routed-width.json')
    assert [t['problems'] for t in note['tries']]==[2,5,3] and note['width_mm']==.2
    assert widths(out/src.name,'SIG')=={.2} and (tmp_path/'paused/width-try-1/paths').is_file()


def test_another_program_does_not_go_on(route, tmp_path, monkeypatch):
    src = board(tmp_path/'a',[POWER],[('Power','VCC')])
    (tmp_path/'paused').mkdir()
    (tmp_path/'paused/routed-width.json').write_text('{"tries":[]}')
    (tmp_path/'paused/state.json').write_text('{}')
    (tmp_path/'paused/state.dat').write_text('')
    monkeypatch.setenv('PCB_PREVIOUS',str(tmp_path/'paused'))
    with pytest.raises(run_state.Mismatch):
        route(src)


def test_the_result_can_be_routed_again(route, tmp_path):
    """grid2.json of a result holds the width that the router chose. It is no wish of the user."""
    first = route(board(tmp_path/'a',default=.4))
    src = board(tmp_path/'b',wall=True,default=.4)
    for name in ('grid2.json','routed-width.json'):
        shutil.copy2(first/name,src.parent)
    raw = read(first/'grid2.json')
    assert raw['width_mm']==.4 and class_widths.automatic(src,raw)
    assert not class_widths.automatic(src,dict(raw,width_mm=.3)) and not class_widths.automatic(src,dict(width_mm=.4))
    out = route(src,raw,name='again')
    assert [t['width_mm'] for t in read(out/'routed-width.json')['tries']]==[.4,.1]
    own = route(board(tmp_path/'c'),dict(width_mm=.2,class_widths=True),name='own')
    assert not class_widths.automatic(own/'a.kicad_pcb',read(own/'grid2.json'))


def test_the_window_follows_the_next_try(tmp_path):
    pytest.importorskip('PyQt6')
    from types import SimpleNamespace as N
    import gui
    (tmp_path/'route').mkdir()
    window = N(root=tmp_path,standings=None,read_passes=lambda f:None,live_view=N(isChecked=lambda:False),result=None,
               stopping=False,phase='route')
    def poll():
        gui.Window.poll_paths(window)
        return window.phase
    paths,log = tmp_path/'route/paths',tmp_path/'route/passes.log'
    log.write_text('')
    assert poll()=='route'
    paths.write_text('')
    assert poll()=='audit'
    log.unlink()
    paths.unlink()
    assert poll()=='audit'  # KiCad still has the board
    log.write_text('')
    assert poll()=='route'


def test_contact_window_of_a_wider_track(route, tmp_path):
    """optimize.py alone, with the settings of the user, used to look for a track of 0.1 mm in the window."""
    from freeze import capture
    src = board(tmp_path/'a')
    b = k.LoadBoard(str(src))
    f = k.FOOTPRINT(b)
    f.SetReference('J1')
    f.SetPosition(mm(10,14))
    b.Add(f)
    for number,net,x in (('1','SIG',9),('2','VCC',11)):
        p = k.PAD(f)
        p.SetAttribute(k.PAD_ATTRIB_SMD)
        p.SetShape(k.PAD_SHAPE_RECTANGLE)
        p.SetSize(mm(.6,1.5))
        p.SetLayerSet(k.PAD.SMDMask())
        p.SetNumber(number)
        p.SetPosition(mm(x,14))
        p.SetNet(b.FindNet(net))
        f.Add(p)
    mask = k.PCB_SHAPE(f,k.SHAPE_T_RECT)
    mask.SetLayer(k.F_Mask)
    mask.SetStart(mm(8,13))
    mask.SetEnd(mm(12,15))
    mask.SetWidth(0)
    mask.SetFilled(True)
    f.Add(mask)
    k.SaveBoard(str(src),b,True)
    out = route(src,dict(contact_refs=['J1']))
    assert widths(out/src.name,'SIG')=={.2}
    (tmp_path/'none.json').write_text(json.dumps(capture(k.LoadBoard(str(out/src.name)),[])))
    done = subprocess.run([sys.executable,'-B',SRC/'optimize.py',out/src.name,tmp_path/'copper','--grid2',src.parent/'grid2.json',
                           '--profile',tmp_path/'user.json','--frozen',tmp_path/'none.json'],capture_output=True,text=True)
    assert done.returncode in (0,2),done.stderr


def test_errors_of_the_source_board_are_not_the_route(tmp_path):
    src = board(tmp_path/'a')
    b = k.LoadBoard(str(src))
    grid2.apply(b,dict(origin=[0,0]),['SIG 200 80 200 0 320 200 0'])
    k.SaveBoard(str(src),b,True)
    track = next(iter(k.LoadBoard(str(src)).GetTracks())).m_Uuid.AsString()
    def row(severity,uuid):
        return dict(type='clearance',severity=severity,items=[dict(uuid=uuid)])
    report = tmp_path/'r.json'
    report.write_text(json.dumps(dict(unconnected_items=[],violations=[
        row('error','pad'),row('warning',track),row('error',track)])))
    assert class_widths.problems(src,report)==1


def test_later_tools_take_the_width_of_the_track(tmp_path):
    """area.py and detour.py used to leave out every track that was not width_mm wide."""
    import area
    src = board(tmp_path/'a')
    b = k.LoadBoard(str(src))
    grid2.apply(b,dict(origin=[0,0]),['SIG 300 80 200 0 100 200 0 120 180 0 200 180 0 220 200 0 320 200 0'])
    rect = area.bounds([4.5,8,15.5,12])
    cfg = dict(settings({}),origin=[0,0])
    assert not list(area.plans(b,rect,cfg,set(),set()))
    plan, = area.plans(b,rect,dict(cfg,class_widths=True),set(),set())
    assert plan['width_nm']==300000
    assert class_widths.on_board(b,{},cfg)['width_mm']==.3
    assert class_widths.on_board(b,dict(width_mm=.1),cfg)['width_mm']==.1


def routed(folder, paths, classes=(), patterns=(), change=None):
    """What widening makes of a board with ready tracks: ({net: {width: mm}}, errors on tracks, log)."""
    from freeze import capture
    src = board(folder,classes,patterns)
    b = k.LoadBoard(str(src))
    grid2.apply(b,dict(origin=[0,0]),paths)
    if change:
        change(b,src)
    k.ZONE_FILLER(b).Fill(b.Zones())
    k.SaveBoard(str(src),b,True)
    for name,data in (('p',{}),('f',capture(k.LoadBoard(str(src)),[])),('g',{})):
        (folder/name).write_text(json.dumps(data))
    with (folder/'log').open('w') as log:
        report = class_widths.widen(src,folder/'out',folder/'g',folder/'p',folder/'f',log=log)
    said = (folder/'log').read_text()
    assert report,said
    found = {}
    for t in k.LoadBoard(str(report/src.name)).GetTracks():
        row,width = found.setdefault(t.GetNetname(),{}),round(t.GetWidth()/1e6,3)
        row[width] = row.get(width,0)+t.GetLength()/1e6
    return found,class_widths.problems(report/src.name,report/'drc.json'),said


CROSS = ['SIG 200 80 200 0 320 200 0','VCC 200 60 80 0 60 320 0']


def test_every_kind_of_board_edge_limits_the_width(tmp_path):
    """The outline is a rectangle, the cutout a circle of a footprint. A class above 10 mm used to stop the step."""
    def cutout(b, src):
        f = k.FOOTPRINT(b)
        f.SetReference('LED')
        b.Add(f)
        s = k.PCB_SHAPE(f,k.SHAPE_T_CIRCLE)
        s.SetLayer(k.Edge_Cuts)
        s.SetCenter(mm(10,12))
        s.SetEnd(mm(11,12))
        f.Add(s)
    found,errors,said = routed(tmp_path/'a',CROSS,[dict(FULL,name='Power',track_width=12),dict(FULL,name='Wide',track_width=3)],
                               [('Power','VCC'),('Wide','SIG')],cutout)
    assert not errors and 'rejected' not in said
    assert max(found['VCC'])>4 and min(found['SIG'])<1.7 and found['SIG'][3]>1


def test_only_the_place_that_kicad_names_stays_narrow(tmp_path):
    """The rule cannot be known in advance. It used to cost the whole net its width."""
    def rule(b, src):
        pad(b,'W',None,1,10,.8,.8)
        src.with_suffix('.kicad_dru').write_text(
            """(version 1)\n(rule far (condition "A.NetName=='VCC' && B.memberOfFootprint('W')") (constraint clearance (min 1.42mm)))\n""")
    found,errors,said = routed(tmp_path/'a',CROSS,[POWER],[('Power','VCC')],rule)
    assert not errors and 'necks rejected' in said and found['VCC'][.5]>8 and 0<found['VCC'][.2]<4


@pytest.mark.skipif(sys.platform=='win32',reason='The stand-in for KiCad is a script')
def test_a_gap_that_kicad_measures_anew_costs_no_width(tmp_path, monkeypatch):
    """KiCad gave another gap between the same text and pad in every run. 411 mm of a supply kept the width of the router."""
    fake = tmp_path/'bin'/'kicad-cli'
    fake.parent.mkdir()
    fake.write_text(f"""#!{sys.executable}
import json, pathlib, subprocess, sys, time
code = subprocess.run([{shutil.which('kicad-cli')!r},*sys.argv[1:]]).returncode
if '-o' in sys.argv and not code:
    path = pathlib.Path(sys.argv[sys.argv.index('-o')+1])
    report = json.loads(path.read_text())
    report['violations'].append(dict(type='silk_overlap',severity='warning',description=f'gap {{time.time_ns()}}',
        items=[dict(uuid=f'00000000-0000-0000-0000-00000000000{{n}}',description=str(n),pos=dict(x=1,y=1)) for n in (1,2)]))
    path.write_text(json.dumps(report))
sys.exit(code)
""")
    fake.chmod(0o755)
    monkeypatch.setenv('PATH',f"{fake.parent}{os.pathsep}{os.environ['PATH']}")
    found,errors,said = routed(tmp_path/'a',CROSS,[POWER],[('Power','VCC')])
    assert not errors and 'rejected' not in said and set(found['VCC'])=={.5}


def test_a_new_island_of_the_pour_does_not_stop_the_other_nets(tmp_path):
    """KiCad then names only the pour, no track."""
    def pour(b, src):
        gnd = k.NETINFO_ITEM(b,'GND')
        b.Add(gnd)
        pad(b,'G',gnd,17,17,1,1)
        for a,c in (((8,5),(5,5)),((5,5),(5,15)),((5,15),(8,15))):
            t = k.PCB_TRACK(b)
            t.SetLayer(k.F_Cu)
            t.SetWidth(k.FromMM(.2))
            t.SetStart(mm(*a))
            t.SetEnd(mm(*c))
            t.SetLocked(True)
            b.Add(t)
        z = k.ZONE(b)
        z.SetNet(gnd)
        z.SetLayer(k.F_Cu)
        z.SetLocalClearance(k.FromMM(.2))
        z.SetMinThickness(k.FromMM(.25))
        z.SetIslandRemovalMode(k.ISLAND_REMOVAL_MODE_NEVER)
        z.Outline().NewOutline()
        for x,y in ((1,1),(19,1),(19,19),(1,19)):
            z.Outline().Append(mm(x,y))
        b.Add(z)
    found,errors,said = routed(tmp_path/'a',['SIG 200 80 200 2 320 200 2','VCC 200 60 80 0 180 80 0 180 320 0 60 320 0'],
                               [dict(POWER,track_width=.7)],[('Power','VCC'),('Power','SIG')],pour)
    assert not errors and 'isolated_copper' in said
    assert set(found['SIG'])=={.7} and set(found['VCC'])=={.2}


def test_rule_that_asks_for_the_width_of_the_class(route, tmp_path):
    """Its error is what widening removes. Narrower tries cannot help, and the track is not left alone."""
    src = board(tmp_path/'a',[POWER],[('Power','VCC')])
    src.with_suffix('.kicad_dru').write_text(
        """(version 1)\n(rule power (condition "A.NetClass == 'Power'") (constraint track_width (min 0.5mm)))\n""")
    out = route(src)
    assert [t['problems'] for t in read(out/'routed-width.json')['tries']]==[0]
    assert widths(out/src.name,'VCC')=={.5} and read(out/'report/metrics.json')['active']['drc']['errors']==0


def test_rule_that_asks_for_more_than_the_class(route, tmp_path):
    """No try can satisfy it. The narrow one used to win, because its error was taken for one that widening removes."""
    src = board(tmp_path/'a',default=.2)
    src.with_suffix('.kicad_dru').write_text(
        """(version 1)\n(rule power (condition "A.NetName == 'VCC'") (constraint track_width (min 0.4mm)))\n""")
    out = route(src)
    assert read(out/'routed-width.json')['width_mm']==.2 and not (out/'width-try-1').exists()
    assert widths(out/src.name,'VCC')=={.2} and read(out/'report/metrics.json')['active']['drc']['errors']


@pytest.mark.parametrize('least',['','(min 0.3mm) '])
def test_rule_that_allows_less_than_the_class(tmp_path, least):
    """The net gets what the rule allows. It used to keep the width of the router."""
    def rule(b, src):
        src.with_suffix('.kicad_dru').write_text(
            f"""(version 1)\n(rule power (condition "A.NetName == 'VCC'") (constraint track_width {least}(max 0.4mm)))\n""")
    found,errors,_ = routed(tmp_path/'a',CROSS,[POWER],[('Power','VCC'),('Power','SIG')],rule)
    assert not errors and set(found['VCC'])=={.4} and set(found['SIG'])=={.5}


def test_corner_of_a_keepout_narrows_only_the_track_beside_it(tmp_path):
    def keepout(b, src):
        z = k.ZONE(b)
        z.SetLayer(k.F_Cu)
        z.SetIsRuleArea(True)
        z.SetDoNotAllowTracks(True)
        for name in ('Vias','Pads','Footprints','ZoneFills'):
            getattr(z,'SetDoNotAllow'+name)(False)
        z.Outline().NewOutline()
        for x,y in ((9,10.15),(9.6,10.15),(9.6,12),(9,12)):
            z.Outline().Append(mm(x,y))
        b.Add(z)
    found,errors,said = routed(tmp_path/'a',CROSS,[POWER],[('Power','VCC'),('Power','SIG')],keepout)
    assert not errors and 'items_not_allowed' in said
    assert found['SIG'][.5]>8 and 0<sum(l for w,l in found['SIG'].items() if w<.5)<4


def test_a_dangling_track_blames_the_wider_one_beside_it(tmp_path):
    """The widened tracks bridge the short diagonal one. KiCad names that one, so the whole net used to stay narrow."""
    paths = ['SIG 150 80 200 0 276 200 0 280 196 0','SIG 150 280 178 0 280 211 0',
             'SIG 150 280 178 0 320 178 0 320 200 0','SIG 150 280 211 0 320 211 0 320 200 0','VCC 150 60 80 0 60 320 0']
    found,errors,said = routed(tmp_path/'a',paths,[dict(POWER,track_width=.3)],[('Power','SIG'),('Power','VCC')])
    assert not errors and 'track_dangling' in said
    assert found['SIG'][.3]>12 and set(found['VCC'])=={.3}


def test_a_track_that_lost_its_pour_blames_the_net_that_moved_it(tmp_path):
    """KiCad names the ground track, which nobody widened. The step used to be given up for every net."""
    def pour(b, src):
        gnd = k.NETINFO_ITEM(b,'GND')
        b.Add(gnd)
        pad(b,'G',gnd,17,4,1,1)
        t = k.PCB_TRACK(b)
        t.SetLayer(k.F_Cu)
        t.SetWidth(k.FromMM(.1))
        t.SetStart(mm(10,9.3))
        t.SetEnd(mm(10,9.35))
        t.SetNet(gnd)
        b.Add(t)
        z = k.ZONE(b)
        z.SetNet(gnd)
        z.SetLayer(k.F_Cu)
        z.SetLocalClearance(k.FromMM(.5))
        z.SetMinThickness(k.FromMM(.25))
        z.Outline().NewOutline()
        for x,y in ((5,1),(19,1),(19,19),(5,19)):
            z.Outline().Append(mm(x,y))
        b.Add(z)
    found,errors,said = routed(tmp_path/'a',CROSS,[dict(POWER,track_width=.6)],[('Power','VCC'),('Power','SIG')],pour)
    assert not errors and 'track_dangling' in said
    assert set(found['VCC'])=={.6} and found['SIG'][.6]>8


@pytest.mark.parametrize('layer',[k.F_Cu,k.B_Cu])
def test_a_via_that_lost_its_pour_blames_the_net_that_moved_it(tmp_path, layer):
    """The pour leaves the via on one layer only. The step used to be given up for every net of the board."""
    def pour(b, src):
        gnd = k.NETINFO_ITEM(b,'GND')
        b.Add(gnd)
        pad(b,'G',gnd,14,16,1,1)
        v = k.PCB_VIA(b)
        v.SetPosition(mm(10,11))
        v.SetDrill(k.FromMM(.3))
        v.SetWidth(k.FromMM(.5))
        v.SetNet(gnd)
        b.Add(v)
        for l in (k.F_Cu,k.B_Cu):
            z = k.ZONE(b)
            z.SetNet(gnd)
            z.SetLayer(l)
            z.SetLocalClearance(k.FromMM(1))
            z.SetMinThickness(k.FromMM(.25))
            z.Outline().NewOutline()
            for x,y in ((5,1),(19,1),(19,19),(5,19)):
                z.Outline().Append(mm(x,y))
            b.Add(z)
        for t in b.GetTracks():
            if t.GetNetname()=='SIG':
                t.SetLayer(layer)
    found,errors,said = routed(tmp_path/'a',CROSS,[dict(POWER,track_width=.8)],[('Power','VCC'),('Power','SIG')],pour)
    assert not errors and 'via_dangling' in said
    assert found['VCC'][.8]>8 and found['SIG'][.8]>8 and 0<sum(l for w,l in found['SIG'].items() if w<.8)<4


def test_two_nets_moved_the_pour_off_a_via(tmp_path):
    """They pass it at different distances. A piece that kept its width must not hide the second one."""
    def pour(b, src):
        gnd = k.NETINFO_ITEM(b,'GND')
        b.Add(gnd)
        pad(b,'G',gnd,10,7.4,1,1)
        v = k.PCB_VIA(b)
        v.SetPosition(mm(8,10.95))
        v.SetDrill(k.FromMM(.3))
        v.SetWidth(k.FromMM(.5))
        v.SetNet(gnd)
        b.Add(v)
        next(f for f in b.GetFootprints() if f.GetReference()=='B').SetPosition(mm(13,10))
        for l in (k.F_Cu,k.B_Cu):
            z = k.ZONE(b)
            z.SetNet(gnd)
            z.SetLayer(l)
            z.SetLocalClearance(k.FromMM(1))
            z.SetMinThickness(k.FromMM(.25))
            z.Outline().NewOutline()
            for x,y in ((1,1),(19,1),(19,19),(1,19)):
                z.Outline().Append(mm(x,y))
            b.Add(z)
    paths = ['SIG 200 80 200 0 260 200 0','VCC 200 60 320 0 60 252 0 360 252 0 360 90 0 60 90 0 60 80 0']
    found,errors,said = routed(tmp_path/'a',paths,[dict(POWER,track_width=.8)],[('Power','VCC'),('Power','SIG')],pour)
    assert not errors and 'via_dangling' in said
    assert found['SIG'][.8]>4 and found['VCC'][.8]>38


@pytest.mark.parametrize('pieces',[180,300])
def test_more_narrow_tracks_than_kicad_lists(tmp_path, pieces):
    """A rule asks for wider tracks. That is what widening is for, so a full list of them must not stop it."""
    def split(b, src):
        vcc = b.FindNet('VCC')
        for t in list(b.GetTracks()):
            if t.GetNetname()=='VCC':
                b.Delete(t)
        def track(net, width, *points):
            for p,q in zip(points,points[1:]):
                t = k.PCB_TRACK(b)
                t.SetNet(net)
                t.SetLayer(k.F_Cu)
                t.SetWidth(k.FromMM(width))
                t.SetStart(mm(*p))
                t.SetEnd(mm(*q))
                t.SetLocked(net is not vcc)
                b.Add(t)
        track(vcc,.2,*((3,4+12*i/pieces) for i in range(pieces+1)))
        wall = k.NETINFO_ITEM(b,'WALL')
        b.Add(wall)
        pad(b,'W1',wall,2,5,.6,.6)
        pad(b,'W2',wall,2,15,.6,.6)
        track(wall,.2,(2,5),(2.55,5),(2.55,15),(2,15))
        src.with_suffix('.kicad_dru').write_text(
            """(version 1)(rule power (condition "A.NetClass == 'Power'") (constraint track_width (min 0.5mm)))""")
    classes = [dict(POWER,track_width=.5),dict(FULL,name='Mid',track_width=.4)]
    found,_,said = routed(tmp_path/'a',CROSS,classes,[('Power','VCC'),('Mid','SIG')],split)
    assert set(found['SIG'])=={.4} and min(found['VCC'])>.2


def test_mask_drawn_on_the_board_is_guarded(tmp_path):
    """KiCad names another pair of its nets every time, like for a mask of a footprint."""
    from optimize import bad_masks, check_key, mask_copper
    b = k.LoadBoard(str(board(tmp_path/'a')))
    s = k.PCB_SHAPE(b,k.SHAPE_T_RECT)
    s.SetLayer(k.F_Mask)
    s.SetStart(mm(8,9))
    s.SetEnd(mm(12,11))
    s.SetFilled(True)
    b.Add(s)
    grid2.apply(b,dict(origin=[0,0]),CROSS)
    ids = {t.GetNetname():t.m_Uuid.AsString() for t in b.GetTracks()}
    row = lambda net:dict(type='solder_mask_bridge',severity='error',description='',items=[
        dict(uuid=s.m_Uuid.AsString(),description='mask'),dict(uuid=ids[net],description=net)])
    masks = bad_masks(b,dict(violations=[row('SIG')]))
    assert check_key(row('SIG'),masks)==check_key(row('VCC'),masks)
    assert mask_copper(b,masks)[0]=={ids['SIG']}


@pytest.mark.parametrize('mil',[6,8,12,24])
def test_later_tools_know_widths_in_mils(tmp_path, mil):
    import area
    nm = mil*25400
    b = k.LoadBoard(str(board(tmp_path/'a')))
    grid2.apply(b,dict(origin=[0,0]),['SIG 100 80 200 0 100 200 0 120 180 0 200 180 0 220 200 0 320 200 0'])
    for t in b.GetTracks():
        t.SetWidth(nm)
    cfg = dict(settings({}),origin=[0,0],class_widths=True)
    plan, = area.plans(b,area.bounds([4.5,8,15.5,12]),cfg,set(),set())
    own = class_widths.rules_for(b,cfg,plan['width_nm'])
    assert nm<=own['width_mm']*1e6<nm+1000
    paths = class_widths.exact([f"SIG {own['width_mm']*1000:.0f} 80 200 0 320 200 0"],nm)
    for t in list(b.GetTracks()):
        b.Delete(t)
    grid2.apply(b,cfg,paths)
    assert {t.GetWidth() for t in b.GetTracks()}=={nm}


def test_which_tracks_are_too_narrow():
    def row(text, kind='track_width'):
        return dict(type=kind,description=text)
    found = [class_widths.too_narrow(row(t)) for t in (
        "Ширина дорожки (правило '0.9 mm' мин. ширина 0,5000 mm; текущая 0,2000 mm)",
        "Track width (rule 'power' min width 0.5000 mm; actual 0.2000 mm)",
        "Track width (rule 'power' max width 0.5000 mm; actual 0.8000 mm)")]
    assert found==[500000,500000,0] and class_widths.too_narrow(row('0.5 mm; 0.2 mm','clearance'))==0


def test_too_narrow_track_is_not_split_into_several_errors(tmp_path):
    """W1 and W2 leave no room for 0.5 mm in two places."""
    def rule(b, src):
        for ref,y in (('W1',8),('W2',12)):
            pad(b,ref,None,2,y,1.2,.6)
        src.with_suffix('.kicad_dru').write_text(
            """(version 1)\n(rule power (condition "A.NetClass == 'Power'") (constraint track_width (min 0.5mm)))\n""")
    found,errors,_ = routed(tmp_path/'a',CROSS,[POWER],[('Power','VCC')],rule)
    assert errors==1 and .5 not in found['VCC']


def test_optimizer_does_not_run_without_need(tmp_path):
    from freeze import capture
    src = board(tmp_path/'a')
    b = k.LoadBoard(str(src))
    grid2.apply(b,dict(origin=[0,0]),['SIG 200 80 200 0 320 200 0','VCC 200 60 80 0 60 320 0'])
    k.SaveBoard(str(src),b,True)
    for name,data in (('p',{}),('f',capture(b,[])),('g',{})):
        (tmp_path/name).write_text(json.dumps(data))
    out = tmp_path/'out'
    assert class_widths.widen(src,out,tmp_path/'g',tmp_path/'p',tmp_path/'f') is None
    assert read(out/'summary.json')=={}


def test_editor_and_templates(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    pytest.importorskip('PyQt6')
    from PyQt6.QtWidgets import QApplication
    import presets
    from settings_editor import Settings
    from test_settings import board as data
    app = QApplication.instance() or QApplication([])
    def editor(grid):
        return Settings(None,dict(data(),sha256='a'*64),{},grid,False,'EN')
    for grid,checked,shown in (({},True,''),(dict(width_mm=.1),False,'0.1'),(dict(width_mm=.15,class_widths=True),True,'0.15'),
                               (dict(class_widths=False),False,'0.1')):
        d = editor(grid)
        assert (d.grid.classes.isChecked(),d.grid.fields['width_mm'].text())==(checked,shown)
        assert d.values()[1]==grid
    d = editor({})
    d.grid.classes.setChecked(False)
    assert d.values()[1]==dict(width_mm=.1)
    d.grid.fields['width_mm'].setText('0,3')
    assert d.values()[1]==dict(width_mm=.3)
    d.grid.classes.setChecked(True)
    assert d.values()[1]=={}
    d.grid.fields['width_mm'].setText('0,15')
    assert d.values()[1]==dict(width_mm=.15,class_widths=True)
    for grid in ({},dict(width_mm=.15,class_widths=True),dict(width_mm=.25)):
        saved = presets.capture(editor(grid),'template','T')
        for before in ({},dict(width_mm=.4),dict(width_mm=.4,class_widths=True)):
            target = editor(before)
            target.stage(presets.prepare(target,saved))
            result = target.values()[1]
            assert (result.get('width_mm'),enabled(result))==(grid.get('width_mm'),enabled(grid))


def draw(path, *rows):
    """Tracks as (net, mm, x1, y1, x2, y2) on a saved board."""
    b = k.LoadBoard(str(path))
    for net,width,x1,y1,x2,y2 in rows:
        t = k.PCB_TRACK(b)
        t.SetStart(k.VECTOR2I_MM(x1,y1))
        t.SetEnd(k.VECTOR2I_MM(x2,y2))
        t.SetWidth(k.FromMM(width))
        t.SetLayer(k.F_Cu)
        t.SetNet(b.FindNet(net))
        b.Add(t)
    k.SaveBoard(str(path),b,True)
    return path


def test_what_counts_as_drawn_wider(tmp_path):
    path = board(tmp_path/'a',[POWER],[('Power','VCC')])
    def found(*rows):
        copy = tmp_path/f'{len(list(tmp_path.iterdir()))}'
        copy.mkdir()
        for file in (path,path.with_suffix('.kicad_pro')):
            shutil.copy2(file,copy)
        return copy/path.name,class_widths.drawn(k.LoadBoard(str(draw(copy/path.name,*rows))))
    assert found(('SIG',.2,4,10,16,10),('VCC',.5,3,4,3,16))[1]=={}
    assert found(('SIG',.6,4,10,16,10),('VCC',.52,3,4,3,16))[1]=={'SIG':.6}
    # A wide end counts for nothing, a narrow one does not hide the width of the rest.
    assert found(('SIG',.2,4,10,14,10),('SIG',1,14,10,16,10))[1]=={}
    assert found(('SIG',.2,4,10,6,10),('SIG',1,6,10,16,10))[1]=={'SIG':1}
    # A power net is a wide trunk with thin branches. Five wide millimetres of a long net are the end at a connector.
    assert found(('SIG',.2,4,10,14,10),('SIG',.8,4,12,10,12))[1]=={'SIG':.8}
    assert found(('SIG',.2,4,10,14,10),('SIG',.8,4,12,8.5,12))[1]=={}
    assert found(*[('SIG',.2,4,y,16,y) for y in (4,6,8,10,12)],('SIG',.8,4,14,9.5,14))[1]=={}
    # The router has chosen .25 itself. Its result keeps what an earlier run has noted, although it is narrower.
    copy,_ = found(('SIG',.25,4,10,16,10))
    copy.with_name('routed-width.json').write_text(json.dumps(dict(width_mm=.25)))
    copy.with_suffix('.drawn-widths.json').write_text(json.dumps(dict(VCC=.9)))
    b = k.LoadBoard(str(copy))
    assert class_widths.drawn(b)=={'VCC':.9} and class_widths.wanted(b)['VCC']==.9 and class_widths.classes(b)['VCC']==.5
    copy.with_suffix('.drawn-widths.json').write_text('{"VCC":"thick"}')
    with pytest.raises(ValueError,match='VCC'):
        class_widths.wanted(b)


def test_tries_with_widths_of_the_board(tmp_path):
    path = board(tmp_path/'a')
    path.with_suffix('.drawn-widths.json').write_text(json.dumps(dict(SIG=.4,VCC=1)))
    assert plans(path)==[dict(width_mm=.4,source='tracks of the board',wide=dict(VCC=1000)),
                         dict(width_mm=.2,source='net classes',wide=dict(SIG=400,VCC=1000)),
                         dict(width_mm=.1,source='default',wide=dict(SIG=400,VCC=1000)),dict(width_mm=.1,source='default',wide={})]


def test_the_router_keeps_the_widths_of_the_board(tmp_path, monkeypatch, binary):
    monkeypatch.setattr(desktop_runtime,'program',lambda source,output:shutil.copy2(binary,output))
    src = draw(board(tmp_path/'a'),('SIG',.2,4,10,16,10),('VCC',.8,3,4,3,16))
    def run(src, out, **rules):
        (src.parent/'grid2.json').write_text(json.dumps(rules))
        assert grid2.route(argparse.Namespace(board=src,out=out,config=None,profile=None,seed=7,reroute=True,smooth=True)) in (0,2)
        return out/src.name
    pcb = run(src,tmp_path/'one')
    assert widths(pcb,'SIG')=={.2} and widths(pcb,'VCC')=={.8}
    rows = read(tmp_path/'one/report/widths.json')['classes']
    assert {name:(row['target'],row['nets'],row['below']) for name,row in rows.items()}=={'Default':(.2,1,0),'Default · 0.8 mm':(.8,1,0)}
    assert widths(run(pcb,tmp_path/'two'),'VCC')=={.8}      # the second run as well
    assert widths(run(src,tmp_path/'three',width_mm=.15),'VCC')=={.15}
    assert widths(run(src,tmp_path/'four',width_mm=.15,class_widths=True),'VCC')=={.2}      # the class, not the board
    assert not list((tmp_path/'three').glob('*.drawn-*')) and not list((tmp_path/'four').glob('*.drawn-*')) and not list((tmp_path/'a').glob('*.drawn-*'))


def test_widths_that_the_program_made_are_not_drawn(route, tmp_path):
    src = board(tmp_path/'a',[POWER],[('Power','VCC')])
    pcb = route(src)/src.name
    assert read(pcb.with_name('routed-width.json'))['widths']==dict(SIG=.2,VCC=.5,ALONE=.2)
    pro = pcb.with_suffix('.kicad_pro')
    pro.write_text(pro.read_text().replace('"track_width": 0.5','"track_width": 0.3'))
    b = k.LoadBoard(str(pcb))
    assert class_widths.classes(b)['VCC']==.3 and class_widths.drawn(b)=={}


def test_a_width_of_the_profile_comes_before_the_board(tmp_path):
    path = draw(board(tmp_path/'a'),('SIG',.5,4,10,16,10),('VCC',.5,3,4,3,16))
    b = k.LoadBoard(str(path))
    assert class_widths.remember(b,{},{'VCC':.3})=={'SIG':.5} and path.with_suffix('.drawn-widths.json').is_file()
    # The user has typed a width: the file of an earlier run goes as well.
    assert class_widths.remember(b,dict(width_mm=.2),{})=={} and not path.with_suffix('.drawn-widths.json').exists()
    assert class_widths.remember(b,dict(width_mm=.2,class_widths=True),{})=={}


def test_chosen_widths_get_room_and_change_nothing_else(tmp_path):
    path = board(tmp_path/'a',[POWER],[('Power','VCC')])
    def rows(path, **chosen):
        return [(p['width_mm'],p['wide'],p.get('extra',False)) for p in plans(path,chosen=chosen)]
    assert plans(path,chosen={})==plans(path)
    usual = [(.2,dict(VCC=500),False),(.1,dict(SIG=200,VCC=500),False),(.1,{},False)]
    assert rows(path)==usual
    # Without such room come the same tries as ever. The net of one pad has nothing to route, the other is not on this board.
    first = [(.2,dict(SIG=800,VCC=500),True),usual[0],(.1,dict(SIG=800,VCC=500),True),*usual[1:]]
    assert rows(path,SIG=.8,ALONE=1,NONE=1)==first and [p['source'] for p in plans(path,chosen=dict(SIG=.8))]==['net classes']*2+['default']*3
    # They come before the class, also when they are narrower. The router starts with the width of the classes all the same.
    # Less room than the class asks for needs no other try.
    assert rows(path,SIG=.15,VCC=.3)==[(.2,dict(VCC=300),False),(.1,dict(SIG=150,VCC=300),False),(.1,{},False)]
    assert [w for w in rows(path,SIG=3,VCC=.15) if w[2]]==[(.2,dict(SIG=2000),True),(.1,dict(SIG=2000,VCC=150),True)]
    # All nets are chosen: that is no reason to route them all that wide.
    assert rows(path,SIG=1,VCC=1)[0][0]==.2
    path.with_suffix('.kicad_pro').unlink()
    bare = tmp_path/'bare.kicad_pcb'
    bare.write_bytes(path.read_bytes())
    assert rows(bare,VCC=.5)==[(.1,dict(VCC=500),True),(.1,{},False)]


@pytest.mark.parametrize('fault',['time','slow'])
def test_a_wish_for_one_net_costs_the_others_nothing(route, tmp_path, monkeypatch, fault):
    """With room for VCC a board of 0.23 mm could not be routed at all, and all its nets went down to 0.1 mm."""
    seen,search,now = [],grid2.search,[0]
    monkeypatch.setattr(grid2,'time',SimpleNamespace(monotonic=lambda:now[0]))
    def first(args,out,pcb,b,cfg,wide,binary_,limits):
        seen.append((cfg['width_mm'],wide,limits[1]))
        if wide:
            now[0] += 1200
            raise subprocess.TimeoutExpired('router',1) if fault=='time' else grid2.run_state.GivenUp('slow')
        return search(args,out,pcb,b,cfg,wide,binary_,limits)
    monkeypatch.setattr(grid2,'search',first)
    out = route(board(tmp_path/'a'),profile=dict(power_widths=dict(VCC=.5)),keep=True)
    assert seen==[(.2,dict(VCC=500),class_widths.LEAST),(.2,{},class_widths.SECONDS)]
    note = read(out/'routed-width.json')
    assert note['width_mm']==.2 and [(t.get('extra'),t['seconds']) for t in note['tries']]==[(True,1200),(None,0)]


def test_a_chosen_width_finds_its_room_on_a_board_without_tracks(route, tmp_path, capfd):
    """The straight way of VCC passes a pad of SIG where 1.5 mm do not fit: without room it had 0.6 mm there. Beside it there is room."""
    out = route(board(tmp_path/'a'),profile=dict(power_widths=dict(VCC=1.5)))
    assert read(out/'routed-width.json')['reserved']==1 and 'room kept for 1 wider nets' in capfd.readouterr().out
    assert read(out/'report/metrics.json')['active']['drc']['errors']==0
    assert widths(out/'a.kicad_pcb','SIG')=={.2} and widths(out/'a.kicad_pcb','VCC')=={1.5}


def test_chosen_widths_that_do_nothing_are_named(route, tmp_path, capfd):
    src = board(tmp_path/'a')
    out = route(src,dict(width_mm=.15),dict(power_widths={'VCC':.5,'+5V':1}))
    said = capfd.readouterr().out
    assert 'does not have: +5V' in said and 'power_widths are only checked' in said
    assert widths(out/src.name,'VCC')=={.15} and 'wide ' not in (out/'input').read_text()
    with pytest.raises(ValueError,match='VCC'):
        route(src,profile=dict(power_widths=dict(VCC='1')),name='bad')
    for n,nothing in enumerate((None,[])):  # was found only after the whole route
        with pytest.raises(ValueError,match='power_widths'):
            route(src,profile=dict(power_widths=nothing),name=f'none{n}')
        assert not (tmp_path/f'none{n}'/'paths').exists()


def test_ten_percent_in_mils(tmp_path):
    for n,(least,width) in enumerate(((.2,.22),(.254,.2794),(.4,.44))):
        path = draw(board(tmp_path/str(n),default=least),('SIG',width,4,10,16,10))
        assert class_widths.drawn(k.LoadBoard(str(path)))=={'SIG':width}


def test_a_damaged_file_of_widths(tmp_path):
    path = board(tmp_path/'a')
    path.with_suffix('.drawn-widths.json').write_text('{"VCC": 0,8}')
    b = k.LoadBoard(str(path))
    with pytest.raises(ValueError,match='a.drawn-widths.json cannot be read'):
        class_widths.wanted(b)
    assert class_widths.audit(b,path.parent)=={}


@pytest.mark.parametrize('fault',['time','slow'])
def test_the_try_with_the_widths_of_the_board_costs_the_others_nothing(tmp_path, monkeypatch, binary, fault):
    monkeypatch.setattr(desktop_runtime,'program',lambda source,output:shutil.copy2(binary,output))
    src = draw(board(tmp_path/'a'),('SIG',.4,4,10,16,10),('VCC',.4,3,4,3,16))
    (src.parent/'grid2.json').write_text('{}')
    seen,search = [],grid2.search
    def first(args,out,pcb,b,cfg,wide,binary_,limits):
        seen.append((cfg['width_mm'],limits[1]))
        if cfg['width_mm']==.4:
            raise subprocess.TimeoutExpired('router',1) if fault=='time' else grid2.run_state.GivenUp('slow')
        return search(args,out,pcb,b,cfg,wide,binary_,limits)
    monkeypatch.setattr(grid2,'search',first)
    assert grid2.route(argparse.Namespace(board=src,out=tmp_path/'out',config=None,profile=None,seed=7,reroute=True,smooth=True,
                                          keep_side=True)) in (0,2)
    assert seen==[(.4,class_widths.LEAST),(.2,class_widths.SECONDS)]


@pytest.mark.parametrize('times,width',[(1,.5),(2,.2)])
def test_a_fill_that_hangs_costs_no_route(route, tmp_path, monkeypatch, capfd, times, width):
    src = board(tmp_path/'a',[POWER],[('Power','VCC')])
    real,left = grid2.drc_key.run,[]
    def run(command, timeout=None, **options):
        if '--refill-zones' in command and list((tmp_path/'out').glob('*-before-widths')) and len(left)<times:
            left.append(command[-1].read_bytes())
            command[-1].write_text('half a board')
            raise subprocess.TimeoutExpired('kicad-cli',timeout)
        return real(command,timeout=timeout,**options)
    monkeypatch.setattr(grid2.drc_key,'run',run)
    out = route(src)
    assert len(left)==times and widths(out/src.name,'VCC')=={width}
    assert ('widening rejected' in capfd.readouterr().out)==(times==2)
    if times==2:
        for file in (out/src.name,out/'refill.json'):
            assert file.read_bytes()==next(out.glob(file.name+'.bak-*-before-widths')).read_bytes()


def test_the_note_counts_the_vias_of_the_router(route, tmp_path):
    out = route(board(tmp_path/'a'))
    vias = sum(t.GetClass()=='PCB_VIA' for t in k.LoadBoard(str(out/'a.kicad_pcb')).GetTracks())
    assert read(out/'routed-width.json')['routed_vias']==vias


def test_every_later_widening_ends_with_the_vias():
    """--keep-width leaves both to a later step, so whoever passes it has to call finish()."""
    users = [p.name for p in SRC.glob('*.py') if "'--keep-width'" in (text := p.read_text()) and 'add_argument(\'--keep-width' not in text]
    assert {'gui_worker.py','seed_race.py','detour.py'}==set(users)
    for name in users:
        text = (SRC/name).read_text()
        assert ' finish(' in text.replace('=',' ').replace('.',' ') and 'widen(' not in text
