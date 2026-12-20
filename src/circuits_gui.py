"""Read-only view shared by an opened PCB and the Wizard result."""
from datetime import datetime
import json
from pathlib import Path
import sys
from PyQt6.QtCore import Qt,QProcess,QRectF,QUrl
from PyQt6.QtGui import QColor,QBrush,QPen,QPainter,QDesktopServices
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,
    QTableWidget,QTableWidgetItem,QHeaderView,QGraphicsView,QGraphicsScene)
from circuits_report import LABELS


class CircuitView(QGraphicsView):
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self.scene():
            self.fitInView(self.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)


class Circuits(QDialog):
    def __init__(self,w,folder=None):
        super().__init__(w)
        self.t=t=w.t
        self.owner=w
        self.board=w.active if folder else w.base
        self.folder=folder
        self.proc=None
        self.setWindowTitle(t('Кварцы и преобразователи','Crystals and converters'))
        self.resize(1120,670)
        layout=QVBoxLayout(self)
        self.note=QLabel(t('Сверяю схему и дорожки на копии…','Comparing schematic and copper on a copy…'))
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        body=QHBoxLayout()
        layout.addLayout(body,1)
        self.table=QTableWidget(0,6)
        self.table.setHorizontalHeaderLabels([t('Узел','Block'),t('Ветвь','Branch'),t('Выводы','Pins'),
                                              t('Прямая','Direct'),t('Медь','Copper'),'Via'])
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setMinimumSectionSize(45)
        body.addWidget(self.table,3)
        self.scene=QGraphicsScene(self)
        self.view=CircuitView(self.scene)
        self.view.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.view.setBackgroundBrush(QBrush(QColor('#091720')))
        body.addWidget(self.view,2)
        self.info=QLabel()
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        layout.addWidget(self.info)
        bar=QHBoxLayout()
        layout.addLayout(bar)
        bar.addWidget(QLabel(t('мм · F оранжевый, B голубой, внутренние зелёные. ? — путь неизвестен, заливки не учтены.',
                               'mm · F orange, B blue, inner green. ? means unknown path, pours excluded.')))
        bar.addStretch()
        self.html=QPushButton(t('HTML-отчёт','HTML report'))
        self.html.clicked.connect(self.open_html)
        self.html.setEnabled(False)
        bar.addWidget(self.html)
        close=QPushButton(t('Закрыть','Close'))
        close.clicked.connect(self.reject)
        bar.addWidget(close)
        self.table.currentCellChanged.connect(self.select)
        if folder:
            self.loaded(0)
        else:
            self.folder=w.output/('circuits-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
            self.proc=QProcess(self)
            self.proc.finished.connect(self.loaded)
            self.proc.errorOccurred.connect(lambda _:self.note.setText(self.proc.errorString()))
            self.proc.start(sys.executable,['-B',str(Path(__file__).with_name('circuits.py')),
                                            str(w.src),str(self.folder),w.base['sha256']])

    def open_html(self):
        url=QUrl.fromLocalFile(str(self.folder/'index.html'))
        url.setFragment(self.owner.lang.lower())
        QDesktopServices.openUrl(url)

    def loaded(self,code,*args):
        t=self.t
        try:
            if code:
                raise ValueError(bytes(self.proc.readAllStandardError()).decode(errors='replace')[-460:])
            report=json.loads((self.folder/'circuits.json').read_text())
        except (OSError,ValueError) as exc:
            self.note.setText(t('Ошибка анализа · ','Analysis failed · ')+str(exc))
            return
        self.html.setEnabled(True)
        self.rows=[]
        self.branch_by_row={}
        notes=[]
        for group in report['groups']:
            ref=group['ref']
            if group['missing']:
                notes.append(ref+' · '+', '.join(t(*LABELS[k]) for k in group['missing']))
            for branch in group['branches']:
                for index in branch['indices']:
                    self.branch_by_row[len(self.rows)+index]=branch
            for p in group['paths']:
                labels=[ref,t(*LABELS[p['kind']]),p['a']+' → '+p['b'],p['direct'],p['mm'],p['vias']]
                self.rows.append((labels,p))
            for hit in group['near']:
                self.rows.append(([ref,t('Соседство','Proximity'),hit['layer'],'—','—','—'],hit))
        text=t('Узлов','Blocks')+f" · {len(report['groups'])}     "+t('Проверить','Review')+f" · {report['review']}"
        if not report['groups']:
            text=t('Подходящих узлов не распознано','No supported circuits recognized')
        if notes or report['skipped']:
            text+=t('   Неполные данные · ','   Incomplete data · ')+', '.join(notes+report['skipped'])
        self.note.setText(text)
        self.table.setRowCount(len(self.rows))
        for i,(labels,p) in enumerate(self.rows):
            for j,value in enumerate(labels):
                item=QTableWidgetItem(str(value if value is not None else '?'))
                item.setToolTip(' · '.join(t(*LABELS[k]) for k in p.get('flags',[])))
                if p.get('flags') or 'other' in p:
                    item.setForeground(QColor('#ffca72'))
                self.table.setItem(i,j,item)
        if self.rows:
            self.table.selectRow(0)

    def select(self,i,*args):
        if i<0:
            return
        t=self.t
        _,p=self.rows[i]
        self.scene.clear()
        lines=[]
        holes=[]
        if 'other' in p:
            lines=[(*p['focus'],'#ff718a'),(*p['neighbor'],'#ffca72')]
            points=p['focus']+p['neighbor']
            text=p['net']+' / '+p['other']+t(' · зазор',' · gap')+f" {p['gap']:.3f} mm"
        else:
            trace=p['trace']
            points=[p['start'],p['end']]+[a[1:] for a in trace]
            text=p['net']+'   '+', '.join(t(*LABELS[k]) for k in p['flags'])
            if trace:
                lines.extend([(p['start'],trace[0][1:],'#adbac6'),(p['end'],trace[-1][1:],'#adbac6')])
            for a,b in zip(trace,trace[1:]):
                if a[0]!=b[0]:
                    holes.append(a[1:])
                else:
                    lines.append((a[1:],b[1:],{'F.Cu':'#f39b64','B.Cu':'#74b8ff'}.get(a[0],'#a6d977')))
            if trace:
                text+='   ·   '+t('Слои','Layers')+' '+', '.join(dict.fromkeys(a[0] for a in trace))
            branch=self.branch_by_row.get(i)
            if branch:
                total=(t('возврат не определён','return unknown') if branch['mm'] is None
                       else f"{branch['mm']:.3f} mm, {branch['vias']} via")
                text+='   ·   '+branch['ref']+t(' · обе ветви ', ' · both branches ')+total
        self.info.setText(text)
        xs,ys=zip(*points)
        area=QRectF(min(xs)-1.5,min(ys)-1.5,max(xs)-min(xs)+3,max(ys)-min(ys)+3)
        self.view.setSceneRect(area)
        for part in self.board['parts'].values():
            x,y,u,v=part['box']
            if area.intersects(QRectF(x,y,u-x,v-y)):
                self.scene.addRect(x,y,u-x,v-y,QPen(QColor('#375865'),.034))
                for _,_,x,y,w,h,angle,*_ in part['pads']:
                    obj=self.scene.addRect(-w/2,-h/2,w,h,QPen(Qt.PenStyle.NoPen),QBrush(QColor(90,140,160,65)))
                    obj.setPos(x,y)
                    obj.setRotation(-angle)
        for a,b,color in lines:
            self.scene.addLine(*a,*b,QPen(QColor(color),.105))
        for x,y in holes:
            self.scene.addEllipse(x-.17,y-.17,.34,.34,QPen(QColor('#ffca72'),.08))
        if 'other' not in p:
            for name,point in [('a','start'),('b','end')]:
                x,y=p[point]
                self.scene.addEllipse(x-.12,y-.12,.24,.24,QPen(QColor('#68e2c7'),.1))
                label=self.scene.addSimpleText(p[name])
                label.setScale(min(area.width(),area.height())*.0025)
                label.setBrush(QBrush(QColor('white')))
                label.setPos(x-label.boundingRect().width()*label.scale()/2,y+.18)
        self.view.fitInView(area,Qt.AspectRatioMode.KeepAspectRatio)

    def reject(self):
        if self.proc and self.proc.state()!=QProcess.ProcessState.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(2000)
        super().reject()
