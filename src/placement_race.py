"""Placement preferences and independent scoring. No change to copper rules."""
from collections import Counter, defaultdict
import math
import re

import numpy as np

from place import box, through, xy
from refine import tree

MODES=('compact','grid','balanced')


def bus(net):
    match=re.fullmatch(r'((?:.*/)?[A-Za-z_]+)(?:\d+|\[\d+\])',net)
    return match.group(1) if match else None


def family(fp):
    lib=str(fp.GetFPID().GetLibItemName()).upper()
    if re.search(r'(^|_)DIP[-_0-9]',lib) and 'SWITCH' not in lib and through(fp) and fp.GetPadCount()>=6:
        return 'DIP'
    return (re.sub(r'\d+$','',fp.GetReference()),lib,fp.IsFlipped())


def pitch(parts):
    """A half pitch lets alternating DIP banks share a common lattice."""
    parts=list(parts)
    if not any(through(f) for f in parts):
        return .25
    if sum(family(f)=='DIP' for f in parts)>1:
        return 1.27
    # Two-terminal 0.1 inch multiples only on a wholly imperial set.
    for f in parts:
        pads=list(f.Pads())
        if not through(f) or len(pads)!=2:
            return .5
        ratio=math.dist(*map(xy,pads))/2.54
        if abs(ratio-round(ratio))>.002:
            return .5
    return 2.54


class Preferences:
    def __init__(self,fps,pending,mode):
        self.grid=mode=='grid'
        self.groups=defaultdict(list)
        self.families={r:family(f) for r,f in fps.items()}
        prefixes=defaultdict(set)
        for fp in fps.values():
            for p in fp.Pads():
                net=p.GetNetname()
                if bus(net):
                    prefixes[bus(net)].add(net)
        self.buses={n for names in prefixes.values() if len(names)>=3 for n in names}
        self.nodes=defaultdict(set)
        for r in pending:
            for p in fps[r].Pads():
                if p.GetNetname():
                    self.nodes[p.GetNetname()].add(r)

    def register(self,ref,fp):
        self.groups[self.families[ref]].append((box(fp),fp.GetOrientationDegrees()%360))

    def weight(self,net,degree):
        # Prefer small shared functional nets and numbered bus members over planes.
        if net in self.buses:
            return 2.0
        return 1.4 if degree<=4 and len(self.nodes[net])>1 else 1.

    def reward(self,ref,angle,rect,X,Y,cols,rows,gap):
        group=self.families[ref]
        peers=self.groups[group]
        dip=group=='DIP'
        scale=(10 if dip else 4.5) if self.grid else (4 if dip else 1.35)
        if not peers and not dip:
            return 0
        # Project the alignment costs onto each axis before indexing the free cells.
        axes=[]
        for axis,grid in enumerate((X,Y)):
            lo,hi=rect[axis],rect[axis+2]
            score=np.zeros_like(grid)
            spacing=np.zeros_like(grid)
            for sides,rotation in peers:
                if (angle-rotation)%180:
                    continue
                a,b=sides[axis],sides[axis+2]
                delta=np.minimum(abs(grid+lo-a),abs(grid+hi-b))
                delta=np.minimum(delta,abs(grid+(lo+hi-a-b)/2))
                score+=np.maximum(0,1-delta/.35)
                sep=np.maximum(grid+lo-b,a-grid-hi)
                spacing=np.maximum(spacing,np.maximum(0,1-abs(sep-gap)/1.1))
            axes.append((np.minimum(score,2),spacing))
        ax,sx=axes[0]
        ay,sy=axes[1]
        reward=ax[cols]*(1+.8*sy[rows])+ay[rows]*(1+.8*sx[cols])
        default=0 if dip or not peers else Counter(a for _,a in peers).most_common(1)[0][0]
        if angle!=default:
            reward-= (6 if dip else .8) if angle%180!=default%180 else (4 if dip else .3)
        return scale*reward


def metrics(board,refs):
    """Row membership uses matching axis and centre within 0.05 mm."""
    groups=defaultdict(list)
    nets=defaultdict(list)
    for f in board.GetFootprints():
        for p in f.Pads():
            if p.GetNetname():
                nets[p.GetNetname()].append(tuple(xy(p)))
        if f.GetReference() in refs:
            x,y,r,b=box(f)
            groups[family(f)].append(((x+r)/2,(y+b)/2,f.GetOrientationDegrees()%360))
    total=aligned=oriented=0
    for parts in groups.values():
        if len(parts)<2:
            continue
        total+=len(parts)
        oriented+=max(Counter(p[2] for p in parts).values())
        for i,(x,y,a) in enumerate(parts):
            aligned+=any(j!=i and (a-b)%180==0 and min(abs(x-u),abs(y-v))<=.050001
                         for j,(u,v,b) in enumerate(parts))
    return dict(mm=round(sum(tree(v) for v in nets.values()),2),aligned=aligned,
                comparable=total,oriented=oriented,
                order=round((70*aligned+30*oriented)/total,1) if total else 0)


def winner(entries):
    valid=[a for a in entries if not a.get('error') and a.get('blocked')==[]]
    if not valid:
        return None
    shortest=max(.001,min(a['mm'] for a in valid))
    return min(valid,key=lambda a:(a['mm']/shortest-.002*a['order'],
                                  a['mode']!='balanced',a['mode']))['mode']


def compare(src,grid,*,tht=True,step=None,gap=.65,modes=MODES,probe=True):
    """Every candidate starts from the same snapshot, including project settings."""
    from contextlib import redirect_stdout
    from pathlib import Path
    from tempfile import TemporaryDirectory
    import sys
    import subprocess
    from assist import snapshot
    from auto_profile import propose
    from escape_check import make_probe
    from grid_rules import escape_rules
    from place import optimize,k
    entries=[]
    with TemporaryDirectory(prefix='placement-race-') as folder, redirect_stdout(sys.stderr):
        path=snapshot(Path(src).resolve(),Path(folder))
        for mode in modes:
            entry=dict(mode=mode)
            entries.append(entry)
            try:
                board=k.LoadBoard(str(path))
                if not board:
                    raise ValueError('KiCad board')
                profile=propose(board,step,gap,tht,mode)
                optimize(board,profile)
                rows=[]
                boxes={}
                for ref in profile['place']:
                    fp=board.FindFootprintByReference(ref)
                    rows.append([ref,'THT' if through(fp) else 'SMD',profile['place'][ref]['side'],
                                 *xy(fp),fp.GetOrientationDegrees()%360])
                    boxes[ref]=box(fp)
                entry.update(metrics(board,profile['place']),profile=profile,rows=rows,boxes=boxes)
                if probe:
                    rules=escape_rules(grid,board.GetCopperLayerCount())
                    lines=make_probe(board,{'escape':rules},folder)().splitlines()
                    entry['blocked']=sorted({line.split()[0] for line in lines if line.strip()})
            except (ValueError,KeyError,RuntimeError,OSError,subprocess.SubprocessError) as exc:
                entry['error']=str(exc)
    return dict(entries=entries,winner=winner(entries))
