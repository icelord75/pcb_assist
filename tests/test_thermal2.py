from pathlib import Path
import subprocess


def test_cost_and_repair(tmp_path):
    exe=tmp_path/'thermal'
    subprocess.run(['g++','-std=c++17','-O1',Path(__file__).with_name('thermal2.cpp'),'-o',exe],check=True)
    subprocess.run([exe,tmp_path],check=True,timeout=10)
