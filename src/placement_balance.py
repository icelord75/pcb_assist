"""Equal total PairLogit pair weight per board, and paired held-out evaluation."""
import argparse
from collections import Counter
from itertools import combinations
from pathlib import Path
import placement_ml as ml
from full_learning import restore, paired, choose, valid
from full_placement import write
from scale_train import fold, learn


def pairs_for(labels,offset):
    pairs=[(offset+i,offset+j) if x<y else (offset+j,offset+i)
           for (i,x),(j,y) in combinations(enumerate(labels),2) if x!=y]
    return pairs,([1.0/len(pairs)]*len(pairs) if pairs else [])


def fit(groups):
    from catboost import CatBoostRanker,Pool
    items,labels,ids,pairs,weights=[],[],[],[],[]
    for group in groups:
        order=[tuple(r['physical']) for r in group]
        edges,w=pairs_for(order,len(items))
        if not edges:continue
        ranks=sorted(set(order),reverse=True)
        ids.extend([len(items)]*len(group))
        labels.extend(ranks.index(key) for key in order)
        items.extend(r['features'] for r in group)
        pairs.extend(edges)
        weights.extend(w)
    if not pairs:raise ValueError('No informative boards')
    names=sorted(items[0])
    if any(sorted(x)!=names for x in items):raise ValueError('Mixed features')
    pool=Pool(ml.matrix(items,names),label=labels,group_id=ids,feature_names=names,
              pairs=pairs,pairs_weight=weights)
    model=CatBoostRanker(loss_function='PairLogit',iterations=60,depth=3,random_seed=7,
                         thread_count=2,verbose=False,allow_writing_files=False)
    model.fit(pool)
    return model


def benchmark(groups,old):
    archive={g[0]['repo'].lower() for g in groups[:old]}
    outcomes={k:[] for k in ('gain','standard','balanced')}
    records=[]
    for i in range(5):
        train=groups[:old]+[g for g in groups[old:] if fold(g[0]['repo'])!=i]
        test=[g for g in groups[old:] if fold(g[0]['repo'])==i and g[0]['repo'].lower() not in archive]
        if not test:continue
        assert not {g[0]['repo'].lower() for g in train}&{g[0]['repo'].lower() for g in test}
        models=dict(standard=learn(train),balanced=fit(train))
        for g in test:
            base=sorted(g,key=lambda r:-r['features']['gain'])
            fs=[r['features'] for r in base]
            results=[r['result'] for r in base]
            orders={key:ml.prediction_order(ml.predict(model,fs),False) for key,model in models.items()}
            orders['gain']=list(range(len(base)))
            record=dict(board=g[0]['board'],repo=g[0]['repo'],fold=i)
            for key,order in orders.items():
                result=choose(results,order)
                outcomes[key].append(result)
                record[key]=dict(trials=[base[j]['index'] for j in order[:2]],best=result)
            records.append(record)
    summary={k:dict(valid=sum(map(valid,items)),clean=sum(valid(r) and r['errors']==0 for r in items),
                    connected=sum(r['status']=='routed' and not r['opens'] for r in items),
                    vs_standard=paired(outcomes['standard'],items),vs_gain=paired(outcomes['gain'],items))
             for k,items in outcomes.items()}
    return dict(held_out=records,summary=summary)


def run(data,out,old):
    groups,_=restore(data)
    if not 0<=old<len(groups):raise ValueError('Invalid archived board count')
    if len({g[0]['board'] for g in groups})!=len(groups):raise ValueError('Repeated board')
    report=benchmark(groups,old)
    stats=[]
    for g in groups:
        edges,w=pairs_for([r['physical'] for r in g],0)
        stats.append(dict(board=g[0]['board'],size=len(g),pairs=len(edges),weight=round(sum(w),10)))
    report.update(boards=stats,old=old,dataset=ml.digest(data))
    out.mkdir(parents=True)
    fit(groups).save_model(str(out/'balanced.cbm'))
    write(out/'balance.json',report)
    print(len(groups),len(report['held_out']),{k:v['valid'] for k,v in report['summary'].items()})


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('data',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--old',type=int,default=0)
    args=p.parse_args()
    run(args.data,args.out,args.old)
