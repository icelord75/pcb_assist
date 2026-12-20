"""Case editor and collision overlay for the 3D viewer."""
import desktop_runtime
from PyQt6.QtWidgets import (QDialog,QDialogButtonBox,QCheckBox,QComboBox,QDoubleSpinBox,
    QFormLayout,QHBoxLayout,QLabel,QMessageBox,QPushButton,QTableWidget,QVBoxLayout,QHeaderView)
import numpy as np
from collision import evaluate,validate,geometry,limits
from board3d import block


class CaseEditor(QDialog):
    def __init__(self,viewer):
        super().__init__(viewer)
        t=self.t=viewer.t
        self.setWindowTitle(t('Корпус · мм','Enclosure · mm'))
        self.resize(665,470)
        layout=QVBoxLayout(self)
        original=viewer.owner.enclosure
        self.active=QCheckBox(t('Учитывать корпус при проверке и выборе стороны',
                                 'Use enclosure in checks and side selection'))
        self.active.setChecked(original is not None)
        layout.addWidget(self.active)
        layout.addWidget(QLabel(t('Координаты KiCad при виде сверху. Высоты от соответствующей поверхности платы.',
                                   'KiCad coordinates in top view. Heights measured from each board surface.')))
        low,high=limits(viewer.meshes[0])
        case=original or dict(bounds=[*low[:2],*high[:2]],top=10,bottom=5,posts=[])
        form=QFormLayout()
        layout.addLayout(form)
        self.dims=[]
        for name,numbers in [(t('Мин. X, Y','Min X, Y'),case['bounds'][:2]),
                             (t('Макс. X, Y','Max X, Y'),case['bounds'][2:]),
                             (t('Высота F, B','Height F, B'),[case['top'],case['bottom']])]:
            row=QHBoxLayout()
            for value in numbers:
                spin=self.number(value,len(self.dims)>=4)
                self.dims.append(spin)
                row.addWidget(spin)
            form.addRow(name,row)
        layout.addWidget(QLabel(t('Стойки и выступы · Z — свободная высота под выступом, 0 для стойки до платы',
                                 'Posts and ribs · Z is free space under the obstacle, 0 for a post touching the PCB')))
        self.table=QTableWidget(0,6)
        self.table.setHorizontalHeaderLabels(['F/B','X1','Y1','X2','Y2','Z'])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table)
        for row in case['posts']:
            self.add(row)
        buttons=QHBoxLayout()
        layout.addLayout(buttons)
        plus=QPushButton(t('+ Выступ','+ Obstacle'))
        plus.clicked.connect(lambda:self.add(['F',0,0,2,2,0]))
        minus=QPushButton(t('Убрать строку','Remove row'))
        minus.clicked.connect(lambda:self.table.removeRow(self.table.currentRow()))
        buttons.addWidget(plus)
        buttons.addWidget(minus)
        actions=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        actions.accepted.connect(self.apply)
        actions.rejected.connect(self.reject)
        buttons.addWidget(actions)

    def number(self,value,positive=False):
        w=QDoubleSpinBox()
        w.setRange(0 if positive else -100000,100000)
        w.setDecimals(3)
        w.setValue(float(value))
        return w

    def add(self,row):
        i=self.table.rowCount()
        self.table.insertRow(i)
        side=QComboBox()
        side.addItems(['F','B'])
        side.setCurrentText(row[0])
        self.table.setCellWidget(i,0,side)
        for col,n in enumerate(row[1:],1):
            self.table.setCellWidget(i,col,self.number(n,col==5))
        self.table.selectRow(i)

    def apply(self):
        self.case=None
        if self.active.isChecked():
            *bounds,top,bottom=[w.value() for w in self.dims]
            posts=[[self.table.cellWidget(i,0).currentText(),
                    *(self.table.cellWidget(i,j).value() for j in range(1,6))]
                   for i in range(self.table.rowCount())]
            self.case=dict(bounds=bounds,top=top,bottom=bottom,posts=posts)
            try:
                validate(self.case)
            except ValueError as error:
                QMessageBox.warning(self,self.windowTitle(),str(error))
                return
        self.accept()


def frame(case,top,selected):
    lines=[]
    x,y,r,b=case['bounds']
    shade=(84,180,221)
    w=.1
    for z in (-case['bottom'],top+case['top']):
        for rect in [(x,y,r,y+w),(x,b-w,r,b),(x,y,x+w,b),(r-w,y,r,b)]:
            block(lines,rect,z,z+w,shade)
    for i,(s,l,t,u,v,h) in enumerate(case['posts'],1):
        start,end=(top+h,top+case['top']) if s=='F' else (-case['bottom'],-h)
        block(lines,(l,t,u,v),start,end,(250,97,163) if selected==str(i) else shade)
    return np.asarray(lines,np.float32)


def inspect(view):
    data=view.scene
    owner=view.owner
    if view.source==owner.src:
        heights={}
        for ref in data['modeled']:
            lo,hi=limits(geometry(view.meshes,data['ranges'][ref]))
            heights[ref]=round(float(max(-lo[2],hi[2]-data['surface'],0)),4)
        owner.model_heights=heights
    view.hits=evaluate(data,view.meshes,desktop_runtime.renderer(view.temp),owner.enclosure)
    view.hits.sort(key=lambda hit:hit[2]!='cross')


def describe(view):
    t=view.t
    view.title.setText(t('Проверка 3D','3D checks'))
    labels=dict(cross=t('Пересечение','Intersection'),bounds=t('Габариты','Bounds'),
                estimate=t('Оценка','Estimate'),top=t('Крышка','Lid'),bottom=t('Дно','Base'),
                wall=t('Стенка','Wall'),post=t('Выступ','Obstacle'))
    view.legend.blockSignals(True)
    view.legend.clear()
    for ref,other,kind in view.hits:
        extra=' · '+other if other else ''
        prefix='≈ ' if kind not in ('estimate','bounds','cross') and ref in view.scene['missing'] else ''
        view.legend.addItem(prefix+labels[kind]+' · '+ref+extra)
    view.legend.setCurrentRow(0 if view.hits else -1)
    view.legend.blockSignals(False)
    n=sum(kind=='cross' for _,_,kind in view.hits)
    status=t('Корпус не задан','Enclosure not specified') if not view.owner.enclosure else t('Корпус учтён','Enclosure included')
    view.details.setText(status+'\n'+t('Пересечения моделей','Model crossings')+f' · {n}\n'+
                         t('Проверить вручную','Review')+f' · {len(view.hits)-n}')
    view.note.setText(t('Красный — выбранные детали. Голубой — корпус. Габариты и ≈ требуют проверки. '
                        'Касания и вложенные объёмы могут не обнаруживаться.',
                        'Red marks selected parts. Blue marks the enclosure. Review bounds and ≈ estimates. '
                        'Touching and nested volumes may be missed.'))


def highlight(view):
    if view.mode.currentIndex()!=2 or not view.scene:
        return
    row=view.legend.currentRow()
    groups=[view.meshes[0],view.meshes[1].copy(),view.meshes[2].copy()]
    selected=None
    if 0<=row<len(view.hits):
        ref,other,kind=view.hits[row]
        if kind=='post':
            selected=other
        for name in ([ref,other] if kind in ('cross','bounds','estimate') else [ref]):
            group,ranges=view.scene['ranges'][name]
            for start,end in ranges:
                groups[group][start:end,9:]=(255,58,75)
    if view.owner.enclosure:
        groups.append(frame(view.owner.enclosure,view.scene['surface'],selected))
    view.canvas.geometry_for_view(np.concatenate(groups),False)
