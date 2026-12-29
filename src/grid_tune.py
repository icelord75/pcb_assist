"""Select a grid phase on the staged board, before the seed race."""
from copy import deepcopy
from io import StringIO
import math
import subprocess
import desktop_runtime
from tempfile import TemporaryDirectory
from pathlib import Path


def candidates(origin, points):
    def score(o):
        distances=[math.hypot(*(math.remainder(x-y,.05) for x,y in zip(p,o))) for p in points]
        rms=math.sqrt(sum(d*d for d in distances)/max(1,len(points)))
        return dict(origin=o,rms_um=round(rms*1000,4))
    offsets=[-.02,-.01,0,.01,.02]
    trials=[score([round(origin[0]+x,6),round(origin[1]+y,6)])
            for x in offsets for y in offsets if x or y]
    return [score(list(origin)),*sorted(trials,key=lambda p:p['rms_um'])]


def choose(tested):
    base=tested[0]
    if 'blocked' not in base:
        return base
    good=[p for p in tested if 'blocked' in p and set(p['blocked'])<=set(base['blocked'])]
    return min(good,key=lambda p:(len(p['blocked']),p['rms_um']))


def tune(board,rules,seed,reroute=False):
    """board must be a disposable in-memory copy. No files or settings are modified."""
    from board_outline import Outline
    from place import xy,k
    from project_paths import NATIVE
    layers=board.GetCopperLayerCount()
    tracks=list(board.GetTracks())
    if layers==2:
        from grid2 import bare,export,settings
        cfg=settings(deepcopy(rules))
        from board_rules import resolve
        cfg = {**cfg, **resolve(board, cfg, 2)}
        if tracks and (not reroute or any(t.IsLocked() for t in tracks)):
            return dict(changed=False,reason='copper')
        import sides
        cfg = sides.settle(board,cfg)
        bare(board,True)
        args=[str(round(cfg['width_mm']*1000)),*[str(cfg[key]) for key in
              ('gap_mm','via_mm','drill_mm','edge_mm')],'1']
        engine='grid2.cpp'
    elif layers in (4,6,8):
        from grid import export
        cfg=deepcopy(rules)
        args=[]
        engine='grid.cpp'
    else:
        return dict(changed=False,reason='layers')
    outline=Outline(board).require()
    original=cfg.get('origin',[math.floor(x*20)/20 for x in outline.bounds[:2]])
    fixed={t.GetNetname() for t in tracks} - set(cfg.get('partial',[])) if layers in (4,6,8) else set()
    roots=[t for t in tracks if t.GetClass()=='PCB_VIA' and
           t.GetNetname() in cfg.get('partial',[])] if layers in (4,6,8) else []
    anchors=[]
    for f in board.GetFootprints():
        for p in f.Pads():
            name=f.GetReference()+'.'+p.GetNumber()
            if not p.GetNetname() or p.GetNetname() in fixed or name in cfg.get('connected',[]):
                continue
            delta=cfg.get('offsets',{}).get(name,(0,0))
            anchors.append((p,[x+d for x,d in zip(xy(p),delta)]))
    phases=candidates(original,[a for _,a in anchors])
    report=dict(changed=False,original=original,selected=original,roots=len(roots),
                anchors=len(anchors),phases=phases)
    if roots or not anchors:
        report['reason']='fixed-via' if roots else 'empty'
        return report
    with TemporaryDirectory(prefix='pcb-phase-') as tmp:
        binary=Path(tmp)/'probe'
        binary=desktop_runtime.program(NATIVE/engine,binary,timeout=120,capture_output=True)
        for phase in phases[:5]:
            origin=phase['origin']
            stream=StringIO()
            try:
                if layers in (4,6,8):
                    for p,pt in anchors:
                        point=k.VECTOR2I(*(round(o*1e6)+50000*round((x-o)*20)
                                           for o,x in zip(origin,pt)))
                        if not p.HitTest(point) or not outline.poly.Contains(point):
                            raise ValueError('Anchor outside pad or board')
                export(board,dict(cfg,origin=origin),stream,pending=())
            except ValueError as exc:
                phase['error']=str(exc)
                if phase is phases[0]:
                    report['reason']='invalid-baseline'
                    return report
                continue
            result=subprocess.run([binary,'--escape',str(seed),*args],input=stream.getvalue(),
                                  text=True,capture_output=True,timeout=60,check=True)
            phase['blocked']=result.stdout.strip().splitlines()
    best=choose(phases)
    report.update(selected=best['origin'],changed=best is not phases[0],
                  reason='improved' if best is not phases[0] else 'baseline')
    return report
