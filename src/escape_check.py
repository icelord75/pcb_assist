"""Opt-in 2/4/6/8-layer placement feasibility check using the actual router."""
from project_paths import NATIVE
from functools import wraps
from io import StringIO
from pathlib import Path
import subprocess
import desktop_runtime
from tempfile import TemporaryDirectory


def make_probe(board,cfg,tmp):
    """Reuse the engine binary in a private directory across equal-layer variants."""
    layers = board.GetCopperLayerCount()
    if layers == 2:
        from grid2 import settings, export
        rules = settings(cfg['escape'])
        from board_rules import resolve
        import sides
        rules = sides.settle(board, {**rules, **resolve(board, rules, 2)})
        engine='grid2.cpp'
        args=[str(round(rules['width_mm']*1000)),
              *[str(rules[key]) for key in ('gap_mm','via_mm','drill_mm','edge_mm')],'1']
    elif layers in (4,6,8):
        from grid import export
        raw=cfg['escape']
        keys={'power','digital','sensitive','pair','partial','mounts','connected','start'}
        from board_rules import FOUR
        extra={'signal_layers'} if layers>4 else set()
        if not isinstance(raw,dict) or raw.keys()-keys-{'origin'}-FOUR.keys()-extra:
            raise ValueError('Expected multilayer grid.json settings')
        rules={key:[] for key in keys}
        rules.update(raw)
        for key in keys:
            if not isinstance(rules[key],list) or any(not isinstance(x,str) or not x for x in rules[key]):
                raise ValueError(f'{key}: expected an array of names')
        if rules['partial'] or len(board.GetTracks()):
            raise ValueError('escape requires an unrouted board without partial roots')
        engine='grid.cpp'
        args=[]
    else:
        raise ValueError('escape requires 2/4/6/8 copper layers')
    if cfg.get('no_vias'):
        raise ValueError('escape does not support no_vias keepouts')
    exe = Path(tmp)/engine.removesuffix('.cpp')
    if not exe.exists():
        exe=desktop_runtime.program(NATIVE/engine,exe)
    def probe(pending=()):
        data = StringIO()
        export(board, rules, data, pending=pending)
        result = subprocess.run([exe,'--escape','7',*args],
                                 input=data.getvalue(),text=True,capture_output=True,timeout=120)
        if result.returncode:
            raise ValueError('Escape check failed: '+result.stderr)
        return result.stdout.strip()
    return probe


def checked(func):
    @wraps(func)
    def run(board, cfg):
        if 'escape' not in cfg:
            return func(board, cfg)
        with TemporaryDirectory(prefix='pcb-escape-') as tmp:
            probe=make_probe(board,cfg,tmp)
            answer = func(board, cfg, probe)
            blocked = probe()
            if blocked:
                raise ValueError('Unreachable nets after placement: '+blocked)
            return answer
    return run
