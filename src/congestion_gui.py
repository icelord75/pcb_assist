"""Bilingual, read-only review of estimated routing demand and footprint coverage."""
from PyQt6.QtCore import Qt,QRectF,QPointF
from PyQt6.QtGui import QColor,QBrush,QPen,QPolygonF,QPainterPath
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,
                             QGraphicsScene,QListWidget,QPushButton)
from congestion import forecast
from manual import draft


class ChannelScene(QGraphicsScene):
    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            pos=event.scenePos()
            parent=self.parent()
            step=parent.data['step']
            if parent.path.contains(pos):
                for i,c in enumerate(parent.ranked):
                    if 0<=pos.x()-c['x']<step and 0<=pos.y()-c['y']<step:
                        parent.list.setCurrentRow(i)
                        event.accept()
                        return
        super().mousePressEvent(event)


class Channels(QDialog):
    def __init__(self,owner):
        super().__init__(owner)
        t=self.t=owner.t
        self.setWindowTitle(t('Каналы и плотность','Channels and density'))
        self.resize(1030,720)
        board=draft(owner.base,owner.w.edits)
        self.board=board
        grid=dict(owner.grid)
        if owner.w.layers in (6,8):
            grid['signal_layers']=owner.w.signal_layers
        self.data=forecast(board,owner.w.layers,grid)
        main=QVBoxLayout(self)
        top=QHBoxLayout()
        main.addLayout(top)
        self.mode=QComboBox()
        for key,ru,en in [('load','Загрузка каналов','Channel demand'),
                          ('F','Плотность · верх','Density · top'),
                          ('B','Плотность · низ','Density · bottom')]:
            self.mode.addItem(t(ru,en),key)
        top.addWidget(self.mode)
        top.addStretch()
        for pct in (0,25,50,75,100):
            label=QLabel(f'  {pct}'+('+' if pct==100 else '')+' %  ')
            label.setStyleSheet(f'background:{color(pct/100).name()};color:{"white" if pct<50 else "#0b1921"};padding:5px')
            top.addWidget(label)
        body=QHBoxLayout()
        main.addLayout(body,1)
        self.scene=ChannelScene(self)
        self.map=type(owner.map)()
        self.map.setScene(self.scene)
        self.map.setBackgroundBrush(QBrush(QColor('#091720')))
        self.map.setSceneRect(QRectF(*board['bounds']).adjusted(-1,-1,1,1))
        body.addWidget(self.map,3)
        right=QVBoxLayout()
        body.addLayout(right,2)
        right.addWidget(QLabel(t('Самые загруженные участки · мм','Busiest areas · mm')))
        self.list=QListWidget()
        right.addWidget(self.list,1)
        self.info=QLabel()
        self.info.setWordWrap(True)
        self.info.setMinimumHeight(84)
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        right.addWidget(self.info)
        self.note=QLabel()
        self.note.setWordWrap(True)
        main.addWidget(self.note)
        outside=self.data['outside']
        if outside:
            main.addWidget(QLabel(t('Вне расчёта до расстановки','Excluded until placed')+' · '+', '.join(outside[:16])))
        done=QPushButton(t('Закрыть','Close'))
        done.clicked.connect(self.accept)
        main.addWidget(done)
        self.path=QPainterPath()
        for ring in board['contours']:
            self.path.addPolygon(QPolygonF([QPointF(x,y) for x,y in ring]))
            self.path.closeSubpath()
        self.mode.currentIndexChanged.connect(self.draw)
        self.list.currentRowChanged.connect(self.highlight)
        self.draw()

    def draw(self):
        t=self.t
        self.list.clear()
        self.scene.clear()
        key=self.mode.currentData()
        step=self.data['step']
        self.ranked=sorted(self.data['cells'],key=lambda c:-c[key])
        clip=self.scene.addPath(self.path,QPen(QColor('#92dbe5'),.08))
        clip.setFlag(clip.GraphicsItemFlag.ItemClipsChildrenToShape)
        for i,c in enumerate(self.ranked):
            item=self.scene.addRect(c['x'],c['y'],step,step,QPen(QColor('#193143'),.022),QBrush(color(c[key])))
            item.setParentItem(clip)
            text=f"{c[key]:.0%}    X {c['x']+step/2:.2f}   Y {c['y']+step/2:.2f}"
            item.setToolTip(text+'\n'+', '.join(c['nets'] if key=='load' else c['parts']))
            self.list.addItem(text)
        for ref,part in self.board['parts'].items():
            if ref in self.data['outside'] or key!='load' and part['side']!=key:
                continue
            x,y,u,v=part['box']
            outline=self.scene.addRect(x,y,u-x,v-y,QPen(QColor(235,255,255,115),step*.028))
            outline.setParentItem(clip)
            outline.setAcceptHoverEvents(False)
            if ref and min(u-x,v-y)>step and max(u-x,v-y)>step*2:
                label=self.scene.addSimpleText(ref)
                label.setBrush(QBrush(QColor('#ffffff')))
                r=label.boundingRect()
                scale=min(step*.58/r.height(),(u-x)*.86/r.width())
                label.setScale(scale)
                label.setPos((x+u-r.width()*scale)/2,(y+v-r.height()*scale)/2)
                label.setParentItem(clip)
        self.marker=self.scene.addRect(0,0,step,step,QPen(QColor('#ffffff'),step*.11))
        self.list.setCurrentRow(0)
        self.note.setText(f'{step:g} mm · '+(t(
            'Прогноз до трассировки. 100 % — расчётный спрос равен доступной площади каналов. Возможны обходы.',
            'Pre-route estimate. 100% means demand equals available routing area. Detours are possible.')
            if key=='load' else t('Доля площади под габаритами деталей. Обе стороны показаны сверху.',
                                 'Footprint box coverage. Both sides viewed from above.')))
        self.map.fitInView(self.map.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)

    def highlight(self,i):
        if i<0:
            return
        c=self.ranked[i]
        self.marker.setPos(c['x'],c['y'])
        self.info.setText(self.t('Каналы','Channels')+f" {c['load']:.0%}   F {c['F']:.0%}   B {c['B']:.0%}\n"+
                          self.t('Цепи','Nets')+' · '+(', '.join(c['nets']) or '—')+'\n'+
                          self.t('Детали','Parts')+' · '+(', '.join(c['parts'][:12]) or '—'))


def color(value):
    stops=['#163449','#226b85','#48cfbb','#ffca69','#ff715e']
    a=min(4,max(0,value*4))
    i=min(3,int(a))
    return QColor(*(round(x+(a-i)*(y-x)) for x,y in zip(QColor(stops[i]).getRgb(),QColor(stops[i+1]).getRgb())))
