"""Seed race setup and live comparison, with no KiCad imports."""
import os
import desktop_runtime
from PyQt6.QtCore import QTimer,Qt
from live_race import Previews, ranking
from PyQt6.QtWidgets import (QAbstractItemView, QDialog, QFormLayout, QVBoxLayout, QHBoxLayout,
    QSpinBox, QPushButton, QComboBox, QLineEdit, QLabel, QTableWidget, QTableWidgetItem,
    QHeaderView, QMessageBox)
from PyQt6.QtGui import QColor
from seed_race import GOALS, parse_seeds

GOAL_NAMES=[('Баланс','Balanced'),('Меньше переходных','Fewest vias'),
            ('Короче дорожки','Shortest length'),('Меньше изгибов','Fewest bends')]


class Setup(QDialog):
    def __init__(self,app):
        super().__init__(app)
        t=app.t
        self.setWindowTitle(t('Соревнование seed','Seed race'))
        self.resize(525,290)
        layout=QVBoxLayout(self)
        form=QFormLayout()
        layout.addLayout(form)
        cfg=app.race or {}
        first=app.seed.value()
        default=list(dict.fromkeys([first,7,42,61]))[:3]
        self.seeds=QLineEdit(cfg.get('seeds',', '.join(map(str,default))))
        form.addRow(t('Список seed','Seed list'),self.seeds)
        self.workers=QSpinBox()
        self.workers.setRange(0,min(64,desktop_runtime.cpu_count()))
        self.workers.setSpecialValueText(t('Авто · до 4','Auto · up to 4'))
        self.workers.setValue(cfg.get('workers',0))
        form.addRow(t('Параллельные процессы','Parallel workers'),self.workers)
        self.goal=QComboBox()
        for key,names in zip(GOALS,GOAL_NAMES):
            self.goal.addItem(t(*names),key)
        self.goal.setCurrentIndex(GOALS.index(cfg.get('goal','balanced')))
        form.addRow(t('Цель','Goal'),self.goal)
        note=QLabel(t('От 2 до 64 разных seed. Число процессов ограничено доступной памятью и CPU. '
                      'Баланс учитывает длину, число переходных и изгибов с равным весом. '
                      'Для выбора победителя нужна схема.',
                      'Use 2 to 64 distinct seeds. Memory and CPU availability cap parallelism. '
                      'Balanced gives equal weight to length, vias and bends. A schematic is required to pick a winner.'))
        note.setWordWrap(True)
        layout.addWidget(note)
        actions=QHBoxLayout()
        layout.addLayout(actions)
        self.options=None
        for title,fn in [(t('Один seed','Single seed'),self.accept),
                         (t('Отмена','Cancel'),self.reject),(t('Соревнование','Enable race'),self.apply)]:
            b=QPushButton(title)
            actions.addWidget(b)
            b.clicked.connect(fn)
        b.setObjectName('primary')
        b.setDefault(True)

    def apply(self):
        try:
            seeds=parse_seeds(self.seeds.text())
        except (ValueError,OverflowError) as exc:
            QMessageBox.warning(self,self.windowTitle(),str(exc))
            return
        self.options=dict(seeds=', '.join(map(str,seeds)),workers=self.workers.value(),
                          goal=self.goal.currentData())
        self.accept()


class Standings(QDialog):
    def __init__(self,app):
        super().__init__(app)
        self.app=app
        self.resize(1240,520)
        layout=QVBoxLayout(self)
        self.heading=QLabel()
        self.heading.setObjectName('head')
        layout.addWidget(self.heading)
        self.table=QTableWidget()
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().hide()
        self.table.setStyleSheet("""
            QTableWidget {gridline-color:#263848;selection-background-color:#20545a}
            QHeaderView::section {padding:6px;background:#152433;color:#a5bdce;border:0}
        """)
        layout.addWidget(self.table)
        self.note=QLabel()
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.rows=[]
        self.previews=Previews()
        self.table.cellDoubleClicked.connect(self.open_trial)
        self.table.cellClicked.connect(self.watch)
        self.timer=QTimer(self)
        self.timer.setInterval(600)
        self.timer.timeout.connect(self.frames)

    def showEvent(self,event):
        super().showEvent(event)
        self.timer.start()
        self.frames()

    def hideEvent(self,event):
        self.timer.stop()
        super().hideEvent(event)

    def clear_frames(self):
        self.previews=Previews()
        for i in range(self.table.rowCount()):
            self.table.removeCellWidget(i,0)
            self.table.setRowHeight(i,32)
            for column in (6,7):
                cell=self.table.item(i,column)
                if cell and cell.text().startswith('≈'):
                    cell.setText('—')
        self.table.setColumnHidden(0,True)

    def frames(self):
        if not self.app.standings or not self.app.live_view.isChecked():
            return
        from gui import paths_frame
        self.table.setColumnHidden(0,False)
        self.previews.poll(self.app,paths_frame)
        for i,r in enumerate(self.rows):
            cached=self.previews.cache.get(r['seed'])
            label=self.table.cellWidget(i,0)
            if not label:
                label=QLabel('…')
                label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                label.setFixedSize(194,114)
                self.table.setCellWidget(i,0,label)
            if cached:
                label.setPixmap(cached[2])
                if r['state']=='routing':
                    self.table.item(i,6).setText('≈ '+str(cached[3]))
                    self.table.item(i,7).setText('≈ '+f'{cached[4]:.2f}'.replace('.',self.app.t(',','.')))
            else:
                label.setText('…' if r['state'] in ('queued','routing') else '—')
            selected=self.app.attempt==str(r['seed']) and r['state']=='routing'
            label.setStyleSheet('border:2px solid #65dfc2' if selected else 'border:none')
            self.table.setRowHeight(i,118)

    def watch(self,row,column):
        r=self.rows[row]
        if r['state']=='routing' and self.app.live_view.isChecked():
            self.app.watch_seed=r['seed']
            self.app.show_board(False)
            self.app.tick()
            self.frames()

    def open_trial(self,row,column):
        r=self.rows[row]
        folder=self.app.root/'trials'/str(r['seed'])
        if folder.is_dir():
            self.app.open_path(folder)

    def refresh(self,data):
        t=self.app.t
        self.setWindowTitle(t('Результаты по seed','Seed results'))
        won=data['winner']
        goal=t(*GOAL_NAMES[GOALS.index(data['goal'])])
        status={'paused':t('Пауза','Paused'),'queued':t('Очередь','Queued'),'routing':t('Трассировка','Routing'),
                'detour':t('Автообход','Auto detour'),'audit':t('Проверка','Audit'),'optimizing':t('Оптимизация','Optimizing'),
                'ok':t('Прошёл','Passed'),'review':t('Замечания','Review'),
                'failed':t('Ошибка','Failed'),'stopped':t('Остановлено','Stopped')}
        reasons={'errors':'DRC','opens':t('обрывы','opens'),'parity':t('схема','parity'),
                 'no_schematic':t('нет схемы','no schematic'),'issues':t('профиль','profile'),
                 'via_limit':t('лимит переходных','via limit')}
        msg=goal+'   ·   '+t('Процессы','Workers')+f" {data['workers']}"
        if won is not None:
            msg+='   ·   '+t('Победитель','Winner')+f'   ★ {won}'
        elif any(r['state']=='stopped' for r in data['rows']):
            msg+='   ·   '+t('Остановлено','Stopped')
        elif data.get('finished'):
            msg+='   ·   '+t('Нет подходящих результатов','No eligible results')
        if data.get('via_limit') is not None:
            msg+=t('   ·   Лимит переходных ','   ·   Via limit ')+str(data['via_limit'])
        self.heading.setText(msg)
        self.rows=ranking(data['rows'],won,data['goal'])
        heads=[t('Плата','Board'),'№','Seed',t('Состояние','Status'),t('Проход','Pass'),t('Конфликты','Conflicts'),
               t('Переходные','Vias'),t('Длина, мм','Length, mm'),t('Изгибы','Bends'),
               t('Обрывы','Opens'),'DRC ⚠ / ×',t('Схема','Parity'),t('Причина','Reason')]
        self.table.setColumnCount(len(heads))
        self.table.setHorizontalHeaderLabels(heads)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0,198)
        self.table.setRowCount(len(data['rows']))
        self.table.clearSelection()
        for i,r in enumerate(self.rows):
            if r['seed']==self.app.watch_seed and r['state']=='routing':
                self.table.selectRow(i)
            top=r['seed']==won
            reason=r.get('error') or ', '.join(reasons[k] for k in r.get('reasons',[]))
            if r.get('detour'):
                note=(t('Обход принят','Detour accepted') if r['detour'].startswith('try-')
                      else t('Обход не нужен','No detour needed'))
                reason=' · '.join(filter(None,[reason,note,t('Окон ','Windows ')+str(r['windows'])]))
            if r.get('gaps'):
                reason=' · '.join(filter(None,[reason,t('Широкий зазор уменьшился','A wide gap has shrunk')]))
            if (r['state']=='failed' and r.get('step')==data['limit'] and r.get('conflicts',0)>0):
                reason=t('Лимит проходов','Pass limit reached')
            cells=[('★ ' if top else '')+str(r['seed']),status[r['state']],
                   f"{r['step']}/{data['limit']}" if 'step' in r else '—',
                   r.get('conflicts'),r.get('vias'),
                   f"{r['length']:.2f}".replace('.',t(',','.')) if 'length' in r else None,r.get('bends'),r.get('opens'),
                   f"{r['warnings']} / {r['errors']}" if 'errors' in r else None,r.get('parity'),reason]
            rank=i+1 if r['state']=='ok' or (r['state']=='routing' and 'conflicts' in r) else '—'
            for col,val in enumerate([rank]+cells,1):
                item=QTableWidgetItem(str(val) if val is not None else '—')
                if top or r.get('error') or r.get('reasons'):
                    item.setForeground(QColor('#65dfc2' if top else '#ffba7b'))
                item.setToolTip(str(reason or val or '')+'\n'+'\n'.join(map(str,r.get('issues',[]))))
                self.table.setItem(i,col,item)
        self.note.setText(t('Клик по активной строке показывает плату. Двойной клик открывает папку. До проверки порядок по конфликтам предварительный. DRC ⚠ / ×',
                            'Click a running seed to preview it. Double-click for its folder. Conflict ranking is provisional until checks finish. DRC ⚠ / ×'))
        self.table.setColumnHidden(0,not self.app.live_view.isChecked())
        if self.isVisible():
            self.frames()
