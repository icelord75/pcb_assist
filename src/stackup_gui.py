"""Saved board stackup and symmetric differential microstrip dialog."""
from datetime import datetime
from pathlib import Path
import hashlib
import json
import sys

from PyQt6.QtCore import QProcess, Qt, QUrl, QRectF
from PyQt6.QtGui import QColor, QPainter, QDesktopServices
from PyQt6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
                             QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget)
import stackup


class Section(QWidget):
    rows = ()

    def paintEvent(self,event):
        if not self.rows:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        sizes = [max(r['um'],1)**.35 for r in self.rows]
        y = 0
        for r,size in zip(self.rows,sizes):
            h = 19+(self.height()-19*len(sizes))*size/sum(sizes)
            name = r['name']
            color = '#68d7ac' if name.endswith('Mask') else '#ffb463' if name.endswith('Cu') else '#89badb'
            rect = QRectF(0,y,self.width(),h-2)
            p.fillRect(rect,QColor(color))
            p.setPen(QColor('#0e2331'))
            p.drawText(rect,Qt.AlignmentFlag.AlignCenter,f"{name}   {r['um']:g} µm")
            y += h


def spin(value,lo,hi,step=5,decimals=3):
    field = QDoubleSpinBox()
    field.setDecimals(decimals)
    field.setRange(lo,hi)
    field.setSingleStep(step)
    field.setValue(value)
    field.setKeyboardTracking(False)
    return field


def note(text=''):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setWordWrap(True)
    return w


class StackDialog(QDialog):
    def __init__(self,owner):
        super().__init__(owner)
        t = self.t = owner.t
        self.owner = owner
        self.setWindowTitle(t('Стек и импеданс','Stackup & impedance'))
        self.setStyleSheet("QDoubleSpinBox {background:#1d3041;color:#dce6ee;border:1px solid #304658;border-radius:5px;padding:4px}")
        self.resize(970,680)
        layout = QVBoxLayout(self)
        self.content = QWidget()
        layout.addWidget(self.content)
        panel = QVBoxLayout(self.content)
        panel.setContentsMargins(0,0,0,0)
        top = QHBoxLayout()
        panel.addLayout(top)
        self.boards = QComboBox()
        if owner.result:
            self.boards.addItem(t('Результат','Result')+' · '+owner.result.name,str(owner.result))
        self.boards.addItem(t('Исходник','Source')+' · '+owner.src.name,str(owner.src))
        top.addWidget(self.boards,1)
        self.pick = QPushButton(t('Импорт стека…','Import stackup…'))
        self.reset = QPushButton(t('Сбросить','Reset'))
        top.addWidget(self.pick)
        top.addWidget(self.reset)
        self.origin = note()
        panel.addWidget(self.origin)
        self.editor = QWidget()
        panel.addWidget(self.editor,1)
        body = QHBoxLayout(self.editor)
        body.setContentsMargins(0,0,0,0)
        left = QVBoxLayout()
        body.addLayout(left,5)
        self.table = QGridLayout()
        left.addLayout(self.table)
        self.summary = note()
        left.addWidget(self.summary)
        left.addStretch()
        mid = QVBoxLayout()
        body.addLayout(mid,3)
        self.section = Section()
        self.section.setMinimumSize(155,260)
        mid.addWidget(self.section,1)
        mid.addWidget(note(t('Сечение · не в масштабе','Section · not to scale')))
        right = QVBoxLayout()
        body.addLayout(right,4)
        right.addWidget(QLabel(t('Дифференциальная пара','Differential pair')))
        form = QFormLayout()
        right.addLayout(form)
        self.side = QComboBox()
        self.side.addItems(['F.Cu','B.Cu'])
        form.addRow(t('Сигнал','Signal'),self.side)
        self.reference = QLabel()
        form.addRow(t('Опора','Reference'),self.reference)
        self.width = spin(150,10,3000)
        self.gap = spin(175,10,3000)
        self.target = spin(90,1,500,1,2)
        self.domain = spin(1100,500,10000,100,0)
        for label,field in [(t('Ширина','Width')+' · µm',self.width),
                            (t('Зазор','Gap')+' · µm',self.gap),
                            (t('Цель','Target')+' · Ω',self.target),
                            (t('Область ≥','Domain ≥')+' µm',self.domain)]:
            form.addRow(label,field)
            field.valueChanged.connect(self.changed)
        self.mode = QComboBox()
        self.mode.addItems([t('Расчёт','Calculate'),t('Подбор ширины','Find width'),t('Подбор зазора','Find gap')])
        right.addWidget(self.mode)
        self.run = QPushButton(t('Рассчитать','Calculate'))
        self.run.setObjectName('primary')
        right.addWidget(self.run)
        self.answer = note()
        self.answer.setStyleSheet('color:#65dfc2;font-size:16px;font-weight:bold')
        right.addWidget(self.answer)
        self.apply = QPushButton(t('Взять размеры в расчёт','Use suggested values'))
        right.addWidget(self.apply)
        right.addStretch()
        panel.addWidget(note(t('* Принятый Dk. Модель предполагает сплошную опору под парой. Проверьте её и материалы. Подбор от ½ до 2× начального размера. Дорожки не меняются.',
                               '* Assumed Dk. Verify the continuous reference plane and materials. Search covers ½ to 2× the initial dimension. Tracks stay unchanged.')))
        self.status = note()
        layout.addWidget(self.status)
        bottom = QHBoxLayout()
        layout.addLayout(bottom)
        self.save = QPushButton(t('Сохранить копию и проверить DRC','Save copy and run DRC'))
        self.open = QPushButton(t('Папка копии','Copy folder'))
        self.open.setEnabled(False)
        self.close_button = QPushButton(t('Закрыть','Close'))
        for w in (self.save,self.open,self.close_button):
            bottom.addWidget(w)
        self.proc = QProcess(self)
        self.proc.readyReadStandardOutput.connect(self.read)
        self.proc.finished.connect(self.finish)
        self.proc.errorOccurred.connect(self.failed)
        self.open.clicked.connect(lambda:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.output))))
        self.close_button.clicked.connect(self.stop_or_close)
        self.pick.clicked.connect(self.choose)
        self.reset.clicked.connect(self.reload)
        self.boards.currentIndexChanged.connect(self.reload)
        self.side.currentIndexChanged.connect(self.changed)
        self.mode.currentIndexChanged.connect(self.changed)
        self.run.clicked.connect(lambda:self.start(False))
        self.save.clicked.connect(lambda:self.start(True))
        self.apply.clicked.connect(self.use)
        self.reload()

    def reload(self):
        self.path = Path(self.boards.currentData())
        self.open.setEnabled(False)
        self.save.setEnabled(False)
        self.editor.setEnabled(False)
        self.pick.setEnabled(False)
        self.origin.setText(str(self.path))
        self.answer.clear()
        try:
            data = self.path.read_bytes()
            self.source = stackup.Board(data.decode())
            self.digest = hashlib.sha256(data).hexdigest()
            self.load_stack(self.path,self.source,self.digest)
        except (OSError,ValueError) as e:
            self.status.setText(str(e))

    def choose(self):
        filename,_ = QFileDialog.getOpenFileName(self,self.t('Импорт стека','Import stackup'),
                                                  str(self.path.parent),'KiCad (*.kicad_pcb)')
        if filename:
            try:
                self.import_file(Path(filename))
            except (OSError,ValueError) as e:
                self.status.setText(str(e))

    def import_file(self,path):
        data = path.read_bytes()
        board = stackup.Board(data.decode())
        if not board.explicit or board.n!=self.source.n:
            raise ValueError(self.t('Нет стека или другое число слоёв','Missing stack or layer count mismatch'))
        self.load_stack(path,board,hashlib.sha256(data).hexdigest())

    def load_stack(self,path,board,digest):
        t = self.t
        for r in board.rows:
            if not ((r['um']>0 or r['name'].endswith('.Mask')) and
                    0<=r['um']<=10000 and (r['dk'] is None or 1<=r['dk']<=30)):
                raise ValueError(t('Значение вне диапазона','Out of range'))
        self.donor,self.board,self.donor_digest = path,board,digest
        self.editor.setEnabled(True)
        self.save.setEnabled(True)
        self.pick.setEnabled(True)
        mark = t('Стек из платы','Board stackup') if board.explicit else t('Шаблон · стек в файле отсутствует','Template · no stack in file')
        self.origin.setText(str(self.path)+'\n'+mark+' · '+str(path))
        while self.table.count():
            old = self.table.takeAt(0).widget()
            old.hide()
            old.deleteLater()
        self.fields = []
        for i,s in enumerate((t('Слой','Layer'),'µm','Dk',t('Материал','Material'))):
            self.table.addWidget(QLabel(s),0,i)
        for i,r in enumerate(board.rows,1):
            self.table.addWidget(QLabel(r['name']),i,0)
            um = spin(r['um'],0 if r['name'].endswith('.Mask') else .001,10000)
            self.table.addWidget(um,i,1)
            dk = None
            if r['dk'] is not None:
                dk = spin(r['dk'],1,30,.1,5)
                if r['assumed'] or not board.explicit:
                    dk.setSuffix(' *')
                self.table.addWidget(dk,i,2)
                dk.valueChanged.connect(self.changed)
            self.table.addWidget(note(r['material']),i,3)
            um.valueChanged.connect(self.changed)
            self.fields.append((um,dk))
        self.changed()

    def rows(self):
        return [dict(r,um=um.value(),dk=dk.value() if dk else None,
                     assumed=r['assumed'] and dk is not None and dk.value()==r['dk'])
                for r,(um,dk) in zip(self.board.rows,self.fields)]

    def changed(self):
        rows = self.rows()
        for r,(_,dk) in zip(rows,self.fields):
            if dk is not None:
                dk.setSuffix(' *' if r['assumed'] or not self.board.explicit else '')
        self.section.rows = rows
        self.section.update()
        self.reference.setText(rows[3 if self.side.currentIndex()==0 else -4]['name'])
        self.summary.setText(self.t('Толщина без маски','Thickness excluding mask')+
                             f' · {self.source.nominal/1000:g} → {stackup.total(rows)/1000:g} mm')
        self.answer.clear()
        self.apply.setEnabled(False)
        self.open.setEnabled(False)
        self.status.clear()

    def use(self):
        self.width.setValue(self.result['width'])
        self.gap.setValue(self.result['gap'])

    def start(self,save):
        job = dict(rows=self.rows(),width=self.width.value(),gap=self.gap.value(),target=self.target.value(),
                   domain=self.domain.value(),front=self.side.currentIndex()==0,
                   mode=('check','width','gap')[self.mode.currentIndex()])
        self.saving = save
        if save:
            self.output = self.owner.output/(self.path.stem+'-stack-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
            job = dict(mode='save',rows=job.pop('rows'),path=str(self.path),digest=self.digest,
                       donor=str(self.donor),donor_digest=self.donor_digest,output=str(self.output),geometry=job)
        else:
            self.answer.clear()
            self.apply.setEnabled(False)
        self.status.setText(self.t('Проверка копии…','Checking copy…') if save else self.t('Расчёт…','Calculating…'))
        self.busy(True)
        self.buffer = b''
        self.proc.start(sys.executable,['-B','-u',stackup.__file__])
        self.proc.write(json.dumps(job).encode()+b'\n')

    def stop_or_close(self):
        if self.proc.state()==QProcess.ProcessState.NotRunning:
            self.reject()
        elif not self.saving:
            self.proc.closeWriteChannel()
            self.close_button.setEnabled(False)
            self.status.setText(self.t('Остановка после текущей точки…','Stopping after this sample…'))

    def busy(self,busy):
        self.content.setEnabled(not busy)
        self.save.setEnabled(not busy)
        self.close_button.setEnabled(not busy or not self.saving)
        self.close_button.setText(self.t('Стоп','Stop') if busy and not self.saving else self.t('Закрыть','Close'))
        self.open.setEnabled(False)

    def read(self):
        self.buffer += bytes(self.proc.readAllStandardOutput())
        for line in self.buffer.decode(errors='replace').splitlines()[-1:]:
            if line.endswith('…'):
                self.status.setText(line)

    def failed(self,err):
        if err==QProcess.ProcessError.FailedToStart:
            self.busy(False)
            self.status.setText(self.proc.errorString())

    def finish(self,code,state):
        self.read()
        self.busy(False)
        t = self.t
        try:
            if code:
                raise ValueError(bytes(self.proc.readAllStandardError()).decode(errors='replace').strip()[-500:])
            info = json.loads(self.buffer.splitlines()[-1])
        except (ValueError,IndexError) as e:
            self.status.setText(t('Ошибка · ','Failed · ')+str(e))
            return
        if info.get('cancelled'):
            self.status.setText(t('Расчёт остановлен','Calculation stopped'))
        elif self.saving:
            self.open.setEnabled(True)
            labels = {'errors':t('ошибки','errors'),'warnings':t('предупреждения','warnings'),
                      'opens':t('обрывы','opens'),'parity':t('схема','parity')}
            values = [f"{labels[k]} {info['before'][k]} → {v}" if v is not None else
                      t('схема не проверена','schematic not checked') for k,v in info['after'].items()]
            self.status.setText(str(self.output)+'\nDRC · '+'   '.join(values))
        else:
            self.result = info
            prefix = f"{info['initial']:.2f} → " if self.mode.currentIndex() else ''
            self.answer.setText(prefix+f"{info['ohm']:.2f} Ω\n"
                                f"Δ {info['ohm']-self.target.value():+.2f} Ω\n"
                                f"{info['width']:g} / {info['gap']:g} µm")
            self.status.setText(t('Оценка · сетка / область','Estimate · grid / domain')+
                                f" · {info['step']:g} / {info['box']:g} µm")
            self.apply.setEnabled(self.mode.currentIndex()!=0)

    def reject(self):
        if self.proc.state()==QProcess.ProcessState.NotRunning:
            super().reject()
