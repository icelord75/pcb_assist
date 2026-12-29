import json
import pytest
from pathlib import Path
import route_placement as rp

def board(path,vias=2,opens=0,parity=0,errors=0):
    path.mkdir(parents=True)
    rp.dump(path/'metrics.json',dict(vias=vias,mm=15,bends=3,opens=opens,parity=parity,errors=errors,warnings=0))
    rp.dump(path/'audit.json',dict(violations=[],schematic_parity=[]))
    return path

def test_rescue(tmp_path):
    a=board(tmp_path/'original',opens=2)
    c=board(tmp_path/'search/candidate/routed',vias=5)
    assert rp.decide(a,None,c)=='rescued'
    assert rp.decide(a,board(tmp_path/'b',opens=1),c)=='rescued'
    summary=rp.report(tmp_path,{'seed':7})
    assert summary['best']=='search/candidate/routed'
    assert rp.decide(a,None,board(tmp_path/'unchecked',parity=None))=='diagnostic'
    assert rp.decide(a,None,board(tmp_path/'bad',errors=2))=='rejected'
    assert rp.decide(a,None,board(tmp_path/'open',opens=1))=='rejected'

def test_original(tmp_path):
    a,b,c=[board(tmp_path/str(n),n) for n in (10,40,38)]
    assert rp.decide(a,b,c)=='control_only'
    assert rp.decide(a,None,c)=='control_only'
    assert rp.decide(a,b,board(tmp_path/'better',9))=='improved'

def test_timeout_replay():
    from route_policy import latest_faults
    lines=['@hot 0 A 5 10 0 4','0 4 1 A:4','@hot 1 B 1 2 0 1']
    assert latest_faults(lines)=={'A':4}
    assert latest_faults(lines+['1 0 0'])=={}

def test_stage():
    from route_policy import prune
    assert prune([(9,0,3),(2,1,1),(2,0,2)],2)==[2,1]
    assert prune([],1)==[]

def test_branch(tmp_path):
    import subprocess
    binary=tmp_path/'branch'
    subprocess.run(['g++','-std=c++17','-O1',Path(__file__).with_name('ml9_branch.cpp'),'-o',binary],check=True)
    subprocess.run([binary],check=True)

def test_stages_real(tmp_path):
    from test_route_placement import fixture
    src=fixture(tmp_path)
    before=src.read_bytes()
    out=tmp_path/'out'
    r=rp.compare(src,out,{'U1'},{'U1'},seconds=30,step=.25,limit=6,profile='wide',staged=True,smooth=True,branch=True)
    assert [row['budget'] for row in r['stages']]==[3,10]
    assert len(r['stages'][-1]['survivors'])==1
    assert (out/'control/smooth.json').exists()
    assert (out/'search/candidate/smooth.json').exists()
    assert src.read_bytes()==before

def test_selection_replay():
    from route_policy import select
    rows=[{'features':{'gain':i}} for i in range(6)]
    curves=[[8,5,3],[9,6,1,0],[9,4,1,2,0],[2],[3,2,0],[2,1,0]]
    assert select(rows,[0,1],curves,[3])==1
    assert select(rows,list(range(6)),curves,[3,10,30])==5
    assert select(rows,[3],curves,[3]) is None

def test_timeout_points():
    from adaptive import faults
    log='@hot 0 A 5 10 2 4\n0 4 1 A:4\n@hot 1 B 5 7 0 1\n'
    assert faults(log,[10,20])==[dict(kind='congestion',net='A',layer=2,pin='-',xy=[10.25,20.5])]
    assert not faults(log+'1 0 0\n',[0,0])

def test_copper_guard():
    old=dict(width_range={'VIN':[200,1000]},via_nets={'GND':10})
    assert rp.copper_risk(old,dict(old,width_range={'VIN':[200,200]}))
    assert rp.copper_risk(old,dict(old,via_nets={}))
    assert not rp.copper_risk(old,old)

def test_control_wins(tmp_path):
    board(tmp_path/'original',opens=2)
    board(tmp_path/'control/routed',vias=5)
    board(tmp_path/'search/candidate/routed',vias=6)
    assert rp.report(tmp_path,{'seed':7})['best']=='control/routed'

def test_smooth_failure(tmp_path,monkeypatch):
    import subprocess
    for f in ('engine.json','input','rules.json','paths','paths.raw'):
        (tmp_path/f).write_text(f)
    def fake(src,folder,*args):
        (folder/'routed').mkdir()
        if folder==tmp_path:raise subprocess.TimeoutExpired('drc',1)
        return {'opens':0}
    monkeypatch.setattr(rp,'_materialize',fake)
    assert rp.materialize(None,tmp_path)=={'opens':0}
    assert (tmp_path/'paths').read_text()=='paths.raw'

def test_timeout_raw(tmp_path,monkeypatch):
    import subprocess
    class B:
        def GetCopperLayerCount(self):return 2
    def fake(args,stderr,env,**kw):
        assert 'PCB_SAVE' not in env
        Path(str(args[1])+'.raw').write_text('complete')
        stderr.write('0 0 0\n')
        raise subprocess.TimeoutExpired('route',1)
    monkeypatch.setenv('PCB_SAVE','x')
    monkeypatch.setattr(rp.subprocess,'run',fake)
    monkeypatch.setattr(rp,'export',lambda *a:'')
    monkeypatch.setattr(rp.grid2,'apply',lambda *a:None)
    cfg=dict(width_mm=.2,gap_mm=.2,via_mm=.6,drill_mm=.3,edge_mm=.4,passes=350)
    row=rp.route('router',B(),cfg,tmp_path/'job',7,10,smooth=True)
    assert row['code']==0 and row['recovered']=='timeout'
    assert (tmp_path/'job/paths').read_text()=='complete'
