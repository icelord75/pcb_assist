"""Optional F/B search for loose placement rules, in top-view board coordinates."""
import heapq
import math
import re

from collision import fits,validate
from place import envelope,through,k,box,pad,position,xy,overlap,rows


def eligible(fp,cfg):
    ref=fp.GetReference()
    library=(str(fp.GetFPID().GetLibNickname())+' '+str(fp.GetFPID().GetLibItemName())).lower()
    return (not fp.IsLocked() and ref not in cfg.get('fixed',{})
            and ref not in cfg.get('access',{}).get('ports',{}) and ref not in cfg.get('contact_refs',[])
            and not re.match(r'^(J|CN|CON|P|XS|XP)(?:[$_]?\d|$)',ref.upper())
            and not any(word in library for word in ('connector','pinheader','socket','terminalblock'))
            and fp.GetPadCount()>0 and all(p.GetAttribute()==k.PAD_ATTRIB_SMD and not p.GetDrillSize().x
                                           for p in fp.Pads()))


def flip_to(fp,side):
    if fp.IsFlipped()!=(side=='B'):
        fp.Flip(fp.GetPosition(),k.FLIP_DIRECTION_LEFT_RIGHT)


def choose(board,cfg,fp,rule,dst,fps,pending,outline,probe):
    from mechanics import items,obstacles
    ref=fp.GetReference()
    if len(board.GetTracks()) or not eligible(fp,cfg):
        raise ValueError(f'{ref}: automatic side requires loose SMD without tracks or vias')
    case=cfg.get('enclosure')
    if case is not None:
        validate(case)
    start=rule['side']
    old=(*xy(fp),fp.GetOrientationDegrees())
    tx,ty=xy(dst)
    gap=cfg['gap']
    step=cfg['step']
    options=[]
    summary={}
    before={p.GetNumber():p.GetNetname() for p in fp.Pads()}
    a,b,c,d=box(fp)
    known=cfg.get('heights',{}).get(ref)
    height=known if known is not None else min(4,max(.45,.45*min(c-a,d-b)))
    if not math.isfinite(height) or height<0:
        raise ValueError('Invalid component height')
    try:
        for side in (start,'B' if start=='F' else 'F'):
            if case and height>case['top' if side=='F' else 'bottom']:
                summary[side]=dict(rejected={'height':height})
                continue
            flip_to(fp,side)
            blocked=list(cfg.get('keepout',{}).get(side,[]))
            blocked.extend(r for _,r in obstacles(board,cfg,side,ref))
            blocked.extend(r['cable'] for r in cfg.get('fixed',{}).values()
                           if 'cable' in r and r['side']==side)
            for name,other in fps.items():
                if name!=ref and name not in pending:
                    if cfg.get('allow_tht') is True and through(other):
                        blocked.append(envelope(other))
                    else:
                        blocked.extend(items(other,side,cfg))
            candidates=[]
            for angle in rule.get('angles',[0,90,180,270]):
                position(fp,0,0,angle)
                dx,dy=xy(pad(fp,rule['pair'][0]))
                candidates.append(rows(rule['area'],box(fp),(tx-dx,ty-dy),step,angle,rule['max_mm']))
            rejected=dict(case=0,space=0,escape=0)
            summary[side]=dict(rejected=rejected)
            for (dist,x,y,angle),rect in heapq.merge(*candidates):
                if not fits(case,side,rect,height):
                    rejected['case']+=1
                    continue
                if any(overlap(rect,r,gap) for r in blocked) or not outline.fits(rect,gap):
                    rejected['space']+=1
                    continue
                position(fp,x,y,angle)
                if probe and probe(pending):
                    rejected['escape']+=1
                    continue
                layer=k.F_Cu if side=='F' else k.B_Cu
                penalty=0 if dst.IsOnLayer(layer) else k.ToMM(board.GetDesignSettings().GetBoardThickness())
                score=round(dist+penalty,6)
                summary[side].update(distance=round(dist,6),score=score,angle=angle,xy=[x,y])
                options.append((score,side!=start,side,x,y,angle,dist))
                break
        if not options:
            raise ValueError(f'{ref}: no placement on F/B · {summary}')
        _,_,winner,x,y,angle,dist=min(options)
        flip_to(fp,winner)
        position(fp,x,y,angle)
        if before!={p.GetNumber():p.GetNetname() for p in fp.Pads()}:
            raise ValueError(f'{ref}: pin mapping changed')
    except Exception:
        flip_to(fp,start)
        position(fp,*old)
        raise
    rule['side']=winner
    cfg.setdefault('side_choices',{})[ref]=dict(initial=start,selected=winner,height=height,
                                               estimated=known is None,options=summary)
    scores=' · '.join(f"{s}={r.get('score','—')}" for s,r in summary.items())
    print(f'{ref}: {start} → {winner} · {scores} · {angle}°')
    return {str(angle):round(dist,3)}
