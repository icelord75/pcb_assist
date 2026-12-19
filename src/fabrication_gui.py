"""RU/EN front end for saved-board fabrication runs."""
from datetime import datetime
import json
from pathlib import Path
import sys

from PyQt6.QtCore import QProcess, QUrl, Qt
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QPlainTextEdit,
                             QPushButton, QVBoxLayout)
import fabrication


class FabricationDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        t = self.t = owner.t
        self.setWindowTitle(t('Производство','Fabrication')+' · Gerber X2 + Excellon')
        self.resize(730,540)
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
        note = QLabel(t('Проверяем сохранённую плату. Сверьте стек, медь, окна маски, пазы и условия заказа с заводом. Полная проверка DFM не выполняется.',
                        'Uses the saved board. Confirm stackup, copper, mask openings, slots and order options with the vendor. Partial DFM only.'))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.status = QPlainTextEdit()
        self.status.setReadOnly(True)
        layout.addWidget(self.status)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.run = QPushButton(t('Проверить и собрать ZIP','Check and build ZIP'))
        self.run.setObjectName('primary')
        self.folder = QPushButton(t('Папка результата','Output folder'))
        close = QPushButton(t('Закрыть','Close'))
        for w in (self.run,self.folder,close):
            row.addWidget(w)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.read)
        self.proc.finished.connect(self.finished_run)
        self.proc.errorOccurred.connect(self.failed)
        self.run.clicked.connect(self.start)
        self.folder.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.root))))
        close.clicked.connect(self.reject)
        self.options.currentIndexChanged.connect(self.refresh)
        self.boards.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        t = self.t
        self.folder.setEnabled(False)
        self.path.setText(self.boards.currentData())
        self.status.clear()
        p = self.options.currentData()
        self.run.setEnabled(bool(p))
        self.rules.clear()
        if p:
            units = t('мм','mm')
            labels = dict(trace_mm=t('Дорожка','Track'),gap_mm=t('Зазор','Gap'),
                          via_hole_mm=t('Отверстие via','Via hole'),via_ring_mm=t('Поясок via','Via ring'),
                          via_pad_mm=t('Площадка via','Via pad'),zone_gap_mm=t('Заливка','Zone gap'),
                          drill_mm=t('Сверло','Drill'),finished_pth_mm='PTH',npth_mm='NPTH',
                          thickness_mm=t('Толщина','Thickness'))
            values = [f'{label} {p[key]:g} {units}' for key,label in labels.items() if key in p]
            link = t('Требования завода','Vendor rules')
            self.rules.setText(' · '.join(values)+f' · <a href="{p["source"]}">{link}</a>')

    def busy(self, value):
        for w in (self.run,self.boards,self.options):
            w.setEnabled(not value)

    def start(self):
        src = self.boards.currentData()
        pid = self.options.currentData()['id']
        self.root = self.owner.output/(Path(src).stem+'-fab-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        self.folder.setEnabled(False)
        self.busy(True)
        self.status.setPlainText(self.t('Проверяю копию…','Checking snapshot…'))
        self.proc.start(sys.executable,['-B',fabrication.__file__,src,str(self.root),pid])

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
        lines = [t('ZIP собран','ZIP built')+' · '+info['zip'] if ok else
                 t('Экспорт заблокирован','Export blocked'),str(self.root)]
        if 'holes' in info:
            lines += [f'{key} · {v}' for key,v in info['holes'].items()]
            lines.append(t('Пазы','Slots')+f" · {info['slots']}")
        for k,label in [('errors',t('Ошибки','Errors')),('warnings',t('Предупреждения','Warnings'))]:
            lines.append(f"{label} · {len(info[k])}")
            lines.extend(info[k][:20])
        lines.append('report.json · drc.json')
        self.status.setPlainText('\n'.join(lines))

    def reject(self):
        if self.proc.state()==QProcess.ProcessState.NotRunning:
            super().reject()
