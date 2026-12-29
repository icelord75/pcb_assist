"""Offline placement experiments. Only train and predict require CatBoost."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys

import placement_context

VERSION = '0.1.0-ml.11'


def sample(size, count):
    if size <= count:
        return list(range(size))
    return [0] + [1 + round(i*(size-2)/(count-2)) for i in range(count-1)]


def sample_indices(moves, count):
    order = sorted(range(len(moves)), key=lambda i: -moves[i]['gain'])
    return [order[i] for i in sample(len(order), count)]


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def board_file(root):
    for name in ('source', 'original'):
        files = list((root/name).glob('*.kicad_pcb'))
        if len(files) == 1:
            return files[0]
    raise ValueError(f'Missing unique board in {root}')


def collect(root, out, count):
    """Replay a spread of archived moves on a fresh copy with the current router."""
    import route_placement as rp
    from assist import snapshot
    import shutil
    if count < 3:
        raise ValueError('Use at least three trials')
    src = board_file(root)
    meta = read(root/'comparison.json')
    moves = read(root/'search/moves.json')
    profile = meta.get('profile','dip')
    ids = sample_indices(moves, count)
    if not ids or out.exists() or out.is_relative_to(src.parent):
        raise ValueError('Need moves and a new output directory outside the source project')
    folder = out/'original'
    folder.mkdir(parents=True)
    pcb = snapshot(src, folder)
    rules = src.with_name('grid2.json')
    if rules.exists():
        shutil.copy2(rules, folder/rules.name)
    search = out/'search'
    search.mkdir()
    board = rp.k.LoadBoard(str(pcb))
    selected = placement_context.enrich(board, [moves[i] for i in ids])
    rp.dump(search/'moves.json', selected)
    layers = board.GetCopperLayerCount()
    binary = rp.desktop_runtime.program(rp.NATIVE/('grid2.cpp' if layers == 2 else 'grid.cpp'), out/'router')
    rp.dump(out/'comparison.json', dict(seed=meta['seed'], seconds=meta['seconds'],
            step=meta['step'], profile=profile, indices=ids, router=digest(binary), board=digest(src)))
    for i, move in enumerate(selected):
        b, cfg = rp.prepare(pcb, move, out/f'planes-{i}',profile)
        result = rp.route(binary, b, cfg, search/f'trial-{i}', meta['seed'], meta['seconds'], True)
        print(out.name, ids[i], result['conflicts'], flush=True)
        del b
    export([out], out/'placement.jsonl')


def features(move):
    x, y, angle = move['start']
    u, v, end = move['target']
    values = {f'{side}_{key}': move[side][key] for side in ('before', 'after')
              for key in ('score', 'span', 'crossings')}
    values.update(gain=move['gain'], dx=u-x, dy=v-y, distance=math.hypot(u-x, v-y),
                  turn=abs((end-angle+180) % 360-180))
    if 'context' in move:
        if set(move['context']) != set(placement_context.NAMES):
            raise ValueError('Incomplete placement context')
        values.update(move['context'])
    return values


def dataset(roots):
    records = {}
    for root in roots:
        meta = read(root/'comparison.json')
        folder = root/'search'
        moves = read(folder/'moves.json')
        board = digest(board_file(root))
        settings = {key: meta.get(key) for key in ('seed', 'seconds', 'step', 'router')}
        for option in ('staged','branch','smooth','drc_models','drc_shortlist'):
            if meta.get(option):settings[option]=True
        settings['board'] = board
        if (root/'source.json').exists():
            provenance = read(root/'source.json')
            if provenance.get('board') != board:
                raise ValueError(f'Board changed in {root}')
            settings['repo'] = provenance['repo']
        settings['schema'] = 2 if moves and 'context' in moves[0] else 1
        profile=meta.get('profile','dip')
        if any(m.get('profile','dip')!=profile for m in moves):raise ValueError('Inconsistent placement profile')
        if profile!='dip':settings['profile']=profile
        ranking = folder/'ranking.json'
        settings['selection'] = (read(ranking)['method'] if ranking.exists() else
                                 'sample' if 'indices' in meta else 'gain')
        rules = next((folder/f'trial-{i}'/'rules.json' for i in range(len(moves))
                      if (folder/f'trial-{i}'/'rules.json').is_file()), folder/'trial-0'/'rules.json')
        settings['rules'] = digest(rules) if rules.exists() else None
        payload = json.dumps([settings, moves], sort_keys=True).encode()
        group = hashlib.sha256(payload).hexdigest()
        for i, move in enumerate(moves):
            rule_file = folder/f'trial-{i}'/'rules.json'
            if rule_file.exists() and digest(rule_file) != settings['rules']:
                raise ValueError(f'Inconsistent trial rules in {folder}')
            path = folder/f'trial-{i}'/'engine.json'
            result = read(path) if path.exists() else {}
            code = result.get('code')
            count = result.get('conflicts')
            valid = code in (0, 1) and type(count) is int and count >= 0
            row = dict(settings, group=group, index=i, size=len(moves), features=features(move),
                       source_index=meta['indices'][i] if 'indices' in meta else i,
                       code=code, elapsed=result.get('seconds'), conflicts=count if valid else None)
            if profile!='dip':
                row.update(package=move['package'],target=move['target'],start=move['start'],ref=move['ref'])
            key = (group, i)
            old = records.get(key)
            if old and old['code'] is not None:
                if code is not None and old['conflicts'] != row['conflicts']:
                    raise ValueError(f'Inconsistent repeat {key}')
                continue
            records[key] = row
    return list(records.values())


def export(roots, output):
    rows = dataset(roots)
    with output.open('x', encoding='utf8') as stream:
        for row in rows:
            print(json.dumps(row, allow_nan=False), file=stream)
    return len(rows), sum(r['conflicts'] is not None for r in rows)


def groups(rows):
    by_group = {}
    for row in rows:
        if row['conflicts'] is not None:
            by_group.setdefault(row['group'], []).append(row)
    return [g for g in by_group.values() if len({r['conflicts'] for r in g}) > 1]


def matrix(items, names):
    return [[x[key] for key in names] for x in items]


def fit(pools, target='conflicts'):
    from catboost import CatBoostRanker, Pool
    if not pools:
        raise ValueError('Need a group with different measured conflict counts')
    items, labels, ids = [], [], []
    for i, pool in enumerate(pools):
        counts = sorted({r[target] for r in pool}, reverse=True)
        for row in pool:
            items.append(row['features'])
            labels.append(counts.index(row[target]))
            ids.append(i)
    names = sorted(items[0])
    if any(set(item) != set(names) for item in items):
        raise ValueError('Mixed placement schemas: backfill legacy groups first')
    data = Pool(matrix(items, names), label=labels, group_id=ids, feature_names=names)
    model = CatBoostRanker(loss_function='PairLogit', iterations=60, depth=3, random_seed=7,
                            thread_count=2, verbose=False, allow_writing_files=False)
    model.fit(data)
    return model


def predict(model, items):
    expected = set(model.feature_names_)
    available = set(items[0])
    if (expected != available and expected != available - set(placement_context.NAMES)
            or any(set(row) != available for row in items)):
        raise ValueError('Incompatible placement features')
    return model.predict(matrix(items, model.feature_names_), thread_count=2).tolist()


def prediction_order(scores, keep_first):
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    if keep_first and order:
        order.remove(0)
        order.insert(0, 0)
    return order


def benchmark(pools, k, *, keep_first=False):
    if k < 1:
        raise ValueError('K must be positive')
    results = []
    repositories = {}
    for pool in pools:
        row = pool[0]
        if row.get('repo'):
            previous = repositories.setdefault(row['board'], row['repo'])
            if previous != row['repo']:
                raise ValueError('Duplicate board in multiple repositories')

    def family(group):
        board = group[0]['board']
        return repositories.get(board, board)

    for name in sorted({family(g) for g in pools}):
        train = [g for g in pools if family(g) != name]
        test = [g for g in pools if family(g) == name and len(g) == g[0]['size'] > k]
        if not train or not test:
            continue
        model = fit(train)
        for pool in test:
            base = sorted(pool, key=lambda r: -r['features']['gain'])
            scores = predict(model, [r['features'] for r in base])
            order = prediction_order(scores, keep_first)
            results.append(dict(board=base[0]['board'], held_out_family=name, group=base[0]['group'], k=k,
                gain=min(r['conflicts'] for r in base[:k]),
                catboost=min(base[i]['conflicts'] for i in order[:k]),
                oracle=min(r['conflicts'] for r in base)))
    return results


def rank(moves, model, python, keep_first=False):
    if not model or len(moves) < 2:
        return moves
    try:
        result = subprocess.run([str(python), str(Path(__file__).resolve()), 'predict', str(model)],
                                input=json.dumps(list(map(features, moves))), text=True,
                                capture_output=True, timeout=60, check=False)
        if result.returncode:
            raise ValueError(result.stderr.strip()[-400:] or f'exit {result.returncode}')
        scores = json.loads(result.stdout)
        if not isinstance(scores, list) or len(scores) != len(moves) or not all(map(math.isfinite, scores)):
            raise ValueError('Invalid placement scores')
        return [moves[i] for i in prediction_order(scores, keep_first)]
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired) as exc:
        print(f'CatBoost unavailable, using gain: {exc}', file=sys.stderr)
        return moves


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--version', action='version', version=VERSION)
    sub = parser.add_subparsers(dest='action', required=True)
    collect_cli = sub.add_parser('collect')
    collect_cli.add_argument('root', type=Path)
    collect_cli.add_argument('output', type=Path)
    collect_cli.add_argument('--count', type=int, default=5)
    data = sub.add_parser('export')
    data.add_argument('output', type=Path)
    data.add_argument('roots', nargs='+', type=Path)
    train = sub.add_parser('train')
    train.add_argument('dataset', type=Path)
    train.add_argument('model', type=Path)
    train.add_argument('--top', type=int, default=2)
    sub.add_parser('predict').add_argument('model', type=Path)
    args = parser.parse_args()
    if args.action == 'collect':
        collect(args.root.resolve(), args.output.resolve(), args.count)
    elif args.action == 'export':
        print('total, labelled:', export(args.roots, args.output))
    elif args.action == 'train':
        if args.model.exists():
            raise FileExistsError(args.model)
        pools = groups([json.loads(line) for line in args.dataset.read_text().splitlines()])
        report = benchmark(pools, args.top)
        model = fit(pools)
        model.save_model(str(args.model))
        print(json.dumps(dict(groups=len(pools), held_out=report,
                              status='ok' if report else 'insufficient data'), indent=2))
    else:
        if args.model.is_dir():
            from placement_multi import hybrid_scores
            print(json.dumps(hybrid_scores(args.model,json.load(sys.stdin)),allow_nan=False))
            return
        from catboost import CatBoostRanker
        model = CatBoostRanker()
        model.load_model(str(args.model))
        print(json.dumps(predict(model, json.load(sys.stdin)), allow_nan=False))


if __name__ == '__main__':
    main()
