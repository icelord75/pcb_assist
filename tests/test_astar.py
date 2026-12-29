import subprocess
from pathlib import Path


def test_four_way_heap_and_thresholds(tmp_path):
    exe=tmp_path/'astar'
    subprocess.run(['g++','-std=c++17','-O1',Path(__file__).with_name('astar.cpp'),'-o',exe],check=True)
    subprocess.run([exe],check=True,timeout=10)
