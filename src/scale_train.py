"""Evaluate new physical measurements on repositories unseen by the frozen model."""
from pathlib import Path
from full_learning import paired,choose,valid,restore
from full_placement import quality,write
import placement_ml as ml
import json,hashlib,sys

def fold(repo):
    return int(hashlib.sha256(repo.lower().encode()).hexdigest(),16)%5

def learn(groups):
    return ml.fit([g for g in groups if len({tuple(r['physical']) for r in g})>1],'physical')

def compare(old,new,previous):
    policies=['gain','old','new','hybrid','oracle']
    outcomes={k:[] for k in policies}
    existing={g[0]['repo'].lower() for g in old}
    details=[]
    for i in range(5):
        train=[g for g in new if fold(g[0]['repo'])!=i]
        test=[g for g in new if fold(g[0]['repo'])==i and g[0]['repo'].lower() not in existing]
        if not test:continue
        model=learn(old+train)
        for group in test:
            rows=sorted(group,key=lambda r:-r['features']['gain'])
            f=[r['features'] for r in rows]
            results=[r['result'] for r in rows]
            scores=ml.predict(model,f)
            orders=dict(gain=list(range(len(f))),old=ml.prediction_order(ml.predict(previous,f),False),
                        new=ml.prediction_order(scores,False),hybrid=ml.prediction_order(scores,True),
                        oracle=sorted(range(len(f)),key=lambda j:quality(results[j])))
            row=dict(repo=rows[0]['repo'],board=rows[0]['board'],fold=i)
            for key,order in orders.items():
                best=choose(results,order)
                outcomes[key].append(best)
                row[key]=dict(trials=[rows[j]['index'] for j in order[:2]],best=best)
            details.append(row)
    if not details:raise ValueError('No unseen repositories')
    summary={}
    for key,items in outcomes.items():
        summary[key]=dict(valid=sum(map(valid,items)),clean=sum(valid(r) and not r['errors'] for r in items),
            connected=sum(r['status']=='routed' and not r['opens'] for r in items),
            vs_gain=paired(outcomes['gain'],items),vs_old=paired(outcomes['old'],items))
    return dict(summary=summary,held_out=details)

def main(base,root,out):
    from catboost import CatBoostRanker
    original,_=restore(base/'data.jsonl')
    families={p.parent.name:ml.read(p) for p in (root/'reference').glob('*/family.json')}
    seen=set()
    old=[]
    for g in original:
        key=families[g[0]['board']]
        if key in seen:continue
        seen.add(key)
        for r in g:r['family']=key
        old.append(g)
    sources={x['board']:x for x in ml.read(base/'sources.json')}
    new=[]
    for p in sorted((root/'boards').glob('*/complete.json')):
        rows=ml.read(p)
        key=rows[0]['family']
        if key in seen:continue
        source=ml.read(p.parent/'source.json')
        if len(rows)<3 or source['board']!=p.parent.name:raise ValueError(p)
        for i,r in enumerate(rows):
            if (r['index']!=i or r['size']!=len(rows) or r['board']!=p.parent.name or
                r['repo']!=source['repo'] or r['family']!=key or r['router']!=old[0][0]['router'] or
                r['group']!=rows[0]['group'] or quality(r['result']) is None):raise ValueError(p)
            r['physical']=quality(r['result'])
        seen.add(key)
        sources[p.parent.name]=source
        new.append(rows)
    print(len(old),len(new),'unique',flush=True)
    previous=CatBoostRanker().load_model(str(base/'full.cbm'))
    report=compare(old,new,previous)
    groups=old+new
    report.update(old=len(old),new=len(new),groups=len(groups),rows=sum(map(len,groups)),
                  informative=sum(len({tuple(r['physical']) for r in g})>1 for g in groups),
                  repositories=len({g[0]['repo'].lower() for g in groups}))
    out.mkdir(parents=True)
    with (out/'data.jsonl').open('x') as stream:
        for g in groups:
            for r in g:print(json.dumps(r,allow_nan=False),file=stream)
    write(out/'sources.json',[sources[g[0]['board']] for g in groups])
    write(out/'benchmark.json',report)
    learn(groups).save_model(str(out/'full.cbm'))
    print('tested',len(report['held_out']),{k:r['valid'] for k,r in report['summary'].items()})

def replay(folder):
    from catboost import CatBoostRanker
    report=ml.read(folder/'benchmark.json')
    groups,_=restore(folder/'data.jsonl')
    if len(groups)!=report['groups'] or len({g[0]['family'] for g in groups})!=len(groups):
        raise ValueError('Incomplete or duplicate data')
    split=report['old']
    previous=CatBoostRanker().load_model(str(folder/'previous.cbm'))
    repeated=compare(groups[:split],groups[split:],previous)
    if any(repeated[k]!=report[k] for k in repeated):raise ValueError('Different held-out results')
    final=CatBoostRanker().load_model(str(folder/'full.cbm'))
    items=[r['features'] for g in groups for r in g]
    if ml.predict(final,items)!=ml.predict(learn(groups),items):
        raise ValueError('Different predictions')
    print(len(groups),'boards,',len(items),'identical predictions and matching evaluation')

if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='--replay':replay(Path(sys.argv[2]))
    else:main(*map(Path,sys.argv[1:]))
