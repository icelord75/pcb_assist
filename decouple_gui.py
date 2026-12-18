"""Review schematic matches before using them for placement or copper auditing."""
import json
from pathlib import Path
import sys

from PyQt6.QtCore import Qt,QProcess
from PyQt6.QtWidgets import (QCheckBox,QComboBox,QDialog,QDialogButtonBox,QDoubleSpinBox,
    QHBoxLayout,QLabel,QTableWidget,QTableWidgetItem,QVBoxLayout,QHeaderView)
from decouple import choices,recommendations


class Decoupling(QDialog):
    def __init__(self,w,profile):
        super().__init__(w)
        t=self.t=w.t
        self.profile=profile
        self.saved=w.decoupling
        self.setWindowTitle(t('Развязка питания','Power decoupling'))
        self.resize(1050,700)
        layout=QVBoxLayout(self)
        self.status=QLabel(t('Читаю схему и дорожки исходной платы…','Reading source schematic and tracks…'))
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.table=QTableWidget(0,8)
        self.table.setHorizontalHeaderLabels([t('Вкл.','Use'),t('Деталь','Part'),t('Цепь','Net'),
            t('Вывод питания','Supply pin'),t('Прямая','Direct'),t('Медь','Track'),t('Перех.','Vias'),t('Выбор','Match')])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3,QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(40)
        layout.addWidget(self.table)
        controls=QHBoxLayout()
        layout.addLayout(controls)
        self.radius=QDoubleSpinBox()
        self.limit=QDoubleSpinBox()
        for widget,caption,low,high,value in (
            (self.radius,t('Поиск свободных SMD ±','Loose SMD search ±'),.1,50,self.saved.get('radius_mm',4)),
            (self.limit,t('Предел по дорожкам','Track limit'),0,1000,self.saved.get('track_mm',0))):
            controls.addWidget(QLabel(caption))
            widget.setRange(low,high)
            widget.setSuffix(' mm')
            widget.setSingleStep(.25)
            widget.setValue(value)
            controls.addWidget(widget)
        self.limit.setSpecialValueText(t('Без предела','No limit'))
        controls.addStretch()
        self.note=QLabel(t('* — в цепи есть заливка. Путь по дорожкам в мм без заливок и высоты переходов. «?» означает, что путь неизвестен. '
                           'Сверьте назначения. Галочки выбирают пары для проверки и расстановки свободных деталей.',
                           '* indicates a net with a zone. Track length in mm excludes pours and via height. “?” means unknown. '
                           'Review the matches. Checked pairs are used for audits and placement of loose parts.'))
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        self.ok=buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setEnabled(False)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(t('Отмена','Cancel'))
        buttons.accepted.connect(self.finish)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.proc=QProcess(self)
        self.proc.finished.connect(self.loaded)
        self.proc.errorOccurred.connect(self.failed)
        self.proc.start(sys.executable,['-B',str(Path(__file__).with_name('decouple.py')),str(w.src)])

    def failed(self,error):
        self.status.setText(self.proc.errorString())

    def loaded(self,code,exit_status):
        try:
            if code or exit_status!=QProcess.ExitStatus.NormalExit:
                raise ValueError(bytes(self.proc.readAllStandardError()).decode(errors='replace')[-540:])
            data=json.loads(bytes(self.proc.readAllStandardOutput()).decode())
            self.populate(data)
        except (ValueError,KeyError,TypeError,AttributeError) as err:
            self.status.setText(self.t('Ошибка анализа · ','Analysis failed · ')+str(err))

    def populate(self,data):
        t=self.t
        profile=dict(self.profile,decoupling=self.saved)
        self.rows=recommendations(choices(data,profile))
        reasons={'profile':t('Профиль','Profile'),'unique':t('Единственный','Unique'),
                 'nearest':t('Ближайший','Nearest'),'ambiguous':t('Неоднозначно','Ambiguous'),
                 'conflict':t('Конфликт','Conflict'),'far':t('Далеко','Far'),
                 'review':t('Проверить','Review'),'duplicate':t('Общий вывод','Shared pin')}
        self.widgets={}
        self.table.setRowCount(len(data))
        for i,ref in enumerate(sorted(data,key=lambda r:(len(r),r))):
            row=data[ref]
            use=QCheckBox()
            select=QComboBox()
            self.widgets[ref]=(use,select)
            self.table.setCellWidget(i,0,use)
            self.table.setItem(i,1,QTableWidgetItem(ref+' · '+row['value']))
            self.table.setItem(i,2,QTableWidgetItem(row['net']+(' *' if row['pour'] else '')))
            for o in row['options']:
                pin,name,num=o['pair']
                select.addItem(f"{ref}.{pin} → {name}.{num}   {o['role']}",o)
            select.setCurrentIndex(row['index'])
            self.table.setCellWidget(i,3,select)
            select.currentIndexChanged.connect(lambda _,i=i,ref=ref:self.update_row(i,ref,True))
            use.toggled.connect(self.update_count)
            enabled=row['reason'] in ('profile','nearest','unique')
            if 'pairs' in self.saved:
                enabled=ref in self.saved['pairs'] and row['reason']!='conflict'
            use.setChecked(enabled)
            if ref in profile.get('place',{}):
                select.setEnabled(False)
                if row['reason']=='conflict':
                    use.setEnabled(False)
            self.table.setItem(i,7,QTableWidgetItem(reasons[row['reason']]))
            self.update_row(i,ref,False)
        self.update_count()
        self.ok.setEnabled(bool(data) or bool(self.saved))

    def update_count(self):
        count=sum(check.isChecked() for check,_ in self.widgets.values())
        self.status.setText(self.t('Исходная плата · выбрано ','Source board · selected ')+
                            f'{count} / {len(self.rows)}'+self.t('   ·   Пары из профиля защищены.',
                                                             '   ·   Existing place rules are protected.'))

    def update_row(self,i,ref,manual):
        use,select=self.widgets[ref]
        opt=select.currentData()
        path=opt['path']
        values=['—' if self.rows[ref]['loose'] else str(opt['mm']),
                str(path[0]) if path else '?',str(path[1]) if path else '—']
        for col,val in enumerate(values,4):
            self.table.setItem(i,col,QTableWidgetItem(val))
        if manual:
            self.table.setItem(i,7,QTableWidgetItem(self.t('Вручную','Manual')))
            use.setChecked(True)

    def finish(self):
        pairs={ref:select.currentData()['pair'] for ref,(use,select) in self.widgets.items() if use.isChecked()}
        self.selection=dict(pairs=pairs,radius_mm=self.radius.value(),track_mm=self.limit.value())
        self.loose=any(self.rows[ref]['loose'] for ref in pairs)
        self.accept()

    def reject(self):
        if self.proc.state()!=QProcess.ProcessState.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(2000)
        super().reject()
