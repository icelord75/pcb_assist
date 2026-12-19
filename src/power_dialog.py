"""Choose routed nets on the opened source, independent of routing stages."""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QPushButton,QLabel,
    QTableWidget,QTableWidgetItem,QAbstractItemView,QDoubleSpinBox,QLineEdit,QMessageBox)


class PowerDialog(QDialog):
    def __init__(self,parent,frame,targets,hints):
        super().__init__(parent)
        t=parent.t
        self.setWindowTitle(t('Питание · мм','Power · mm'))
        self.resize(800,550)
        box=QVBoxLayout(self)
        note=QLabel(t('Отдельный запуск на копии открытого исходника. Проверьте цели по току и стеку платы.',
                      'Separate run on a copy of the opened source. Check targets against current and stackup.'))
        note.setWordWrap(True)
        box.addWidget(note)
        search=QLineEdit()
        search.setPlaceholderText(t('Поиск по цепи · фильтр сохраняет отметки','Filter nets · hidden checks stay selected'))
        box.addWidget(search)
        dc=QPushButton(t('DC · падение напряжения и карта тока…','DC · voltage drop and current map…'))
        dc.setAutoDefault(False)
        def analyse():
            from dc_gui import DcDialog
            item=self.table.item(self.table.currentRow(),0)
            try:
                dialog=DcDialog(self,parent,frame,item.text() if item else None)
            except (OSError,ValueError,KeyError) as exc:
                QMessageBox.warning(self,'DC',str(exc))
                return
            dialog.exec()
            dialog.deleteLater()
        dc.clicked.connect(analyse)
        box.addWidget(dc)
        groups={}
        for trace in frame['traces']:
            if trace[0]:
                groups.setdefault(trace[0],[]).append(trace)
        table=self.table=QTableWidget(len(groups),5)
        table.setHorizontalHeaderLabels(t(['Цепь','Класс','Мин.','Цель','Уже цели, мм'],
                                          ['Net','Class','Min','Target','Below, mm']))
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(34)
        table.setColumnWidth(0,270)
        table.horizontalHeader().setStretchLastSection(True)
        box.addWidget(table)
        self.rows={}
        classes=frame.get('net_classes',{})
        def suggested(n):
            return (n in targets or (not targets and n.upper().split('/')[-1] not in ('GND','VSS')
                    and (classes.get(n)=='Power' or n in hints or
                         n.upper().split('/')[-1] in ('VCC','VDD','VBUS','VIN','VOUT'))))
        for i,n in enumerate(sorted(groups,key=lambda n:(not suggested(n),n))):
            item=QTableWidgetItem(n)
            item.setCheckState(Qt.CheckState.Checked if suggested(n) else Qt.CheckState.Unchecked)
            table.setItem(i,0,item)
            cls=classes.get(n,'')
            table.setItem(i,1,QTableWidgetItem(cls))
            table.setItem(i,2,QTableWidgetItem(f'{min(r[-1] for r in groups[n]):g}'))
            spin=QDoubleSpinBox()
            spin.setDecimals(6)
            spin.setRange(.001,10)
            spin.setSingleStep(.05)
            default=frame.get('class_widths',{}).get(cls) if cls=='Power' else None
            spin.setValue(targets.get(n,default or .25))
            table.setCellWidget(i,3,spin)
            self.rows[n]=(item,spin)
            def update(value,row=i,traces=groups[n]):
                import math
                length=sum(math.hypot(a-x,b-y) for _,_,x,y,a,b,w in traces if w<value)
                table.setItem(row,4,QTableWidgetItem(f'{length:.3f}'))
            spin.valueChanged.connect(update)
            update(spin.value())
        def filter_rows(text):
            for name,(item,_) in self.rows.items():
                table.setRowHidden(item.row(),text.casefold() not in name.casefold())
        search.textChanged.connect(filter_rows)
        buttons=QHBoxLayout()
        box.addLayout(buttons)
        self.audit=QPushButton(t('Проверить','Audit'))
        self.widen=QPushButton(t('Расширить на копии','Widen on copy'))
        cancel=QPushButton(t('Отмена','Cancel'))
        for btn in (self.audit,self.widen,cancel):
            buttons.addWidget(btn)
            btn.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        self.audit.clicked.connect(lambda:self.finish('audit'))
        self.widen.clicked.connect(lambda:self.finish('widen'))
        def refresh():
            count=len(self.selected())
            self.audit.setEnabled(bool(count))
            self.widen.setEnabled(bool(count))
            self.widen.setText(t('Расширить на копии','Widen on copy')+f' ({count})')
        table.itemChanged.connect(refresh)
        refresh()

    def selected(self):
        return {n:s.value() for n,(item,s) in self.rows.items() if item.checkState()==Qt.CheckState.Checked}

    def finish(self,mode):
        self.mode=mode
        self.accept()
