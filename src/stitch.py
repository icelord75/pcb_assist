"""Opt-in GND stitching on an isolated source snapshot."""
import json
import math
from pathlib import Path
import sys

import pcbnew as k
import area
import contacts
import drc_key
import ground
import barriers
from assist import changed,view,snapshot
from board_outline import Outline
from class_widths import on_board
from freeze import verify
from grid_rules import DEFAULTS
from optimize import copy_project,mask_copper,same_fills,uid,bad_masks
from signal_check import validate
from straighten import drc,fingerprint,build_report


def fills(board):
    return {(uid(z),l):k.SHAPE_POLY_SET(z.GetFilledPolysList(l))
            for z in board.Zones() if not z.GetIsRuleArea() for l in z.GetLayerSet().CuStack()}


def insert(board,net,cfg,points):
    ids=set()
    for point in points:
        v=k.PCB_VIA(board)
        v.SetViaType(k.VIATYPE_THROUGH)
        v.SetLayerPair(k.F_Cu,k.B_Cu)
        v.SetPosition(k.VECTOR2I(*map(k.FromMM,point)))
        v.SetWidth(k.FromMM(cfg['via_mm']))
        v.SetDrill(k.FromMM(cfg['drill_mm']))
        v.SetNet(board.FindNet(net))
        board.Add(v)
        ids.add(uid(v))
    return ids


def window_rules(board,rules):
    """What contacts.audit needs, for a board that these rules did not route just now."""
    cfg=on_board(board,rules,{**DEFAULTS,**rules})
    cfg.setdefault('origin',[math.floor(x*20)/20 for x in Outline(board).require().bounds[:2]])
    return cfg


def verify_bridges(board,net,ids):
    board.BuildConnectivity()
    conn=board.GetConnectivity()
    zones=[]
    for n,l,z,p in ground.planes(board,[net]):
        # KiCad joins a hole to the outline by a cut without width. Its two edges are no border of the pour.
        whole=k.SHAPE_POLY_SET(p)
        whole.Simplify()
        zones.append((n,l,z,whole))
    found=set()
    for t in board.GetTracks():
        if uid(t) not in ids:
            continue
        if t.GetNetname()!=net or t.GetClass()!='PCB_VIA':
            raise ValueError('Unexpected stitch geometry')
        pos=t.GetPosition()
        radius=t.GetWidth(k.F_Cu)//2
        # Require an entire annulus inside each actual zone, after refill.
        layers={l for _,l,_,p in zones if p.Contains(pos)
                and not p.CollideEdge(pos,None,radius) and conn.IsConnectedOnLayer(t,l)}
        if len(layers)<2:
            raise ValueError('Via misses a ground pour')
        found.add(uid(t))
    if found!=ids:
        raise ValueError('Missing stitch')


def run(src,out,raw,rules,profile,frozen,notify,board):
    out.mkdir()
    cfg=ground.options(raw)
    signals=validate(profile['signal_check'])
    if len(signals['ground'])!=1 or not board.FindNet(signals['ground'][0]):
        raise ValueError('Select one existing ground net')
    net=signals['ground'][0]
    if frozen:
        verify(board,frozen)
    notify('audit')
    original=view(board,profile)
    baseline=drc(src)
    if original['issues'] or baseline['unconnected_items'] or baseline.get('schematic_parity'):
        raise ValueError('Resolve profile, connectivity and schematic parity before stitching')
    before=area.records(board)
    masks=contacts.stored(board)
    masks.update(contacts.windows(board,rules.get('contact_refs',[])))
    found=bad_masks(board,baseline)
    masks=found.join(masks if found.whole else {**masks,**found})
    k.ZONE_FILLER(board).Fill(board.Zones())
    old_ids,old_mask=mask_copper(board,masks)
    copper=fills(board)
    stats=ground.examine(board,signals)
    limit=cfg['limit']
    for opts in (profile,rules):
        cap=opts.get('via_limit')
        if cap is not None:
            if type(cap) is not int or cap<0:
                raise ValueError('Invalid via limit')
            limit=min(limit,max(0,cap-len(original['vias'])))
    points=[]
    if len(stats['ground_layers'])<2:
        reason='single'
    elif net in frozen.get('copper',{}):
        reason='fixed'
    elif not limit:
        reason='limit'
    else:
        points=ground.candidates(board,net,cfg,stats,masks,rules,limit)
        reason='space'
    log=dict(config=cfg,net=net,before=stats,candidates=points,rejected=[])
    source=src
    accepted=[]
    ids=set()
    expected=before

    def guard(b,added,records):
        if frozen:
            verify(b,frozen)
        current=area.records(b)
        if current!=records or current.keys()-before.keys()!=added or any(current.get(i)!=v for i,v in before.items()):
            raise ValueError('Original copper changed')
        if not same_fills(copper,fills(b)):
            raise ValueError('Zone geometry changed')
        actual,mask=mask_copper(b,masks)
        if actual!=old_ids or not same_fills(old_mask,mask):
            raise ValueError('Contact window changed')
        verify_bridges(b,net,added)
        data=view(b,profile)
        if data['issues'] or changed(original,data,'parts','pad_shapes','contours'):
            raise ValueError('Profile or footprint changed')
        if barriers.worse(original,data) or barriers.intruders(src,b):
            raise ValueError('A wide gap between nets would shrink')

    for trial in range(6):
        if not points:
            break
        scratch=out/f'base-{trial}'
        scratch.mkdir()
        b=k.LoadBoard(str(snapshot(src,scratch)))
        added=insert(b,net,cfg,points)
        records=area.records(b)
        k.ZONE_FILLER(b).Fill(b.Zones())
        near=barriers.intruders(src,b)
        if near:  # one via beside another circuit must not take the others with it
            spots=[k.ToMM(t.GetPosition()) for t in b.GetTracks() if t.m_Uuid.AsString() in near]
            fit=[p for p in points if not any(math.dist(s,p)<1e-4 for s in spots)]
            if len(fit)<len(points):
                log['rejected'].append(dict(count=len(points),error='A wide gap between nets would shrink'))
                points=fit
                reason='guard'
                continue
        dest=copy_project(src,out/f'trial-{trial}')
        k.SaveBoard(str(dest),b,True)
        try:
            if drc_key.extra(drc(dest),baseline,fingerprint,masks):
                raise ValueError('New DRC findings')
            b=k.LoadBoard(str(dest))
            guard(b,added,records)
            k.ZONE_FILLER(b).Fill(b.Zones())
            guard(b,added,records)
        except ValueError as exc:
            log['rejected'].append(dict(count=len(points),error=str(exc)))
            points=points[:len(points)//2]
            reason='guard'
            continue
        source,accepted,ids,expected=dest,points,added,records
        reason='added'
        break
    report=out/'report'
    config=out/'profile.json'
    config.write_text(json.dumps(profile))
    build_report([sys.executable,'-B',Path(__file__).with_name('assist.py'),source,report,
                  '--base',src,'--profile',config],report)
    final=report/src.name
    audit=drc(final)
    if drc_key.extra(audit,baseline,fingerprint,masks) if accepted else drc_key.new(audit,baseline,fingerprint):
        raise ValueError('New DRC findings in final board')
    b=k.LoadBoard(str(final))
    if ids:
        guard(b,ids,expected)
    k.ZONE_FILLER(b).Fill(b.Zones())
    guard(b,ids,expected)
    if rules.get('contact_refs'):
        contacts.audit(b,window_rules(board,rules),out/'contacts.json')
    log.update(added=accepted,reason=reason,after=ground.examine(b,signals))
    (out/'summary.json').write_text(json.dumps(log,indent=2,ensure_ascii=False))
    notify('stitched',reason=reason,count=len(accepted),net=net)
    return report,final
