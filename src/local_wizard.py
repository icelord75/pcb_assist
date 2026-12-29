"""Qt front end for the isolated, routing-driven DIP placement worker."""
from datetime import datetime
import json
from pathlib import Path
import sys

from PyQt6.QtCore import Qt, QProcess, QTimer, QPointF
from PyQt6.QtGui import QColor, QPen, QBrush, QPainter, QPolygonF
from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QFormLayout,QGraphicsView,
    QGraphicsScene,QPushButton,QLabel,QLineEdit,QDoubleSpinBox,QSpinBox,QPlainTextEdit)

import run_workspace
import wizard


TEXT={
    'title':('Улучшить расстановку DIP','Improve DIP placement','DIP-Platzierung optimieren','优化 DIP 布局'),
    'allow':('Разрешить движение','Movable parts','Bewegliche Bauteile','允许移动'),
    'group':('Группы через ;','Groups separated by ;','Gruppen mit ; trennen','用 ; 分隔组'),
    'unlock':('Снять замок на копии','Unlock on copy','Auf Kopie entsperren','在副本上解锁'),
    'step':('Шаг, мм','Pitch, mm','Schritt, mm','步长 mm'),
    'rounds':('Раунды','Rounds','Runden','轮数'),
    'run':('Проверить на копии','Test on copy','Auf Kopie testen','在副本上测试'),
    'stop':('Стоп после попытки','Stop after attempt','Nach Versuch stoppen','本次尝试后停止'),
    'best':('Лучший вариант','Best version','Beste Variante','最佳版本'),
    'folder':('Папка','Folder','Ordner','文件夹'),
    'accept':('Принято','Accepted','Übernommen','已接受'),
    'reject':('Откат','Reverted','Verworfen','已回退'),
    'failed':('Ошибка','Failed','Fehler','出错'),
    'vias':('Переходные','Vias','Vias','过孔'),
    'tip':('Укажи DIP по обозначениям. В группе сохраняются расстояния. Работаем с сохранённой платой.',
           'List DIP references. Groups keep their spacing. Uses the saved board.',
           'DIP-Referenzen eingeben. Gruppen behalten ihre Abstände. Verwendet die gespeicherte Platine.',
           '请输入 DIP 位号。组内相对位置不变。使用已保存的电路板。'),
    'invalid':('Проверь выбор DIP и блокировки','Check DIP selection and locks',
               'DIP-Auswahl und Sperren prüfen','检查 DIP 选择和锁定'),
    'chart':('Лучшая длина, мм · попытки','Best length, mm · attempts',
             'Beste Länge, mm · Versuche','最佳长度 mm · 尝试次数'),
    'ready':('Готово','Done','Fertig','完成'),
    'busy':('Проверка…','Checking…','Prüfung…','检查中…'),
    'single':('Сдвиг или поворот','Move or rotate','Verschieben oder drehen','移动或旋转'),
    'swap':('Обмен','Swap','Tausch','交换'),
    'together':('Группа','Group','Gruppe','组'),
    'zone':('Изменилась внешняя заливка','Outer fill changed','Äußere Füllung geändert','区域外铺铜改变'),
    'opens':('Есть обрывы','Open connections','Offene Verbindungen','存在未连接项'),
    'cost':('Нет выигрыша','No gain','Kein Gewinn','没有改善'),
    'violations':('Новые замечания KiCad','New KiCad issues','Neue KiCad-Hinweise','新增 KiCad 问题'),
    'limited':('Список KiCad полон, сравнить нельзя','KiCad list is full, no comparison',
               'KiCad-Liste ist voll, kein Vergleich','KiCad 列表已满，无法比较'),
    'accepted':('Проверка пройдена','Checks passed','Prüfung bestanden','检查通过'),
    'preview':('Повторить попытку','Replay attempt','Versuch abspielen','回放尝试'),
    'keep':('Оставлен оригинал','Original retained','Original beibehalten','保留原始版本'),
    'blocked':('Нет локального маршрута','No local route','Kein lokaler Weg','无局部路径'),
    'stopped':('Остановлено','Stopped','Angehalten','已停止'),
}


def strings(lang):
    i=('RU','EN','DE','ZH').index(lang)
    return {key:values[i] for key,values in TEXT.items()}


def selections(parts,groups):
    def refs(s):
        return s.replace(',',' ').split()
    return refs(parts),[refs(g) for g in groups.split(';') if g.strip()]


class Preview(QGraphicsView):
    def __init__(self,data):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setBackgroundBrush(QColor('#091922'))
        self.parts={}
        self.data=data
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.tick)
        for ring in data['contours']:
            self.scene().addPolygon(QPolygonF([QPointF(*p) for p in ring]),QPen(QColor('#4cd8c6'),.18))
        for ref,f in data['parts'].items():
            l,t,r,b=f['box']
            p=self.scene().addRect(l,t,r-l,b-t,QPen(QColor('#081a23'),.1),QBrush(QColor('#345969')))
            p.setToolTip(ref)
            p.setTransformOriginPoint(*f['xy'])
            self.parts[ref]=p
        self.extent=self.scene().itemsBoundingRect().adjusted(-2,-2,2,2)
        self.poses={}
        self.reset()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.fitInView(self.extent,Qt.AspectRatioMode.KeepAspectRatio)

    def reset(self):
        self.timer.stop()
        for ref,item in self.parts.items():
            item.setPos(0,0)
            item.setRotation(0)
            item.setBrush(QColor('#345969'))
            item.setZValue(0)
        if self.poses:
            self.moves=self.poses
            self.frame(1)

    def animate(self,moves):
        self.reset()
        self.moves=moves
        self.n=0
        self.frame(0)
        self.timer.start(25)

    def tick(self):
        self.n+=1
        self.frame(self.n/30)
        if self.n>=30:
            self.timer.stop()

    def frame(self,t):
        t=t*t*(3-2*t)
        for r,m in self.moves.items():
            f=self.data['parts'][r]
            p=self.parts[r]
            x,y,a=m['start']
            u,v,c=m['target']
            p.setZValue(1)
            p.setBrush(QColor('#ffb859' if t<1 else '#51ddc6'))
            p.setPos(x+(u-x)*t-f['xy'][0],y+(v-y)*t-f['xy'][1])
            p.setRotation(f.get('angle',a)-a-((c-a+180)%360-180)*t)


class LocalDialog(QDialog):
    def __init__(self,owner):
        super().__init__(owner)
        self.owner=owner
        self.w=owner.w
        tr=self.trs=strings(self.w.lang)
        self.setWindowTitle(tr['title'])
        self.resize(920,600)
        root=QVBoxLayout(self)
        root.addWidget(QLabel(tr['tip']))
        split=QHBoxLayout()
        root.addLayout(split,1)
        self.preview=Preview(owner.base)
        split.addWidget(self.preview,3)
        controls=QVBoxLayout()
        split.addLayout(controls,2)
        form=QFormLayout()
        controls.addLayout(form)
        self.parts,self.groups,self.unlock=QLineEdit(),QLineEdit(),QLineEdit()
        self.parts.setPlaceholderText('U1 U2 U3 U4')
        self.groups.setPlaceholderText('U1 U2; U3 U4')
        self.step=QDoubleSpinBox()
        self.step.setRange(.05,5)
        self.step.setSingleStep(.05)
        self.step.setValue(.25)
        self.rounds=QSpinBox()
        self.rounds.setRange(1,30)
        self.rounds.setValue(2)
        for key,item in [('allow',self.parts),('group',self.groups),('unlock',self.unlock),
                         ('step',self.step),('rounds',self.rounds)]:
            form.addRow(tr[key],item)
        self.score=QLabel()
        controls.addWidget(self.score)
        controls.addWidget(QLabel(tr['chart']))
        self.graph=QGraphicsView()
        self.graph.setScene(QGraphicsScene(self))
        self.graph.setMaximumHeight(120)
        controls.addWidget(self.graph)
        replay=QHBoxLayout()
        self.index=QSpinBox()
        self.index.setRange(1,1)
        replay.addWidget(self.index)
        self.play=QPushButton(tr['preview'])
        self.play.clicked.connect(self.replay)
        self.play.setEnabled(False)
        replay.addWidget(self.play)
        controls.addLayout(replay)
        self.log=QPlainTextEdit()
        self.log.setReadOnly(True)
        controls.addWidget(self.log)
        actions=QHBoxLayout()
        root.addLayout(actions)
        self.proc=QProcess(self)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.read)
        self.proc.finished.connect(self.finish)
        self.proc.errorOccurred.connect(self.error)
        self.buttons={}
        for key,fn in [('run',self.start),('stop',self.stop),('best',self.open_best),('folder',self.folder)]:
            btn=QPushButton(tr[key])
            actions.addWidget(btn)
            btn.clicked.connect(fn)
            self.buttons[key]=btn
            btn.setEnabled(key=='run')
        self.buttons['run'].setObjectName('primary')
        self.out=None
        self.points=[]
        self.history=[]

    def start(self):
        refs,groups=selections(self.parts.text(),self.groups.text())
        unlock=selections(self.unlock.text(),'')[0]
        blocked=self.w.profile_locks|set(self.w.edits)
        if (not refs or not set(refs)<=self.preview.parts.keys() or set(refs)&blocked
                or not set(unlock)<=set(refs) or self.w.edits or self.w.contact_refs
                or (set(refs)&set(self.owner.base.get('protected_refs',[])))-set(unlock)):
            self.log.appendPlainText(self.trs['invalid'])
            return
        try:
            wizard.verify_inputs(wizard.inputs(self.w),self.owner.hashes)
        except (ValueError,OSError) as e:
            self.log.appendPlainText(str(e))
            return
        self.out=run_workspace.results()/datetime.now().strftime('local-%Y%m%d-%H%M%S-%f')
        self.log.clear()
        self.preview.poses={}
        self.preview.reset()
        self.points=[]
        self.history=[]
        self.play.setEnabled(False)
        self.graph.scene().clear()
        self.score.setText(self.trs['busy'])
        args=['-B',str(Path(__file__).with_name('local_placement.py')),str(self.w.src),str(self.out),
              '--step',str(self.step.value()),'--rounds',str(self.rounds.value()),'--allow',*refs]
        if unlock:
            args+=['--unlock',*unlock]
        for g in groups:
            args+=['--group',*g]
        for key,button in self.buttons.items():
            button.setEnabled(key=='stop')
        self.proc.start(sys.executable,args)

    def read(self):
        while self.proc.canReadLine():
            line=bytes(self.proc.readLine()).decode('utf8','replace').strip()
            if not line.startswith('@@'):
                self.log.appendPlainText(line)
                continue
            event=json.loads(line[2:])
            stage=event['stage']
            if stage=='attempt':
                self.preview.animate(event['moves'])
                key='together' if event['kind']=='group' else event['kind']
                self.log.appendPlainText(f"{event['index']} · {self.trs[key]} · "+', '.join(event['moves']))
            if stage=='result':
                self.history.append(event)
                if event['accepted']:
                    self.preview.poses.update(event['moves'])
                self.preview.reset()
                why=event['reason']
                message=self.trs.get('blocked' if why.startswith('Local router exit') else why,why)
                self.log.appendPlainText(self.trs['accept' if event['accepted'] else 'reject']+' · '+message)
            if stage in ('original','result'):
                m=event.get('score',event.get('metrics'))
                self.score.setText(f"{self.trs['vias']} {m['vias']}   ·   {m['mm']:.2f} mm")
                self.points.append(m['mm'])
                self.chart()
            if stage=='finish':
                if event['stopped']:
                    self.log.appendPlainText(self.trs['stopped'])
                if Path(event['best']).parts[0]=='original':
                    self.log.appendPlainText(self.trs['keep'])

    def replay(self):
        n=self.index.value()-1
        self.preview.poses={}
        for item in self.history[:n]:
            if item['accepted']:
                self.preview.poses.update(item['moves'])
        self.preview.animate(self.history[n]['moves'])

    def chart(self):
        scene=self.graph.scene()
        scene.clear()
        lo,hi=min(self.points),max(self.points)
        last=None
        for i,n in enumerate(self.points):
            x=300*i/max(1,len(self.points)-1)
            y=70*(hi-n)/(hi-lo) if hi>lo else 35
            if last:
                scene.addLine(*last,x,y,QPen(QColor('#33b7aa'),2))
            scene.addEllipse(x-3,y-3,6,6,QPen(QColor('#259b91')),QBrush(QColor('#4ee8c9')))
            last=(x,y)
        self.graph.fitInView(-6,-6,312,82,Qt.AspectRatioMode.KeepAspectRatio)

    def stop(self):
        if self.out and self.out.exists():
            (self.out/'stop').touch(exist_ok=True)
            self.buttons['stop'].setEnabled(False)

    def error(self,*_):
        self.log.appendPlainText(self.proc.errorString())
        if self.proc.state()==QProcess.ProcessState.NotRunning:
            self.finish(1)

    def finish(self,code,*_):
        self.read()
        self.preview.reset()
        ready=code==0 and (self.out/'result.json').is_file()
        self.buttons['best'].setEnabled(ready)
        self.buttons['folder'].setEnabled(self.out.exists())
        self.buttons['run'].setEnabled(True)
        self.buttons['stop'].setEnabled(False)
        self.index.setRange(1,max(1,len(self.history)))
        self.play.setEnabled(bool(self.history))
        self.log.appendPlainText(self.trs['ready' if ready else 'failed'])

    def folder(self):
        self.w.open_path(self.out)

    def open_best(self):
        self.w.open_path(self.out/json.loads((self.out/'result.json').read_text())['best'])

    def reject(self):
        if self.proc.state()!=QProcess.ProcessState.NotRunning:
            self.stop()
            return
        super().reject()
