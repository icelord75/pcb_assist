from pathlib import Path
import subprocess


def test_alternative_layers(tmp_path):
    exe = tmp_path / 'alternatives'
    src = Path(__file__).with_name('cuda6.cpp')
    subprocess.run(['g++','-DGRID2_MULTI','-O2','-std=c++17',src,'-o',exe],check=True)
    subprocess.run([exe],check=True,timeout=30)
