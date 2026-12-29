"""Zone probes on unrouted copies and bounded physical retries."""
import json,subprocess,tempfile
from collections import Counter
from pathlib import Path

def valid(result):
    return result['status']=='routed' and not result['opens'] and not result['added']

def select_retry(order,results,limit=2):
    ids=list(dict.fromkeys(order))[:limit]
    if not ids:return None,0
    for n,i in enumerate(ids,1):
        if valid(results[i]):return i,n
    return ids[0],len(ids)

def key(m):
    x,y,a=m['target']
    return m['ref'],round(x,6),round(y,6),round(a%360,6)

def unique_moves(moves):
    found={}
    for m in moves:found.setdefault(key(m),m)
    return list(found.values())

def summary(report,original):
    def thermal(data):
        return Counter(tuple(sorted(i.get('description','') for i in v.get('items',[])))
                       for v in data['violations'] if v['type']=='starved_thermal' and v['severity']=='error')
    now,old=thermal(report),thermal(original)
    errors=Counter(v['type'] for v in report['violations'] if v['severity']=='error')
    return dict(thermal=sum(now.values()),thermal_added=sum((now-old).values()),
                thermal_removed=sum((old-now).values()),thermal_base=sum(old.values()),
                zone_errors=sum(errors.values()),zone_clearance=errors['clearance'],
                zone_shorts=errors['shorting_items'],zone_islands=sum(v['type']=='isolated_copper' for v in report['violations']))

def probe(src,board,original,tmp):
    from route_placement import k
    with tempfile.TemporaryDirectory(dir=tmp) as folder:
        from assist import snapshot
        pcb=snapshot(src,Path(folder))
        pcb.rename(pcb.with_suffix('.bak-input'))
        if not k.SaveBoard(str(pcb),board,True):raise ValueError('Could not save zone probe')
        audit=pcb.parent/'probe.json'
        subprocess.run(['kicad-cli','pcb','drc','--all-track-errors','--severity-all','--refill-zones',
            '--format','json','-o',audit,pcb],check=True,timeout=180,stdout=subprocess.DEVNULL)
        values=summary(json.loads(audit.read_text()),original)
        zones=[z for z in board.Zones() if not z.GetIsRuleArea()]
        nets={z.GetNetname() for z in zones if z.GetNetname()}
        values.update(zone_count=len(zones),zone_nets=len(nets),
                      zone_pads=sum(p.GetNetname() in nets for p in board.GetPads()))
        return values

def expand(board,profile,previous,allowed,limit):
    import route_placement as rp
    import placement_context
    from placement_moves import diverse
    if not 20<=limit<=50:raise ValueError('Expected a 20–50 pose budget')
    saved=unique_moves(previous)
    if len(saved)!=len(previous):raise ValueError('Duplicate archived pose')
    candidates=[]
    for step in (.25,.5,1.,1.27,.125,.635,2.54,.2,.4,.8,1.5,1.905,3.81,.15,.3,2.,.75):
        candidates.extend(rp.shortlist(board,allowed,set(),step,profile=profile))
        candidates=unique_moves(candidates)
        if len(candidates)>=limit*3:break
    used={key(m) for m in saved}
    if len(used|{key(m) for m in candidates})<limit:
        # Bounded extra distances where a narrow corridor allows only one direction.
        for tick in range(1,101):
            step=round(.05*tick,2)
            candidates.extend(rp.shortlist(board,allowed,set(),step,profile=profile))
            candidates=unique_moves(candidates)
            if len(used|{key(m) for m in candidates})>=limit:break
    pool=[m for m in candidates if key(m) not in used]
    extra=[pool[i] for i in diverse(pool,limit-len(saved))]
    return saved+placement_context.enrich(board,extra)

def live(src,out,allowed,binary,seed,seconds,profile,directory,python,budget,plain=False):
    """Probe 20–50 placements, try two, route a second only after failure."""
    import route_placement as rp
    import placement_ml as ml
    board=rp.k.LoadBoard(str(src))
    moves=expand(board,profile,[],allowed,budget)
    out.mkdir()
    rp.dump(out/'moves.json',moves)
    if not moves:return []
    baseline=ml.read(src.parent/'audit.json')
    xs=[]
    for i,m in enumerate(moves):
        if plain:
            xs.append(ml.features(m))
            continue
        b,_=rp.prepare(src,m,out/f'probe-{i}',profile)
        xs.append(dict(ml.features(m),**probe(src,b,baseline,out)))
        del b
    model=Path(directory)/profile/('plain.cbm' if plain else 'zones.cbm')
    cp=subprocess.run([str(python),str(Path(__file__).with_name('ml10.py')),str(model)],
            input=json.dumps(xs),text=True,capture_output=True,timeout=90,check=True)
    scores=json.loads(cp.stdout)
    if len(scores)!=len(xs) or not all(0<=s<=1 for s in scores):raise ValueError('Invalid classifier output')
    order=sorted(range(len(moves)),key=lambda i:(-scores[i],-moves[i]['gain']))
    rp.dump(out/'ranking.json',dict(method='plain_retry' if plain else 'thermal',digest=ml.digest(model),scores=scores,features=xs))
    ranked=[]
    for rank,i in enumerate(order[:2]):
        b,cfg=rp.prepare(src,moves[i],out/f'planes-{i}',profile)
        eng=rp.route(binary,b,cfg,out/f'trial-{i}',seed,seconds,True,branch=True)
        if eng['code'] in (0,1) and eng['conflicts'] is not None:
            ranked.append((eng['conflicts'],-moves[i]['gain'],rank,i))
    finalists=[t[-1] for t in sorted(ranked)]
    rp.dump(out/'stages.json',[dict(budget=3,attempts=order[:2],survivors=finalists)])
    attempted=[]
    old=rp.markers(src.parent/'audit.json')
    for i in finalists:
        m=moves[i];d=out/f'full-{i}'
        b,cfg=rp.prepare(src,m,out/f'final-{i}',profile)
        engine=rp.route(binary,b,cfg,d,seed,seconds,branch=True,smooth=True)
        if (d/'input').read_bytes()!=(out/f'trial-{i}'/'input').read_bytes():raise ValueError('Input mismatch')
        ok=False
        if engine['code']==0:
            metrics=rp.materialize(src,d,m,profile)
            markers=rp.markers(d/'routed/audit.json')
            ok=not metrics['opens'] and not (markers[0]-old[0]) and not (markers[1]-old[1])
        attempted.append(dict(index=i,valid=ok,code=engine['code']))
        if ok:break
    if attempted:
        winner=(attempted[-1] if attempted[-1]['valid'] else attempted[0])['index']
        (out/f'full-{winner}').rename(out/'candidate')
        rp.dump(out/'chosen.json',dict(move=moves[winner],trial=winner))
    return attempted
