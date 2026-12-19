"""Choose the two open nets and the geometry of a single-layer pair."""
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QComboBox,QLabel,
                             QDoubleSpinBox,QDialogButtonBox)


class PairDialog(QDialog):
    def __init__(self,parent,frame):
        super().__init__(parent)
        t=parent.t
        self.setWindowTitle(t('Дифференциальная пара','Differential pair'))
        self.setMinimumWidth(460)
        layout=QVBoxLayout(self)
        hint=QLabel(t('Один разрыв в каждой цепи и два свободных конца на выбранном слое. Помощник проложит обе линии на копии и закрепит их. Существующая медь останется на месте.',
                      'One open connection per net and two free ends on the selected layer. Both traces will be routed and locked on a copy. Existing copper stays in place.'))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        form=QFormLayout()
        layout.addLayout(form)
        names=sorted(({p[1] for part in frame['parts'].values() for p in part['pads']}|set(frame['nets']))-{''})
        self.plus,self.minus,self.layer=QComboBox(),QComboBox(),QComboBox()
        for combo,title in [(self.plus,t('Цепь +','Positive net')),(self.minus,t('Цепь −','Negative net'))]:
            combo.addItems(names)
            form.addRow(title,combo)
        def match(net):
            for a,b in [('_DP','_DM'),('_P','_N'),('+','-'),('P','N')]:
                if net.endswith(a) and net[:-len(a)]+b in names:
                    self.minus.setCurrentText(net[:-len(a)]+b)
                    return
        self.plus.currentTextChanged.connect(match)
        self.plus.setCurrentText(parent.canvas.exact or next((n for n in names if n.endswith('_DP')),self.plus.currentText()))
        match(self.plus.currentText())
        self.layer.addItems(frame['stack'])
        self.layer.setCurrentText(parent.canvas.layer)
        form.addRow(t('Слой','Layer'),self.layer)
        self.fields={}
        for key,title,default,low,high in [
                ('width_mm',t('Ширина линии, мм','Trace width, mm'),.15,.01,5),
                ('gap_mm',t('Зазор между краями, мм','Edge gap, mm'),.175,.01,5),
                ('skew_mm',t('Макс. разница новых длин, мм','Max new length difference, mm'),.5,0,100),
                ('min_percent',t('Мин. доля параллельного пути, %','Min. coupled length, %'),75,1,100)]:
            field=QDoubleSpinBox()
            field.setDecimals(3 if key!='min_percent' else 1)
            field.setRange(low,high)
            field.setSingleStep(.025 if high==5 else 1 if key=='min_percent' else .05)
            field.setValue(default)
            form.addRow(title,field)
            self.fields[key]=field
        note=QLabel(t('Проверьте размеры по стеку платы. Длины измеряются только между свободными концами.',
                      'Check dimensions against the stackup. Lengths cover only the spans between free ends.'))
        note.setWordWrap(True)
        layout.addWidget(note)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(t('Проложить пару','Route pair'))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(t('Отмена','Cancel'))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        def update():
            buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(self.plus.currentText()!=self.minus.currentText())
        for c in (self.plus,self.minus):
            c.currentIndexChanged.connect(update)
        update()

    def values(self):
        return dict(plus=self.plus.currentText(),minus=self.minus.currentText(),layer=self.layer.currentText(),
                    **{k:f.value() for k,f in self.fields.items()})
