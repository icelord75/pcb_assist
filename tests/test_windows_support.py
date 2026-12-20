from pathlib import Path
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


def test_slots(monkeypatch):
    monkeypatch.delattr(rt.os,'sched_getaffinity',raising=False)
    monkeypatch.setattr(rt.os,'cpu_count',lambda: None)
    assert rt.cpu_count()==1
