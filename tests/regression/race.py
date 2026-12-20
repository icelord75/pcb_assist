"""Run the actual GUI worker with two seeds on one isolated fixture."""
import argparse
from datetime import date
import json
from pathlib import Path
import shutil
import subprocess
import sys

from run import ALL, verify
from route_case import SRC, fixture_locks, k


def run(source, name, root):
    verify(source, [name])
    root.mkdir(parents=True)
    shutil.copytree(source/name, root/'original')
    pcb, = (root/'original').rglob('*.kicad_pcb')
    if not pcb.with_suffix('.kicad_sch').is_file():
        raise ValueError('A KiCad schematic is required')
    board = k.LoadBoard(str(pcb))
    layers = board.GetCopperLayerCount()
    if layers in (6, 8):
        fixture_locks(pcb, board)
        shutil.copy2(pcb, str(pcb)+date.today().strftime('.bak-%Y%m%d-locks'))
        k.SaveBoard(str(pcb), board, True)
    files = {}
    for key in ('grid', 'profile', 'critical', 'routing'):
        path = pcb.with_name('grid2.json' if key=='grid' and layers==2 else key+'.json')
        files[key] = str(path) if path.is_file() else ''
    seed = ALL[name]
    spec = dict(board=str(pcb), layers=layers, place=False, rotate=False, escape=False,
                seed=seed, route=True, reroute=True, optimize=True, live=False,
                race=dict(seeds=f'{seed}, {49-seed}', goal='balanced', workers=2), **files)
    (root/'job.json').write_text(json.dumps(spec, indent=2))
    return subprocess.call([sys.executable, '-B', '-u', SRC/'gui_worker.py', 'run', root])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('fixtures', type=Path)
    parser.add_argument('name', choices=ALL)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    sys.exit(run(args.fixtures.resolve(), args.name, args.output.resolve()))
