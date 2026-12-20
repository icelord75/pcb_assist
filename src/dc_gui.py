"""Interactive DC analysis. KiCad and numerical libraries stay in the worker."""
from collections import Counter, defaultdict
from datetime import datetime
import json
from pathlib import Path
import re
import sys

from PyQt6.QtCore import Qt,QProcess,QProcessEnvironment,QUrl,QTimer
from PyQt6.QtGui import QDesktopServices,QPixmap,QColor,QPen,QPainterPath,QPainter
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QComboBox,
    QCheckBox,QDoubleSpinBox,QLabel,QWidget,QPushButton,QTableWidget,QTableWidgetItem,
    QGraphicsView,QGraphicsScene,QAbstractItemView)
from stackup import Board


class Map(QGraphicsView):
    def fit(self):
        if self.scene() and self.scene().items():
            self.fitInView(self.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self,event):
        super().resizeEvent(event)
        # A scrollbar appearing during zoom also resizes the viewport.
        if getattr(self,'outer',None)!=self.size():
            self.outer=self.size()
            self.fit()

    def wheelEvent(self,event):
        s=1.25 if event.angleDelta().y()>0 else .8
        self.scale(s,s)


def number(value,lo=0,hi=1000,decimals=3):
    spin=QDoubleSpinBox()
    spin.setDecimals(decimals)
    spin.setRange(lo,hi)
    spin.setValue(value)
    return spin


class DcDialog(QDialog):
    def __init__(self,parent,w,frame,suggested):
        super().__init__(parent)
        self.w=w
        t=self.t=w.t
        self.sha=frame['sha256']
        self.proc=None
        self.data=None
        self.setWindowTitle(t('Питание · падение напряжения и плотность тока','Power · voltage drop and current density'))
        self.resize(1140,760)
        layout=QHBoxLayout(self)
        self.controls=QWidget()
        layout.addWidget(self.controls,3)
        form=QFormLayout(self.controls)
        self.pins=defaultdict(Counter)
        for ref,part in frame['parts'].items():
            for num,net,*_ in part['pads']:
                if net and num:
                    self.pins[net][f'{ref}.{num}']+=1
        self.net=QComboBox()
        self.net.setEditable(True)
        self.net.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.net.addItems(sorted(n for n,c in self.pins.items() if list(c.values()).count(1)>=2))
        if not self.net.count():
            raise ValueError(t('Нет цепей с двумя однозначными выводами','No nets with two unambiguous pads'))
        for name in (suggested,'+3V3','GND'):
            if name and self.net.findText(name)>=0:
                self.net.setCurrentText(name)
                break
        self.source=QComboBox()
        for combo in (self.source,self.net):
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(10)
        self.volts=number(0)
        self.ret=QCheckBox(t('Возврат к источнику','Return to reference'))
        form.addRow(t('Цепь','Net'),self.net)
        form.addRow(t('Источник','Source'),self.source)
        form.addRow(t('Напряжение, В','Voltage, V'),self.volts)
        form.addRow(self.ret)
        self.table=QTableWidget(0,2)
        self.table.setHorizontalHeaderLabels(t(['Нагрузка','мА'],['Electrical load','mA']))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(40)
        form.addRow(self.table)
        stack=Board(w.src.read_text())
        form.addRow(QLabel((t('Стек платы','Board stack') if stack.explicit else t('Допущение · шаблон','Assumed stack'))+
                           f' · {stack.nominal/1000:g} mm'))
        row=QHBoxLayout()
        self.cu={}
        for layer in stack.rows:
            if layer['name'].endswith('.Cu'):
                col=QVBoxLayout()
                col.addWidget(QLabel(layer['name']))
                spin=self.cu[layer['name']]=number(layer['um'],1,500,2)
                col.addWidget(spin)
                row.addLayout(col)
        form.addRow(t('Медь, мкм','Cu, µm'),row)
        self.wall=number(20,1,150,2)
        self.temp=number(20,-50,150,1)
        self.pitch=number(.05,.01,.5)
        self.pitch.setSingleStep(.01)
        form.addRow(t('Стенка, мкм','Wall, µm'),self.wall)
        form.addRow(t('Медь, °C','Copper, °C'),self.temp)
        form.addRow(t('Шаг заливки, мм','Mesh, mm'),self.pitch)
        self.start=QPushButton(t('Рассчитать','Calculate'))
        form.addRow(self.start)
        right=QVBoxLayout()
        layout.addLayout(right,4)
        self.status=QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        right.addWidget(self.status)
        tools=QHBoxLayout()
        right.addLayout(tools)
        self.layer=QComboBox()
        tools.addWidget(self.layer)
        self.motion=QCheckBox(t('Ток ▶','Flow ▶'))
        self.motion.setToolTip(t('Направление тока · скорость условная','Current direction · illustrative speed'))
        self.motion.setEnabled(False)
        tools.addWidget(self.motion)
        self.timer=QTimer(self)
        self.timer.setInterval(40)
        self.timer.timeout.connect(self.advance)
        self.motion.toggled.connect(self.play)
        self.paths=[]
        self.view=Map()
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.view.setScene(QGraphicsScene(self.view))
        self.view.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.view.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        for label,fn in [(t('Вписать','Fit'),self.view.fit),('HTML',lambda:self.open_file('index.html')),
                         ('JSON',lambda:self.open_file('dc.json'))]:
            btn=QPushButton(label)
            btn.setAutoDefault(False)
            btn.clicked.connect(fn)
            tools.addWidget(btn)
        right.addWidget(self.view,3)
        self.legend=QLabel()
        right.addWidget(self.legend)
        self.edges=QTableWidget(0,4)
        self.edges.setHorizontalHeaderLabels(t(['Слой','X / Y, мм','мА','А/мм²'],['Layer','X / Y, mm','mA','A/mm²']))
        self.edges.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.edges.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.edges.horizontalHeader().setStretchLastSection(True)
        self.edges.verticalHeader().hide()
        right.addWidget(self.edges,1)
        self.edges.currentCellChanged.connect(self.locate)
        self.layer.currentIndexChanged.connect(self.show_map)
        self.net.currentTextChanged.connect(self.choose)
        self.source.currentTextChanged.connect(self.hide_source)
        self.start.clicked.connect(self.calculate)
        self.choose()
        for spin in (self.temp,self.wall,self.pitch,self.volts,*self.cu.values()):
            spin.valueChanged.connect(self.clear)
        self.ret.toggled.connect(self.clear)

    def choose(self):
        self.source.blockSignals(True)
        self.source.clear()
        net=self.net.currentText()
        pins=sorted(k for k,n in self.pins.get(net,{}).items() if n==1)
        self.source.addItems(pins)
        self.source.blockSignals(False)
        self.table.setRowCount(0)
        self.table.setRowCount(len(pins))
        self.loads={}
        for i,key in enumerate(pins):
            self.table.setItem(i,0,QTableWidgetItem(key))
            spin=self.loads[key]=number(0,0,1e6)
            self.table.setCellWidget(i,1,spin)
            spin.valueChanged.connect(self.clear)
        self.ret.setChecked(net.upper().split('/')[-1] in ('GND','VSS','AGND','DGND'))
        m=re.fullmatch(r'\+?(\d+)V(\d*)(?:_.*)?',net)
        self.volts.setValue(float('.'.join(m.groups())) if m else 0)
        self.hide_source()

    def hide_source(self):
        for i,key in enumerate(self.loads):
            self.table.setRowHidden(i,key==self.source.currentText())
        self.clear()

    def clear(self):
        self.data=None
        self.timer.stop()
        self.paths=[]
        self.motion.setEnabled(False)
        self.layer.clear()
        self.view.scene().clear()
        self.legend.clear()
        self.edges.setRowCount(0)
        self.status.setText(self.t('Проверьте источник и напряжение. Задайте ток хотя бы одной нагрузки. Карта показывает плотность тока, нагрев не рассчитывается.',
                                   'Check source and voltage. Enter at least one load current. The map shows current density. Heating is excluded.'))

    def calculate(self):
        self.clear()
        source=self.source.currentText()
        loads={k:v.value()/1000 for k,v in self.loads.items() if v.value() and k!=source}
        if not loads:
            return
        opts=dict(net=self.net.currentText(),source=source,volts=self.volts.value(),loads=loads,
                  temp_c=self.temp.value(),wall_um=self.wall.value(),step_mm=self.pitch.value(),
                  return_path=self.ret.isChecked(),sha256=self.sha,copper_um={n:v.value() for n,v in self.cu.items()})
        root=self.w.output/datetime.now().strftime('dc-%Y%m%d-%H%M%S-%f')
        self.report=root/'report'
        try:
            root.mkdir(parents=True)
            (root/'options.json').write_text(json.dumps(opts,ensure_ascii=False,indent=2))
        except OSError as exc:
            self.status.setText(str(exc))
            return
        self.controls.setEnabled(False)
        self.status.setText(self.t('Расчёт на копии…','Solving on a copy…'))
        p=self.proc=QProcess(self)
        env=QProcessEnvironment.systemEnvironment()
        env.insert('OPENBLAS_NUM_THREADS','1')
        p.setProcessEnvironment(env)
        p.finished.connect(self.finished)
        p.errorOccurred.connect(lambda err:self.finished(-1) if err==QProcess.ProcessError.FailedToStart else None)
        p.start(sys.executable,['-B',str(Path(__file__).with_name('dc.py')),str(self.w.src),
                                str(root/'options.json'),str(self.report)])

    def done(self,code):
        self.timer.stop()
        if self.proc:
            self.proc.kill()
            self.proc.waitForFinished()
        super().done(code)

    def finished(self,code):
        p,self.proc=self.proc,None
        self.controls.setEnabled(True)
        p.deleteLater()
        try:
            if code or p.exitStatus()!=QProcess.ExitStatus.NormalExit:
                raise ValueError(bytes(p.readAllStandardError()).decode(errors='replace').strip().split('\n')[-1] or p.errorString())
            self.data=json.loads((self.report/'dc.json').read_text())
        except (ValueError,OSError) as exc:
            self.status.setText(self.t('Расчёт прерван · ','Calculation stopped · ')+str(exc))
            return
        d=self.data
        lines=[self.t('Потери','Loss')+f" {d['loss_mw']:.5g} mW · {d['amps']*1000:g} mA"]
        for load in d['loads'][:4]:
            lines.append(f"{load['ref']}   Δ {load['mv']:.5g} mV   {load['volts']:.7g} V")
        if len(d['loads'])>4:
            lines.append(f"+ {len(d['loads'])-4} → HTML")
        if d['planes']:
            delta=max(l.get('change_pct',0) for l in d['loads'])
            lines.append(self.t('Проверьте сетку','Verify mesh') if d.get('coarse_error') else
                         self.t('Макс. изменение ΔV при удвоении шага','Max ΔV change at double pitch')+f" ≈ {delta:.2f}%"+(' ⚠' if delta>5 else ''))
        self.status.setText('\n'.join(lines))
        self.layer.addItems([m['layer'] for m in d['maps']])
        if d['planes']:
            self.layer.setCurrentText(d['planes'][0]['layer'])

    def open_file(self,name):
        if self.data:
            url=QUrl.fromLocalFile(str(self.report/name))
            if name.endswith('.html'):
                url.setFragment(self.w.lang.lower())
            QDesktopServices.openUrl(url)

    def play(self):
        self.timer.stop()
        if self.paths:
            self.dots.setVisible(self.motion.isChecked())
            if self.motion.isChecked() and self.isVisible():
                self.advance()
                self.timer.start()

    def hideEvent(self,event):
        self.timer.stop()
        super().hideEvent(event)

    def showEvent(self,event):
        super().showEvent(event)
        self.play()

    def advance(self):
        if not self.paths:
            return
        self.phase=(self.phase+1)%40
        marks=QPainterPath()
        for i,(path,spacing) in enumerate(self.paths):
            pos=((self.phase+i*13)%40)/40*spacing
            while pos<1:
                pt=path.pointAtPercent(pos)
                marks.addEllipse(pt,2.6,2.6)
                pos+=spacing
        self.dots.setPath(marks)

    def show_map(self,i):
        if i<0:
            return
        m=self.data['maps'][i]
        scene=self.view.scene()
        scene.clear()
        pix=QPixmap(str(self.report/m['file']))
        scene.addPixmap(pix)
        self.marker=scene.addEllipse(-9,-9,18,18,QPen(QColor('#ffffff'),1))
        self.marker.hide()
        scene.setSceneRect(0,0,pix.width(),pix.height())
        self.view.fit()
        self.paths=[]
        self.phase=0
        for points in self.data.get('flow',{}).get(m['layer'],[]):
            path=QPainterPath()
            for j,(x,y) in enumerate(points):
                draw=path.lineTo if j else path.moveTo
                draw((x-m['origin'][0])*m['px_per_mm'],(y-m['origin'][1])*m['px_per_mm'])
            if path.length()>0:
                self.paths.append((path,1/max(1,round(path.length()/45))))
        self.dots=scene.addPath(QPainterPath(),QPen(QColor('#09334c'),1),QColor('#ffffff'))
        self.motion.setEnabled(bool(self.paths))
        self.play()
        self.legend.setText(f'<span style="color:#28485e">▰</span> {m["peak"]*.0001:.3g}　'
                            f'<span style="color:#23ceb6">▰</span> {m["peak"]*.01:.3g}　'
                            f'<span style="color:#ff5946">▰</span> {m["peak"]:.4g} A/mm² · log')
        self.segments=sorted((e for e in self.data['edges'] if m['layer'] in (e['layer'],e['to'])),
                             key=lambda e:-e['density'])
        self.edges.setRowCount(0)
        self.edges.setRowCount(len(self.segments))
        for r,e in enumerate(self.segments):
            layer=e['layer']+(' → '+e['to'] if e['kind']=='via' else '')
            for c,s in enumerate([layer,' / '.join(f'{v:.2f}' for v in e['start']),
                                  f"{abs(e['amps'])*1000:.4g}",f"{e['density']:.4g}"]):
                self.edges.setItem(r,c,QTableWidgetItem(s))
        self.edges.resizeColumnsToContents()

    def locate(self,r,*args):
        if r<0 or not self.data:
            return
        e=self.segments[r]
        m=self.data['maps'][self.layer.currentIndex()]
        x,y=[(v-o)*m['px_per_mm'] for v,o in zip(e['start'],m['origin'])]
        self.marker.setPos(x,y)
        self.marker.show()
        self.view.resetTransform()
        self.view.scale(2,2)
        self.view.centerOn(x,y)
        self.edges.setToolTip(f"{e['length']:.4g} mm · {e['ohm']*1000:.4g} mΩ · {e['mv']:.4g} mV")
