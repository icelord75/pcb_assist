"""Keep live writes off the destination filesystem, including seed races."""
import errno
import desktop_runtime
from pathlib import Path
import shutil
import subprocess
import tempfile
import warnings


_created = {}


def results():
    return Path.home()/'tmp'/'pcb-assist-runs'


def base():
    folder = Path.home()/'tmp'
    folder.mkdir(mode=0o700,exist_ok=True)
    return folder


def start(destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(str(destination))
    try:
        private = Path(tempfile.mkdtemp(prefix='pcb-assist-',dir=base()))
    except OSError as exc:
        if exc.errno not in (errno.EACCES,errno.EPERM,errno.EROFS):
            raise
        # Restricted launchers may expose a read-only home directory.
        private = Path(tempfile.mkdtemp(prefix='pcb-assist-',dir=None if desktop_runtime.WINDOWS else '/tmp'))
        warnings.warn(f'Cannot write ~/tmp. Working in {private}')
    work = private / destination.name
    work.mkdir()
    _created[work] = private.stat()
    return work


def publish(work, destination, *, regression=False):
    """Publish a closed tree once. Never merge with another run or follow links."""
    paused = (work/'paused.json').is_file()
    def ignore(folder, names):
        base = Path(folder)
        relative = base.relative_to(work)
        skip = set()
        if not paused:
            if regression and len(relative.parts)==1:
                skip.update({'tmp','cache'})
            if base==work:
                skip.update({'adaptive-tmp','detour-tmp'})
            if base.parent.name=='trials' and base.name.isdecimal():
                skip.update({'tmp','detour-tmp'})
            if base!=work and (base.name=='route' or base.name.startswith(('failed-','width-try-'))):  # the run itself is named after the board
                skip.update({'router','input','spokes','spokes.map','paths','paths.raw','paths.rejected'})
            if base.parent.name=='routes' and base.name.isdecimal():  # a stopped replace_run.py. A finished one has tidied up
                skip.update({'router','input','spokes','spokes.map','paths','paths.raw','paths.rejected','unsmoothed','widening'})
            skip.update({'live.paths','live.paths.heat'})
        for name in set(names)-skip:
            if (base/name).is_symlink():
                raise ValueError(f'Linked output: {base/name}')
        return skip

    if destination.exists() or destination.is_symlink():
        raise FileExistsError(str(destination))
    staging = destination.with_name('.'+destination.name+'.copying')
    shutil.copytree(work, staging, ignore=ignore)
    if paused:
        import run_state
        run_state.verify(staging)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(str(destination))
    staging.rename(destination)

    # Only recycle a private directory allocated by this process after the
    # entire result has been published, including every resumable state file.
    identity = _created.pop(work,None)
    if identity is not None:
        private = work.parent
        try:
            info = private.lstat()
            if (info.st_dev,info.st_ino)!=(identity.st_dev,identity.st_ino):
                raise ValueError('Working directory changed')
            desktop_runtime.recycle([private],timeout=30)
        except (ValueError,OSError,subprocess.SubprocessError) as exc:
            warnings.warn(f'Saved result, temporary files remain at {private}: {exc}')
