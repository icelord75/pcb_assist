"""Read-only example catalogue. Each selection produces its own project."""
import json
import os
from pathlib import Path
import shutil
import tempfile

from project_paths import ROOT

NAMES = {'pro':'P13Live Pro v0.6', 'micro':'Micro 8088', 'icesio':'iCESIO',
         'trellis_core':'Trellis Core','16Ch':'16Ch Sensor Hub','thatmicpre':'THAT Mic Pre'}
START = ROOT/'tests/fixtures/demos/p13live-start/p13live-pro.kicad_pcb'
BASE = Path.home()/'tmp'/'pcb-assist-demos'


def catalog(t):
    examples = ROOT/'examples'
    entries = [
        (t('Делитель · расстановка и трассировка','Divider · placement and routing'),
         examples/'divider'/'divider.kicad_pcb'),
        (t('Делитель · дуги и вырез','Divider · arcs and cutout'),
         examples/'contours'/'divider.kicad_pcb')]
    local = ROOT/'local-demos.json'
    if local.is_file():
        paths = json.loads(local.read_text())
    else:
        paths = {}
        for key in NAMES:
            files = list((ROOT/'tests/fixtures/boards'/key).glob('**/*.kicad_pcb'))
            if len(files)==1:
                paths[key] = str(files[0])
    start = Path(paths['pro_start']) if 'pro_start' in paths else START
    if start.is_file():
        entries.append((t('P13Live · в контуре только разъёмы · локальная','P13Live · only connectors placed · local'),start))
    for key,label in NAMES.items():
        if key in paths and Path(paths[key]).is_file():
            entries.append((label+t(' · локальная',' · local'),Path(paths[key])))
    return entries


def copy_project(board):
    if board.suffix!='.kicad_pcb' or not board.is_file() or board.is_symlink():
        raise ValueError(str(board))
    BASE.mkdir(parents=True,exist_ok=True)
    dest=Path(tempfile.mkdtemp(dir=BASE,prefix=board.parent.name+'-'))
    for base,dirs,files in os.walk(board.parent):
        src=Path(base)
        dirs[:]=[d for d in dirs if not (src/d).is_symlink() and not d.startswith('.')
                 and not d.endswith('-backups') and d not in ('runs','pcb-assist-runs')]
        for name in files:
            item=src/name
            if (item.is_symlink() or not item.is_file() or '.bak-' in name or name.startswith('~')
                    or not (item.suffix in {'.kicad_pcb','.kicad_pro','.kicad_sch','.kicad_mod',
                              '.kicad_sym','.kicad_wks','.kicad_dru','.json','.pro','.sch','.lib','.net'}
                            or name in ('sym-lib-table','fp-lib-table'))):
                continue
            target=dest/item.relative_to(board.parent)
            target.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(item,target)
    return dest/board.name


def choose(window):
    from PyQt6.QtWidgets import QDialog,QDialogButtonBox,QLabel,QListWidget,QVBoxLayout,QMessageBox
    t=window.t
    dlg=QDialog(window)
    dlg.setWindowTitle(t('Демонстрационные проекты','Demo projects'))
    layout=QVBoxLayout(dlg)
    layout.addWidget(QLabel(t('Выберите плату. Откроется отдельная копия в ~/tmp.',
                              'Choose a board to open a separate copy in ~/tmp.')))
    projects=QListWidget()
    layout.addWidget(projects)
    buttons=QDialogButtonBox()
    buttons.addButton(t('Открыть копию','Open copy'),QDialogButtonBox.ButtonRole.AcceptRole)
    buttons.addButton(t('Отмена','Cancel'),QDialogButtonBox.ButtonRole.RejectRole)
    buttons.accepted.connect(dlg.accept)
    buttons.rejected.connect(dlg.reject)
    projects.itemDoubleClicked.connect(dlg.accept)
    layout.addWidget(buttons)
    dlg.resize(490,420)
    try:
        entries=catalog(t)
        projects.addItems([label for label,path in entries])
        projects.setCurrentRow(0)
        if dlg.exec():
            window.load_board(copy_project(entries[projects.currentRow()][1]))
    except (OSError,ValueError) as exc:
        QMessageBox.warning(window,'PCB Assist',str(exc))
