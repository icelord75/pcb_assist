"""Rank measured full-route outcomes. Hold out entire repositories."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
from full_placement import quality, location, write
import placement_ml as ml


def valid(result):
    return (result['status']=='routed' and not result['opens'] and not result['added'])


def choose(results, order):
    return min((results[i] for i in order[:2]), key=quality)


def paired(refs, choices):
    both = [(a,b) for a,b in zip(refs,choices,strict=True) if valid(a) and valid(b)]
    return dict(both_valid=len(both), new_only=sum(map(valid,choices))-len(both),
                reference_only=sum(map(valid,refs))-len(both),
                better=sum(quality(b)<quality(a) for a,b in zip(refs,choices)),
                worse=sum(quality(b)>quality(a) for a,b in zip(refs,choices)),
                reference_vias=sum(a['vias'] for a,b in both),
                reference_mm=round(sum(a['mm'] for a,b in both),3),
                delta_vias=sum(b['vias']-a['vias'] for a,b in both),
                delta_mm=round(sum(b['mm']-a['mm'] for a,b in both),3))


def assemble(root, data, partial=False):
    if ml.digest(data) != ml.read(root/'config.json')['dataset']:
        raise ValueError('Different placement data')
    measured = defaultdict(list)
    counts = Counter()
    for line in data.read_text().splitlines():
        row = json.loads(line)
        folder = location(root,row)
        path = folder/'result.json'
        if not path.exists():
            counts['pending'] += 1
            continue
        result = ml.read(path)
        counts[result['status']] += 1
        if quality(result) is None:
            continue
        row.update(result=result, physical=quality(result), engine=ml.read(folder/'engine.json'))
        measured[row['group']].append(row)
    pools = [pool for pool in measured.values() if len(pool)==pool[0]['size']]
    if not partial and sum(map(len,pools)) != sum(counts.values()):
        raise ValueError(f'Wait for complete measured groups: {counts}')
    return pools, counts


def benchmark(pools):
    policies = ('gain','conflicts','physical','hybrid_conflicts','hybrid','oracle')
    choices = {k:[] for k in policies}
    records = []
    for name in sorted({p[0]['repo'] for p in pools}):
        train = [p for p in pools if p[0]['repo']!=name]
        test = [p for p in pools if p[0]['repo']==name]
        models = {key:ml.fit([g for g in train if len({r[key] for r in g})>1], key)
                  for key in ('conflicts','physical')}
        for pool in test:
            base = sorted(pool, key=lambda r:-r['features']['gain'])
            results = [r['result'] for r in base]
            features = [r['features'] for r in base]
            scores = {key:ml.predict(model,features) for key,model in models.items()}
            order = {k:ml.prediction_order(v,False) for k,v in scores.items()}
            order.update(gain=list(range(len(base))),
                         hybrid_conflicts=ml.prediction_order(scores['conflicts'], True),
                         hybrid=ml.prediction_order(scores['physical'], True),
                         oracle=sorted(range(len(base)),key=lambda i:quality(results[i])))
            record = dict(repo=name,board=base[0]['board'],group=base[0]['group'])
            for key, indices in order.items():
                best = choose(results, indices)
                record[key] = dict(trials=[base[i]['index'] for i in indices[:2]],best=best)
                choices[key].append(best)
            records.append(record)
    summary = {}
    for key, outcomes in choices.items():
        ok = [r for r in outcomes if valid(r)]
        summary[key] = dict(connected=sum(r['status']=='routed' and not r['opens'] for r in outcomes),
                            valid=len(ok), clean=sum(r['errors']==0 for r in ok),
                            vs_gain=paired(choices['gain'], outcomes),
                            vs_conflicts=paired(choices['conflicts'], outcomes),
                            vs_hybrid_conflicts=paired(choices['hybrid_conflicts'], outcomes))
    return dict(summary=summary, held_out=records)


def restore(data):
    measured = defaultdict(list)
    counts = Counter()
    for line in data.read_text().splitlines():
        row = json.loads(line)
        row['physical'] = quality(row['result'])
        if row['physical'] is None:
            raise ValueError('Unverified result')
        counts[row['result']['status']] += 1
        measured[row['group']].append(row)
    for rows in measured.values():
        if (len({(r['board'], r['repo'], r['size']) for r in rows}) != 1
                or sorted(r['index'] for r in rows) != list(range(rows[0]['size']))):
            raise ValueError('Inconsistent or incomplete group')
    return list(measured.values()), counts


def train(root, data, out, partial):
    pools, counts = assemble(root,data,partial) if root else restore(data)
    informative = [g for g in pools if len({r['physical'] for r in g})>1]
    print(counts, len(pools), 'complete,',len(informative),'informative',flush=True)
    if len({g[0]['repo'] for g in informative}) < 2:
        raise ValueError('Need measurements on at least two informative repositories')
    out.mkdir(parents=True)
    with (out/'data.jsonl').open('x') as f:
        for g in pools:
            for r in g:
                print(json.dumps(r,allow_nan=False),file=f)
    report = benchmark(pools)
    report.update(status=counts, partial=partial, groups=len(pools),
                  informative=len(informative), repositories=len({g[0]['repo'] for g in pools}))
    write(out/'benchmark.json',report)
    model = ml.fit(informative,'physical')
    model.save_model(str(out/'full.cbm'))
    print(json.dumps(report['summary'],indent=2))


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,help='Raw measurement folder. Omit to refit from labelled JSONL.')
    p.add_argument('data',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--partial',action='store_true',help='Provisional model on complete groups only')
    a=p.parse_args()
    train(a.root,a.data,a.out,a.partial)
