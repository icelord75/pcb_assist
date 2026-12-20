"""Desktop 3D inspection of saved boards. KiCad stays in a child process."""
import ctypes as ct
import desktop_runtime
import json
import math
import os
from pathlib import Path
import signal
import sys
import tempfile

import numpy as np
from PyQt6.QtCore import QProcess, Qt, QTimer, QPointF
from PyQt6.QtGui import QImage, QPainter, QColor, QLinearGradient
from PyQt6.QtWidgets import (QApplication,QCheckBox,QComboBox,QDialog,QHBoxLayout,
    QLabel,QListWidget,QPushButton,QVBoxLayout,QWidget)

import board3d
import collision_gui


def selected(owner):
    return owner.src if owner.before.isChecked() or owner.result is None else owner.result


def show(owner):
    dlg=Viewer(owner)
    try:
        dlg.exec()
    finally:
        dlg.deleteLater()


class Canvas(QWidget):
    default_yaw=-.48

    def __init__(self):
        super().__init__()
        self.setMinimumSize(360,300)
        self.cut=False
        self.mesh=None
        self.drag=None
        self.reset()

    def load(self,path):
        self.draw=ct.CDLL(str(path)).draw
        self.draw.argtypes=[ct.c_void_p,ct.c_int,ct.c_int,ct.c_void_p,ct.c_int]+[ct.c_float]*5
        self.draw.restype=None

    def geometry_for_view(self,mesh,cut):
        self.cut=cut
        self.mesh=np.array(mesh,dtype=np.float32,order='C',copy=True)
        if self.mesh.ndim!=2 or self.mesh.shape[1]!=12 or not len(self.mesh):
            self.mesh=None
            raise ValueError('Empty mesh')
        xyz=self.mesh[:,:9].reshape(len(self.mesh),3,3)
        lo,hi=xyz.min(axis=(0,1)),xyz.max(axis=(0,1))
        xyz-=(lo+hi)/2
        self.extent=hi-lo
        self.update()

    def reset(self,yaw=None,tilt=None):
        self.yaw=(.32 if self.cut else self.default_yaw) if yaw is None else yaw
        self.tilt=(1.12 if self.cut else .79) if tilt is None else tilt
        self.zoom=1.
        self.pan=QPointF()
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        light=QApplication.instance().property('light')
        gradient=QLinearGradient(0,0,0,self.height())
        gradient.setColorAt(0,QColor('#e4f2f6' if light else '#182e3f'))
        gradient.setColorAt(1,QColor('#bbced9' if light else '#07121b'))
        p.fillRect(self.rect(),gradient)
        if self.mesh is None:
            return
        w,h=self.width(),self.height()
        # Supersample static views, cap the raster while rotating.
        factor=min(2 if not self.drag and not self.animating else 1,3200/max(w,h))
        iw,ih=max(1,int(w*factor)),max(1,int(h*factor))
        image=QImage(iw,ih,QImage.Format.Format_ARGB32)
        image.fill(0)
        dx,dy,dz=self.extent
        c,s=abs(math.cos(self.yaw)),abs(math.sin(self.yaw))
        area_x=c*dx+s*dy
        area_y=abs(math.cos(self.tilt))*(s*dx+c*dy)+abs(math.sin(self.tilt))*dz
        fit=min(iw/max(area_x,.01),ih/max(area_y,.01))*.88
        if self.animating:
            span=math.hypot(dx,dy)
            fit=.88*min(iw/span,ih/(span*abs(math.cos(self.tilt))+dz*abs(math.sin(self.tilt))+.001))
        elif self.drag:
            fit=self.fixed_fit*factor
        else:
            self.fixed_fit=fit/factor
        self.draw(int(image.bits()),iw,ih,self.mesh.ctypes.data,len(self.mesh),self.yaw,self.tilt,
                  fit*self.zoom,iw/2+self.pan.x()*factor,ih/2+self.pan.y()*factor)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        p.drawImage(self.rect(),image)

    animating=False
    fixed_fit=1.

    def mousePressEvent(self,event):
        self.drag=event.position()

    def mouseMoveEvent(self,event):
        if self.drag is None:
            return
        d=event.position()-self.drag
        self.drag=event.position()
        if event.buttons() & Qt.MouseButton.LeftButton:
            self.yaw+=d.x()*.01
            self.tilt+=d.y()*.01
        else:
            self.pan+=d
        self.update()

    def mouseReleaseEvent(self,event):
        self.drag=None
        self.update()

    def wheelEvent(self,event):
        self.zoom=min(18,max(.15,self.zoom*1.15**(event.angleDelta().y()/120)))
        self.update()


class Viewer(QDialog):
    def __init__(self,owner):
        super().__init__(owner)
        self.owner=owner
        t=self.t=owner.t
        self.scene=None
        self.failed=False
        self.source=selected(owner)
        self.setWindowTitle('PCB Assist · 3D · '+self.source.name)
        self.resize(1120,740)
        layout=QVBoxLayout(self)
        top=QHBoxLayout()
        layout.addLayout(top)
        self.mode=QComboBox()
        self.mode.addItems([t('Сборка','Assembly'),t('Разрез стека','Stack section')])
        self.mode.addItem(t('Столкновения','Collisions'))
        top.addWidget(self.mode)
        self.case_button=QPushButton(t('Корпус…','Enclosure…'))
        self.case_button.setEnabled(False)
        self.case_button.clicked.connect(self.edit_case)
        top.addWidget(self.case_button)
        self.canvas=Canvas()
        self.spin=QPushButton(t('↻ Вращать','↻ Rotate'))
        self.spin.setCheckable(True)
        top.addWidget(self.spin)
        for title,angles in [(t('Верх','Top'),(0,0)),(t('Низ','Bottom'),(math.pi,math.pi)),
                             (t('Сброс','Reset'),())]:
            btn=QPushButton(title)
            btn.clicked.connect(lambda _,a=angles:self.reset(*a))
            top.addWidget(btn)
        top.addStretch()
        top.addWidget(QLabel(t('Сохранённый результат','Saved result') if self.source==owner.result
                             else t('Исходный файл','Source file')))
        close=QPushButton(t('Закрыть','Close'))
        close.clicked.connect(self.reject)
        top.addWidget(close)
        mid=QHBoxLayout()
        layout.addLayout(mid,1)
        mid.addWidget(self.canvas,1)
        self.panel=QWidget()
        self.panel.setFixedWidth(292)
        mid.addWidget(self.panel)
        side=QVBoxLayout(self.panel)
        self.title=QLabel()
        self.title.setObjectName('head')
        side.addWidget(self.title)
        self.models=QCheckBox(t('Модели KiCad','KiCad models'))
        self.proxy=QCheckBox(t('Условные корпуса','Approximate bodies'))
        for check in (self.models,self.proxy):
            check.setChecked(True)
            check.toggled.connect(self.rebuild)
            side.addWidget(check)
        self.hide_part=QComboBox()
        self.hide_part.setEditable(True)
        self.hide_part.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.hide_part.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        side.addWidget(self.hide_part)
        self.vias=QComboBox()
        self.vias.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        side.addWidget(self.vias)
        self.details=QLabel()
        self.details.setTextFormat(Qt.TextFormat.PlainText)
        self.details.setWordWrap(True)
        side.addWidget(self.details)
        self.legend=QListWidget()
        side.addWidget(self.legend)
        self.note=QLabel()
        self.note.setWordWrap(True)
        side.addWidget(self.note)
        self.status=QLabel(t('KiCad · загружаю 3D-модели…','KiCad · loading 3D models…'))
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.mode.setEnabled(False)
        self.spin.setEnabled(False)
        self.panel.hide()
        self.timer=QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.tick)
        self.spin.toggled.connect(self.animate)
        self.workspace=tempfile.TemporaryDirectory(prefix='pcb-assist-3d-',dir=None if desktop_runtime.WINDOWS else '/tmp')
        self.temp=Path(self.workspace.name)
        self.proc=QProcess(self)
        desktop_runtime.session(self.proc)
        self.proc.finished.connect(self.loaded)
        self.proc.errorOccurred.connect(self.error)
        self.finished.connect(self.stop)
        self.proc.start(sys.executable,['-B',str(Path(board3d.__file__)),str(self.source),str(self.temp)])

    def stop(self,*args):
        self.timer.stop()
        self.proc.blockSignals(True)
        if self.proc.state()==QProcess.ProcessState.Starting:
            self.proc.waitForStarted(1000)
        pid=self.proc.processId()
        if pid:
            try:
                desktop_runtime.stop(pid,force=True)
            except ProcessLookupError:
                pass
            self.proc.waitForFinished(3000)
        self.workspace.cleanup()

    def error(self,code):
        if code==QProcess.ProcessError.FailedToStart:
            self.failed=True
            self.status.setText(self.proc.errorString())

    def loaded(self,code,exit_status):
        try:
            if code or exit_status!=QProcess.ExitStatus.NormalExit:
                raise RuntimeError(bytes(self.proc.readAllStandardError()).decode(errors='replace')[-550:])
            self.canvas.load(desktop_runtime.renderer(self.temp))
            self.meshes=[np.load(self.temp/f'{i}.npy',allow_pickle=False) for i in range(3)]
            self.scene=json.loads((self.temp/'scene.json').read_text())
            self.hide_part.addItem(self.t('Показать все','Show all'),None)
            for ref in sorted(self.scene['ranges']):
                self.hide_part.addItem(self.t('Скрыть ','Hide ')+ref,ref)
            self.hide_part.completer().setFilterMode(Qt.MatchFlag.MatchContains)
            self.hide_part.currentIndexChanged.connect(self.rebuild)
            self.vias.addItem(self.t('Без перехода','No via'))
            for i,(net,x,y,*_) in enumerate(self.scene['vias'],1):
                self.vias.addItem(f'{i} · {net}  ({x:.2f}, {y:.2f})')
            if self.scene['vias']:
                self.vias.setCurrentIndex(1)
            self.vias.currentIndexChanged.connect(self.rebuild)
            self.mode.currentIndexChanged.connect(self.switch)
            collision_gui.inspect(self)
            self.legend.currentRowChanged.connect(lambda:collision_gui.highlight(self))
            self.case_button.setEnabled(True)
            self.mode.setEnabled(True)
            self.mode.model().item(1).setEnabled(bool(self.scene['rows']))
            self.spin.setEnabled(True)
            self.panel.show()
            self.switch()
            self.status.setText(self.t('ЛКМ — вращение   ·   ПКМ — сдвиг   ·   Колесо — масштаб',
                                       'Drag to rotate   ·   Right drag to pan   ·   Scroll to zoom'))
            if self.scene['stack_error']:
                self.status.setText(self.scene['stack_error'])
        except Exception as err:
            self.failed=True
            self.status.setText(self.t('Не удалось открыть 3D · ','Cannot open 3D · ')+str(err))
            self.scene=None

    def edit_case(self):
        dialog=collision_gui.CaseEditor(self)
        if dialog.exec():
            self.owner.enclosure=dialog.case
            collision_gui.inspect(self)
            self.mode.setCurrentIndex(2)
            self.switch()
        dialog.deleteLater()

    def switch(self):
        self.spin.setChecked(False)
        self.rebuild()
        self.canvas.reset()

    def rebuild(self):
        if not self.scene:
            return
        t=self.t
        cut=self.mode.currentIndex()==1
        if self.mode.currentIndex()==2:
            for w in (self.models,self.proxy,self.hide_part,self.vias):
                w.hide()
            collision_gui.describe(self)
            collision_gui.highlight(self)
            return
        self.legend.clear()
        self.models.setVisible(not cut)
        self.proxy.setVisible(not cut)
        self.hide_part.setVisible(not cut)
        self.vias.setVisible(cut)
        data=self.scene
        if cut:
            rows=data['rows']
            self.title.setText(t('Стек KiCad','KiCad stack') if data['explicit']
                               else t('Шаблон стека','Estimated stack'))
            idx=self.vias.currentIndex()-1
            via=data['vias'][idx] if idx>=0 else None
            mm=t('мм','mm')
            thick=sum(v for name,v in rows if not name.endswith('.Mask'))/1000
            details=t('Толщина','Thickness')+f'  {thick:g} {mm}'
            if via:
                details+=f'\n{via[5]} → {via[6]}\n'+t('Площадка','Pad')+f' Ø{via[3]:g} {mm}\n'
                details+=t('Сверление','Drill')+f' Ø{via[4]:g} {mm}'
            self.details.setText(details)
            for i,(name,um) in enumerate(rows):
                self.legend.addItem(f'{name}   ·   {um:g} '+t('мкм','µm'))
                self.legend.item(i).setForeground(QColor(*board3d.layer_color(name)).darker(
                    145 if QApplication.instance().property('light') else 85))
            self.note.setText(t('Схематично. Стенка 25 мкм условная. Соединения с полигонами и окна маски не проверяются.',
                                'Illustration. Assumed 25 µm plating. Plane connections and mask openings are not verified.'))
            try:
                mesh=board3d.section(rows,via)
            except ValueError as err:
                self.details.setText(str(err))
                mesh=board3d.section(rows,None)
        else:
            self.title.setText(t('Сборка','Assembly'))
            missing=data['missing']
            self.details.setText(t('Загружено моделей','Modeled parts')+f"  ·  {len(data['modeled'])}\n"+
                                 t('Без модели','Missing models')+f'  ·  {len(missing)}')
            self.legend.addItems(missing)
            note=t('Оранжевые корпуса условны. Их высота и форма приблизительны.',
                   'Orange bodies are placeholders. Their heights and shapes are approximate.')
            if data['frames']:
                note+=t(' Рамкой показаны ',' Frames indicate ')+', '.join(data['frames'])+'.'
            if data['fallback']:
                note=t('Экспорт не удался. Показан габаритный прямоугольник. ',
                       'Export failed. Showing the board bounding box. ')+note
            if not missing and not data['fallback']:
                note=''
            if data['substitutions']:
                note+=t(' Замены WRL → STEP по имени · ',' Matching WRL → STEP paths · ')+str(data['substitutions'])
            self.note.setText(note)
            self.note.setToolTip(data['fallback'])
            items=[self.meshes[0]]
            group,ranges=data['ranges'].get(self.hide_part.currentData(),(None,[]))
            for i,check in enumerate((self.models,self.proxy),1):
                if check.isChecked():
                    part=self.meshes[i]
                    if group==i:
                        visible=np.ones(len(part),dtype=bool)
                        for first,end in ranges:
                            visible[first:end]=False
                        part=part[visible]
                    items.append(part)
            mesh=np.concatenate(items)
        self.canvas.geometry_for_view(mesh,cut)

    def reset(self,*angles):
        self.spin.setChecked(False)
        self.canvas.reset(*angles)

    def animate(self,on):
        self.canvas.animating=on
        if on:
            self.timer.start()
        else:
            self.timer.stop()
            self.canvas.update()

    def tick(self):
        self.canvas.yaw+=.018
        self.canvas.update()
