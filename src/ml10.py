"""Stage-specific CatBoost probabilities for Grid2. Inputs stop at the budget."""
import json, sys, math
from pathlib import Path

STEPS=(3,10,30)

def signals(lines,budget):
    curve=[]
    loads={}
    nets=[]
    for line in lines:
        a=line.split()
        if len(a)==7 and a[0]=='@hot' and a[1]==str(len(curve)):
            loads[a[2]]=int(a[-1])
        elif len(a)>=3 and a[0].isdigit() and a[1].isdigit() and a[2].isdigit():
            if int(a[0])!=len(curve):raise ValueError('non-contiguous Grid2 passes')
            curve.append(int(a[1]))
            nets.append(loads)
            loads={}
            if not curve[-1] or len(curve)==budget:break
    if not curve or (len(curve)<budget and curve[-1]):return None
    last=curve[-1]
    return dict(first=curve[0],last=last,low=min(curve),peak=max(curve),passes_used=len(curve),
                speed=(curve[0]-last)/max(1,len(curve)-1),remaining=last/max(1,curve[0]),
                increases=sum(b>a for a,b in zip(curve,curve[1:])),
                first_nets=len(nets[0]),last_nets=len(nets[-1]),
                distinct=len(set().union(*nets)),persistent=len(set.intersection(*map(set,nets))),
                worst_net=max(nets[-1].values(),default=0),
                concentration=max(nets[-1].values(),default=0)/max(1,last))

def choose(order,scores,gains,steps):
    current=list(order)
    rank={i:p for p,i in enumerate(order)}
    for step in steps:
        values=scores[step]
        eligible=[i for i in current if values[i] is not None]
        eligible.sort(key=lambda i:(-values[i],-gains[i],rank[i]))
        current=eligible[:1 if step==steps[-1] else (len(eligible)+1)//2]
        if len(current)<2:break
    return current[0] if current else None

def predict(model,items):
    matrix=[[f[k] for k in model.feature_names_] for f in items]
    return model.predict_proba(matrix,thread_count=2)[:,1].tolist()

def live(directory,step,items,python):
    import subprocess
    run=subprocess.run([str(python),str(Path(__file__).resolve()),str(Path(directory)/f'{step}.cbm')],
        input=json.dumps(items),text=True,capture_output=True,timeout=60,check=True)
    scores=json.loads(run.stdout)
    if len(scores)!=len(items) or not all(math.isfinite(x) and 0<=x<=1 for x in scores):
        raise ValueError('bad DRC probabilities')
    return scores

if __name__=='__main__':
    from catboost import CatBoostClassifier
    print(json.dumps(predict(CatBoostClassifier().load_model(sys.argv[1]),json.load(sys.stdin))))
