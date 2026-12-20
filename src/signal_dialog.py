"""Explicit net roles for the read-only signal check."""
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,
    QTableWidget,QTableWidgetItem,QAbstractItemView,QDoubleSpinBox,QSpinBox,QLineEdit,QPushButton)
from signal_check import validate,suggest


class SignalDialog(QDialog):
    def __init__(self,parent,frame,rules,settings):
        super().__init__(parent)
        t=parent.t
        self.setWindowTitle(t('Сигналы · проверка копии','Signals · audit a copy'))
        self.resize(900,560)
        box=QVBoxLayout(self)
        names=dict.fromkeys(frame.get('zone_nets',[]),'—')
        names.update(frame['net_classes'])
        cfg=validate(settings) if settings is not None else suggest(names,rules)
        roles={name:key for key in ('analog','digital','ground') for name in cfg[key]}
        note=QLabel(t('Риск наводки оценивается по длине параллельного участка и зазору. Проверьте роли цепей. Для обеих групп сигналов проверяется заливка земли на соседних слоях.',
                      'Review net roles. Parallel length and gap screen for crosstalk risk. Both signal groups are checked against ground fills on adjacent layers.'))
        note.setWordWrap(True)
        box.addWidget(note)
        fields=QHBoxLayout()
        box.addLayout(fields)
        self.limits={}
        for key,title in [('gap_mm',t('Зазор меньше, мм','Clearance below, mm')),
                          ('parallel_mm',t('Параллельно от, мм','Min. parallel, mm')),
                          ('min_mm',t('Просвет от, мм','Min. opening, mm'))]:
            fields.addWidget(QLabel(title))
            field=QDoubleSpinBox()
            field.setDecimals(4)
            field.setRange(.0001 if key=='gap_mm' else 0,10000)
            field.setSingleStep(.05)
            field.setValue(cfg[key])
            fields.addWidget(field)
            self.limits[key]=field
        self.stitch=None
        ground=QHBoxLayout()
        box.addLayout(ground)
        self.options={}
        for key,title,default in [
                ('return_mm',t('Возврат до, мм','Return radius, mm'),cfg['return_mm']),
                ('pitch_mm',t('Шаг от, мм','Spacing, mm'),3.),
                ('via_mm',t('Ø, мм','Via Ø, mm'),rules.get('via_mm',.45 if frame.get('layers')==4 else .5)),
                ('drill_mm',t('Сверло, мм','Drill, mm'),rules.get('drill_mm',.2)),
                ('limit',t('Добавить до','Max added'),10)]:
            field=QSpinBox() if key=='limit' else QDoubleSpinBox()
            if key=='limit':
                field.setRange(1,250)
            else:
                field.setDecimals(3)
                field.setRange(.001,100 if key.endswith(('pitch_mm','return_mm')) else 2)
                field.setSingleStep(.05)
            field.setValue(default)
            ground.addWidget(QLabel(title))
            ground.addWidget(field)
            (self.limits if key=='return_mm' else self.options)[key]=field
        hint=QLabel(t('Проверка сохраняет исходную медь. Сшивка на копии требует одну цепь земли и перекрытие её заливок на двух слоях.',
                      'Audit preserves copper. Stitching on a copy requires one ground net with overlapping fills on two layers.'))
        hint.setWordWrap(True)
        box.addWidget(hint)
        search=QLineEdit()
        search.setPlaceholderText(t('Поиск · скрытые цепи сохраняют роль','Filter · hidden nets retain their role'))
        box.addWidget(search)
        nets=sorted(set(names)|set(roles),key=lambda n:(roles.get(n,'z'),n))
        table=QTableWidget(len(nets),3)
        table.setHorizontalHeaderLabels(t(['Цепь','Класс KiCad','Роль'],['Net','KiCad class','Role']))
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setColumnWidth(0,300)
        table.setColumnWidth(1,145)
        table.horizontalHeader().setStretchLastSection(True)
        table.verticalHeader().setDefaultSectionSize(36)
        table.verticalHeader().hide()
        box.addWidget(table)
        self.roles={}
        for i,n in enumerate(nets):
            table.setItem(i,0,QTableWidgetItem(n))
            table.setItem(i,1,QTableWidgetItem(names.get(n,'—')))
            combo=QComboBox()
            for key,title in [('', '—'),('analog',t('Чувствительная','Sensitive')),
                              ('digital',t('Цифровая','Digital')),('ground',t('Земля','Ground'))]:
                combo.addItem(title,key)
            combo.setCurrentIndex(combo.findData(roles.get(n,'')))
            self.roles[n]=combo
            table.setCellWidget(i,2,combo)
        def filtering(text):
            for i,n in enumerate(nets):
                table.setRowHidden(i,text.casefold() not in n.casefold())
        search.textChanged.connect(filtering)
        footer=QHBoxLayout()
        box.addLayout(footer)
        summary=QLabel()
        footer.addWidget(summary)
        footer.addStretch()
        self.run=QPushButton(t('Проверить','Audit'))
        cancel=QPushButton(t('Отмена','Cancel'))
        self.add=QPushButton(t('Сшить землю на копии','Stitch ground on copy'))
        def add():
            self.stitch={key:field.value() for key,field in self.options.items()}
            self.accept()
        self.add.clicked.connect(add)
        for btn in (self.run,self.add,cancel):
            footer.addWidget(btn)
            btn.setAutoDefault(False)
        self.run.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        def update():
            a,d,g=[len(self.values()[k]) for k in ('analog','digital','ground')]
            summary.setText(t('Чувств. {a} · Цифр. {d} · Земля {g}','Sensitive {a} · Digital {d} · Ground {g}').format(a=a,d=d,g=g))
            self.run.setEnabled(bool((a and d) or g))
            via=self.options['via_mm'].value()
            self.add.setEnabled(g==1 and .1<=self.options['drill_mm'].value()<via and
                                self.options['pitch_mm'].value()>=max(.5,via+.2))
        for field in self.options.values():
            field.valueChanged.connect(update)
        for c in self.roles.values():
            c.currentIndexChanged.connect(update)
        update()

    def values(self):
        result=dict(analog=[],digital=[],ground=[])
        for n,combo in self.roles.items():
            if combo.currentData():
                result[combo.currentData()].append(n)
        result.update({k:v.value() for k,v in self.limits.items()})
        return result
