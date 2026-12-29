"""Regression tests for the standalone two-layer command."""
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from grid2 import export, settings, k

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT/'examples/divider/divider.kicad_pcb'


@pytest.mark.parametrize('raw', [
    {'via_mm': .2}, {'width_mm': .1015}, {'passes': 0},
    {'gap_mm': float('nan')}, {'offsets': {'D.1': [1]}}, {'power': ['GND']}, {'thermal_spokes': 0},
])
def test_invalid_rules(raw):
    with pytest.raises(ValueError):
        settings(raw)


def test_grid2_geometry(tmp_path):
    path = tmp_path/DEMO.name
    shutil.copy2(DEMO, path)
    board = k.LoadBoard(str(path))
    cfg = settings({})
    out = StringIO()
    export(board, cfg, out)
    assert cfg['origin'] == [100, 50]
    assert 'p 40 80 3 J1.1' in out.getvalue()
    for raw in [{'origin': [0]}, {'offsets': {'J1.1': [2, 0]}},
                {'offsets': {'J1.3': [0, 0]}}]:
        with pytest.raises(ValueError):
            export(board, settings(raw), StringIO())
    board.SetCopperLayerCount(4)
    with pytest.raises(ValueError, match='two copper layers'):
        export(board, cfg, StringIO())


def test_grid2_routing(tmp_path):
    if not shutil.which('g++') or not shutil.which('kicad-cli'):
        pytest.skip('Needs g++ and KiCad CLI')
    out = tmp_path/'two'
    raw = DEMO.read_bytes()
    exe = [sys.executable, '-B', ROOT/'grid2.py']
    subprocess.run([*exe, DEMO, out], check=True, timeout=120)
    assert raw == DEMO.read_bytes()
    m = json.loads((out/'report/metrics.json').read_text())
    assert m['base']['parts'] == m['active']['parts']
    drc = m['active']['drc']
    assert (drc['errors'], drc['opens'], drc['parity']) == (0, 0, 0)
    # A KiCad without its footprint libraries warns about them on any board. That says nothing about the route.
    found = json.loads((out/'report/drc.json').read_text())['violations']
    assert {v['type'] for v in found} <= {'lib_footprint_issues', 'lib_footprint_mismatch'}
    assert not m['active']['issues']
    pcb = out/DEMO.name
    board = k.LoadBoard(str(pcb))
    tracks = list(board.GetTracks())
    assert tracks
    for obj in tracks:
        if obj.GetClass() == 'PCB_VIA':
            assert obj.GetWidth(k.F_Cu) == 600000 and obj.GetDrillValue() == 300000
        else:
            assert obj.GetLayer() in (k.F_Cu, k.B_Cu) and obj.GetWidth() == 200000
    for argv, msg in [([DEMO,out], 'File exists'), ([pcb,tmp_path/'again'], '--reroute')]:
        result = subprocess.run(exe+argv, capture_output=True, text=True)
        assert result.returncode and msg in result.stderr
    locked = tmp_path/'locked.kicad_pcb'
    tracks[0].SetLocked(True)
    k.SaveBoard(str(locked), board)
    result = subprocess.run([*exe,locked,tmp_path/'locked','--reroute'], capture_output=True, text=True)
    assert result.returncode and 'Locked copper' in result.stderr
