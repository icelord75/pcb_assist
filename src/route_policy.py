"""Shared Grid2 trial selection and pass diagnostics."""
import re
from collections import Counter

def prune(scores,keep):
    return [i for _,_,i in sorted(scores)[:keep]]

def latest_faults(lines):
    """Only commit sparse points for a fully logged pass, including a zero."""
    last={}
    pending={}
    for line in lines:
        fields=line.split()
        if len(fields)==7 and fields[0]=='@hot' and fields[1].isdigit() and fields[-1].isdigit():
            pending.setdefault(fields[1],{})[fields[2]]=int(fields[-1])
        elif re.match(r'^\d+ \d+ \d+(?: |$)',line):
            last=pending.pop(fields[0],{}) if int(fields[1]) else {}
            if not last and int(fields[1]):
                for token in fields[3:]:
                    name,_,v=token.rpartition(':')
                    if name and v.isdigit():last[name]=int(v)
            pending.clear()
    counts=Counter()
    for n,v in last.items():
        if n.startswith('@hex:'):n=bytes.fromhex(n[5:]).decode()
        counts[n]+=v
    return dict(counts)

def select(rows,orders,curves,stages):
    active=list(orders)
    rank={idx:pos for pos,idx in enumerate(active)}
    initial=active.copy()
    for step in stages:
        scores=[]
        for i in active:
            line=curves[i]
            if not line or (len(line)<step and line[-1]!=0):continue
            scores.append((line[min(step,len(line))-1],-rows[i]['features']['gain'],rank[i]))
        keep=1 if step==stages[-1] else (len(scores)+1)//2
        active=[initial[pos] for pos in prune(scores,keep)]
        if len(active)<2:break
    return active[0] if active else None

def latest_points(lines):
    """One location per affected net from the last completed negotiation."""
    points=[]
    step=None
    for line in reversed(lines):
        if re.match(r'^\d+ \d+ \d+(?: |$)',line):
            if step is not None:break
            step,total=line.split()[:2]
            if int(total)==0:break
        elif step is not None and line.startswith('@hot '):
            fields=line.split()
            if len(fields)==7 and fields[1]==step:
                points.append(fields[2:])
    return points[::-1]
