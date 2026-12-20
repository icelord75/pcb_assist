"""Run one isolated routing case. The parent provides a private project copy."""
import json
from pathlib import Path
import subprocess
import sys
import time

import pcbnew as k

SRC = Path(__file__).resolve().parents[2] / 'src'
sys.path.insert(0, str(SRC))
from freeze import capture
from reroute4 import prepare


def fixture_locks(pcb,board):
    """Apply the published controls on a disposable, checksum-verified fixture."""
    from multilayer import inspect,check_vias
    check_vias(board)
    cfg=inspect(board)
    cfg.pop('planes')
    fixed=set()
    if pcb.stem=='OpenFC':
        fixed={p.GetNetname() for p in board.FindFootprintByReference('U18').Pads()}|{'/OSD/OSD_SYNC'}
        for t in board.GetTracks():
            if t.GetNetname() in fixed:
                t.SetLocked(True)
        expected=410
    elif pcb.stem=='zest':
        pads=[p for p in board.GetPads() if p.GetNumber()=='HTAB' and p.GetNetname()=='GND']
        for t in board.GetTracks():
            if t.GetClass()=='PCB_VIA' and t.GetNetname()=='GND' and any(p.HitTest(t.GetPosition()) for p in pads):
                t.SetLocked(True)
        cfg['partial']=['GND']
        expected=32
    else:
        expected=0
    if sum(t.IsLocked() for t in board.GetTracks())!=expected:
        raise ValueError('Unexpected locked copper on fixture')
    for key in 'power digital sensitive pair partial mounts connected start'.split():
        cfg.setdefault(key,[])
    for name,data in [('grid',cfg),('critical',capture(board,sorted(fixed),require_locks=True))]:
        with pcb.with_name(name+'.json').open('x') as f:
            json.dump(data,f,indent=2)


def stage(pcb, board):
    rules = pcb.with_name('grid.json')
    if not rules.exists():
        rules.write_text(json.dumps({key: [] for key in
            'power digital sensitive pair partial mounts connected start'.split()}))
    critical = pcb.with_name('critical.json')
    if not critical.exists():
        critical.write_text(json.dumps(capture(board, [])))
    profile = pcb.with_name('profile.json')
    if not profile.exists():
        profile.write_text('{}')
    prepare(board, json.loads(rules.read_text()), json.loads(critical.read_text()), True)
    for zone in board.Zones():
        zone.UnFill()
    import shutil
    from datetime import date
    shutil.copy2(pcb, str(pcb) + date.today().strftime('.bak-%Y%m%d-stage'))
    k.SaveBoard(str(pcb), board, True)


def run(root, seed):
    pcb, = (root/'work').rglob('*.kicad_pcb')
    board = k.LoadBoard(str(pcb))
    layers = board.GetCopperLayerCount()
    if layers in (6,8):
        fixture_locks(pcb,board)
    if layers in (4,6,8):
        stage(pcb, board)
        script, extra = 'grid.py', ['--no-pour']
    elif layers == 2:
        script, extra = 'grid2.py', ['--reroute']
    else:
        raise ValueError('Expected 2/4/6/8 layers')
    start = time.monotonic()
    result = subprocess.run([sys.executable, '-B', SRC/script, pcb, root/'route',
                             '--seed', str(seed), *extra])
    (root/'engine.json').write_text(json.dumps(dict(seed=seed, layers=layers,
        seconds=round(time.monotonic()-start, 2), code=result.returncode)))
    return result.returncode


if __name__ == '__main__':
    sys.exit(run(Path(sys.argv[1]).resolve(), int(sys.argv[2])))
