"""Optional ML.7 predictor suite. Input is pre-route measurements only."""
import json,math,sys
from pathlib import Path
from full_learning import restore,choose,valid,paired
from full_placement import write
from scale_train import fold,learn
import placement_balance as bal
import placement_ml as ml
VERSION=ml.VERSION

def extend(f):
    # Proxies computed identically on historical and live candidates.
    blocked=1-f['escape']
    return dict(f,crossings_per_mm=f['after_crossings']/max(1,f['after_span']),
                blocked_pressure=blocked*f['congestion'],
                via_escape_pressure=blocked*f['via_estimate'],
                occupied_pressure=f['density']*f['congestion'],
                excess_demand=max(0,f['congestion']-1))

def connected(r):
    return r['status']=='routed' and not r['opens']

def fit(groups):
    from catboost import CatBoostRegressor,CatBoostClassifier,Pool
    models={}
    for target in ['connected','vias','mm']:
        X=[];y=[];w=[]
        for group in groups:
            rows=[r for r in group if target=='connected' or connected(r['result'])]
            for r in rows:
                res=r['result']
                X.append(extend(r['features']))
                y.append(int(connected(res)) if target=='connected' else math.log1p(res[target]))
                w.append(1/len(rows))
        names=sorted(X[0])
        pool=Pool(ml.matrix(X,names),label=y,weight=w,feature_names=names)
        cls=CatBoostClassifier if target=='connected' else CatBoostRegressor
        model=cls(iterations=100,depth=5,thread_count=2,random_seed=7,verbose=False,allow_writing_files=False)
        model.fit(pool)
        models[target]=model
    return models

def orders(prob,vias,length,rank):
    def order(values,reverse=False):
        return sorted(range(len(values)),key=values.__getitem__,reverse=reverse)
    rankings=[order(prob,True),order(vias),order(length),order(rank,True)]
    costs=[sum(w*r.index(i) for w,r in zip((4,2,1,3),rankings)) for i in range(len(prob))]
    best=order(costs)
    return dict(multi=best,hybrid=[0]+[i for i in best if i])

def predict(models,fs):
    X=[extend(f) for f in fs]
    out={}
    for key,m in models.items():
        vals=ml.matrix(X,m.feature_names_)
        if key=='connected':out[key]=m.predict_proba(vals,thread_count=2)[:,1].tolist()
        else:out[key]=[max(0,math.expm1(x)) for x in m.predict(vals,thread_count=2)]
    return out

def hybrid_scores(directory,features):
    from catboost import CatBoostClassifier,CatBoostRegressor,CatBoostRanker
    models={}
    for key,cls in [('connected',CatBoostClassifier),('vias',CatBoostRegressor),('mm',CatBoostRegressor)]:
        models[key]=cls().load_model(str(directory/(key+'.cbm')))
    ext=CatBoostRanker().load_model(str(directory/'extended.cbm'))
    base=sorted(range(len(features)),key=lambda i:-features[i]['gain'])
    fs=[features[i] for i in base]
    p=predict(models,fs)
    rank=ml.predict(ext,[extend(f) for f in fs])
    order=orders(p['connected'],p['vias'],p['mm'],rank)['hybrid']
    scores=[0]*len(base)
    for i,j in enumerate(order):scores[base[j]]=-i
    return scores

def run(data,out,old):
    groups,_=restore(data)
    out.mkdir(parents=True)
    prior={g[0]['repo'].lower() for g in groups[:old]}
    outcomes={k:[] for k in ['gain','standard','balanced','extended','multi','hybrid']}
    scores=[]; records=[]
    def extended(train):
        return bal.fit([[dict(r,features=extend(r['features'])) for r in g] for g in train])
    for split in range(5):
        train=groups[:old]+[g for g in groups[old:] if fold(g[0]['repo'])!=split]
        test=[g for g in groups[old:] if fold(g[0]['repo'])==split and g[0]['repo'].lower() not in prior]
        if not test:continue
        assert not {g[0]['repo'].lower() for g in train}&{g[0]['repo'].lower() for g in test}
        std,b,ext,models=learn(train),bal.fit(train),extended(train),fit(train)
        for group in test:
            rows=sorted(group,key=lambda r:-r['features']['gain'])
            fs=[r['features'] for r in rows]
            res=[r['result'] for r in rows]
            pred=predict(models,fs)
            for i,r in enumerate(res):
                scores.append(dict(actual=r,**{k:v[i] for k,v in pred.items()}))
            rank=ml.predict(ext,[extend(f) for f in fs])
            order=orders(pred['connected'],pred['vias'],pred['mm'],rank)
            order.update(gain=list(range(len(fs))),standard=ml.prediction_order(ml.predict(std,fs),False),
                         balanced=ml.prediction_order(ml.predict(b,fs),False),extended=ml.prediction_order(rank,False))
            for k,idx in order.items():outcomes[k].append(choose(res,idx))
            records.append(dict(board=rows[0]['board'],fold=split,repo=rows[0]['repo'],
                trials={k:[rows[i]['index'] for i in idx[:2]] for k,idx in order.items()}))
    summary={k:dict(valid=sum(map(valid,v)),clean=sum(valid(r) and not r['errors'] for r in v),
                    connected=sum(map(connected,v)),vs_gain=paired(outcomes['gain'],v)) for k,v in outcomes.items()}
    errors=dict(brier=sum((p['connected']-connected(p['actual']))**2 for p in scores)/len(scores))
    ok=[p for p in scores if connected(p['actual'])]
    for key in ('vias','mm'):errors[key+'_mae']=sum(abs(p[key]-p['actual'][key]) for p in ok)/len(ok)
    for name,m in dict(**fit(groups),extended=extended(groups)).items():m.save_model(str(out/(name+'.cbm')))
    write(out/'report.json',dict(version=VERSION,dataset=ml.digest(data),boards=len(groups),test=len(records),
        errors=errors,summary=summary,held_out=records))
    print(len(records),errors,{k:v['valid'] for k,v in summary.items()},flush=True)

if __name__=='__main__':
    print(VERSION,flush=True)
    run(Path(sys.argv[1]),Path(sys.argv[2]),int(sys.argv[3]))
