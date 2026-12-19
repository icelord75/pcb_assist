"""View-only classification and directed copper samples, in board millimetres."""
import re

CATEGORIES={
    'power':('#ffb457','Питание','Power'),
    'usb':('#b799ff','USB','USB'),
    'analog':('#57deba','Аналог','Analog'),
    'digital':('#59b5fd','Цифра','Digital'),
    'other':('#536d7b','Прочее','Other'),
}


def category(ref,rows):
    row=rows.get(ref,{})
    if not row or row.get('status'):
        return 'other'
    owner=rows.get(row.get('block'),{})
    role=row.get('role')
    def usb(part):
        signals=[pin[0] for pin in part.get('pins',{}).values()]
        return any(re.search(r'USB[_./ -]*(D[PM+\-]|DP|DM)|^/?D[+-]$',s.upper()) for s in signals)
    def family(part):
        key=part.get('role')
        if key in ('regulator','buck','feedback','inductor','bypass'):
            return 'power'
        if key in ('sensor','amplifier'):
            return 'analog'
        if key in ('mcu','memory','display','crystal','load'):
            return 'digital'
        if usb(part) or 'USB' in part.get('symbol','').upper():
            return 'usb'
        if key in ('driver','interface'):
            return 'digital'
    if role not in ('mcu','regulator','buck') and usb(row):
        return 'usb'
    return family(row) or family(owner) or 'other'


def track_flow(edges,threshold):
    result={}
    for e in edges:
        if e['kind']!='track' or abs(e['amps'])<=threshold:
            continue
        path=[e['start'],e['end']]
        result.setdefault(e['layer'],[]).append(path if e['amps']>0 else path[::-1])
    return result


def sheet_flow(meta,idx,amps,edges,reverse,threshold):
    """Trace short paths exclusively along conducting, downhill mesh faces."""
    import numpy as np
    h,w=idx.shape
    strength=np.zeros(h*w)
    successor=np.full(h*w,-1,np.int32)
    pos=meta['offset']
    for a,_,where,axis in edges(idx):
        val=amps[pos:pos+len(a)]
        pos+=len(a)
        if reverse:
            val=-val
        start=where+where//(w-1) if axis else where
        end=start+(1 if axis else w)
        for direction,u,v in ((val,start,end),(-val,end,start)):
            use=(direction>threshold)&(direction>strength[u])
            strength[u[use]]=direction[use]
            successor[u[use]]=v[use]
    # One strong seed per tile. Follow successive real edges, never bridge voids.
    step=meta['step']
    tile=max(3,round(1.2/step))
    seeds=np.flatnonzero(strength)
    if not len(seeds):
        return []
    keys=(seeds//w//tile)*((w+tile-1)//tile)+(seeds%w//tile)
    best=np.zeros(int(keys.max())+1)
    np.maximum.at(best,keys,strength[seeds])
    choose=strength[seeds]==best[keys]
    seeds=seeds[choose][np.unique(keys[choose],return_index=True)[1]]
    x,y=meta['origin']
    out=[]
    visited=set()
    for n in seeds[np.argsort(-strength[seeds])[:320]]:
        path=[]
        for _ in range(max(4,round(2.4/step))):
            r,c=divmod(int(n),w)
            path.append([round(x+(c+.5)*step,6),round(y+(r+.5)*step,6)])
            if n in visited or successor[n]<0:
                break
            visited.add(n)
            n=successor[n]
        if len(path)>=3:
            out.append(path)
    return out
