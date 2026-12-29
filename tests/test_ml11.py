from ml11 import summary,select_retry,unique_moves

def test_marker():
    v=dict(type='starved_thermal',severity='error',items=[dict(description='zone'),dict(description='pad')])
    f=summary(dict(violations=[v,v]),dict(violations=[v]))
    assert f['thermal']==2 and f['thermal_added']==1

def test_retry():
    good={'status':'routed','opens':0,'added':0}
    assert select_retry([0,1],[good,good])==(0,1)
    assert select_retry([0,1],[dict(good,added=1),good])==(1,2)
    assert select_retry([0,1],[dict(good,opens=1),good])==(1,2)
    assert select_retry([0,0],[dict(good,added=2)])==(0,1)

def test_distinct():
    a=dict(ref='U1',target=[0,1,0])
    assert unique_moves([a,dict(a,target=[0,1,360]),dict(a,ref='U2')])==[a,dict(a,ref='U2')]

def test_exact_return(tmp_path):
    import route_placement as rp
    from test_route_placement import fixture
    b=rp.k.LoadBoard(str(fixture(tmp_path)))
    fp=b.FindFootprintByReference('U1')
    fp.SetPosition(rp.k.VECTOR2I(50685000,133420000))
    for i in range(4):
        with rp.moved(fp,[50.685,133.17,90],True):
            assert fp.GetPosition().y==133170000
        assert fp.GetPosition().y==133420000 and fp.IsLocked()

def test_sparse_trials(tmp_path,monkeypatch):
    import placement_ml as ml
    import json,pytest
    (tmp_path/'original').mkdir()
    (tmp_path/'original/x.kicad_pcb').write_text('sample')
    (tmp_path/'comparison.json').write_text('{}')
    folder=tmp_path/'search'
    (folder/'trial-2').mkdir(parents=True)
    (folder/'trial-2/rules.json').write_text('{}')
    (folder/'moves.json').write_text(json.dumps([{}, {}, {}]))
    monkeypatch.setattr(ml,'features',lambda m:{})
    assert len(ml.dataset([tmp_path]))==3
    (folder/'trial-1').mkdir()
    (folder/'trial-1/rules.json').write_text('{"changed":true}')
    with pytest.raises(ValueError,match='Inconsistent'):ml.dataset([tmp_path])
