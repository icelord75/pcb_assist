"""Mechanical placement overlays. All stored coordinates use KiCad's top view."""
from copy import deepcopy
from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QColor,QPen
from PyQt6.QtWidgets import (QDialog,QHBoxLayout,QVBoxLayout,QComboBox,QCheckBox,
    QLabel,QPushButton,QDialogButtonBox,QDoubleSpinBox,QFormLayout,QListWidget)
from access import FACES, facing, corridor, blocked_edge, validate
from manual import draft


def draw(canvas,p):
    editor=getattr(canvas,'editor',None)
    data=editor.preview() if editor else canvas.app.access
    if not data and not editor:
        return
    def paint(side,rect,color):
        if side!='*' and canvas.layer not in ('*',side+'.Cu'):
            return
        a,b,x,y=rect
        c=QColor(color)
        p.setPen(QPen(c,2/canvas.scale,Qt.PenStyle.DashLine))
        c.setAlpha(62)
        p.setBrush(c)
        p.drawRect(QRectF(a,b,x-a,y-b))
    p.save()
    if editor:
        for tag,rects in editor.profile.get('keepout',{}).items():
            for rect in rects:
                paint(tag,rect,'#b298ff')
        for rule in editor.profile.get('fixed',{}).values():
            if 'cable' in rule:
                paint(rule['side'],rule['cable'],'#b298ff')
        if editor.rubber:
            paint('*',editor.rubber,'#ffffff')
    for tag,*rect in data.get('zones',[]):
        paint(tag,rect,'#ff865d')
    for ref,spec in data.get('ports',{}).items():
        part=canvas.data['parts'].get(ref)
        if not part or abs(part['angle']%90)>.001:
            continue
        rect=corridor(part['box'],part['angle'],spec)
        bad=blocked_edge(rect,facing(spec,part['angle']),canvas.data['contours'])
        paint(part['side'],rect,'#ff5478' if bad else '#54ffcc')
    p.restore()


class AccessDialog(QDialog):
    def __init__(self,w,Board,profile):
        super().__init__(w)
        t=self.t=w.t
        self.owner=w
        self.profile=profile
        self.setWindowTitle(t('Механика · размещение и разъёмы','Mechanics · placement and connectors'))
        self.resize(1080,770)
        self.data=deepcopy(w.access)
        self.zones=self.data.setdefault('zones',[])
        self.ports=self.data.setdefault('ports',{})
        self.rubber=None
        self.busy=True
        main=QHBoxLayout(self)
        self.canvas=Board(w)
        self.canvas.editor=self
        self.canvas.data=draft(w.base,w.edits)
        main.addWidget(self.canvas,1)
        panel=QVBoxLayout()
        main.addLayout(panel)
        def label(text):
            x=QLabel(text)
            x.setWordWrap(True)
            x.setFixedWidth(320)
            panel.addWidget(x)
            return x
        label(t('ЛКМ — запрет размещения · ПКМ — выбрать разъём. Колесо — масштаб, средняя кнопка — сдвиг.',
                'Drag to forbid placement. Right-click a connector. Scroll to zoom, middle-drag to pan.'))
        self.side=QComboBox()
        self.side.addItems([t('Верх','Top'),t('Низ · зеркально','Bottom · mirrored'),t('Обе стороны','Both sides')])
        self.side.currentIndexChanged.connect(self.change_side)
        panel.addWidget(self.side)
        label(t('Оранжевый — запрет · фиолетовый — профиль. Бирюзовый — кабель, красный — проверьте выход к краю.',
                'Orange = keepout, purple = profile. Teal = cable, red = check access to edge.'))
        self.rows=QListWidget()
        self.rows.setFixedHeight(100)
        self.rows.itemDoubleClicked.connect(self.edit_row)
        panel.addWidget(self.rows)
        def button(ru,en,fn):
            b=QPushButton(t(ru,en))
            b.setAutoDefault(False)
            b.clicked.connect(fn)
            panel.addWidget(b)
        button('Снять выбранное ограничение','Remove selected constraint',self.remove)
        label(t('Разъём · направление в виде сверху','Connector · direction in top view'))
        self.refs=QComboBox()
        self.refs.addItem('—')
        for ref in sorted(w.base['parts'],key=lambda r:(not r.startswith(('J','CN','P')),r)):
            if ref not in w.base.get('repeated_refs',()):
                self.refs.addItem(ref)
        self.refs.currentIndexChanged.connect(self.select)
        panel.addWidget(self.refs)
        form=QFormLayout()
        panel.addLayout(form)
        self.face=QComboBox()
        self.face.addItems(['—',t('Вверх','Up'),t('Вправо','Right'),t('Вниз','Down'),t('Влево','Left')])
        form.addRow(t('Выход сейчас','Current exit'),self.face)
        def dimension(ru,en,low,high):
            s=QDoubleSpinBox()
            s.setRange(low,high)
            s.setSuffix(' mm')
            s.setSingleStep(.1)
            form.addRow(t(ru,en),s)
            s.valueChanged.connect(self.refresh)
            return s
        self.width_mm=dimension('Ширина','Width',.01,500)
        self.depth=dimension('Наружу','Outward',.01,500)
        self.inset=dimension('Внутрь корпуса','Inward',0,500)
        self.auto=QCheckBox(t('Подобрать край и поворот','Find edge and rotation'))
        panel.addWidget(self.auto)
        self.note=label('')
        self.face.currentIndexChanged.connect(self.refresh)
        self.auto.toggled.connect(self.refresh)
        button('Запомнить разъём','Set connector',self.store)
        self.status=label(t('Уточните размеры по чертежу штекера.','Verify dimensions against the mating plug drawing.'))
        panel.addStretch()
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(t('Отмена','Cancel'))
        buttons.accepted.connect(self.finish)
        buttons.rejected.connect(self.reject)
        panel.addWidget(buttons)
        self.busy=False
        self.change_side()
        self.list_rows()
        self.select()

    def change_side(self):
        self.canvas.layer=('F.Cu','B.Cu','*')[self.side.currentIndex()]
        self.canvas.update()

    def list_rows(self):
        self.rows.clear()
        for side,x,y,r,b in self.zones:
            self.rows.addItem(f'{side}  ({x:.2f}, {y:.2f})  {r-x:.2f} × {b-y:.2f} mm')
        for name,spec in self.ports.items():
            self.rows.addItem(f'{name} · {spec["width"]} × {spec["depth"]} mm')
        self.canvas.update()

    def add(self):
        x,y,r,b=self.rubber
        self.rubber=None
        if min(r-x,b-y)>=.05 and max(map(abs,(x,y,r,b)))<2147:
            self.zones.append(['FB*'[self.side.currentIndex()],x,y,r,b])
            self.list_rows()
            self.rows.setCurrentRow(len(self.zones)-1)
        self.canvas.update()

    def edit_row(self,item):
        i=self.rows.row(item)
        if i>=len(self.zones):
            self.refs.setCurrentText(list(self.ports)[i-len(self.zones)])
        else:
            side,x,y,r,b=self.zones[i]
            self.side.setCurrentIndex('FB*'.index(side))
            self.canvas.focus((x+r)/2,(y+b)/2)

    def remove(self):
        i=self.rows.currentRow()
        if i<0:
            return
        if i<len(self.zones):
            self.zones.pop(i)
        else:
            self.ports.pop(list(self.ports)[i-len(self.zones)])
            self.refs.setCurrentIndex(0)
        self.list_rows()

    def select(self):
        self.busy=True
        name=self.refs.currentText()
        self.canvas.hot=name
        part=self.canvas.data['parts'].get(name)
        spec=self.ports.get(name,{})
        self.face.setCurrentIndex(0)
        eligible=False
        if part:
            angle=part['angle']
            self.side.setCurrentIndex(int(part['side']=='B'))
            default={'face':'S'} if part['fp'].startswith('JST_SH_SM') and part['side']=='F' and 'Horizontal' in part['fp'] else {}
            if (spec or default) and angle%90==0:
                self.face.setCurrentIndex(1+FACES.index(facing(spec or default,angle)))
            x,y,r,b=part['box']
            self.width_mm.setValue(spec.get('width',max(r-x,b-y)))
            self.depth.setValue(spec.get('depth',6))
            self.inset.setValue(spec.get('inset',0))
            base=self.owner.base
            eligible=not (base['traces'] or base['vias'] or name in base['preplaced']
                          or self.canvas.reason(name) or name in self.owner.edits
                          or any(p[7] for p in part['pads']) or name in self.profile.get('place',{})
                          or any(name in group for group in self.profile.get('groups',[])))
        for widget in (self.face,self.width_mm,self.depth,self.inset):
            widget.setEnabled(bool(part))
        self.auto.setEnabled(eligible)
        self.auto.setChecked(eligible and spec.get('auto',False))
        self.busy=False
        self.refresh()

    def current(self):
        name=self.refs.currentText()
        i=self.face.currentIndex()-1
        if i<0 or not self.refs.currentIndex():
            return
        angle=self.canvas.data['parts'][name]['angle']
        if angle%90:
            return
        return dict(face=FACES[(i+round(angle/90))%4],width=self.width_mm.value(),
                    depth=self.depth.value(),inset=self.inset.value(),auto=self.auto.isChecked())

    def refresh(self):
        if self.busy:
            return
        self.note.setText(self.t('Свободный SMD · включите «Расстановка»','Loose SMD · enable placement')
                          if self.auto.isEnabled() else self.t('Только проверка положения','Check current position only'))
        self.canvas.update()

    def preview(self):
        spec=None if self.busy else self.current()
        return dict(self.data,ports={**self.ports,self.refs.currentText():spec}) if spec else self.data

    def store(self):
        spec=self.current()
        if not spec:
            self.status.setText(self.t('Выберите деталь и выход. Угол кратен 90°.','Select a part and direction. Use 90° increments.'))
            return False
        self.ports[self.refs.currentText()]=spec
        self.list_rows()
        self.rows.setCurrentRow(len(self.zones)+list(self.ports).index(self.refs.currentText()))
        self.status.setText(self.t('Разъём добавлен в список','Connector added to list'))
        return True

    def finish(self):
        if self.refs.currentIndex() and not self.store():
            return
        validate(self.data)
        self.accept()
