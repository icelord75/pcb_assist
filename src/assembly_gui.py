"""Desktop assembly package export."""
from datetime import datetime
import json
from pathlib import Path
import sys

from PyQt6.QtCore import QProcess, Qt
from PyQt6.QtWidgets import (QDialog,QLabel,QComboBox,QCheckBox,QDoubleSpinBox,
                             QVBoxLayout,QHBoxLayout,QGridLayout,QPushButton)
from assembly import FILES


class AssemblyDialog(QDialog):
    def __init__(self,owner):
        super().__init__(owner)
        self.owner=owner
        self.t=t=owner.t
        self.setWindowTitle(t('Сборка','Assembly'))
        self.setMinimumWidth(560)
        layout=QVBoxLayout(self)
        self.board=QComboBox()
        for name,path in [(t('Результат','Result'),owner.result),(t('Исходная плата','Source board'),owner.src)]:
            if path:
                self.board.addItem(name+' · '+path.name,str(path))
        layout.addWidget(self.board)
        grid=QGridLayout()
        layout.addLayout(grid)
        self.checks={}
        for i,name in enumerate(FILES):
            option=self.checks[name]=QCheckBox(name)
            option.setChecked(True)
            grid.addWidget(option,i%5,i//5)
        row=QHBoxLayout()
        layout.addLayout(row)
        row.addWidget(QLabel(t('Диаметр жала, мм','Tip diameter, mm')))
        self.tip=QDoubleSpinBox()
        self.tip.setRange(.1,3.)
        self.tip.setSingleStep(.1)
        self.tip.setValue(.6)
        row.addWidget(self.tip)
        self.checks['Soldering-access.html'].toggled.connect(self.tip.setEnabled)
        label=QLabel(t('Координаты KiCad · мм · X → Y ↑ · без отражения X. Верх и низ включают все типы монтажа. '
                       'Проверяйте DRC, пропуски и ориентацию деталей перед заказом.',
                       'KiCad coordinates · mm · X → Y ↑ · no X mirroring. Top and bottom include all mounting types. '
                       'Check DRC, omissions and orientation before ordering.'))
        label.setWordWrap(True)
        layout.addWidget(label)
        self.status=QLabel(str(owner.output))
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status)
        self.proc=QProcess(self)
        self.proc.finished.connect(self.done_export)
        self.proc.errorOccurred.connect(self.error)
        self.actions=[]
        buttons=QHBoxLayout()
        layout.addLayout(buttons)
        for label,file in [(t('Папка','Folder'),''),('PDF','Assembly.pdf'),(t('Доступ','Access'),'Soldering-access.html')]:
            btn=QPushButton(label)
            btn.clicked.connect(lambda checked=False,name=file:owner.open_path(self.target/name))
            btn.setEnabled(False)
            self.actions.append((btn,file))
            buttons.addWidget(btn)
        self.run=QPushButton(t('Создать комплект','Export package'))
        self.run.setObjectName("primary")
        self.run.setDefault(True)
        buttons.addWidget(self.run)
        self.run.clicked.connect(self.start)
        for option in self.checks.values():
            option.toggled.connect(self.refresh)
        self.board.currentIndexChanged.connect(self.refresh)
        self.tip.valueChanged.connect(self.refresh)

    def refresh(self):
        for btn,_ in self.actions:
            btn.setEnabled(False)
        self.status.setText(str(self.owner.output))
        self.run.setEnabled(any(c.isChecked() for n,c in self.checks.items() if n!='Assembly.zip'))

    def busy(self,value):
        for w in [self.board,self.run,*self.checks.values()]:
            w.setEnabled(not value)
        self.tip.setEnabled(not value and self.checks['Soldering-access.html'].isChecked())

    def start(self):
        self.refresh()
        self.busy(True)
        board=Path(self.board.currentData())
        self.target=self.owner.output/(board.stem+datetime.now().strftime('-assembly-%Y%m%d-%H%M%S-%f'))
        files=[n for n,c in self.checks.items() if c.isChecked()]
        self.status.setText(self.t('Подготовка комплекта…','Preparing package…'))
        self.proc.start(sys.executable,['-B',str(Path(__file__).with_name('assembly.py')),
                        str(board),str(self.target),json.dumps(files),self.owner.lang,str(self.tip.value())])

    def error(self,kind):
        if kind==QProcess.ProcessError.FailedToStart:
            self.busy(False)
            self.status.setText(self.proc.errorString())

    def done_export(self,code,status):
        self.busy(False)
        err=bytes(self.proc.readAllStandardError()).decode(errors='replace')
        out=bytes(self.proc.readAllStandardOutput()).decode(errors='replace')
        try:
            if code or status!=QProcess.ExitStatus.NormalExit:
                raise ValueError(err[-900:])
            data=json.loads(out.splitlines()[-1])
        except (IndexError,ValueError) as e:
            self.status.setText(self.t('Ошибка. Комплект неполный. ','Failed. Incomplete package. ')+str(e))
            return
        t=self.t
        msg=t('Установить','Fit')+f" {data['fit']} · SMD {data['smd']} · DNP {data['dnp']}"
        msg+=t(' · доступ проверить ',' · check access ')+str(data['tight'])
        if data['review']:
            msg+=t('\nПропущены · ','\nOmitted · ')+', '.join(data['review'])
        self.status.setText(msg+'\n'+str(self.target))
        for btn,name in self.actions:
            btn.setEnabled((self.target/name).exists())

    def reject(self):
        if self.proc.state()==QProcess.ProcessState.NotRunning:
            super().reject()
