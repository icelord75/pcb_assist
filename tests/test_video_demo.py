from pathlib import Path
import json
import os
import subprocess
import sys
import pytest

GUIDE = Path(__file__).resolve().parents[1]/'video-guide'


def test_invalid_script(tmp_path):
    script = tmp_path/'bad.json'
    for step in (['board.open', '/tmp/example'], ['wizard.run', 1], ['wizard.colors', 'yes']):
        script.write_text(json.dumps(dict(format=1, example='contours', steps=[step])))
        result = subprocess.run([sys.executable, '-B', GUIDE/'demo.py', '--replay', script],
                                text=True, capture_output=True, timeout=10)
        assert result.returncode and 'Invalid step' in result.stderr


def test_demo_roundtrip(tmp_path):
    pytest.importorskip('pcbnew')
    pytest.importorskip('PyQt6')
    args = []
    for lang in ('RU','EN','DE','ZH'):
        out = tmp_path/lang
        subprocess.run([sys.executable, '-B', GUIDE/'demo.py', '--out', out, '--lang', lang,
                        '--headless', '--delay', '0', *args], check=True, timeout=180,
                       env=dict(os.environ, HOME=str(tmp_path)))
        summary = json.loads((out/'summary.json').read_text())
        assert summary['unchanged'] and (out/summary['report']).is_file()
        assert all(summary['drc'][k]==0 for k in ('errors','opens','parity'))
        assert summary['task']=='place'
        args = ['--replay', out/'actions.json']
