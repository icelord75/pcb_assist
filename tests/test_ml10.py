from ml10 import signals, choose

def test_prefix():
    log=['@hot 0 A 3 4 0 8','0 8 1','@hot 1 A 2 4 0 5','1 5 1','@hot 2 B 4 4 0 2','2 2 1']
    f=signals(log,3)
    assert f==signals(log+['3 0 0'],3)
    assert f['speed']==3 and f['persistent']==0 and f['last']==2
    assert signals(log[:-1],3) is None
    assert signals(['0 0 0'],30)['last']==0

def test_stage():
    stages={3:[0.1,0.2,0.8,0.5,0.9,0.3],10:[0,0,0.3,0.4,0.9,0],30:[0,0,0,0.9,0.1,0]}
    assert choose(list(range(6)),stages,[1]*6,[3,10,30])==3
    assert choose([0,1],{3:[None,None]},[1,1],[3]) is None

def test_live(tmp_path,monkeypatch):
    import ml10
    import route_placement as rp
    from test_route_placement import fixture
    src=fixture(tmp_path)
    before=src.read_bytes()
    models=tmp_path/'models/dip'
    models.mkdir(parents=True)
    for n in (0,3,10,30):(models/f'{n}.cbm').touch()
    calls=[]
    # The narrow test board permits one shift at each distance.
    original_targets=rp.targets
    def two_steps(fp,centres,step,wide):
        for distance in (.25,.5):
            yield from original_targets(fp,centres,distance,wide)
    monkeypatch.setattr(rp,'targets',two_steps)
    def predict(directory,n,items,python):
        assert directory==models
        assert all(('last' in x)==bool(n) for x in items)
        calls.append(n)
        return [(i+1)/len(items) for i in range(len(items))]
    monkeypatch.setattr(ml10,'live',predict)
    r=rp.compare(src,tmp_path/'out',{'U1'},{'U1'},seconds=60,step=.25,limit=2,
        branch=True,smooth=True,drc_model=models.parent,drc_shortlist=True)
    assert calls==[0,3] and r['stages'][0]['survivors']==[1]
    assert src.read_bytes()==before
