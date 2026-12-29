"""Choose routed nets on the opened source, independent of routing stages."""
import net_classes
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QValidator
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QPushButton,QLabel,
    QTableWidget,QTableWidgetItem,QAbstractItemView,QDoubleSpinBox,QLineEdit,QMessageBox)


class Number(QDoubleSpinBox):
    """Takes a point and a comma alike. Qt would drop the one that the language does not use, and 1.5 would become 15.

    A number above the maximum becomes the maximum. Qt would refuse its last digit, and 40 would become 4. Where the least value has a
    name of its own, an empty field means that value.
    """
    replaced=pyqtSignal()

    def own(self,text):
        return text.replace(',','.').replace('.',self.locale().decimalPoint())

    def validate(self,text,pos):
        state,*rest=super().validate(self.own(text),pos)
        if self.blank(text):
            state=QValidator.State.Acceptable
        elif state==QValidator.State.Invalid and self.above(text):
            state,rest=QValidator.State.Intermediate,[self.own(text),pos]
        return state,*rest

    def valueFromText(self,text):
        return self.minimum() if self.blank(text) else super().valueFromText(self.own(text))

    def fixup(self,text):
        if not self.above(text):
            return super().fixup(text)
        self.replaced.emit()
        return self.textFromValue(self.maximum())+self.suffix()

    def bare(self,text):
        return self.own(text).removesuffix(self.suffix()).strip()

    def blank(self,text):
        return bool(self.specialValueText()) and not self.bare(text)

    def above(self,text):
        value,good=self.locale().toDouble(self.bare(text))
        return good and value>self.maximum()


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
        ask=QPushButton(t('Рассчитать ширину по току…','Compute widths from currents…'))
        ask.setAutoDefault(False)
        ask.clicked.connect(lambda:self.ask(parent))
        box.addWidget(ask)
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
                    and (net_classes.member(classes.get(n,''),{'Power'}) or n in hints or
                         n.upper().split('/')[-1] in ('VCC','VDD','VBUS','VIN','VOUT'))))
        for i,n in enumerate(sorted(groups,key=lambda n:(not suggested(n),n))):
            item=QTableWidgetItem(n)
            item.setCheckState(Qt.CheckState.Checked if suggested(n) else Qt.CheckState.Unchecked)
            table.setItem(i,0,item)
            cls=classes.get(n,'')
            table.setItem(i,1,QTableWidgetItem(net_classes.main(cls)))
            table.setItem(i,2,QTableWidgetItem(f'{min(r[-1] for r in groups[n]):g}'))
            spin=Number()
            spin.setDecimals(6)
            spin.setRange(.001,10)
            spin.setSingleStep(.05)
            default=frame.get('class_widths',{}).get(cls) if net_classes.member(cls,{'Power'}) else None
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

    def ask(self,window):
        """The questions about currents. Nets with an answer get its width here as well, also where the class would do: tracks may be narrower."""
        import net_answers
        before=dict(window.power_widths)
        try:
            before.update(net_answers.widths(net_answers.validate(window.profile_now()[0].get('important_nets',{}))))
        except (OSError,ValueError,TypeError,AttributeError):
            pass  # important() tells
        answers=window.important(self)
        if answers is None:
            return
        widths=net_answers.widths(answers)
        for net,width in before.items():
            if net in self.rows and net not in widths and net not in window.power_widths and abs(self.rows[net][1].value()-width)<1e-6:
                self.rows[net][0].setCheckState(Qt.CheckState.Unchecked)  # Its answer is gone, and the target came from there.
        for net,answer in answers['nets'].items():
            if net in self.rows:
                item,spin=self.rows[net]
                if net in widths:
                    spin.setValue(widths[net])
                    item.setCheckState(Qt.CheckState.Checked)
                elif answer==net_answers.USUAL:
                    item.setCheckState(Qt.CheckState.Unchecked)

    def selected(self):
        return {n:s.value() for n,(item,s) in self.rows.items() if item.checkState()==Qt.CheckState.Checked}

    def finish(self,mode):
        self.mode=mode
        self.accept()
