"""Exact clearances of the two-layer router, and the room it keeps for nets with a wider class."""
import itertools
import math
import random
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'src')]
import desktop_runtime
from project_paths import NATIVE

pytestmark = pytest.mark.skipif(not shutil.which('g++'),reason='Needs g++')
TICK = 50000  # nm
STEPS = [(1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1)]

# Prints the offsets that init() closes around copper, and what shape() does to a small grid.
PROBE = '''
#define main grid_program
#include "%s"
#undef main
int main(){
    string kind;
    while(cin>>kind){
        double w,v;
        cin>>w>>gap>>v;
        radius=w/2;viaRadius=v/2;drillRadius=.05;edge=.2;
        W=H=kind=="stencil"?400:64;N=W*H;M=4*N;
        dirs={1,W+1,W,W-1,-1,-W-1,-W,1-W};
        grid.assign(M,Cell{});
        if(kind=="stencil"){
            leftEdge=topEdge=0;rightEdge=bottomEdge=19.95;
            for(auto& s:stencil)s.clear();
            init();
            for(int l:{0,3}){
                const int from=at(200,200,l);
                for(int off:stencil[l]){
                    const int p=from+off;
                    cout<<l<<" "<<p/N<<" "<<X(p)-200<<" "<<Y(p)-200<<" ";
                }
                cout<<"\\n";
            }
        }else{
            int id,l,rect;double x,y,u,t,r;
            cin>>id>>l>>x>>y>>u>>t>>r>>rect;
            steps::closed.clear();steps::owner.clear();
            shape(id,l,x,y,u,t,r,rect);
            for(int z:{0,2,3})for(int p=z*N;p<(z+1)*N;p++){
                int shut=0;
                if(z<3)for(int j=0;j<8;j++)shut|=!steps::permitted(p,j,id+1)<<j;
                if(z<3)for(int j=0;j<8;j++)if(!steps::permitted(p,j,id))return 1; // never for the net itself
                if(grid[p].stop||shut)cout<<z<<" "<<X(p)<<" "<<Y(p)<<" "<<(grid[p].stop!=0)<<" "<<shut<<" ";
            }
            cout<<"\\n";
        }
    }
}
'''

# The same for the router of four and more layers.
PROBE4 = '''
#define main grid_program
#include "%s"
#undef main
int main(){
    string kind;
    W=H=400;N=W*H;M=4*N;
    dirs={1,W+1,W,W-1,-1,-W-1,-W,1-W};
    leftEdge=topEdge=0;rightEdge=bottomEdge=19.95;
    for(auto& cells:map0)cells.assign(M,Cell{});
    viaMask.assign(N,0);
    while(cin>>kind){
        double w,g,v;
        cin>>w>>g>>v;
        for(double& r:radius)r=w/2;
        for(double& x:gap)x=g;
        viaRadius=v/2;
        span=ceil(20*(2*max(radius[1],viaRadius)+g));
        for(auto& a:stencil)for(auto& b:a)for(auto& c:b)c.clear();
        init();
        for(int l:{0,3}){
            const int from=at(200,200,l);
            for(int off:stencil[0][l][0]){
                const int p=from+off;
                cout<<l<<" "<<p/N<<" "<<X(p)-200<<" "<<Y(p)-200<<" ";
            }
            cout<<"\\n";
        }
    }
}
'''


def compiled(folder, source, engine):
    (folder/'probe.cpp').write_text(source%(NATIVE/engine).as_posix())
    subprocess.run(['g++','-O2','-std=c++17',folder/'probe.cpp','-o',folder/'probe'],check=True)
    return lambda text: subprocess.run([folder/'probe'],input=text,text=True,capture_output=True,check=True).stdout.splitlines()


@pytest.fixture(scope='module')
def probe(tmp_path_factory):
    return compiled(tmp_path_factory.mktemp('probe'),PROBE,'grid2.cpp')


@pytest.fixture(scope='module')
def router(tmp_path_factory):
    return desktop_runtime.program(NATIVE/'grid2.cpp',tmp_path_factory.mktemp('router')/'router')


def gap2(p, step, q):
    """Four times the squared distance in ticks from the grid point q to the unit step p, p+step. Exact."""
    u,v = q[0]-p[0],q[1]-p[1]
    along = u*step[0]+v*step[1]
    # Between the ends lies only the middle of a diagonal.
    if 0 < along < step[0]**2+step[1]**2:
        return 2*(u*step[1]-v*step[0])**2
    return 4*min(u*u+v*v,(u-step[0])**2+(v-step[1])**2)


@pytest.mark.parametrize('engine',['grid2.cpp','grid.cpp'])
def test_stencils_are_exact(tmp_path, engine):
    """No pair of open steps comes too close, and nothing is closed that does not."""
    widths = [100,127,150,152,200,203,250,254,300,381,400,500]
    gaps = [.11,.127,.15,.1524,.2,.2032,.25,.254,.3]
    vias = [.4,.45,.5,.55,.56,.6,.8]
    cases = list(itertools.product(widths,gaps,vias))
    out = compiled(tmp_path,PROBE if engine=='grid2.cpp' else PROBE4,engine)(
        ''.join(f'stencil {w/1000} {g} {v}\n' for w,g,v in cases))
    assert len(out) == 2*len(cases)
    seen,widened = set(),set()
    for n,(w,g,v) in enumerate(cases):
        half = {0:w*500,3:round(v*5e5)}
        kinds = [(l,h) for l,h in ((0,0),(3,0),(0,3)) if (round(g*1e6)+half[l]+half[h],l,h) not in seen]
        rows = defaultdict(set)
        for l,text in zip((0,3),out[2*n:2*n+2]) if kinds else ():
            f = list(map(int,text.split()))
            for k in range(0,len(f),4):
                rows[l,f[k+1]].add((f[k+2],f[k+3]))
        for l,h in kinds:
            need = round(g*1e6)+half[l]+half[h]
            seen.add((need,l,h))
            shut,limit = rows[l,h],4*(need-1)**2  # the router allows 1 nm, less than KiCad rounds
            near = need//TICK+2
            around = [(i,j) for i in range(-near,near+1) for j in range(-near,near+1)]
            nodes = {q for q in around if 4*(q[0]**2+q[1]**2)*TICK**2 < limit}
            assert nodes <= shut
            broken = set()
            ring = [q for q in around if need/TICK-2 < math.hypot(*q) < need/TICK+2]
            # The copper is a via or a step from the origin, the foreign copper likewise.
            for a in STEPS if l==0 else [(0,0)]:
                for b in STEPS if h==0 else [(0,0)]:
                    for q in ring:
                        r = q[0]+b[0],q[1]+b[1]
                        # Far inside there is nothing to prove: the nodes themselves are closed.
                        cells = {q,r,(q[0]-a[0],q[1]-a[1]),(r[0]-a[0],r[1]-a[1])}
                        if cells&nodes:
                            continue
                        if min(gap2(q,b,(0,0)),gap2(q,b,a),gap2((0,0),a,q),gap2((0,0),a,r))*TICK**2 < limit:
                            assert cells&shut,(w,g,v,l,h,a,q,b)
                            broken |= cells
            assert shut-nodes <= broken
            if broken:
                widened.add((need,l,h))
    # The known failure: 12.04 ticks between a via and a diagonal track.
    assert (602000,3,0) in widened and (602000,0,3) in widened
    # The usual rules need nothing new.
    assert not widened&{(300000,0,0),(500000,3,0),(400000,0,0),(575000,3,0),(450000,0,0),(600000,3,0),(210000,0,0),(385000,3,0)}


def distance(a, b, c, d):
    """Between two segments that do not cross."""
    def one(p,a,b):
        x,y = b[0]-a[0],b[1]-a[1]
        s = x*x+y*y
        t = min(1,max(0,((p[0]-a[0])*x+(p[1]-a[1])*y)/s)) if s else 0
        return math.hypot(p[0]-a[0]-t*x,p[1]-a[1]-t*y)
    return min(one(a,c,d),one(b,c,d),one(c,a,b),one(d,a,b))


def crossed(a, b, c, d):
    def side(o,p,q):
        return (p[0]-o[0])*(q[1]-o[1])-(p[1]-o[1])*(q[0]-o[0])
    return side(a,b,c)*side(a,b,d)<0 and side(c,d,a)*side(c,d,b)<0


def test_fixed_shapes_are_exact(probe):
    """Every open step next to a pad, hole or segment anywhere between the grid points keeps its clearance."""
    rng = random.Random(4)
    cases = []
    for n in range(150):
        w,g,v = rng.choice([.1,.15,.2,.254,.3]),rng.choice([.1,.127,.15,.2,.2032,.25]),rng.choice([.4,.5,.55])
        x,y = (rng.uniform(28,34) for _ in range(2))
        kind = n%3
        u,t = (x,y) if kind==0 else (x+rng.uniform(0,6),y+rng.uniform(0,6)) if kind==1 else (x+rng.uniform(-7,7),y+rng.uniform(-7,7))
        cases.append((w,g,v,rng.choice([0,2,3]),x,y,u,t,0 if kind==1 else rng.choice([0,.1,.25,.4]),int(kind==1)))
    out = probe(''.join(f'shape {w} {g} {v} 5 {l} {x!r} {y!r} {u!r} {t!r} {r} {rect}\n' for w,g,v,l,x,y,u,t,r,rect in cases))
    assert len(out) == len(cases)
    closed = 0
    for text,(w,g,v,l,x,y,u,t,r,rect) in zip(out,cases):
        f = list(map(int,text.split()))
        stop,shut = defaultdict(set),{}
        for k in range(0,len(f),5):
            if f[k+3]:
                stop[f[k]].add((f[k+1],f[k+2]))
            if f[k+4]:
                shut[f[k],f[k+1],f[k+2]] = f[k+4]
        corners = [(x,y),(u,y),(u,t),(x,t)]
        def away(a,b):
            if rect:
                if x<=a[0]<=u and y<=a[1]<=t:
                    return 0
                return min(0 if crossed(a,b,c,d) else distance(a,b,c,d) for c,d in zip(corners,corners[1:]+corners[:1]))
            return 0 if crossed(a,b,(x,y),(u,t)) else distance(a,b,(x,y),(u,t))
        need = (r+w/2+max(g,.125 if l==3 else 0))*20
        for z in (0,2):
            if l not in (z,3):
                assert not stop[z] and not any(k[0]==z for k in shut)
                continue
            for i in range(5,59):
                for j in range(5,59):
                    d = away((i,j),(i,j))
                    if (i,j) in stop[z]:
                        assert d < need+(.08 if rect else 0)
                        continue
                    if d > need+2:
                        assert (z,i,j) not in shut
                        continue
                    for k,(a,b) in enumerate(STEPS):
                        end = i+a,j+b
                        if end in stop[z]:
                            continue
                        d = away((i,j),end)
                        if shut.get((z,i,j),0)>>k&1:
                            closed += 1
                            assert d < need
                        else:
                            assert d >= need-3e-5,f'{(w,g,v,l,x,y,u,t,r,rect)} {i} {j} {k}'
    assert closed > 5


class Board:
    """Input of the router on a grid of 50 um with the origin in the corner."""
    def __init__(self, width, height, rules):
        self.rows,self.nets,self.size,self.rules = [],[],(width,height),rules

    def pad(self, net, x, y, w, h, layer=0):
        self.rows.append(f's {net} 0 {layer} {x-w/2} {y-h/2} {x+w/2} {y+h/2} 0 1 0')

    def wall(self, x, y, u, v, layer=3):
        self.rows.append(f's -1 0 {layer} {x} {y} {u} {v} 0 1 0')

    def net(self, code, pins, wide=None):
        self.nets.append(f'n {code} 0 N{code}')
        if wide is not None:
            self.nets.append(f'wide {wide}')
        self.nets += [f'p {x} {y} {l} N{code}.{k}' for k,(x,y,l) in enumerate(pins)]

    def text(self):
        w,h = self.size
        return f'0 {w} 0 {h}\n'+'\n'.join(self.rows+self.nets)+'\n'

    def args(self, out, seed=7, smooth=True, passes=350):
        w,g,v,d,e = self.rules
        return [out,str(seed),str(w),str(g),str(v),str(d),str(e),str(passes),*(['--smooth'] if smooth else [])]


def run(router, board, out, env=None, **options):
    import os
    result = subprocess.run([router,*board.args(out,**options)],input=board.text(),text=True,capture_output=True,
                            timeout=100,env={**os.environ,**(env or {})})
    return result


def tracks(path):
    """{net: [(layer, a, b)]}, layer 3 is a via."""
    result = defaultdict(list)
    for line in path.read_text().splitlines():
        name,_,*f = line.split()
        f = list(map(int,f))
        points = [tuple(f[k:k+3]) for k in range(0,len(f),3)]
        result[name] += [(3,p[:2],p[:2]) for p in points if p[2]==3]
        result[name] += [(a[2],a[:2],b[:2]) for a,b in zip(points,points[1:]) if a[2]==b[2]]
    return result


def closest(found, rules):
    """The worst clearance in mm between the copper of different nets, minus the rule."""
    w,g,v = rules[0]/1000,rules[1],rules[2]
    worst = math.inf
    for (n,a),(m,b) in itertools.combinations(found.items(),2):
        for z,p,q in a:
            for y,s,t in b:
                if z!=3 and y!=3 and z!=y:
                    continue
                need = max(g,.125) if z==y==3 else g
                need += (v if z==3 else w)/2+(v if y==3 else w)/2
                if max(min(p[0],q[0])-max(s[0],t[0]),min(s[0],t[0])-max(p[0],q[0]),
                       min(p[1],q[1])-max(s[1],t[1]),min(s[1],t[1])-max(p[1],q[1]))*.05 > need+.05:
                    continue
                worst = min(worst,(0 if crossed(p,q,s,t) else distance(p,q,s,t))*.05-need)
    return worst


def crowd(rules, seed, wide=None):
    """Random pins on both sides of a small board, close enough to need vias."""
    rng = random.Random(seed)
    b = Board(18,18,rules)
    cells = [(20+20*i,20+20*j) for i in range(17) for j in range(17)]
    rng.shuffle(cells)
    for code in range(1,21):
        pins = [(*cells.pop(),rng.choice([0,2])) for _ in range(3)]
        for x,y,l in pins:
            b.pad(code,x,y,8,8,l)
        b.net(code,pins,wide if code<4 else None)
    return b


@pytest.mark.parametrize('rules',[(254,.2,.55,.3,.3),(203,.2032,.55,.3,.3),(127,.127,.45,.2,.3),(150,.2,.56,.3,.3)])
def test_routed_boards_keep_the_clearance(router, tmp_path, rules):
    for seed in range(4):
        out = tmp_path/f'p{seed}'
        result = run(router,crowd(rules,seed),out,smooth=bool(seed%2))
        assert result.returncode==0,result.stderr
        assert closest(tracks(out),rules) >= -1e-6-1e-9


NARROW = (200,.2,.55,.3,.3)


def lanes(wide=None):
    """N1 crosses the board in the middle. Its neighbours start right next to it and have room to step aside."""
    b = Board(20,12,NARROW)
    for code,y in ((1,120),(2,112),(3,128)):
        pins = [(30,y,0),(370,y,0)]
        for x,y,_ in pins:
            b.pad(code,x,y,6,4)
        b.net(code,pins,wide if code==1 else None)
    return b


def share(found, net, width, rules):
    """Part of the length of a net where the foreign tracks leave room for this width in mm."""
    base = rules[0]/1000
    total = good = 0
    for z,a,b in found[net]:
        n = max(abs(b[0]-a[0]),abs(b[1]-a[1]))
        for k in range(n):
            p,q = [(a[0]+(b[0]-a[0])*m/n,a[1]+(b[1]-a[1])*m/n) for m in (k,k+1)]
            total += math.dist(p,q)
            good += math.dist(p,q)*all(
                distance(p,q,s,t)*.05 >= width/2+rules[1]+(rules[2] if y==3 else base)/2-1e-6
                for name,rows in found.items() if name!=net for y,s,t in rows if y in (z,3))
    return good/total


def test_the_neighbours_leave_room(router, tmp_path):
    found = {}
    for name,wide in (('old',None),('new',600)):
        result = run(router,lanes(wide),tmp_path/name)
        assert result.returncode==0,result.stderr
        assert ('@room' in result.stderr)==(wide is not None)
        found[name] = tracks(tmp_path/name)
        assert {row.split()[1] for row in (tmp_path/name).read_text().splitlines()}=={'200'}
        assert closest(found[name],NARROW) >= -1e-6
    assert share(found['old'],'N1',.6,NARROW) < .1
    assert share(found['new'],'N1',.6,NARROW) > .9


@pytest.mark.parametrize('wide',[1,199,200])
def test_a_class_without_more_width_changes_nothing(router, tmp_path, wide):
    for name,width in (('old',None),('new',wide)):
        assert run(router,crowd(NARROW,3,width),tmp_path/name).returncode==0
    assert (tmp_path/'old').read_bytes()==(tmp_path/'new').read_bytes()


@pytest.mark.parametrize('line',['wide 0','wide -5','wide 200001','wide x'])
def test_bad_width(router, tmp_path, line):
    b = lanes()
    b.nets.insert(1,line)
    assert run(router,b,tmp_path/'p').returncode==3
    b = lanes()
    b.rows.append('wide 400')  # before the first net
    assert run(router,b,tmp_path/'p').returncode==3


def test_a_narrow_gate_is_no_obstacle(router, tmp_path):
    """The only way leads through a slit that takes the base width alone."""
    b = Board(20,12,NARROW)
    b.wall(195,0,205,114)
    b.wall(195,126,205,240)
    for x in (40,360):
        b.pad(1,x,60,8,8)
    b.net(1,[(40,60,0),(360,60,0)],4000)
    result = run(router,b,tmp_path/'p')
    assert result.returncode==0,result.stderr
    found = tracks(tmp_path/'p')
    assert any(min(p[0],q[0])<200<max(p[0],q[0]) for _,p,q in found['N1'])


def test_a_crowded_board_is_still_solved(router, tmp_path):
    before = after = 0
    for seed in range(5):
        assert run(router,crowd(NARROW,seed),tmp_path/f'old{seed}').returncode==0
        result = run(router,crowd(NARROW,seed,500),tmp_path/f'new{seed}')
        assert result.returncode==0,result.stderr
        old,new = tracks(tmp_path/f'old{seed}'),tracks(tmp_path/f'new{seed}')
        assert closest(new,NARROW) >= -1e-6
        before += sum(share(old,f'N{n}',.5,NARROW) for n in (1,2,3))/15
        after += sum(share(new,f'N{n}',.5,NARROW) for n in (1,2,3))/15
    assert after > before+.1,(before,after)


def test_the_other_modes_take_the_same_input(router, tmp_path):
    b = crowd(NARROW,1,500)
    args = b.args('--trial')
    trial = subprocess.run([router,*args[:-1]],input=b.text(),text=True,capture_output=True,timeout=100)
    assert trial.returncode==0,trial.stderr
    escape = subprocess.run([router,*b.args('--escape')[:-1]],input=b.text(),text=True,capture_output=True,timeout=100)
    assert escape.returncode==0 and escape.stdout==''
    branch = subprocess.run([router,*b.args(tmp_path/'p'),'--branch'],input=b.text(),text=True,capture_output=True,timeout=100)
    assert branch.returncode==0 and closest(tracks(tmp_path/'p'),NARROW) >= -1e-6


def test_a_paused_run_ends_the_same(router, tmp_path):
    b = crowd(NARROW,2,500)
    whole = run(router,b,tmp_path/'whole')
    assert whole.returncode==0 and len(re.findall(r'^\d+ \d+ \d+',whole.stderr,re.M))>2
    gate,state = tmp_path/'gate',tmp_path/'state'
    gate.touch()
    assert run(router,b,tmp_path/'part',dict(PCB_PAUSE=str(gate),PCB_SAVE=str(state))).returncode==75
    result = run(router,b,tmp_path/'rest',dict(PCB_LOAD=str(state)))
    assert result.returncode==0,result.stderr
    assert (tmp_path/'rest').read_bytes()==(tmp_path/'whole').read_bytes()


def test_the_band_counts_the_same_costs(tmp_path):
    """The accelerator throws a candidate away when the router arrives at another price."""
    exe = tmp_path/'router'
    subprocess.run(['g++','-O2','-std=c++17','-DGRID2_FAST','-DGRID2_BAND',NATIVE/'grid2.cpp','-o',exe],check=True)
    result = run(exe,lanes(600),tmp_path/'p',dict(PCB_BAND='cpu',PCB_BAND_POPS='5'))
    assert result.returncode==0,result.stderr
    tried,accepted = map(int,re.search(r'@band attempts (\d+) accepted (\d+)',result.stderr).groups())
    assert accepted and share(tracks(tmp_path/'p'),'N1',.6,NARROW) > .8
