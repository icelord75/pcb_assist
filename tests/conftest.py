"""Make the source tree visible to pytest and its Python subprocesses."""
import os
from pathlib import Path
import sys

src = str(Path(__file__).resolve().parents[1] / "src")
sys.path.insert(0, src)
os.environ["PYTHONPATH"] = os.pathsep.join(filter(None, (src, os.getenv("PYTHONPATH"))))
