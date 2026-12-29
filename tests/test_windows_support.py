from pathlib import Path
import re
import pytest
import desktop_runtime as rt


def test_packaged_program(tmp_path,monkeypatch):
    monkeypatch.setattr(rt,'WINDOWS',True)
    monkeypatch.setattr(rt,'BIN',tmp_path)
    with pytest.raises(FileNotFoundError):
        rt.program('grid.cpp',tmp_path/'out')
    exe=tmp_path/'grid.exe'
    exe.touch()
    assert rt.program('grid.cpp',tmp_path/'out')==exe
    assert rt.renderer(tmp_path)==tmp_path/'view3d.dll'


def test_windows_builds_the_same_grid2():
    script = (Path(__file__).resolve().parents[1]/'windows/build.ps1').read_text(encoding='utf-8')
    line, = [l for l in script.splitlines() if "-eq 'grid2'" in l]
    assert re.findall(r"'(-D\w+)'",line)==rt.FLAGS['grid2']


def test_slots(monkeypatch):
    monkeypatch.delattr(rt.os,'sched_getaffinity',raising=False)
    monkeypatch.setattr(rt.os,'cpu_count',lambda: None)
    assert rt.cpu_count()==1


def test_windows_builds_every_program_of_the_app():
    script=(rt.BIN.parent/'windows/build.ps1').read_text()
    built=set(re.findall(r"'(\w+)'",re.search(r'foreach \(\$target in (.*?)\)',script).group(1)))
    used=set()
    for path in (rt.BIN.parent/'src').glob('*.py'):
        text=path.read_text(encoding='utf-8')
        if 'desktop_runtime.program(' in text:
            used|=set(re.findall(r"'(\w+)\.cpp'",text))
    assert {'grid','grid2','anneal','microstrip'}<=used and used<=built,used-built


def test_constants_that_windows_lacks():
    """MinGW has no M_PI and the like with -std=c++17, and the packages are built on Windows only."""
    import re
    root = Path(__file__).resolve().parents[1]
    for file in [*(root/'native').iterdir(),*(root/'windows').glob('*.cpp')]:
        if file.suffix in ('.h','.cpp'):
            code = re.sub(r'//.*','',file.read_text(encoding='utf-8'))
            assert not re.search(r'\bM_[A-Z]\w*',code),file.name
