"""Opt-in two-row SMD footprints and movement sampling."""
import re
from collections import defaultdict

PROFILES=('dip','wide','smd')
SMD_NAME=re.compile(r'^(TSSOP|SSOP|SOIC|SOP|MSOP|VSSOP|LQFP|TQFP|QFP|QFN)[-_](\d+)(?:[-_]|$)',re.I)


def package(fp):
    from place import k,validate_part
    from board_outline import owns_edges
    match=SMD_NAME.match(str(fp.GetFPID().GetLibItemName()))
    if not match or fp.IsLocked() or fp.GetParentGroup() or owns_edges(fp) or list(fp.Zones()):
        return None
    try:
        validate_part(fp,True)
    except ValueError:
        return None
    if re.search('connector|switch|header|socket|jumper|select',fp.GetValue(),re.I):return None
    pads=list(fp.Pads())
    side=fp.GetLayer()
    ep=re.search(r"[-_](\d+)EP(?:[-_]|$)",str(fp.GetFPID().GetLibItemName()),re.I)
    count=int(match[2])+(int(ep[1]) if ep and match[1].upper()=="QFN" else 0)
    if side not in (k.F_Cu,k.B_Cu) or len(pads)<4 or len(pads)!=count:return None
    if len({p.GetNumber() for p in pads})!=len(pads):return None
    other=k.B_Cu if side==k.F_Cu else k.F_Cu
    if any(p.IsLocked() or not p.GetNumber() or p.GetAttribute()!=k.PAD_ATTRIB_SMD or
           p.GetDrillSize().x or p.GetDrillSize().y or not p.IsOnLayer(side) or p.IsOnLayer(other)
           for p in pads):return None
    return match[1].upper()


def diverse(moves,count):
    """Round-robin by move kind and reference, taking high gain first."""
    if count<=0:return []
    buckets=defaultdict(list)
    for i in sorted(range(len(moves)),key=lambda j:-moves[j]['gain']):
        m=moves[i]
        x,y,a=m['start']
        u,v,b=m['target']
        angle=round((b-a)%360)
        kind=str(angle) if angle else 'diagonal' if x!=u and y!=v else 'axis'
        buckets[kind,m['ref']].append(i)
    chosen=[]
    while buckets and len(chosen)<count:
        used=set()
        for key in list(buckets):
            if key[0] in used:continue
            used.add(key[0])
            chosen.append(buckets[key].pop(0))
            if not buckets[key]:del buckets[key]
            else:buckets[key]=buckets.pop(key)
            if len(chosen)==count:break
    return chosen
