import placement_context as pc


def test_layer_changes():
    assert pc.transitions(3, 3, []) == 0
    assert pc.transitions(1, 2, []) == 1
    assert pc.transitions(3, 3, [1, 2, 1]) == 2
    assert pc.transitions(1, 1, [2]) == 2


def test_bus_direction():
    assert pc.alignment([(1,0), (4,0)]) == 1
    assert pc.alignment([(1,0), (-1,0)]) == 0
    assert pc.alignment([]) == 0


def test_context_on_copy(tmp_path):
    from test_route_placement import fixture
    import route_placement as rp
    b = rp.k.LoadBoard(str(fixture(tmp_path)))
    initial = rp.geometry(b)
    moves = rp.shortlist(b, {'U1'}, {'U1'}, .25)
    assert moves
    enriched = pc.enrich(b, moves)
    assert rp.geometry(b) == initial
    assert 'context' not in moves[0]
    assert set(enriched[0]['context']) == set(pc.NAMES)
    assert 0 <= enriched[0]['context']['escape'] <= 1
    assert pc.enrich(b, moves) == enriched


def test_legacy_projection_and_missing_data():
    import placement_ml as ml
    import pytest
    class Model:
        feature_names_ = ['gain']
        def predict(self, matrix, **kwargs):
            assert matrix == [[1]]
            return self
        def tolist(self):
            return [42]
    full = dict.fromkeys(pc.NAMES, 1)
    assert ml.predict(Model(), [dict(full, gain=1)]) == [42]
    with pytest.raises(ValueError):
        ml.predict(Model(), [dict(full, gain=1, unexpected=1)])
    with pytest.raises(ValueError):
        ml.predict(Model(), [dict(full, gain=1), dict(gain=1)])


def test_projection_and_occupancy():
    assert pc.crossing((0,0), (2,0), (1,-1), (1,1)) == .5
    assert pc.crossing((0,0), (2,0), (0,0), (2,2)) is None
    assert pc.occupancy((0,0,2,2), [(6,6,7,7)]) > 0
    assert pc.occupancy((0,0,2,2), [(7,7,8,8)]) == 0


def test_keep_first_reserves_one_trial(monkeypatch):
    import placement_ml as ml
    pools = [[dict(board=name, group=name, size=3, features={'gain':3-i}, conflicts=i)
              for i in range(3)] for name in ['a','b']]
    monkeypatch.setattr(ml, 'fit', lambda pools: None)
    monkeypatch.setattr(ml, 'predict', lambda model, items: [0,1,2])
    assert [r['catboost'] for r in ml.benchmark(pools, 2)] == [1,1]
    assert [r['catboost'] for r in ml.benchmark(pools, 2, keep_first=True)] == [0,0]


def test_keep_first_live(monkeypatch):
    import placement_ml as ml
    from types import SimpleNamespace
    moves = [dict(gain=i) for i in [3,2,1]]
    monkeypatch.setattr(ml, 'features', lambda m:m)
    monkeypatch.setattr(ml.subprocess, 'run', lambda *a, **kw:SimpleNamespace(returncode=0, stdout='[0, 1, 2]'))
    assert ml.rank(moves, 'demo', 'python', True) == [moves[0], moves[2], moves[1]]
    assert ml.rank(moves, 'demo', 'python') == moves[::-1]
