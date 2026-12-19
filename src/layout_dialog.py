"""Two synchronized, read-only KiCad snapshots."""
import json
import sys
from pathlib import Path
from PyQt6.QtCore import Qt,QProcess,QEvent
from PyQt6.QtGui import QRegion
from PyQt6.QtWidgets import (QDialog,QHBoxLayout,QVBoxLayout,QComboBox,QPushButton,
    QLabel,QGridLayout,QWidget,QSlider,QFileDialog,QCheckBox,QMessageBox,QSizePolicy)
from layout_diff import alignment,compare,bounds


class Divider(QLabel):
    """Draggable grip over two full-size, identically transformed views."""
    def __init__(self,canvas,slider):
        super().__init__(canvas)
        self.slider=slider
        self.setCursor(Qt.CursorShape.SplitHCursor)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setText('◀▶')
        self.setStyleSheet('background:transparent;color:white;border:0')
        self.hide()

    def paintEvent(self,event):
        from PyQt6.QtGui import QPainter,QColor
        painter=QPainter(self)
        painter.fillRect(self.width()//2-1,0,3,self.height(),QColor('#64e3cc'))
        painter.fillRect(0,self.height()//2-16,self.width(),32,QColor('#18475a'))
        painter.end()
        super().paintEvent(event)

    def mouseMoveEvent(self,event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            x=self.parentWidget().mapFromGlobal(event.globalPosition()).x()
            self.slider.setValue(round(1000*x/max(1,self.parentWidget().width())))


class Comparison(QDialog):
    region=None
    contact_refs=()

    def __init__(self,parent,board_type,home):
        super().__init__(parent)
        self.home=home
        self.t=t=parent.t
        self.setWindowTitle(t('Сравнение разводок','Layout comparison'))
        self.resize(1210,820)
        self.base={}
        self.proc=None
        self.paths=[parent.src,None]
        self.frames=[parent.base,None]
        self.buttons=[]
        self.headers=[]
        self.boards=[]
        box=QVBoxLayout(self)
        top=QHBoxLayout()
        box.addLayout(top)
        self.layer=QComboBox()
        self.net=QComboBox()
        self.net.setMinimumWidth(140)
        self.net.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.net.setMaxVisibleItems(20)
        self.changes=QCheckBox(t('Отличия','Differences'))
        self.changes.setChecked(True)
        self.align=QCheckBox(t('Совместить контуры','Align bounds'))
        self.align.setToolTip(t('Совместить верхние левые углы габаритов плат без поворота',
                                'Match top left corners of the board bounds without rotation'))
        self.wipe=QCheckBox(t('Шторка A/B','A/B slider'))
        fit=QPushButton(t('Вписать','Fit'))
        for w in (self.layer,self.net,self.changes,self.align,self.wipe,fit):
            top.addWidget(w,1 if w==self.net else 0)
        layouts=QHBoxLayout()
        box.addLayout(layouts)
        self.canvas=QWidget()
        self.views=QGridLayout(self.canvas)
        self.views.setContentsMargins(0,0,0,0)
        self.views.setSpacing(0)
        box.addWidget(self.canvas,1)
        self.slider=QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0,1000)
        self.slider.setValue(500)
        self.slider.setAccessibleName(self.wipe.text())
        self.slider.hide()
        box.addWidget(self.slider)
        self.divider=Divider(self.canvas,self.slider)
        self.slider.valueChanged.connect(self.clip)
        self.wipe.toggled.connect(self.overlay)
        for i,color in enumerate(('#ff8275','#4de7bc')):
            col=QVBoxLayout()
            layouts.addLayout(col,1)
            btn=QPushButton(t('Открыть ','Open ')+('A','B')[i]+'…')
            btn.setAutoDefault(False)
            btn.clicked.connect(lambda _,i=i:self.choose(i))
            self.buttons.append(btn)
            col.addWidget(btn)
            label=QLabel()
            label.setStyleSheet('color:'+color+';font-weight:bold')
            label.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
            self.headers.append(label)
            col.addWidget(label)
            board=board_type(self)
            board.tint=color
            self.views.addWidget(board,0,i)
            self.boards.append(board)
        self.boards[0].pair=self.boards[1]
        self.boards[1].pair=self.boards[0]
        self.summary=QLabel()
        self.summary.setWordWrap(True)
        self.coords=QLabel()
        self.coords.setTextFormat(Qt.TextFormat.PlainText)
        box.addWidget(self.summary)
        box.addWidget(self.coords)
        self.layer.currentIndexChanged.connect(self.refresh)
        self.net.currentIndexChanged.connect(self.refresh)
        self.changes.toggled.connect(self.refresh)
        self.align.toggled.connect(self.rebuild)
        fit.setAutoDefault(False)
        fit.clicked.connect(self.boards[0].fit)
        self.boards[0].installEventFilter(self)
        self.rebuild()
        if parent.result and parent.result.is_file():
            self.load(1,parent.result)

    def overlay(self,enabled):
        a,b=self.boards
        self.views.removeWidget(b)
        self.views.addWidget(b,0,0 if enabled else 1)
        self.slider.setVisible(enabled)
        self.divider.setVisible(enabled)
        a.raise_()
        self.divider.raise_()
        self.views.activate()
        self.clip()

    def eventFilter(self,obj,event):
        if event.type()==QEvent.Type.Resize and obj is self.boards[0]:
            self.clip()
        return super().eventFilter(obj,event)

    def clip(self):
        a=self.boards[0]
        if not self.wipe.isChecked():
            a.clearMask()
            return
        x=round(a.width()*self.slider.value()/1000)
        # An empty mask would reveal the whole widget at the left endpoint.
        a.setMask(QRegion(x-a.width(),0,a.width(),a.height()))
        self.divider.setGeometry(x-15,0,30,a.height())

    def choose(self,i):
        path=self.paths[i] or self.paths[0]
        name,_=QFileDialog.getOpenFileName(self,self.windowTitle(),str(path.parent),'KiCad (*.kicad_pcb)')
        if name:
            self.load(i,Path(name))

    def load(self,i,path):
        if self.proc:
            return
        for btn in self.buttons:
            btn.setEnabled(False)
        self.coords.setText(self.t('Чтение копии…','Reading copy…'))
        proc=self.proc=QProcess(self)
        def done(code):
            if self.proc is not proc:
                return
            self.proc=None
            for btn in self.buttons:
                btn.setEnabled(True)
            self.coords.clear()
            proc.deleteLater()
            try:
                if code:
                    raise ValueError(bytes(proc.readAllStandardError()).decode(errors='replace')[-600:] or proc.errorString())
                lines=bytes(proc.readAllStandardOutput()).decode().splitlines()
                frame=next(json.loads(line[5:])['data'] for line in lines if line.startswith('@pcb '))
            except (ValueError,KeyError,StopIteration) as exc:
                QMessageBox.warning(self,self.windowTitle(),str(exc) or self.t('Нет снимка','Missing snapshot'))
                return
            self.frames[i]=frame
            self.paths[i]=path
            self.rebuild()
        proc.finished.connect(done)
        proc.errorOccurred.connect(lambda err:done(1) if err==QProcess.ProcessError.FailedToStart else None)
        proc.start(sys.executable,['-B',str(self.home/'src/gui_worker.py'),'preview',str(path)])

    def done(self,code):
        if self.proc:
            proc,self.proc=self.proc,None
            proc.kill()
            proc.waitForFinished(2000)
        super().done(code)

    def select_net(self,name):
        self.net.setCurrentIndex(max(0,self.net.findData(name)))

    def rebuild(self):
        a,b=self.frames
        t=self.t
        offset,rect=alignment(a,b or a,self.align.isChecked())
        self.base=dict(bounds=rect)
        self.boards[1].offset=offset
        frames=[f for f in self.frames if f]
        self.diffs=compare(a,b,offset) if b else None
        self.wipe.setEnabled(b is not None)
        self.changes.setEnabled(bool(self.diffs))
        layer,net=self.layer.currentData(),self.net.currentData()
        for widget in (self.layer,self.net):
            widget.blockSignals(True)
            widget.clear()
        self.layer.addItem(t('Все слои','All layers'),'*')
        for l in sorted({l for f in frames for l in f['stack']},key=lambda x:(x!='F.Cu',x=='B.Cu',x)):
            self.layer.addItem(l,l)
        self.layer.setCurrentIndex(max(0,self.layer.findData(layer)))
        self.net.addItem(t('Все цепи','All nets'),'')
        changed={n for d in self.diffs or [] for n in d['nets']}
        names={n for f in frames for n in f['nets']}
        names.update(p[1] for f in frames for c in f['parts'].values() for p in c['pads'])
        for n in sorted(filter(None,names),key=lambda s:(s not in changed,s)):
            self.net.addItem(('Δ  ' if n in changed else '')+n,n)
        self.select_net(net)
        for widget in (self.layer,self.net):
            widget.blockSignals(False)
        for i,f in enumerate(self.frames):
            self.boards[i].data=f
            self.buttons[i].setToolTip(str(self.paths[i] or ''))
            if f:
                path=self.paths[i]
                self.buttons[i].setText('AB'[i]+'   '+(path.parent.name+'/'+path.name).replace('&','&&')+'  …')
        if not b:
            msg=t('Выберите вторую плату кнопкой «Открыть B…».','Choose another board with Open B…')
        else:
            msg=t('Розовый · только A     Бирюзовый · только B     Серый · совпадение',
                  'Coral · A only     Mint · B only     Grey · common')
            msg+=t('    Изменено цепей · ','    Changed nets · ')+str(len(changed))
            if a['stack']!=b['stack'] or any(abs(x-y)>.001 for x,y in zip(bounds(a)[2:],bounds(b)[2:])):
                msg+=t('    ⚠ Разные размеры или слои','    ⚠ Different dimensions or layers')
            if any(f.get('has_arcs') for f in frames):
                msg+=t('    Дуги · точность 0,001 мм','    Arcs · 0.001 mm tolerance')
            if offset!=(0,0):
                msg+=f'    B ΔX {offset[0]:.3f} ΔY {offset[1]:.3f} mm'
        self.legend=msg
        self.summary.setText(msg)
        self.boards[0].fit()
        self.refresh()

    def refresh(self):
        net=self.net.currentData() or ''
        if self.diffs and not self.changes.isChecked():
            self.summary.setText(self.t('Обычные цвета слоёв','Normal layer colours'))
        else:
            self.summary.setText(self.legend+(self.t('    Жёлтый · выбранная цепь','    Yellow · selected net') if net else ''))
        for i,board in enumerate(self.boards):
            board.exact=net
            board.layer=self.layer.currentData() or '*'
            board.diff=self.diffs[i] if self.diffs and self.changes.isChecked() else None
            board.update()
            f=board.data
            if f:
                mm,count=f['nets'].get(net,(0,0)) if net else (f['length'],len(f['vias']))
                text=f'{mm:.2f} mm  ·  {count} '+self.t('перех.','vias')
                diff=board.diff
                if diff:
                    length=diff['length']
                    unique=len(diff['vias'])
                    if net:
                        import math
                        length=sum(math.hypot(x-u,y-v) for n,l,x,y,u,v,w in diff['traces'] if n==net)
                        unique=sum(f['vias'][j][0]==net for j in diff['vias'])
                    text+=self.t('    Только ','    Only ')+'AB'[i]+f'  {length:.2f} mm  ·  {unique} '+self.t('перех.','vias')
                self.headers[i].setText(text)
