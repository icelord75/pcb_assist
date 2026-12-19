"""RU/EN front end for saved-board fabrication runs."""
from datetime import datetime
import json
import hashlib
from collections import Counter
import dfm
from pathlib import Path
import sys

from PyQt6.QtCore import QProcess, QUrl, Qt
from PyQt6.QtGui import QDesktopServices, QColor
from PyQt6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QPlainTextEdit,
                             QPushButton, QVBoxLayout, QListWidget, QListWidgetItem, QLineEdit)
import fabrication
import silkscreen


class FabricationDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        t = self.t = owner.t
        self.setWindowTitle(t('Производство','Fabrication')+' · Gerber X2 + Excellon')
        self.resize(950,740)
        layout = QVBoxLayout(self)
        self.boards = QComboBox()
        if owner.result:
            self.boards.addItem(t('Результат','Result')+' · '+owner.result.name,str(owner.result))
        self.boards.addItem(t('Исходник','Source')+' · '+owner.src.name,str(owner.src))
        layout.addWidget(self.boards)
        self.path = QLabel()
        self.path.setWordWrap(True)
        self.path.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.path)
        self.options = QComboBox()
        self.options.addItem(t('Выберите завод и технологию…','Select vendor and process…'))
        for p in fabrication.profiles():
            layers = '/'.join(map(str,p['layers']))+'L'
            self.options.addItem(' · '.join((p['region'],p['vendor'],layers,p['service'])),p)
        layout.addWidget(self.options)
        self.rules = QLabel()
        self.rules.setOpenExternalLinks(True)
        self.rules.setWordWrap(True)
        layout.addWidget(self.rules)
        silk = QHBoxLayout()
        layout.addLayout(silk)
        self.fix = QPushButton(t('Исправить шелкографию','Fix silkscreen'))
        self.fix.clicked.connect(lambda:self.start(fix=True))
        self.legend = QLabel()
        self.legend.setWordWrap(True)
        silk.addWidget(self.fix)
        silk.addWidget(self.legend,1)
        self.copy_button = QPushButton(t('Копия в KiCad','Copy in KiCad'))
        self.copy_button.clicked.connect(self.open_copy)
        silk.addWidget(self.copy_button)
        note = QLabel(t('Проверяется сохранённая плата. Двойной щелчок по XY покажет участок исходника или результата трассировки. Исправленную копию смотрите в KiCad.',
                        'Uses the saved board. Double-click XY to locate it on a source or routed board. Inspect corrected copies in KiCad.'))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.status = QPlainTextEdit()
        self.status.setReadOnly(True)
        self.status.setMaximumHeight(155)
        layout.addWidget(self.status)
        filters = QHBoxLayout()
        layout.addLayout(filters)
        self.groups = QComboBox()
        self.groups.setMinimumWidth(315)
        self.query = QLineEdit()
        self.query.setPlaceholderText(t('Поиск по цепи, детали или правилу…','Filter by net, part or rule…'))
        self.query.setClearButtonEnabled(True)
        filters.addWidget(self.groups)
        filters.addWidget(self.query,1)
        self.results = QListWidget()
        self.results.setWordWrap(True)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.setSpacing(3)
        layout.addWidget(self.results,1)
        self.groups.currentIndexChanged.connect(self.filter_rows)
        self.query.textChanged.connect(self.filter_rows)
        self.results.itemActivated.connect(self.locate)
        self.results.itemDoubleClicked.connect(self.locate)
        self.audit = QPushButton(t('Только DFM','DFM only'))
        self.html = QPushButton(t('HTML-отчёт','HTML report'))
        self.html.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.root/'dfm.html'))))
        self.audit.clicked.connect(lambda:self.start(True))
        row = QHBoxLayout()
        layout.addLayout(row)
        self.run = QPushButton(t('Проверить и собрать ZIP','Check and build ZIP'))
        self.run.setObjectName('primary')
        self.folder = QPushButton(t('Папка результата','Output folder'))
        close = QPushButton(t('Закрыть','Close'))
        for w in (self.audit,self.run,self.html,self.folder,close):
            row.addWidget(w)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.read)
        self.proc.finished.connect(self.finished_run)
        self.proc.errorOccurred.connect(self.failed)
        self.run.clicked.connect(lambda:self.start(False))
        self.folder.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.root))))
        close.clicked.connect(self.reject)
        self.options.currentIndexChanged.connect(self.refresh)
        self.boards.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        t = self.t
        self.folder.setEnabled(False)
        self.clear_results()
        self.path.setText(self.boards.currentData())
        self.status.clear()
        p = self.options.currentData()
        self.fix.setEnabled(silkscreen.supported(p or {}))
        self.legend.setText(t('Правки на копии. ZIP при успешной проверке.',
                              'Edits a copy. Builds ZIP on success.') if self.fix.isEnabled() else
                            t('Выберите профиль с нормами шелкографии.','Select a profile with legend limits.'))
        self.run.setEnabled(bool(p))
        self.audit.setEnabled(bool(p))
        self.rules.clear()
        if p:
            units = t('мм','mm')
            labels = dict(trace_mm=t('Дорожка','Track'),gap_mm=t('Зазор','Gap'),
                          via_hole_mm=t('Отверстие via','Via hole'),via_ring_mm=t('Поясок via','Via ring'),
                          via_pad_mm=t('Площадка via','Via pad'),zone_gap_mm=t('Заливка','Zone gap'),
                          drill_mm=t('Сверло','Drill'),finished_pth_mm='PTH',npth_mm='NPTH',
                          thickness_mm=t('Толщина','Thickness'),silk_height_mm=t('Текст','Text height'),
                          silk_stroke_mm=t('Штрих','Stroke'))
            values = [f'{label} {p[key]:g} {units}' for key,label in labels.items() if key in p]
            link = t('Требования завода','Vendor rules')
            if 'edge_mm' in p:
                values.append(t('Фрезеровка','Milled edge')+f' {p["edge_mm"]:g} {units}')
            self.rules.setText(' · '.join(values)+f' · <a style="color:#65dfc2" href="{p["source"]}">{link}</a>')

    def clear_results(self):
        self.copy_button.setEnabled(False)
        self.info = {}
        self.results.clear()
        self.groups.clear()
        self.query.clear()
        self.html.setEnabled(False)

    def rule_label(self,rule):
        if rule not in dfm.RULE_NAMES:
            return rule
        return self.t(*dfm.RULE_NAMES[rule].rsplit(' / ',1))

    def show_results(self,info):
        self.info = info
        self.html.setEnabled((self.root/'dfm.html').is_file())
        self.groups.blockSignals(True)
        self.groups.addItem(self.t('Все замечания','All findings'),None)
        groups = Counter((f['source'],f['rule']) for f in info['findings'])
        for (source,rule),count in groups.items():
            self.groups.addItem(f'{source} · {self.rule_label(rule)} ({count})',[source,rule])
        self.groups.blockSignals(False)
        self.filter_rows()

    def filter_rows(self):
        self.results.clear()
        group = self.groups.currentData()
        query = self.query.text().casefold()
        for i,f in enumerate(self.info.get('findings',[])):
            if group and group!=[f['source'],f['rule']]:
                continue
            pos = f['points']
            xy = ' · '.join(f'{x:g}, {y:g}' for x,y in pos)
            label = self.rule_label(f['rule'])
            text = '  ·  '.join(v for v in [f['source'],label,f['layer'],xy] if v)+'\n'+f['detail']
            if query and query not in (text+f['rule']).casefold():
                continue
            item = QListWidgetItem(('!  ' if f['level']=='errors' else '△  ')+text)
            item.setForeground(QColor('#ffb298' if f['level']=='errors' else '#ffda87'))
            item.setData(Qt.ItemDataRole.UserRole,i)
            item.setToolTip(text)
            self.results.addItem(item)

    def open_copy(self):
        path = self.info['silk']['board']
        if not QProcess.startDetached('pcbnew',[path]):
            self.status.appendPlainText(self.t('Не удалось открыть KiCad','Could not launch KiCad'))

    def locate(self,item):
        f = self.info['findings'][item.data(Qt.ItemDataRole.UserRole)]
        if not f['points'] or not self.isVisible():
            return
        if 'silk' in self.info:
            self.status.appendPlainText(self.t('Координаты относятся к исправленной плате. Откройте «Копия в KiCad».',
                                               'These coordinates refer to the corrected board. Use Copy in KiCad.'))
            return
        path = Path(self.info['source'])
        before = path==self.owner.src
        if (not before and path!=self.owner.result) or not path.is_file() or (
                hashlib.sha256(path.read_bytes()).hexdigest()!=self.info['source_sha256']):
            self.status.setPlainText(self.t('Плата изменилась. Повторите проверку.','Board changed. Run again.'))
            return
        self.accept()
        self.owner.show_board(before)
        self.owner.side.setCurrentIndex(max(0,self.owner.side.findData(f['layer'])))
        canvas = self.owner.canvas
        canvas.mark = f['points']
        canvas.focus(*canvas.mark[0])

    def busy(self, value):
        self.fix.setEnabled(not value and silkscreen.supported(self.options.currentData() or {}))
        for w in (self.audit,self.run,self.boards,self.options):
            w.setEnabled(not value)

    def start(self,only=False,fix=False):
        self.clear_results()
        src = self.boards.currentData()
        pid = self.options.currentData()['id']
        self.root = self.owner.output/(Path(src).stem+('-silk-' if fix else '-fab-')+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        self.folder.setEnabled(False)
        self.busy(True)
        self.status.setPlainText(self.t('Проверяю копию…','Checking snapshot…'))
        worker = silkscreen if fix else fabrication
        self.proc.start(sys.executable,['-B',worker.__file__,src,str(self.root),pid]+(['--dfm-only'] if only else []))

    def read(self):
        data = bytes(self.proc.readAllStandardOutput()).decode(errors='replace').strip()
        if data:
            self.status.appendPlainText(data)

    def failed(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.status.appendPlainText(self.proc.errorString())
            self.busy(False)

    def finished_run(self, code, exit_status):
        self.read()
        self.busy(False)
        self.folder.setEnabled(self.root.is_dir())
        t = self.t
        try:
            info = json.loads((self.root/'report.json').read_text())
        except (OSError, ValueError):
            self.status.appendPlainText(t('Сбой проверки. Нет отчёта.','Check failed. Report unavailable.'))
            return
        ok = code==0 and 'zip' in info and (self.root/info['zip']).is_file()
        self.show_results(info)
        if info['dfm_only'] and 'silk' not in info:
            title = t('DFM завершён','DFM finished') if info['complete'] else t('Сбой DFM','DFM failed')
        else:
            title = t('ZIP собран','ZIP built')+' · '+info['zip'] if ok else t('Экспорт заблокирован','Export blocked')
        lines = [title+' · '+t('Ошибки','Errors')+f" {len(info['errors'])} · "+
                 t('Предупреждения','Warnings')+f" {len(info['warnings'])}",str(self.root)]
        if 'silk' in info:
            s = info['silk']
            self.copy_button.setEnabled(Path(s['board']).is_file())
            lines.insert(0,' · '.join([t('Ошибки','Errors')+f" {s['before']['errors']} → {s['after']['errors']}",
                            t('Предупреждения','Warnings')+f" {s['before']['warnings']} → {s['after']['warnings']}"]))
            lines.insert(1,' · '.join([t('Надписи','Labels')+f" {s['labels']}",t('Сдвинуто','Moved')+f" {s['moved']}",
                            t('Линии и дуги','Lines and arcs')+f" {s['graphics']}",
                            t('Пропущено','Skipped')+f" {len(s['skipped'])}",t('Библиотеки','Libraries')+f" {len(s['library_warnings'])}"]))
        if 'holes' in info:
            lines.append(' · '.join(f"{k} {v}" for k,v in info['holes'].items())+
                         t(' · пазов ',' · slots ')+str(info['slots']))
        if info.get('missing'):
            lines.append(t('Нет норм · ','Missing limits · ')+', '.join(self.rule_label(v) for v in info['missing']))
        lines.extend(info.get('assumptions',[]))
        if not info['complete']:
            lines.extend(info['errors'][-1:])
        self.status.setPlainText('\n'.join(lines))

    def reject(self):
        if self.proc.state()==QProcess.ProcessState.NotRunning:
            super().reject()
