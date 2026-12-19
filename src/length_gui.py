"""Pick a group and run guarded length matching outside the Qt process."""
from datetime import datetime
import json
import os
from pathlib import Path
import signal
import sys

from PyQt6.QtCore import QProcess, Qt
from PyQt6.QtWidgets import (QCheckBox,QComboBox,QDialog,QDoubleSpinBox,QHBoxLayout,
    QLabel,QLineEdit,QPushButton,QTreeWidget,QTreeWidgetItem,QVBoxLayout)
from finish_gui import settings


class LengthDialog(QDialog):
    def __init__(self,w):
        super().__init__(w)
        self.w=w
        t=self.t=w.t
        self.setWindowTitle(t('Выравнивание длин','Length matching'))
        self.resize(820,630)
        layout=QVBoxLayout(self)
        self.source=QComboBox()
        self.source.addItem(t('Открытая плата','Opened board')+' · '+str(w.src),False)
        if w.result:
            self.source.addItem(t('Результат','Result')+' · '+str(w.result),True)
            self.source.setCurrentIndex(1)
        layout.addWidget(self.source)
        self.search=QLineEdit()
        self.search.setPlaceholderText(t('Фильтр цепей · выбор сохраняется','Filter nets · selection retained'))
        layout.addWidget(self.search)
        self.table=QTreeWidget()
        self.table.setRootIsDecorated(False)
        self.table.setHeaderLabels([t('Цепь','Net'),t('До, мм','Before, mm'),t('Переходы','Vias'),
                                    t('После, мм','After, mm'),t('Ограничение','Restriction')])
        self.table.setColumnWidth(0,222)
        self.table.setColumnWidth(4,195)
        layout.addWidget(self.table)
        row=QHBoxLayout()
        layout.addLayout(row)
        self.auto=QCheckBox(t('По самой длинной','Match longest'))
        self.auto.setChecked(True)
        row.addWidget(self.auto)
        def spin(label,value,low,high):
            row.addWidget(QLabel(label))
            s=QDoubleSpinBox()
            s.setDecimals(4)
            s.setRange(low,high)
            s.setSingleStep(.05)
            s.setValue(value)
            row.addWidget(s)
            return s
        self.target=spin(t('Цель','Target'),0,0,100000)
        self.tol=spin('±',.05,.001,10)
        self.gap=spin(t('Зазор','Gap'),.2,.01,10)
        row.addWidget(QLabel(t('мм','mm')))
        note=QLabel(t('Удлинение простых цепей на копии. Измеряем по центру дорожек без высоты переходов. '
                      'Задержки и взаимное влияние сигналов проверяйте отдельно.',
                      'Extends simple paths on a copy. Centerline lengths exclude via height. '
                      'Check signal delay and coupling separately.'))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.status=QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status)
        actions=QHBoxLayout()
        layout.addLayout(actions)
        self.go=QPushButton(t('Выровнять на копии','Match on copy'))
        self.go.setObjectName('primary')
        self.stop=QPushButton(t('Стоп','Stop'))
        self.report=QPushButton(t('Отчёт','Report'))
        self.folder=QPushButton(t('Папка результата','Result folder'))
        for btn in (self.go,self.stop,self.report,self.folder):
            actions.addWidget(btn)
        self.proc=QProcess(self)
        self.proc.setUnixProcessParameters(QProcess.UnixProcessFlag.CreateNewSession)
        self.proc.finished.connect(self.finished_run)
        self.proc.errorOccurred.connect(self.error)
        self.go.clicked.connect(lambda:self.start(False))
        self.stop.clicked.connect(self.cancel)
        self.report.clicked.connect(lambda:w.open_path(self.root/'index.html'))
        self.folder.clicked.connect(lambda:w.open_path(self.root/'result'))
        self.source.currentIndexChanged.connect(lambda:self.start(True))
        self.search.textChanged.connect(self.filter_rows)
        self.table.itemChanged.connect(self.refresh)
        self.auto.toggled.connect(self.refresh)
        for s in (self.target,self.tol,self.gap):
            s.valueChanged.connect(self.refresh)
        self.start(True)

    def filter_rows(self):
        for n,item in self.items.items():
            item.setHidden(self.search.text().casefold() not in n.casefold())

    def selected(self):
        return [n for n,item in self.items.items() if item.checkState(0)==Qt.CheckState.Checked]

    def refresh(self):
        if self.stop.isEnabled():
            return
        names=self.selected()
        longest=max((self.rows[n]['mm'] for n in names),default=0)
        auto=self.auto.isChecked()
        self.target.setEnabled(not auto)
        if auto:
            self.target.blockSignals(True)
            self.target.setValue(longest)
            self.target.blockSignals(False)
        target=longest if auto else self.target.value()
        self.report.setEnabled(False)
        self.folder.setEnabled(False)
        self.table.blockSignals(True)
        for item in self.items.values():
            item.setText(3,'')
        self.table.blockSignals(False)
        valid=len(names)>int(auto) and target>=longest
        self.go.setEnabled(valid)
        hint=self.t('Выбрано','Selected')+f' · {len(names)}'
        if target<longest:
            hint+=self.t(' · Увеличьте цель',' · Increase target')
        elif not valid:
            hint+=self.t(' · Выберите две цепи или задайте цель вручную',' · Select two nets or set a manual target')
        self.status.setText(hint)

    def running(self,active):
        self.stop.setEnabled(active)
        for control in (self.source,self.table,self.auto,self.target,self.gap,self.tol):
            control.setEnabled(not active)
        self.go.setEnabled(False)
        self.report.setEnabled(False)
        self.folder.setEnabled(False)
        if not active:
            self.refresh()

    def start(self,scan):
        self.scan=scan
        self.cancelled=False
        t=self.t
        source=self.source.currentData()
        path=self.w.result if source else self.w.src
        args=['-B',str(Path(__file__).with_name('length_match.py')),str(path)]
        if scan:
            self.items={}
            self.rows={}
            self.table.clear()
            try:
                self.opts=settings(self.w,source)
            except (OSError,ValueError) as exc:
                self.running(False)
                self.status.setText(str(exc))
                return
        else:
            self.root=self.w.output/(path.stem+datetime.now().strftime('-length-%Y%m%d-%H%M%S-%f'))
            args.append(str(self.root))
            self.opts.update(names=self.selected(),tol=self.tol.value(),gap=self.gap.value(),
                             target=None if self.auto.isChecked() else self.target.value(),lang=self.w.lang)
        self.running(True)
        self.status.setText(t('Чтение платы…','Reading board…') if scan else
                            t('Подбор меандра и проверка KiCad…','Tuning and checking with KiCad…'))
        self.proc.start(sys.executable,args)
        self.proc.write(json.dumps(self.opts).encode()+b'\n')
        self.proc.closeWriteChannel()

    def error(self,kind):
        if kind==QProcess.ProcessError.FailedToStart:
            self.running(False)
            self.status.setText(self.proc.errorString())

    def finished_run(self,code,status):
        self.running(False)
        out=bytes(self.proc.readAllStandardOutput()).decode(errors='replace')
        err=bytes(self.proc.readAllStandardError()).decode(errors='replace')
        t=self.t
        if self.cancelled:
            self.status.setText(t('Остановлено','Stopped'))
            return
        try:
            if code or status!=QProcess.ExitStatus.NormalExit:
                raise ValueError(err.strip().splitlines()[-1] if err.strip() else 'Worker failed')
            data=json.loads([s[8:] for s in out.splitlines() if s.startswith('@length ')][-1])
        except (ValueError,IndexError) as exc:
            self.status.setText(t('Нет результата · ','No result · ')+str(exc))
            return
        if self.scan:
            self.opts.setdefault('sha256',data['sha256'])
            self.rows=data['rows']
            labels={'locked':t('Закреплена','Locked'),'protected':t('Защищена','Protected'),
                    'topology':t('Нет простого пути','No simple path'),'':''}
            self.table.blockSignals(True)
            for name,r in sorted(self.rows.items(),key=lambda x:(bool(x[1]['reason']),x[0])):
                item=QTreeWidgetItem([name,f"{r['mm']:.5f}",str(r['vias']),'',labels[r['reason']]])
                self.table.addTopLevelItem(item)
                if not r['reason']:
                    item.setCheckState(0,Qt.CheckState.Unchecked)
                else:
                    item.setDisabled(True)
                self.items[name]=item
            self.table.blockSignals(False)
            self.filter_rows()
            self.refresh()
        else:
            self.table.blockSignals(True)
            for name,value in data['after'].items():
                self.items[name].setText(3,f'{value:.5f}')
            self.table.blockSignals(False)
            r=data['final']
            self.status.setText(t('Готово на копии','Saved on copy')+f" · DRC {r['errors']} · "+
                                t('обрывы','opens')+f" {r['opens']} · "+t('по схеме','parity')+
                                ' '+str(r['parity'] if r['parity'] is not None else '—'))
            self.report.setEnabled(True)
            self.folder.setEnabled(True)

    def cancel(self):
        self.cancelled=True
        pid=self.proc.processId()
        if pid:
            try:
                os.killpg(pid,signal.SIGTERM)
            except ProcessLookupError:
                pass

    def reject(self):
        if self.proc.state()==QProcess.ProcessState.NotRunning:
            super().reject()
