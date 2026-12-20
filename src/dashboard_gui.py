"""Run and board inspection. No KiCad bindings in the desktop process."""
from collections import Counter,defaultdict
import json
from pathlib import Path
import sys

from PyQt6.QtCore import Qt,QProcess,QPointF,QRectF,QTimer
from PyQt6.QtGui import QTransform,QBrush,QColor,QPainter,QPainterPath,QPen
from PyQt6.QtWidgets import (QToolTip,QComboBox,QDialog,QGraphicsScene,QGraphicsView,
    QHBoxLayout,QLabel,QLineEdit,QListWidget,QListWidgetItem,QPushButton,QVBoxLayout,QWidget)
from dashboard import outline
from dc_gui import Map
from net_pick import pad_path

KINDS={
    'width':('#ffac63','Сужения','Neckdowns'),
    'via':('#bd9bff','Пары переходных','Via pairs'),
    'busy':('#54daca','Плотные участки','Congestion'),
    'error':('#ff707a','Ошибки DRC','DRC errors'),
    'open':('#ff70ca','Обрывы','Opens'),
    'warning':('#f5d269','Предупреждения','Warnings'),
}


def label(box,text,color='#a6bacb',size=13):
    item=QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setStyleSheet(f'color:{color};font-size:{size}px;background:transparent')
    box.addWidget(item)
    return item


def button(box,text,callback):
    b=QPushButton(text)
    b.setAutoDefault(False)
    b.clicked.connect(callback)
    box.addWidget(b)
    return b


def pen(color,width=0):
    return QPen(QColor(color),width,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap)


def path_for(segments):
    path=QPainterPath()
    for x,y,u,v in segments:
        path.moveTo(x,y)
        path.lineTo(u,v)
    return path


class BoardMap(Map):
    def __init__(self,dialog):
        super().__init__()
        self.dialog=dialog
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setBackgroundBrush(QColor('#09141c'))
        self.points=[]
        self.highlight=None

    def draw(self,board,layer):
        scene=self.scene()
        scene.clear()
        self.highlight=None
        self.points=[]
        self.mask=outline(board)
        scene.addPath(self.mask,pen('#4da499',.04),QBrush(QColor('#112f36')))
        x,y,w,h=board['bounds']
        self.setSceneRect(QRectF(x,y,w,h).adjusted(-w*.04,-h*.04,w*.04,h*.04))
        groups=defaultdict(list)
        for _,l,x,y,u,v,width in board['traces']:
            if not layer or layer==l:
                groups[l,width].append((x,y,u,v))
        stack=board.get('stack') or sorted({l for l,_ in groups})
        for (l,width),segments in groups.items():
            color='#91684b' if l==stack[0] else '#396ba0' if l==stack[-1] else '#598468'
            scene.addPath(path_for(segments),pen(color,width))
        pads=QPainterPath()
        pads.setFillRule(Qt.FillRule.WindingFill)
        holes=QPainterPath()
        for ref,shapes in board.get('pad_shapes',{}).items():
            for pad,shape in zip(board['parts'][ref]['pads'],shapes):
                layers=shape['layers']
                if layers and (not layer or layer in layers):
                    pads.addPath(pad_path(layers[layer or next(iter(layers))]))
                dx,dy=shape['drill']
                if dx and dy:
                    hole=QPainterPath()
                    hole.addRoundedRect(QRectF(-dx/2,-dy/2,dx,dy),min(dx,dy)/2,min(dx,dy)/2)
                    holes.addPath(QTransform().translate(*pad[2:4]).rotate(-pad[6]).map(hole))
        no=QPen(Qt.PenStyle.NoPen)
        scene.addPath(pads,no,QBrush(QColor('#709b99')))
        vias=QPainterPath()
        for i,(_,x,y) in enumerate(board['vias']):
            if layer and board.get('via_layers') and layer not in board['via_layers'][i]:
                continue
            diameter,drill=board['via_sizes'][i]
            vias.addEllipse(QPointF(x,y),diameter/2,diameter/2)
            holes.addEllipse(QPointF(x,y),drill/2,drill/2)
        scene.addPath(vias,no,QBrush(QColor('#d6b77d')))
        scene.addPath(holes,no,QBrush(QColor('#09141c')))

    def markers(self,rows):
        for item in self.points:
            self.scene().removeItem(item)
        self.points=[]
        self.select(None)
        for r in rows:
            color=QColor(KINDS[r['kind']][0])
            x,y=r['x'],r['y']
            shape=QPainterPath()
            if r['kind']=='busy':
                size=r['size']
                shape.addRect(QRectF(x-size/2,y-size/2,size,size))
                shape=shape.intersected(self.mask)
                color.setAlpha(105)
                item=self.scene().addPath(shape,pen('#54daca',.07),QBrush(color))
            else:
                shape.addEllipse(QPointF(),4,4)
                item=self.scene().addPath(shape,pen('#101821',1),QBrush(color))
                item.setPos(x,y)
                item.setFlag(item.GraphicsItemFlag.ItemIgnoresTransformations)
            self.points.append(item)

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            hit=[]
            for i,r in enumerate(self.dialog.visible_rows):
                pos=self.mapFromScene(QPointF(r['x'],r['y']))
                diff=event.position()-QPointF(pos)
                distance=max(abs(diff.x()),abs(diff.y()))
                if distance<=max(7,r.get('size',0)*self.transform().m11()/2):
                    hit.append((distance,i))
            if hit:
                idx=min(hit)[1]
                if self.dialog.list.currentRow()==idx:
                    self.dialog.focus_row(idx)
                else:
                    self.dialog.list.setCurrentRow(idx)
                event.accept()
                return
        super().mousePressEvent(event)

    def select(self,row):
        if self.highlight:
            self.scene().removeItem(self.highlight)
            self.highlight=None
        if row is None:
            return
        x,y=row['x'],row['y']
        path=path_for(row.get('segments',[]))
        radius=row.get('size',.8)*.55
        path.addEllipse(QPointF(x,y),radius,radius)
        self.highlight=self.scene().addPath(path,pen('#ffffff',.09))
        self.highlight.setZValue(10)
        frame=path.boundingRect().adjusted(-2,-2,2,2)
        self.fitInView(frame,Qt.AspectRatioMode.KeepAspectRatio)
        self.centerOn(frame.center())


class Trend(QWidget):
    def __init__(self,rows,column,t):
        super().__init__()
        self.rows=rows
        self.t=t
        self.column=column
        self.setFixedHeight(66)
        self.setMouseTracking(True)

    def plot_point(self,i):
        v=self.rows[i][self.column]
        return QPointF(5+(self.width()-10)*i/max(1,len(self.rows)-1),
                       60-52*v/self.maximum)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(pen('#284354',1))
        for y in (8,34,60):
            p.drawLine(5,y,self.width()-5,y)
        self.maximum=max(1,max(row[self.column] for row in self.rows))
        path=QPainterPath()
        for i in range(len(self.rows)):
            point=self.plot_point(i)
            (path.lineTo if i else path.moveTo)(point)
        color='#60dfbd' if self.column==1 else '#65bafa'
        p.setPen(pen(color,2))
        p.drawPath(path)
        p.setBrush(QColor(color))
        p.drawEllipse(point,3,3)

    def mouseMoveEvent(self,event):
        x=(event.position().x()-5)/max(1,self.width()-10)
        i=round(max(0,min(1,x))*(len(self.rows)-1))
        n,points,nets=self.rows[i]
        text=self.t('Проход {count} · точек {points} · цепей {nets}',
                    'Pass {count} · {points} points · {nets} nets').format(count=n+1,points=points,nets=nets)
        QToolTip.showText(event.globalPosition().toPoint(),text,self)


class Dashboard(QDialog):
    def __init__(self,parent,t,request=None):
        super().__init__(parent)
        self.t=t
        self.setWindowTitle(t('Итоги и карта','Dashboard'))
        self.resize(1140,765)
        self.box=QVBoxLayout(self)
        self.info=label(self.box,t('Чтение копии и проверка KiCad…','Reading copy and running KiCad checks…'))
        self.info.setWordWrap(True)
        self.proc=None
        if request:
            self.proc=QProcess(self)
            self.proc.finished.connect(self.finished_read)
            self.proc.errorOccurred.connect(lambda _:self.info.setText(self.proc.errorString()))
            self.proc.start(sys.executable,['-B',str(Path(__file__).with_name('dashboard.py'))])
            self.proc.write((json.dumps(request)+'\n').encode())
            self.proc.closeWriteChannel()

    def reject(self):
        if self.proc and self.proc.state()!=QProcess.ProcessState.NotRunning:
            self.proc.finished.disconnect(self.finished_read)
            self.proc.kill()
            self.proc.waitForFinished(2000)
        super().reject()

    def finished_read(self,code,*_):
        raw=bytes(self.proc.readAllStandardOutput()).splitlines()
        try:
            if code:
                raise ValueError(bytes(self.proc.readAllStandardError()).decode(errors='replace')[-600:])
            self.populate(json.loads(next(line[11:] for line in raw if line.startswith(b'@dashboard '))))
        except (StopIteration,ValueError,TypeError,KeyError,IndexError) as exc:
            self.info.setText(self.t('Не удалось собрать данные. ','Could not load data. ')+str(exc))

    def populate(self,data):
        self.data=data
        self.board=data['board']
        t=self.t
        self.info.hide()
        top=QHBoxLayout()
        self.box.addLayout(top)
        label(top,data['name'],'#e5f5ff',20)
        top.addStretch()
        subtitle=t('Открытая плата','Opened board')
        if data['result']:
            subtitle=t('Результат','Result')
            if data['before']:
                subtitle=(t('Начало запуска','Run input') if data['stage']=='source' else
                          t('Вход этапа','Stage input'))+'   →   '+subtitle
        if data['seed'] is not None:
            subtitle+='   ·   Seed '+str(data['seed'])
        label(top,subtitle,'#72ddc8',15)
        strip=QHBoxLayout()
        self.box.addLayout(strip)
        for key,ru,en in [('length','Длина, мм','Length, mm'),('vias','Переходные','Vias'),
                          ('bends','Изгибы','Bends'),('opens','Обрывы','Opens'),
                          ('errors','Ошибки DRC','DRC errors'),('warnings','Предупреждения','Warnings'),
                          ('parity','По схеме','Parity issues')]:
            panel=QWidget()
            panel.setStyleSheet('background:#162834;border-radius:8px')
            strip.addWidget(panel,1)
            box=QVBoxLayout(panel)
            label(box,t(ru,en))
            value=data['after'][key]
            old=(data['before'] or {}).get(key)
            color='#f7a57b' if value and key in ('errors','opens','parity') else '#e5f5ff'
            label(box,'—' if value is None else str(value),color,21)
            if data['before']:
                delta='—'
                if old is not None and value is not None:
                    delta=t('Было ','Was ')+str(old)
                    if value!=old:
                        delta+='  '+(f'{value-old:+.2f}' if key=='length' else f'{value-old:+d}')
                label(box,delta,'#9dbcd0',12).setToolTip(t('До и изменение','Before and delta'))
        body=QHBoxLayout()
        self.box.addLayout(body,1)
        left=QVBoxLayout()
        right=QVBoxLayout()
        body.addLayout(left,3)
        body.addLayout(right,2)
        tools=QHBoxLayout()
        left.addLayout(tools)
        self.layer=QComboBox()
        self.layer.addItem(t('Все слои','All layers'),'')
        for l in self.board.get('stack') or sorted({a[1] for a in self.board['traces']}):
            self.layer.addItem(l,l)
        tools.addWidget(self.layer)
        self.find=QLineEdit()
        self.find.setPlaceholderText(t('Цепь или тип DRC…','Net or DRC type…'))
        tools.addWidget(self.find,1)
        self.map=BoardMap(self)
        button(tools,t('Вписать','Fit'),self.map.fit)
        left.addWidget(self.map,1)
        self.filter=QComboBox()
        counts=Counter(r['kind'] for r in data['rows'])
        self.filter.addItem(t('Все отметки','All markers')+f"  ·  {len(data['rows'])}",'')
        for key,(color,ru,en) in KINDS.items():
            self.filter.addItem(t(ru,en)+f'  ·  {counts[key]}',key)
            self.filter.setItemData(self.filter.count()-1,QColor(color),Qt.ItemDataRole.ForegroundRole)
        right.addWidget(self.filter)
        legend=QHBoxLayout()
        left.addLayout(legend)
        for key in ('width','via','busy'):
            color,ru,en=KINDS[key]
            badge=button(legend,f'{t(ru,en)}  {counts[key]}',
                         lambda _,k=key:self.filter.setCurrentIndex(self.filter.findData(k)))
            badge.setStyleSheet(f'color:{color};padding:4px;font-size:12px')
        self.list=QListWidget()
        self.list.setStyleSheet('QListWidget{font:13px "DejaVu Sans"} QListWidget::item{padding:6px;border-bottom:1px solid #1d3441} QListWidget::item:selected{background:#214653}')
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        right.addWidget(self.list,1)
        self.details=label(right,'','#dce9ee')
        self.details.setWordWrap(True)
        self.details.setMinimumHeight(54)
        passes=data['passes']
        if passes:
            label(right,t('Конфликты по проходам','Routing conflicts')+f'  ·  {len(passes)}')
            charts=QHBoxLayout()
            right.addLayout(charts)
            for col,name in [(1,t('Точки','Points')),(2,t('Цепи','Nets'))]:
                pane=QVBoxLayout()
                charts.addLayout(pane,1)
                label(pane,f'{name}   {passes[0][col]} → {passes[-1][col]}',
                      '#60dfbd' if col==1 else '#65bafa')
                pane.addWidget(Trend(passes,col,t))
        else:
            label(right,t('Журнал проходов отсутствует','No routing pass log'))
        note=label(self.box,t('Сужения, пары переходных и плотность — оценки геометрии. Проверьте их перед правками. Прочерк означает отсутствие данных.',
                              'Neckdowns, via pairs and congestion are geometry estimates. Check before editing. A dash indicates unavailable data.'))
        note.setWordWrap(True)
        self.layer.currentIndexChanged.connect(self.redraw)
        self.filter.currentIndexChanged.connect(self.refresh)
        self.find.textChanged.connect(self.refresh)
        self.list.currentRowChanged.connect(self.focus_row)
        self.redraw()
        QTimer.singleShot(0,self.map.fit)

    def redraw(self):
        self.map.draw(self.board,self.layer.currentData())
        self.refresh()

    def refresh(self):
        t=self.t
        kind=self.filter.currentData()
        layer=self.layer.currentData()
        query=self.find.text().strip().casefold()
        self.list.clear()
        self.visible_rows=[]
        for r in self.data['rows']:
            k=r['kind']
            if (kind and kind!=k) or (layer and layer not in (r.get('layer'),r.get('other'))):
                continue
            title=t(*KINDS[k][1:])
            what=r.get('net',r.get('label',''))
            if k=='busy':
                what=f"{len(r['nets'])} "+t('цепей','nets')+f" · {100*r['load']:.0f}%"
            if query and query not in (what+' '+' '.join(r.get('nets',[]))+' '+title).casefold():
                continue
            line=f"{title}  ·  {what}  ·  "+r.get('layer','KiCad')+f"  ({r['x']:.2f}, {r['y']:.2f})"
            item=QListWidgetItem(line)
            item.setForeground(QColor(KINDS[k][0]))
            item.setToolTip(line)
            self.list.addItem(item)
            self.visible_rows.append(r)
        self.map.markers(self.visible_rows)
        self.map.fit()
        self.details.setText(t('Выберите точку на карте или строку в списке.','Select a marker or a list item.')
                             if self.visible_rows else t('Нет отметок по фильтру','No matching markers'))

    def focus_row(self,i):
        if i<0:
            return
        r=self.visible_rows[i]
        self.map.select(r)
        t=self.t
        text=r.get('description','')
        if r['kind']=='width':
            goal=t('Цель','Target') if r['goal'] else t('Рядом','Adjacent')
            text=t('Ширина ','Width ')+f"{r['width']:g} mm   ·   {goal} {r['limit']:g} mm   ·   "+t('Длина ','Length ')+f"{r['mm']:.2f} mm"
            if r['locked']:
                text+='  ·  '+t('Закреплено','Locked')
        elif r['kind']=='via':
            text=f"{r['other']} → {r['layer']} → {r['other']}   ·   {r['mm']:.2f} mm"
        elif r['kind']=='busy':
            text=f"{r['size']} × {r['size']} mm   ·   "+', '.join(r['nets'])
        self.details.setText(text)
