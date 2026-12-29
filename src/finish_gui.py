"""Desktop front end. KiCad runs only in the child process."""
from datetime import datetime
import desktop_runtime
import json
import os
from pathlib import Path
import signal
import sys

from PyQt6.QtCore import QProcess, Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel,
    QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget)


STEPS = {
    'ground': ('Термомостики и сшивка GND','GND thermals and stitching'),
    'silk': ('Исправить графику и высоту надписей на шелкографии','Adjust silkscreen artwork and text height'),
    'smooth': ('Выпрямить дорожки','Straighten tracks'),
    'library': ('Восстановить недоступные посадочные места с платы','Recover unavailable footprints from board'),
}
LABELS = dict(STEPS, text=('Высота надписей','Text height'), baseline=('Вход','Input'),thermals=('Термомостики','Thermals'),
              bridges=('Пробная сшивка','Stitch trial'), stitches=('Переходы GND','GND vias'),
              preview=('Предпросмотр','Preview'),cutouts=('Вырезы GND','GND cutouts'),
              rejected=('отклонено','rejected'),accepted=('принято','accepted'),
              reviewed=('рассмотрено','reviewed'),skip=('пропущено','skipped'),
              probe=('проба','trial'),ok=('проверено','checked'))


class CutDialog(QDialog):
    def __init__(self,parent,cuts,root,t):
        super().__init__(parent)
        self.setWindowTitle(t('Вырезы в заливке GND','GND pour cutouts'))
        self.resize(610,630)
        layout=QVBoxLayout(self)
        note=QLabel(t('Красная рамка — убрать заливку внутри неё. Зелёный — GND. Площадки показаны условно. Проверьте обратный путь тока. Плата не фрезеруется.',
                      'Red square removes fill inside it. Green shows GND. Pads are schematic. Check the return path. No board milling.'))
        note.setWordWrap(True)
        layout.addWidget(note)
        area=QScrollArea()
        area.setWidgetResizable(True)
        inner=QWidget()
        rows=QVBoxLayout(inner)
        area.setWidget(inner)
        layout.addWidget(area)
        self.choices={}
        for c in cuts:
            size=2*c['r']
            check=QCheckBox(f"{c['ref']} · {c['layer']} · X {c['x']:.3f} Y {c['y']:.3f} · {size:.3f} × {size:.3f} mm")
            rows.addWidget(check)
            self.choices[c['id']]=check
            image=QPixmap(str(root/c['image']))
            check.setEnabled(not image.isNull())
            label=QLabel()
            label.setPixmap(image)
            rows.addWidget(label,alignment=Qt.AlignmentFlag.AlignCenter)
        bar=QHBoxLayout()
        layout.addLayout(bar)
        skip=QPushButton(t('Пропустить все','Skip all'))
        skip.setDefault(True)
        skip.clicked.connect(self.reject)
        bar.addWidget(skip)
        apply=QPushButton(t('Применить отмеченные на копии','Apply checked to copy'))
        apply.setAutoDefault(False)
        apply.setEnabled(False)
        for check in self.choices.values():
            check.toggled.connect(lambda:apply.setEnabled(bool(self.selected())))
        apply.clicked.connect(self.accept)
        bar.addWidget(apply)

    def selected(self):
        return [key for key,c in self.choices.items() if c.isEnabled() and c.isChecked()]


def settings(w,result):
    values={}
    for key in ('grid','profile','critical'):
        path=w.files.get(key)
        if w.rule_set and key in w.rule_set:
            values[key]=w.rule_set[key]
        elif path:
            values[key]=json.loads(Path(path).read_text())
    if result:
        for key,file in [('grid','grid2.json' if w.layers==2 else 'grid.json'),
                         ('profile','profile.json'),('critical','protected.json')]:
            path=(w.report if w.replaced else w.root)/file
            if path.is_file():
                data=json.loads(path.read_text())
                if key!='critical' or data.get('copper'):
                    values[key]=data
    elif w.base.get('sha256'):
        values['sha256']=w.base['sha256']
    return values


class FinishDialog(QDialog):
    def __init__(self,w,result=False,parent=None):
        super().__init__(parent or w)
        t=self.t=w.t
        self.w=w
        self.setWindowTitle(t('Автодоводка · отдельная копия','Auto-finish · separate copy'))
        self.resize(720,530)
        layout=QVBoxLayout(self)
        self.source=QComboBox()
        self.source.addItem(t('Открытая плата','Opened board')+' · '+str(w.src),False)
        if w.result:
            self.source.addItem(t('Результат','Result')+' · '+str(w.result),True)
            self.source.setCurrentIndex(int(result))
        layout.addWidget(self.source)
        self.steps={}
        for key,names in STEPS.items():
            check=QCheckBox(t(*names))
            check.setChecked(True)
            layout.addWidget(check)
            self.steps[key]=check
        note=QLabel(t('Вырезы GND требуют подтверждения. Локальные копии посадочных мест не подтверждают совпадение с библиотекой автора. Используется сохранённая плата.',
                      'GND cutouts require approval. Board-derived footprints do not verify the upstream library. Uses the saved board.'))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.log=QPlainTextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(self.log)
        bar=QHBoxLayout()
        layout.addLayout(bar)
        self.go=QPushButton(t('Запустить','Start'))
        self.go.clicked.connect(self.start)
        self.stop=QPushButton(t('Остановить','Stop'))
        self.stop.clicked.connect(self.cancel)
        self.report=QPushButton(t('Отчёт','Report'))
        self.report.clicked.connect(lambda:w.open_path(self.root/'index.html'))
        self.folder=QPushButton(t('Результат','Result folder'))
        self.folder.clicked.connect(lambda:w.open_path(self.root/'result'))
        for btn in (self.go,self.stop,self.report,self.folder):
            bar.addWidget(btn)
            btn.setEnabled(btn==self.go)
        self.proc=QProcess(self)
        desktop_runtime.session(self.proc)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.receive)
        self.proc.finished.connect(self.finished_run)
        self.proc.errorOccurred.connect(self.error)

    def start(self):
        result=self.source.currentData()
        src=self.w.result if result else self.w.src
        self.root=self.w.output/(src.stem+datetime.now().strftime('-finish-%Y%m%d-%H%M%S-%f'))
        self.log.clear()
        self.report.setEnabled(False)
        self.folder.setEnabled(False)
        try:
            opts=settings(self.w,result)
            opts['steps']=[key for key,c in self.steps.items() if c.isChecked()]
            self.root.mkdir(parents=True)
            self.root=self.root/'finish'
            config=self.root.parent/'options.json'
            config.write_text(json.dumps(opts))
        except (ValueError,OSError) as exc:
            self.log.appendPlainText(str(exc))
            return
        self.log.appendPlainText(str(self.root))
        self.running(True)
        self.done=False
        self.proc.start(sys.executable,['-B','-u',str(Path(__file__).with_name('finish.py')),
            str(src),str(self.root),'--options',str(config),'--interactive'])

    def running(self,active):
        for widget in (self.source,self.go,*self.steps.values()):
            widget.setEnabled(not active)
        self.stop.setEnabled(active)

    def error(self,code):
        self.log.appendPlainText(self.proc.errorString())
        if code==QProcess.ProcessError.FailedToStart:
            self.running(False)

    def receive(self):
        while self.proc.canReadLine():
            line=bytes(self.proc.readLine()).decode(errors='replace').strip()
            if not line.startswith('@finish '):
                self.log.appendPlainText(line)
                continue
            msg=json.loads(line[8:])
            if msg['event']=='preview':
                dialog=CutDialog(self,msg['cuts'],self.root,self.t)
                ids=dialog.selected() if dialog.exec() else []
                self.proc.write((json.dumps(ids)+'\n').encode())
                dialog.deleteLater()
                continue
            if msg['event']=='done':
                self.done=True
                title=self.t('Готово','Finished')
            else:
                title=self.t(*LABELS[msg['stage'].split('-')[0]])+' · '+self.t(*LABELS[msg['status']])
            m=msg.get('metrics')
            if m:
                title+=f" · DRC {m['errors']} · ⚠ {m['warnings']} · "+self.t('обрывы','opens')+f" {m['opens']} · "+self.t('зигзаги','teeth')+f" {m['teeth']} · via {m['vias']}"
                title+=' · '+self.t('схема','parity')+' '+('—' if m['parity'] is None else str(m['parity']))
            self.log.appendPlainText(title+' '+', '.join(msg.get('reasons',[])))

    def finished_run(self,code,*_):
        self.receive()
        self.running(False)
        good=code==0 and self.done
        self.report.setEnabled(good)
        self.folder.setEnabled(good)
        if not good:
            self.log.appendPlainText(self.t('Нет проверенного результата','No verified result'))

    def cancel(self):
        pid=self.proc.processId()
        if pid:
            try:
                desktop_runtime.stop(pid)
            except ProcessLookupError:
                pass

    def reject(self):
        if self.proc.state()!=QProcess.ProcessState.NotRunning:
            self.cancel()
            return
        super().reject()
