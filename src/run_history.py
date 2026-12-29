"""Local desktop history. Cleanup never walks arbitrary directories."""
from datetime import datetime
import desktop_runtime
import json
from pathlib import Path
import subprocess

KEY='history/runs-v1'
COMPLETE=('done','review','no_winner','kept','refused')


def entries(settings):
    try:
        rows=json.loads(settings.value(KEY,'[]'))
        return [r for r in rows if isinstance(r,dict) and all(isinstance(r.get(k),str)
                for k in ('folder','board','state','time','seeds','report','result'))]
    except (TypeError,ValueError):
        return []


def remember(settings,root,board,state,job,result=None,report=None,*,previous=None):
    settings.sync()
    old=[r for r in entries(settings) if r['folder'] not in (str(root),str(previous))]
    seeds=(job.get('race') or {}).get('seeds',job.get('seed','') if job.get('route') else '')
    row=dict(folder=str(root),board=str(board),state=state,seeds=str(seeds),
             time=datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
             result=str(result or ''),report=str(report or ''))
    settings.setValue(KEY,json.dumps([row,*old],ensure_ascii=False))
    settings.sync()


def candidates(root,state):
    if (state not in COMPLETE or not root.is_absolute() or root.resolve()!=root
            or not root.is_dir() or (root/'paused.json').exists()):
        return {}
    def scopes():
        yield root
        trials=root/'trials'
        if not trials.is_symlink() and trials.is_dir():
            for trial in trials.iterdir():
                if trial.name.isdecimal() and not trial.is_symlink() and trial.is_dir():
                    yield trial
        for trial in root.glob('failed-*-seed-*'):
            if not trial.is_symlink() and trial.is_dir():
                # Failed attempts already contain the route files directly.
                yield trial
    items={}
    for folder in scopes():
        route=folder if folder.name.startswith('failed-') and folder!=root else folder/'route'
        tries=[p for p in route.glob('width-try-*') if p.is_dir() and not p.is_symlink()]
        for p in (folder/'live.paths',folder/'live.paths.heat',route/'router',*(
                place/name for place in (route,*tries)
                for name in ('input','spokes','spokes.map','paths','paths.raw','paths.rejected'))):
            if p.is_symlink() or not p.is_file() or p.resolve()!=p:
                continue
            st=p.stat()
            if st.st_nlink==1:
                items[str(p.relative_to(root))]=(st.st_size,st.st_dev,st.st_ino,st.st_mtime_ns)
    return items


def trash(root,state,preview):
    if not preview or candidates(root,state)!=preview:
        raise ValueError('File list changed')
    desktop_runtime.recycle([root/p for p in preview])


def show(window):
    from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QTableWidget,QTableWidgetItem,
        QAbstractItemView,QPushButton,QMessageBox,QLabel,QHeaderView,QTabWidget)
    t=window.t
    dialog=QDialog(window)
    dialog.setWindowTitle(t('История','History'))
    layout=QVBoxLayout(dialog)
    tabs=QTabWidget()
    layout.addWidget(tabs)
    table=QTableWidget(0,4)
    projects=QTableWidget(0,1)
    tabs.addTab(table,t('Запуски','Runs'))
    tabs.addTab(projects,t('Проекты','Projects'))
    table.setHorizontalHeaderLabels([t('Когда','When'),t('Плата','Board'),'Seed',t('Состояние','Status')])
    projects.setHorizontalHeaderLabels([t('Недавно открытые платы','Recently opened boards')])
    for view in (table,projects):
        view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        view.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        view.verticalHeader().hide()
        view.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        view.horizontalHeader().setStretchLastSection(True)
    rows=entries(window.settings)
    names=dict(paused=t('Пауза','Paused'),running=t('Нет итога','Unfinished'),
               stopped=t('Остановлен','Stopped'),error=t('Ошибка','Error'),
               done=t('Готово','Done'),review=t('Замечания','Review'),
               no_winner=t('Нет победителя','No winner'),
               kept=t('Осталась прежняя','Places kept'),refused=t('Отказ','Refused'))
    for i,r in enumerate(rows):
        table.insertRow(i)
        for j,value in enumerate((r['time'],Path(r['board']).name,r['seeds'],names.get(r['state'],'—'))):
            table.setItem(i,j,QTableWidgetItem(value))
    paths=window.settings.value('history/projects',[],type=list)
    for i,path in enumerate(paths):
        projects.insertRow(i)
        projects.setItem(i,0,QTableWidgetItem(str(path)))
    info=QLabel()
    info.setWordWrap(True)
    layout.addWidget(info)
    bar=QHBoxLayout()
    layout.addLayout(bar)
    def current():
        i=table.currentRow()
        return rows[i] if i>=0 and tabs.currentIndex()==0 else {}
    def board():
        if tabs.currentIndex()==1 and projects.currentRow()>=0:
            return Path(paths[projects.currentRow()])
        return Path(current().get('board',''))
    def open_board(path):
        dialog.accept()
        window.load_board(path)
    def resume():
        root=Path(current()['folder'])
        dialog.accept()
        window.resume_run(root)
    def clean():
        r=current()
        root=Path(r['folder'])
        try:
            files=candidates(root,r['state'])
            if not files:
                refresh()
                return
            prompt=QMessageBox(dialog)
            prompt.setWindowTitle(t('Временные файлы','Temporary files'))
            size=sum(s[0] for s in files.values())
            prompt.setText(t('Переместить в корзину?','Move to trash?')+f'  {len(files)} · {size/1048576:.2f} MiB')
            prompt.setInformativeText(str(root)+'\n'+'\n'.join(list(files)[:8])+('\n…' if len(files)>8 else ''))
            prompt.setDetailedText('\n'.join(files))
            prompt.setStandardButtons(QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.Cancel)
            prompt.setDefaultButton(QMessageBox.StandardButton.Cancel)
            if prompt.exec()==QMessageBox.StandardButton.Yes:
                trash(root,r['state'],files)
        except (ValueError,RuntimeError,OSError,subprocess.SubprocessError) as exc:
            QMessageBox.warning(dialog,'PCB Assist',str(exc))
        refresh()
    def summary():
        root=Path(current()['folder'])
        if (root/'replace.json').is_file():
            dialog.accept()
            window.show_outcome(root)
        else:
            window.dashboard(current())
    def button(ru,en,callback):
        b=QPushButton(t(ru,en))
        b.clicked.connect(callback)
        bar.addWidget(b)
        return b
    cont=button('Продолжить','Resume',resume)
    source=button('Исходник','Source',lambda:open_board(board()))
    result=button('Результат','Result',lambda:open_board(Path(current()['result'])))
    dashboard=button('Итоги…','Dashboard…',summary)
    report=button('Отчёт','Report',lambda:window.open_path(Path(current()['report'])/'index.html'))
    folder=button('Папка','Folder',lambda:window.open_path(Path(current()['folder'])))
    cleanup=button('Очистить…','Clean up…',clean)
    def refresh(*_):
        r=current()
        root=Path(r.get('folder',''))
        source.setEnabled(board().is_file())
        cont.setEnabled(r.get('state')=='paused' and (root/'paused.json').is_file())
        folder.setEnabled(bool(r) and root.is_dir())
        result.setEnabled(Path(r.get('result','')).is_file())
        dashboard.setEnabled(bool(r.get('report')) and (Path(r['report'])/'metrics.json').is_file()
                             or bool(r) and (root/'replace.json').is_file())
        report.setEnabled(bool(r.get('report')) and (Path(r['report'])/'index.html').is_file())
        try:
            items=candidates(root,r.get('state'))
        except (OSError,RuntimeError):
            items={}
        cleanup.setEnabled(bool(items))
        detail=f" · {sum(v[0] for v in items.values())/1048576:.2f} MiB" if items else ''
        info.setText(r.get('folder','')+detail)
    for view in (table,projects):
        view.currentCellChanged.connect(refresh)
        view.selectRow(0)
    tabs.currentChanged.connect(refresh)
    refresh()
    dialog.resize(890,490)
    dialog.exec()
    dialog.deleteLater()
