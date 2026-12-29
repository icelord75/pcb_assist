import placement_ml as ml


def test_sample():
    assert ml.sample(40, 5) == [0, 1, 14, 26, 39]
    assert ml.sample(2, 5) == [0, 1]


def test_features():
    pose = dict(span=3, crossings=2, score=9)
    move = dict(before=pose, after=pose, gain=0, start=[1,2,0], target=[4,6,180])
    assert ml.features(move) == ml.features(dict(move, conflicts=1, ref='SECRET'))
    assert ml.features(move)['distance'] == 5


def test_export(tmp_path):
    import json
    (tmp_path/'original').mkdir()
    (tmp_path/'original/a.kicad_pcb').write_text('board')
    (tmp_path/'comparison.json').write_text('{"seed":7,"step":1,"seconds":30}')
    folder = tmp_path/'search'
    folder.mkdir()
    pose = dict(span=3, crossings=2, score=9)
    move = dict(before=pose, after=pose, gain=0, start=[1,2,0], target=[4,6,180])
    (folder/'moves.json').write_text(json.dumps([move]*3))
    for i, code in enumerate([1, 'timeout']):
        trial = folder/f'trial-{i}'
        trial.mkdir()
        (trial/'engine.json').write_text(json.dumps(dict(code=code, conflicts=7)))
    rows = ml.dataset([tmp_path, tmp_path])
    assert [r['conflicts'] for r in rows] == [7, None, None]
    assert not ml.groups(rows)


def test_fallback(capsys):
    moves = [dict(x=1), dict(x=2)]
    assert ml.rank(moves, None, 'missing') is moves
    assert not capsys.readouterr().err
    pose = dict(span=3, crossings=2, score=9)
    moves = [dict(before=pose, after=pose, gain=n, start=[1,2,0], target=[4,6,180])
             for n in [2, 1]]
    assert ml.rank(moves, 'missing.cbm', '/does/not/exist') is moves
    assert 'using gain' in capsys.readouterr().err


def test_leave_board_out(monkeypatch):
    def pool(board, group, size=3):
        return [dict(board=board, group=group, size=size, features=dict(gain=i),
                     conflicts=i) for i in range(3)]
    pools = [pool('a', 1), pool('a', 2), pool('b', 3), pool('c', 4, 5)]
    seen = []
    monkeypatch.setattr(ml, 'fit', lambda train: seen.append({g[0]['board'] for g in train}))
    monkeypatch.setattr(ml, 'predict', lambda model, items: [-i['gain'] for i in items])
    results = ml.benchmark(pools, 2)
    assert seen == [{'b', 'c'}, {'a', 'c'}]
    assert len(results) == 3
    assert all(r['gain'] == 1 and r['catboost'] == 0 for r in results)


def test_search_before_limit(tmp_path, monkeypatch):
    import route_placement as rp
    moves = [dict(gain=2, ref='U1'), dict(gain=1, ref='U2')]
    monkeypatch.setattr(rp.k, 'LoadBoard', lambda path: None)
    monkeypatch.setattr(rp, 'shortlist', lambda *args: moves)
    monkeypatch.setattr(ml.placement_context, 'enrich', lambda board, items: items)
    monkeypatch.setattr(ml, 'rank', lambda items, *args: items[::-1])
    monkeypatch.setattr(rp, 'prepare', lambda src, move, dest: (move['ref'], {}))

    def route(binary, board, cfg, dest, *args, **kwargs):
        dest.mkdir()
        (dest/'input').write_text(board)
        return dict(code=1, conflicts=5)
    monkeypatch.setattr(rp, 'route', route)
    out = tmp_path/'search'
    rp.search(None, out, set(), set(), None, 7, 30, 1, 1, model='test')
    assert ml.read(out/'moves.json')[0]['ref'] == 'U2'
    assert (out/'trial-0/input').read_text() == 'U2'
    assert ml.read(out/'chosen.json')['trial'] == 0
    assert not (out/'trial-1').exists()


def test_replay_by_gain():
    moves = [{'gain': x} for x in [1, 0, 4, 5, 3]]
    assert ml.sample_indices(moves, 3) == [3, 2, 1]


def test_hold_out_repository(monkeypatch):
    pools = [[dict(board=name, repo=repo, group=name, size=2, features={'gain': n}, conflicts=n)
              for n in range(2)] for name, repo in [('a','r'), ('b','r'), ('c','other')]]
    seen = []
    monkeypatch.setattr(ml, 'fit', lambda train: seen.append({g[0]['board'] for g in train}))
    monkeypatch.setattr(ml, 'predict', lambda model, items: [0, 1])
    assert len(ml.benchmark(pools, 1)) == 3
    assert seen == [{'a','b'}, {'c'}]
