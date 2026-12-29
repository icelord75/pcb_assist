import full_placement as fp


def test_labels():
    good = dict(status='routed', opens=0, added=0, vias=4, mm=500)
    assert fp.quality(good) < fp.quality(dict(good, vias=5, mm=1))
    assert fp.quality(good) < fp.quality(dict(good, mm=510))
    assert fp.quality(good) < fp.quality(dict(good, opens=1, vias=0))
    assert fp.quality(good) < fp.quality(dict(good, added=1, vias=0))
    assert fp.quality(good) < fp.quality(dict(status='incomplete'))
    assert fp.quality(dict(status='unknown')) is None


def test_pair_metrics():
    import full_learning as fl
    good = dict(status='routed', opens=0, added=0, vias=4, mm=500, errors=0)
    bad = dict(status='timeout')
    assert fl.choose([bad, good], [0,1]) == good
    scores = fl.paired([good, bad, good], [dict(good, vias=2, mm=550), good, bad])
    assert scores['both_valid'] == 1
    assert scores['new_only'] == scores['reference_only'] == 1
    assert scores['delta_vias'] == -2
    assert scores['delta_mm'] == 50


def test_nonmeasurement():
    import full_learning as fl
    assert not fl.valid(dict(status='timeout'))
    assert not fl.valid(dict(status='routed', opens=1, added=0))


def test_training_labels(monkeypatch):
    import types, sys
    from placement_ml import fit
    saved = {}
    class Model:
        def __init__(self, **kwargs):
            pass
        def fit(self, data):
            saved.update(data)
    monkeypatch.setitem(sys.modules, 'catboost', types.SimpleNamespace(
        Pool=lambda matrix, **kw:kw, CatBoostRanker=Model))
    pool = [dict(features={'x':i}, physical=(0,i,0), conflicts=99-i) for i in range(3)]
    fit([pool], 'physical')
    assert saved['label'] == [2,1,0]


def test_reserve(tmp_path):
    from full_resources import memory_available
    f = tmp_path/'meminfo'
    f.write_text('MemFree:  500 kB\nMemAvailable:   16777216 kB\n')
    assert memory_available(f) == 16


def test_no_replace(tmp_path):
    import pytest
    path = tmp_path/'result.json'
    fp.write(path, {'status': 'old'})
    with pytest.raises(FileExistsError):
        fp.write(path, {'status':'new'})
    assert fp.ml.read(path)['status']=='old'


def test_repositories(monkeypatch):
    import full_learning as fl
    pools=[]
    for i,repo in enumerate(('r','r','s')):
        pools.append([dict(repo=repo,board=i,group=i,index=j,features={'gain':3-j},
                           result=dict(status='routed',opens=0,added=0,errors=0,vias=j,mm=3),
                           physical=(0,j,3),conflicts=3-j) for j in range(3)])
    calls=[]
    monkeypatch.setattr(fl.ml,'fit',lambda train,key:calls.append((key,{p[0]['board'] for p in train})))
    monkeypatch.setattr(fl.ml,'predict',lambda model, features:[1,2,3])
    report=fl.benchmark(pools)
    assert calls==[('conflicts',{2}),('physical',{2}),('conflicts',{0,1}),('physical',{0,1})]
    assert report['summary']['physical']['vs_gain']['worse']==3
    assert report['summary']['hybrid']['vs_gain']['worse']==0


def test_restore_labels(tmp_path):
    import full_learning as fl
    import pytest
    import json
    path=tmp_path/'group.jsonl'
    rows=[dict(index=i,board='a',repo='x',size=2,group='g',physical=[9],result=dict(
        status='routed', opens=0, added=0, vias=i, mm=50)) for i in range(2)]
    path.write_text(''.join(json.dumps(x)+'\n' for x in rows))
    groups, counts=fl.restore(path)
    assert groups[0][0]['physical']==(0,0,50)
    assert counts['routed']==2
    other=tmp_path/'incomplete.jsonl'
    other.write_text(json.dumps(rows[0]))
    with pytest.raises(ValueError):
        fl.restore(other)
