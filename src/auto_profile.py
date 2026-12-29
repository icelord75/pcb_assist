"""Propose an ordered placement profile for parked SMDs and optional THT parts on a bare board."""
import argparse
from collections import Counter, defaultdict
import json
import math
import sys
from pathlib import Path

import numpy as np
from placement_race import MODES, Preferences, pitch
from board_outline import Outline, protected
from references import display_refs
from place import through, box, envelope, validate_part, k, position, xy


class NoSpace(ValueError):
    """No legal placement for a part in this packing attempt."""


def propose(board, step=None, gap=.65, tht=False, mode="compact"):
    """Read a loaded working copy, restoring parked footprints on exit."""
    if mode not in MODES:
        raise ValueError('Unknown placement mode')
    if not (.1 <= gap <= 5):
        raise ValueError('Check placement pitch and spacing')
    if len(board.GetTracks()) or any(z.GetIsRuleArea() for z in board.Zones()):
        raise ValueError('Requires an unrouted project without rule areas')
    outline = Outline(board).require()
    x0,y0,x1,y1 = outline.bounds
    pinned = protected(board, {}, outline)
    fps = dict(display_refs(board))
    pending = set(fps)-pinned
    # A placed repeat is only an obstacle. A profile cannot address a parked one.
    shared = sorted(ref for ref in pending if ref!=fps[ref].GetReference())
    if shared:
        raise ValueError('Repeated references, place these parts by hand: '+', '.join(shared))
    for ref in sorted(pending):
        fp = fps[ref]
        if ref.startswith(("J", "SW", "USB")):
            raise ValueError(f"Position ports and switches first: {ref}")
        if tht:
            validate_part(fp, True)
            continue
        if not list(fp.Pads()) or any(p.GetDrillSize().x for p in fp.Pads()):
            raise ValueError(f'Place through-hole and mechanical parts first: {ref}')
    for ref in pinned:
        if not outline.preplaced(fps[ref]):
            raise ValueError(f'Locked outside board: {ref}')
    if not pending:
        raise ValueError('No parked parts' if tht else 'No parked SMDs')
    # The wizard enables THT support, but a pure SMD run must match the CLI.
    tht=tht and any(through(fps[r]) for r in pending)
    if step is None:
        step=.5 if mode=='compact' else pitch(fps[r] for r in pending)
        if mode=='balanced':
            step=max(.25,step/2)
    if not .1<=step<=2.54 or (x1-x0)*(y1-y0)/step**2 > 1000000:
        raise ValueError('Check placement pitch and field size')
    original = {r:(fps[r].GetPosition(),fps[r].GetOrientation()) for r in pending}
    ink = [box(o) for o in board.GetDrawings()
           if isinstance(o,k.PCB_TEXT) and o.GetLayer() in (k.F_SilkS,k.B_SilkS)] if tht else []

    def attempt(blocks):
        try:
            profile = _generate(fps, pending.copy(), outline, step, gap, tht, blocks, mode)
            if not ink:
                return profile, 0
            from refine import tree
            nets = defaultdict(list)
            for fp in fps.values():
                for pad in fp.Pads():
                    if pad.GetNetname():
                        nets[pad.GetNetname()].append(tuple(xy(pad)))
            return profile, sum(tree(points) for points in nets.values())
        finally:
            for ref,(pt,angle) in original.items():
                fps[ref].SetOrientation(angle)
                fps[ref].SetPosition(pt)

    try:
        cfg, length = attempt(ink)
    except NoSpace:
        if not ink:
            raise
        cfg, _ = attempt([])
        cfg['review_silkscreen'] = True
    else:
        if ink:
            # Prefer legible board text unless avoiding it adds over 5% to
            # the estimated tree length. Both tries retain every hard obstacle.
            try:
                compact, shorter = attempt([])
            except NoSpace:
                pass
            else:
                if length > 1.05 * shorter:
                    cfg = dict(compact, review_silkscreen=True)
    if mode!="compact":
        cfg["placement_mode"]=mode
    if tht:
        cfg['allow_tht'] = True
    return cfg


def _generate(fps, pending, outline, step, gap, tht, blocks, mode):
    prefs=Preferences(fps,pending,mode) if mode!='compact' else None
    bounds = envelope if tht else box
    # A pair must be unambiguous when reloaded by the standard placer.
    pins = {}
    degree = Counter()
    for ref, fp in fps.items():
        counts = Counter(p.GetNumber() for p in fp.Pads())
        pins[ref] = {p.GetNumber():p for p in fp.Pads()
                     if ref==fp.GetReference() and p.GetNetname() and p.GetNumber() and counts[p.GetNumber()]==1}
        degree.update(p.GetNetname() for p in fp.Pads() if p.GetNetname())
    anchors = defaultdict(list)
    obstacles = list(blocks)

    def register(ref):
        obstacles.append(bounds(fps[ref]))
        if prefs:
            prefs.register(ref,fps[ref])
        for n,p in sorted(pins[ref].items()):
            anchors[p.GetNetname()].append((ref,n,*xy(p)))

    for ref in sorted(set(fps)-pending):
        register(ref)
    l,t,r,b = outline.bounds
    X = np.arange(math.ceil(l/step), math.floor(r/step)+1)*step
    Y = np.arange(math.ceil(t/step), math.floor(b/step)+1)*step
    rules = {}
    # Large drilled packages are hard to fit after small parts fragment the free area.
    area = {}
    for ref in pending:
        a,c,d,e = bounds(fps[ref])
        area[ref] = round((d-a)*(e-c),3) if tht else 0
    while pending:
        candidates = []
        for ref in sorted(pending):
            links = [(n,p.GetNetname()) for n,p in pins[ref].items() if anchors.get(p.GetNetname())]
            if links:
                score = sum(1/degree[net] for _,net in links)
                count = len(pins[ref])
                candidates.append((-count if count>=8 else 0,-area[ref],-count,-score,ref,links))
        if not candidates:
            raise ValueError('No placed net anchor for '+', '.join(sorted(pending)))
        *_,ref,links = min(candidates)
        fp = fps[ref]
        best = None
        for angle in range(0,360,90):
            position(fp,0,0,angle)
            a,c,d,e = bounds(fp)
            # Reserve a fan-out channel around high pin count parts.
            margin = max(gap,1.4) if len(pins[ref]) >= 8 else gap
            free = np.outer((Y+c>=t+margin)&(Y+e<=b-margin),
                            (X+a>=l+margin)&(X+d<=r-margin))
            for u,v,w,h in obstacles:
                ix = np.searchsorted(X,[u-d-margin,w-a+margin])
                iy = np.searchsorted(Y,[v-e-margin,h-c+margin])
                free[iy[0]:iy[1],ix[0]:ix[1]] = False
            rows,cols = np.nonzero(free)
            xs,ys = X[cols],Y[rows]
            cost = np.hypot(xs-(l+r)/2,ys-(t+b)/2)*(.8 if not rules else .025)
            for n,net in links:
                dx,dy = xy(pins[ref][n])
                # Limit large plane fan-outs. Prefer active devices over chains of bypass caps.
                dist = np.full(xs.shape,np.inf)
                for target,num,tx,ty in anchors[net][:12]:
                    penalty = 2 if len(pins[target]) <= 2 else 0
                    np.minimum(dist, np.hypot(xs+dx-tx,ys+dy-ty)+penalty, out=dist)
                if prefs and ref.startswith('C') and net.upper() not in ('GND','/GND','0'):
                    # Potential bypass capacitor: keep a supply pin nearby even on a busy rail.
                    targets=[(tx,ty) for target,num,tx,ty in anchors[net] if len(pins[target])>=8]
                    if targets:
                        nearest=np.full(xs.shape,np.inf)
                        for tx,ty in targets:
                            np.minimum(nearest,np.hypot(xs+dx-tx,ys+dy-ty),out=nearest)
                        cost += nearest*(.25 if prefs.grid else .7)
                cost += dist/degree[net]*(prefs.weight(net,degree[net]) if prefs else 1.)
            if prefs:
                cost -= prefs.reward(ref,angle,(a,c,d,e),X,Y,cols,rows,margin)
                if prefs.grid and prefs.families[ref]=='DIP':
                    # Pack horizontal DIP banks from the top so the first
                    # large device cannot split the available span in two.
                    cost += 6*(ys+c-t) + 1.5*(xs+a-l) + (1500 if angle else 0)
            while cost.size:
                i = cost.argmin()
                if not np.isfinite(cost[i]) or best and cost[i]>=best[0]:
                    break
                x,y = float(xs[i]),float(ys[i])
                rect = [x+a,y+c,x+d,y+e]
                if outline.fits(rect,margin):
                    best = (cost[i],x,y,angle,rect)
                    break
                cost[i] = np.inf
        if not best:
            raise NoSpace('No free area for '+ref)
        _,x,y,angle,rect = best
        position(fp,x,y,angle)
        options = [(degree[net],math.dist(xy(pins[ref][n]),(tx,ty)),n,target,num)
                   for n,net in links for target,num,tx,ty in anchors[net]]
        _,distance,n,target,num = min(options)
        rules[ref] = dict(pair=[n,target,num], side='B' if fp.IsFlipped() else 'F',
                          area=[v+pad for v,pad in zip(rect,(-.01,-.01,.01,.01))],
                          angles=[angle],max_mm=round(distance+.02,4))
        register(ref)
        pending.remove(ref)
    return dict(step=step,gap=gap,place=rules)


def main():
    from tht_text import LANGUAGES, diagnostic, tr
    base=argparse.ArgumentParser(add_help=False)
    base.add_argument('--lang',type=str.upper,choices=LANGUAGES,default='EN')
    lang=base.parse_known_args()[0].lang
    parser=argparse.ArgumentParser(parents=[base],description=tr(lang,'title'))
    parser.add_argument('board',type=Path,help=tr(lang,'board'))
    parser.add_argument('output',type=Path,help=tr(lang,'output'))
    parser.add_argument('--step',type=float,help=tr(lang,'step'))
    parser.add_argument('--gap',type=float,default=.65,help=tr(lang,'gap'))
    parser.add_argument('--tht',action='store_true',help=tr(lang,'tht'))
    parser.add_argument('--mode',choices=(*MODES,'race'),default='compact',help=tr(lang,'mode'))
    parser.add_argument('--rules',type=Path,help=tr(lang,'rules'))
    args=parser.parse_args()
    try:
        if args.mode=='race':
            from placement_race import compare
            rules=json.loads(args.rules.read_text(encoding='utf-8')) if args.rules else {}
            result=compare(args.board,rules,tht=args.tht,step=args.step,gap=args.gap)
            args.output.mkdir()
            for entry in result['entries']:
                if 'profile' in entry:
                    path=args.output/('placement-'+entry['mode']+'.json')
                    path.write_text(json.dumps(entry['profile'],indent=2),encoding='utf-8')
            (args.output/'comparison.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
            print(tr(lang,'best'),result['winner'] or '—')
            if not result['winner']:
                raise SystemExit(2)
            return
        if args.rules:
            parser.error('--rules requires --mode race')
        board=k.LoadBoard(str(args.board.resolve()))
        if not board:
            raise ValueError(str(args.board))
        cfg=propose(board,args.step,args.gap,args.tht,args.mode)
        if cfg.get('review_silkscreen'):
            print(tr(lang,'ink'),file=sys.stderr)
        with args.output.open('x',encoding='utf-8') as stream:
            json.dump(cfg,stream,indent=2)
    except (OSError,ValueError,RuntimeError) as exc:
        parser.error(diagnostic(lang,str(exc)))


if __name__=='__main__':
    main()
