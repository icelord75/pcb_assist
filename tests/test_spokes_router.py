"""The two-layer router keeps thermal spokes, judged by the fill of KiCad."""
import os
import subprocess
import sys
from pathlib import Path

import pcbnew as k
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/d) for d in ('tests','src')]
import grid2
import spoke_plan as relief
import spokes
from test_spokes import make, pad, starved

RULES = dict(origin=[0,0],width_mm=.2,gap_mm=.2,edge_mm=.3,via_mm=.6,drill_mm=.3)
SIDES = [((8.6,8.6),(8.6,11.4)),((11.4,8.6),(11.4,11.4))]
PAD = 's 1 0 3 184 184 216 216 0 1 0\nn 1 0 GND\np 200 200 3 J1.1\n'
# The shortest way from A to B runs right above the pad and cuts its upper spoke.
SIGNAL = 'n 2 0 SIG\np 100 178 0 A.1\np 300 178 0 B.1\n'


@pytest.fixture(scope='module')
def binary(tmp_path_factory):
    out = tmp_path_factory.mktemp('router')/'router'
    subprocess.run(['g++','-O1','-std=c++17','-w','-DGRID2_FAST','-DGRID2_RELIEF',ROOT/'native/grid2.cpp','-o',out],check=True)
    return out


def route(binary, folder, walls, nets=SIGNAL, sidecar=True, **env):
    """Route on a copy of the board without tracks, then fill it. Returns (board, path, router paths)."""
    folder.mkdir()
    bare = make(folder/'bare.kicad_pcb',walls)
    (folder/'spokes').write_text('\n'.join(relief.pours(bare,[0,0],.2))+'\n')
    (folder/'map').write_text('')
    fixed = ''.join(f's 9 1 0 {a[0]*20:g} {a[1]*20:g} {b[0]*20:g} {b[1]*20:g} .1 0 0\n' for a,b in walls)
    if sidecar:
        env['PCB_SPOKES'] = str(folder/'spokes')
    r = subprocess.run([binary,folder/'paths','7','200','.2','.6','.3','.3','50','--smooth'],input='0 20 0 20\n'+fixed+PAD+nets,
                       text=True,capture_output=True,env=dict(os.environ,PCB_THERMAL=str(folder/'map'),PCB_ASTAR='adaptive',**env))
    if r.returncode:
        return r.returncode
    path = folder/'a.kicad_pcb'
    make(path,walls)
    b = k.LoadBoard(str(path))
    with (folder/'paths').open() as lines:
        grid2.apply(b,RULES,lines)
    k.ZONE_FILLER(b).Fill(b.Zones())
    k.SaveBoard(str(path),b)
    return b,path,(folder/'paths').read_text()


def legal(path):
    return not any(v['type'] in ('clearance','shorting_items','tracks_crossing','hole_clearance') for v in starved(path)[1]['violations'])


def test_moves_a_track_off_the_spoke(tmp_path,binary):
    b,path,_ = route(binary,tmp_path/'old',SIDES,sidecar=False)
    assert spokes.count(b,pad(b),k.F_Cu)[0]==1 and len(starved(path)[0])==1
    b,path,text = route(binary,tmp_path/'new',SIDES)
    assert spokes.count(b,pad(b),k.F_Cu)[0]==2 and starved(path)[0]==[]
    assert legal(path) and text.count('SIG')==1


def test_adds_a_track_where_no_spoke_fits(tmp_path,binary):
    walls = [*SIDES,((8.6,8.6),(9.6,8.6)),((10.4,8.6),(11.4,8.6))]
    b,path,_ = route(binary,tmp_path/'old',walls,nets='',sidecar=False)
    assert not spokes.enough(spokes.count(b,pad(b),k.F_Cu),2)
    b,path,text = route(binary,tmp_path/'new',walls,nets='')
    assert spokes.enough(spokes.count(b,pad(b),k.F_Cu),2) and starved(path)[0]==[]
    assert legal(path) and text.startswith('GND ')


def test_adds_a_track_when_the_trials_have_used_up_the_time(tmp_path):
    # Every look at this clock takes .9 s, as on a slow computer. The trials alone need more than 5 s.
    (tmp_path/'slow.h').write_text("""#include <bits/stdc++.h>
struct Slow:std::chrono::steady_clock{static time_point now(){static int n=0;return time_point(std::chrono::milliseconds(900*++n));}};
namespace std::chrono{using slow=::Slow;}
#define steady_clock slow
""")
    slow = tmp_path/'router'
    subprocess.run(['g++','-O1','-std=c++17','-w','-DGRID2_FAST','-DGRID2_RELIEF','-include',tmp_path/'slow.h',ROOT/'native/grid2.cpp','-o',slow],check=True)
    walls = [*SIDES,((8.6,8.6),(9.6,8.6)),((10.4,8.6),(11.4,8.6))]
    b,path,text = route(slow,tmp_path/'new',walls,nets='',PCB_SPOKES_SECONDS='5')
    assert text.startswith('GND ') and starved(path)[0]==[] and legal(path)


def test_keeps_a_spoke_that_is_already_thin(tmp_path,binary):
    # A fixed track leaves .3 mm of the upper spoke. KiCad still counts it, so it must not be cut.
    walls = [*SIDES,((10.35,8.78),(10.35,8.8))]
    signal = SIGNAL.replace('178','168')
    b,path,_ = route(binary,tmp_path/'old',walls,signal,sidecar=False)
    thin, = [l.split() for l in (tmp_path/'old/spokes').read_text().splitlines() if l.startswith('thin ')]
    assert float(thin[4])<174  # it leads into the pour behind the gap, which can be cut too
    assert len(starved(path)[0])==1
    b,path,_ = route(binary,tmp_path/'new',walls,signal)
    assert starved(path)[0]==[] and legal(path)


def test_a_trial_never_takes_up_a_finished_route(tmp_path,binary):
    route(binary,tmp_path/'old',SIDES,sidecar=False)
    empty = tmp_path/'empty'
    empty.mkdir()
    r = subprocess.run([binary,'--trial','7','200','.2','.6','.3','.3','50','--smooth'],input='0 20 0 20\n'+PAD+SIGNAL,text=True,
                       capture_output=True,cwd=empty,env=dict(os.environ,PCB_THERMAL=str(tmp_path/'old/map'),PCB_SPOKES_FROM=str(tmp_path/'old/paths.raw')))
    assert r.returncode==0 and not list(empty.iterdir())


def test_a_repeated_run_is_the_same(tmp_path,binary):
    first,second = (route(binary,tmp_path/n,SIDES)[2] for n in 'ab')
    assert first==second


def test_nothing_changes_without_damage(tmp_path,binary):
    far = SIGNAL.replace('178','60')
    assert route(binary,tmp_path/'old',SIDES,far,sidecar=False)[2]==route(binary,tmp_path/'new',SIDES,far)[2]


def test_refines_a_finished_route(tmp_path,binary):
    route(binary,tmp_path/'old',SIDES,sidecar=False)
    b,path,_ = route(binary,tmp_path/'new',SIDES,PCB_SPOKES_FROM=str(tmp_path/'old/paths.raw'))
    assert spokes.count(b,pad(b),k.F_Cu)[0]==2 and starved(path)[0]==[]


@pytest.mark.parametrize('text',['pad 2 2 3 0 0 1 0 1 1 3 0 0 1 0 1 1\n','thin 0 0 1 1 1\n','pour 1 0 4 2\narea 2 0 0 1 1\n','pour 1 1 4 2\n','what\n'])
def test_rejects_a_broken_sidecar(tmp_path,binary,text):
    (tmp_path/'bad').write_text(text)
    assert route(binary,tmp_path/'x',SIDES,sidecar=False,PCB_SPOKES=str(tmp_path/'bad'))==3
