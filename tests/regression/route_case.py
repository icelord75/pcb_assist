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
    if layers == 4:
        stage(pcb, board)
        script, extra = 'grid.py', ['--no-pour']
    elif layers == 2:
        script, extra = 'grid2.py', ['--reroute']
    else:
        raise ValueError('Expected 2 or 4 layers')
    start = time.monotonic()
    result = subprocess.run([sys.executable, '-B', SRC/script, pcb, root/'route',
                             '--seed', str(seed), *extra])
    (root/'engine.json').write_text(json.dumps(dict(seed=seed, layers=layers,
        seconds=round(time.monotonic()-start, 2), code=result.returncode)))
    return result.returncode


if __name__ == '__main__':
    sys.exit(run(Path(sys.argv[1]).resolve(), int(sys.argv[2])))
