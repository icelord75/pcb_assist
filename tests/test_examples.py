"""The bundled examples pass the worker with the settings the window picks for them."""
import json
import subprocess
import sys
from pathlib import Path

import pytest
import pcbnew as k
from assist import view

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('name',['divider','contours'])
def test_place_and_route(tmp_path, name):
    src = ROOT/'examples'/name
    board = src/'divider.kicad_pcb'
    original = board.read_bytes()
    job = dict(board=str(board),profile=str(src/'profile.json'),grid=str(src/'grid2.json'),critical='',
               seed=0,layers=2,place=True,rotate=True,route=True,escape=False,reroute=False,adaptive=False)
    (tmp_path/'job.json').write_text(json.dumps(job))
    done = subprocess.run([sys.executable,'-B',ROOT/'src/gui_worker.py','run',tmp_path],
                          capture_output=True,text=True,timeout=240)
    assert done.returncode==0,done.stderr
    for report in ('placement','route/report'):
        data = json.loads((tmp_path/report/'metrics.json').read_text())['active']
        assert not data['issues'],report
    assert not any(data['drc'][key] for key in ('errors','opens','parity'))
    assert board.read_bytes()==original


def test_divider_is_routed_without_placement():
    """README and MCP route this board as it is, so its parts stay on the board and obey the profile."""
    src = ROOT/'examples/divider'
    data = view(k.LoadBoard(str(src/'divider.kicad_pcb')),json.loads((src/'profile.json').read_text()))
    assert data['preplaced']==sorted(data['parts'])
    assert not data['issues']
