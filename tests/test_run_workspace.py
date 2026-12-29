from pathlib import Path
import pytest
import run_state
import run_workspace as workspace


@pytest.fixture(autouse=True)
def private_home(monkeypatch,tmp_path):
    monkeypatch.setenv('HOME',str(tmp_path))
    calls=[]
    monkeypatch.setattr(workspace.subprocess,'run',lambda args,**kw:calls.append(args))
    return calls


def test_private_work_and_exclusive_output(tmp_path,private_home):
    destination=tmp_path/'outputs'/'one'
    work=workspace.start(destination)
    assert work.parent.parent==tmp_path/'tmp' and work.parent.stat().st_mode & 0o077==0
    assert not destination.exists()
    (work/'run.log').write_text('finished')
    (work/'live.paths').write_text('frame')
    workspace.publish(work,destination)
    assert (destination/'run.log').read_text()=='finished'
    assert not (destination/'live.paths').exists()
    assert private_home==[['gio','trash','--',str(work.parent)]]
    with pytest.raises(FileExistsError):
        workspace.publish(work,destination)


def test_checkpoint_export(tmp_path):
    dest=tmp_path/'paused'
    work=workspace.start(dest)
    run_state.publish(work/'job.json',{'place':False})
    (work/'source').mkdir()
    (work/'route').mkdir()
    (work/'route'/'input').write_text('needed')
    with pytest.raises(SystemExit):
        run_state.suspend(work,None,0,7)
    workspace.publish(work,dest)
    run_state.verify(dest)
    assert (dest/'route'/'input').read_text()=='needed'


def test_refuse_links_and_keep_work(tmp_path,private_home):
    dest=tmp_path/'failed'
    work=workspace.start(dest)
    (work/'board').write_text('data')
    (work/'external').symlink_to(tmp_path)
    with pytest.raises(ValueError):
        workspace.publish(work,dest)
    assert not dest.exists() and (work/'board').read_text()=='data'
    assert not private_home


def test_read_only_home(monkeypatch,tmp_path):
    import errno
    def unavailable():
        raise OSError(errno.EROFS,'Read-only home')
    monkeypatch.setattr(workspace,'base',unavailable)
    def scratch(prefix,dir):
        assert dir=='/tmp'
        folder=tmp_path/'scratch'
        folder.mkdir()
        return str(folder)
    monkeypatch.setattr(workspace.tempfile,'mkdtemp',scratch)
    with pytest.warns(UserWarning,match='Cannot write'):
        assert workspace.start(tmp_path/'test')==tmp_path/'scratch'/'test'


def test_a_run_named_after_a_board_called_failed(tmp_path):
    work = tmp_path/'failed-spi-20261228'
    for name in ('input', 'route', 'route/input'):
        (work/name).mkdir(parents=True)
        (work/name/'b.kicad_pcb').write_text('board')
    workspace.publish(work, tmp_path/'out')
    assert sorted(path.relative_to(tmp_path/'out').as_posix() for path in (tmp_path/'out').rglob('*')) == ['input', 'input/b.kicad_pcb', 'route', 'route/b.kicad_pcb']
