from pathlib import Path
import subprocess
import sys


def test_nine_selector():
    case=Path(__file__).with_name('run.py')
    result=subprocess.run([sys.executable,'-B',case,'--help'],capture_output=True,text=True,check=True)
    assert all(n in result.stdout for n in ('openfc','zest','marble'))
