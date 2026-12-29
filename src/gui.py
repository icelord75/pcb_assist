#!/usr/bin/env python3
"""Local PCB Assist desktop. KiCad is loaded only by gui_worker.py."""
from ui_language import LANGUAGES, translate
from project_paths import ASSETS, ROOT, SRC
import desktop_runtime
import crash_report
import live_race
import net_answers
import demos
import drc_key
import desktop_options
import artwork
import board_frame
import busy
import viewer3d
import copy
from manual import draft, pose
from net_pick import candidates as net_hits, pad_path
import hashlib
import replace_gui
import route_note
import run_history
import run_state
import run_workspace
from datetime import datetime
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time
from PyQt6.QtCore import Qt, QTimer, QEasingCurve, QVariantAnimation, QProcess, QProcessEnvironment, QPointF, QRectF, QSettings, QUrl
from PyQt6.QtGui import (QPainter, QPainterPath, QColor, QPen, QIcon, QFont,
                         QDesktopServices, QKeySequence)
from PyQt6.QtWidgets import (QApplication, QWidget, QLabel, QFrame, QVBoxLayout,
    QHBoxLayout, QGridLayout, QPushButton, QCheckBox, QSpinBox,
    QLineEdit, QProgressBar, QComboBox, QFileDialog, QPlainTextEdit, QMessageBox, QSplitter,
    QSizePolicy, QScrollArea, QDialog, QDialogButtonBox, QListWidget, QMenu)

HOME=ROOT
COLORS={'In3.Cu':'#ee87ba','In4.Cu':'#67dfd1','In5.Cu':'#e5cc62','In6.Cu':'#d69e85','F.Cu':'#f1a663','In1.Cu':'#c59aff','In2.Cu':'#bee075','B.Cu':'#64afff'}
STYLE="""
QWidget {background:#0c141e;color:#dce6ee;font:13px 'DejaVu Sans'}
QFrame#panel {background:#131f2c;border:1px solid #263848;border-radius:12px}
QFrame#panel QLabel,QCheckBox {background:transparent}
QLabel#brand {font-size:21px;font-weight:700}
QLabel#head {font-weight:700;font-size:14px}
QLabel#muted {color:#93aabd;font-size:12px}
QLabel#value {font-size:21px;font-weight:700;color:#73e4ca}
QLabel#tag {font-size:12px;font-weight:700;background:#173d40;color:#8defdb;border-radius:7px;padding:6px 10px}
QPushButton,QComboBox,QLineEdit,QSpinBox,QToolButton {background:#1d3041;border:1px solid #304658;border-radius:7px;padding:7px}
QPushButton:hover,QToolButton:hover {border-color:#50bda8;background:#233d4d}
QPushButton:checked {color:#75edd5;border-color:#338a83;background:#15413f}
QPushButton#primary {background:#65dfc2;color:#092627;font-weight:700;padding:11px}
QPushButton#primary:hover {background:#88f4d9}
QPushButton#stop {color:#ff9a8b}
QPushButton:disabled,QPushButton#primary:disabled,QPushButton#stop:disabled,QComboBox:disabled,QCheckBox:disabled,QSpinBox:disabled {background:transparent;color:#617485;border-color:#2b3a47}
QCheckBox {spacing:9px;padding:3px}
QCheckBox::indicator {width:15px;height:15px;border:1px solid #456277;border-radius:4px;background:#0c1823}
QCheckBox::indicator:checked {background:#61dcc0;image:url(CHECK)}
QCheckBox::indicator:checked:disabled {background:#536f76}
QPlainTextEdit,QListWidget {background:#0b151f;border:1px solid #253747;border-radius:7px;padding:5px;color:#adbfce;font:12px monospace}
QListWidget::item:selected {background:#20545a;color:white}
QSplitter::handle {background:#0c141e}
QToolTip {background:#203548;color:white;border:1px solid #407876}
"""


def read(path):
    return json.loads(path.read_text())


def paths_frame(text,origin,via_mm=.45,drill_mm=.20,layers=None):
    layers=layers or ('F.Cu','In2.Cu','B.Cu')
    traces,vias=[],[]
    length=0.
    live=None
    for line in text.splitlines():
        net,w,*coords=line.split()
        if net=='!live' and w=='frame':
            step,routed,total=map(int,coords[:3])
            live=dict(step=step,routed=routed,total=total,net=coords[3] if len(coords)>3 else '',hits=[])
            continue
        if net=='!live' and w=='hit':
            if live is None:
                raise ValueError('Missing live frame header')
            x,y,z=map(int,coords)
            live['hits'].append((origin[0]+x*.05,origin[1]+y*.05,(*layers,'via')[z]))
            continue
        prev=None
        for i in range(0,len(coords),3):
            x,y,z=map(int,coords[i:i+3])
            x,y=origin[0]+x*.05,origin[1]+y*.05
            if z==len(layers):
                vias.append([net,x,y])
                prev=None
            else:
                if prev:
                    traces.append([net,layers[z],*prev,x,y,int(w)/1000])
                    length+=math.dist(prev,(x,y))
                prev=x,y
    data=dict(traces=traces,vias=vias,via_sizes=[[via_mm,drill_mm] for _ in vias],length=round(length,2))
    if live is not None:
        data['live']=live
    return data


class Chart(QWidget):
    def __init__(self):
        super().__init__()
        self.values=[]
        self.setFixedHeight(68)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w,h=self.width()-8,self.height()-10
        light=QApplication.instance().property('light')
        p.setPen(QColor('#bbccd5' if light else '#2a4152'))
        for y in (5,5+h//2,5+h):
            p.drawLine(4,y,w+4,y)
        if not self.values:
            return
        m=max(1,max(self.values))
        path=QPainterPath()
        for i,v in enumerate(self.values):
            x=4+i*w/max(1,len(self.values)-1)
            y=5+h*(1-v/m)
            if i:
                path.lineTo(x,y)
            else:
                path.moveTo(x,y)
        p.setPen(QPen(QColor('#007968' if light else '#70e0c4'),2))
        p.drawPath(path)
        p.setBrush(QColor('#007968' if light else '#70e0c4'))
        p.drawEllipse(QPointF(x,y),3.,3.)


class Board(QWidget):
    def __init__(self,app):
        super().__init__()
        self.app=app
        self.data=None
        self.layer='*'
        self.find=''
        self.exact=''
        self.press=None
        self.diff=None
        self.offset=(0.,0.)
        self.pair=None
        self.hot=''
        self.mark=[]
        self.parallel_mark=(None,None)
        self.zoom=1.
        self.pan=QPointF()
        self.around=None  # board_frame.frame(), None for the board alone
        self.slide=QVariantAnimation(self)
        self.slide.setDuration(600)
        self.slide.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.slide.valueChanged.connect(self.update)
        self.moving=None
        self.anchor=None
        self.drag=None
        self.setMouseTracking(True)
        self.setMinimumSize(320,215)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Expanding)

    def sync_view(self):
        if self.pair:
            self.pair.zoom=self.zoom
            self.pair.pan=QPointF(self.pan)
            self.pair.update()
        self.update()

    def fit(self):
        self.zoom=1.
        self.pan=QPointF()
        self.sync_view()

    def aim(self,around,smooth=False):
        """Show this rectangle, or the board alone. Another one takes back the zoom of the user."""
        if around==self.around:
            return
        start=self.visible_part() if smooth else None
        self.slide.stop()
        self.around=around
        if smooth:
            self.slide.setStartValue(QRectF(*start))
            self.slide.setEndValue(QRectF(*(around or self.app.base['bounds'])))
            self.slide.start()
        self.fit()

    def visible_part(self):
        if self.slide.state()==QVariantAnimation.State.Running:
            return self.slide.currentValue().getRect()
        return self.around or self.app.base['bounds']

    def transform(self):
        x,y,w,h=self.visible_part()
        margin=146 if hasattr(self,'editor') else 50
        self.scale=min((self.width()-margin)/max(.01,w),(self.height()-margin)/max(.01,h))*self.zoom
        self.sign=-1 if self.layer=='B.Cu' else 1
        if self.pair:
            self.scale=min((min(self.width(),self.pair.width())-margin)/max(.01,w),
                           (min(self.height(),self.pair.height())-margin)/max(.01,h))*self.zoom
        self.mid=QPointF(x+w/2+self.offset[0],y+h/2+self.offset[1])
        self.center=QPointF(self.width()/2,self.height()/2)+self.pan

    def model(self,pt):
        a=(pt-self.center)/self.scale
        return self.mid+QPointF(a.x()*self.sign,a.y())

    def magnify(self,f,pt=None):
        z=max(.25,min(60,self.zoom*f))
        if pt is not None:
            delta=pt-QPointF(self.width()/2,self.height()/2)
            self.pan=delta-(delta-self.pan)*(z/self.zoom)
        self.zoom=z
        self.sync_view()

    def focus(self,x,y):
        if self.data:
            self.zoom=4
            self.transform()
            self.pan=QPointF((self.mid.x()-x)*self.sign,self.mid.y()-y)*self.scale
            self.sync_view()

    def wheelEvent(self,e):
        self.magnify(1.18**(e.angleDelta().y()/120),e.position())

    def candidates(self, pos):
        self.transform()
        pt = self.model(pos)
        hits = []
        for ref, c in self.data['parts'].items():
            x,y,r,b = c['box']
            if self.layer in ('*',c['side']+'.Cu') and x<=pt.x()<=r and y<=pt.y()<=b:
                hits.append(((r-x)*(b-y),ref))
        return [ref for _,ref in sorted(hits)]

    def reason(self, ref):
        t = self.app.t
        if ref in self.data.get('protected_refs',[]):
            return t('Защита KiCad или Edge.Cuts','KiCad or Edge.Cuts lock')
        if ref in self.app.profile_locks:
            return t('Защита профиля','Profile lock')
        return ''

    def refresh_draft(self):
        self.data = draft(self.app.base,self.app.edits)
        self.app.edit.setText(self.app.t('Правка','Edit')+f' ({len(self.app.edits)})')
        self.update()

    def apply_edit(self, ref, action):
        edits = self.app.edits
        initial = pose(self.app.base['parts'][ref])
        edit = copy.deepcopy(edits.get(ref,initial))
        if action=='reset':
            edit=initial
        elif self.reason(ref):
            return
        elif action=='lock':
            edit['lock']=not edit['lock']
        elif edit['lock'] or self.data['traces'] or self.data['vias']:
            return
        elif isinstance(action,int):
            edit['turns']=(edit['turns']+action)%4
        else:
            edit['xy']=action
        if edit==initial:
            edits.pop(ref,None)
        else:
            edits[ref]=edit
        self.hot=ref
        self.refresh_draft()

    def edit_menu(self, refs, screen):
        menu=QMenu(self)
        t=self.app.t
        actions={}
        for ref in refs:
            c=self.data['parts'][ref]
            title=f"{ref} · {c['side']}.Cu · {c['angle']:g}°"
            sub=menu.addMenu(title) if len(refs)>1 else menu
            if sub is menu:
                sub.addSection(title)
            reason=self.reason(ref)
            locked=self.app.edits.get(ref,{}).get('lock',False)
            if reason:
                sub.addAction(reason).setEnabled(False)
            else:
                label=t('Снять фиксацию','Unlock') if locked else t('Зафиксировать','Lock')
                actions[sub.addAction(label)]=(ref,'lock')
                if self.data['traces'] or self.data['vias']:
                    sub.addAction(t('На плате есть медь','Tracks or vias present')).setEnabled(False)
                elif not locked:
                    for turn,arrow in ((self.sign,'↶'),(-self.sign,'↷')):
                        actions[sub.addAction(arrow+' 90°')]=(ref,turn)
            if ref in self.app.edits:
                actions[sub.addAction(t('Сбросить правку','Reset edit'))]=(ref,'reset')
            if ref in self.data.get('preplaced',[]) and not reason:
                sub.addAction(t('Авторасстановка пропускает деталь','Skipped by auto-placement')).setEnabled(False)
        clear=None
        if self.app.edits:
            menu.addSeparator()
            clear=menu.addAction(t('Сбросить все правки','Reset all edits'))
        if not menu.isEmpty():
            result=menu.exec(screen)
            if result in actions:
                self.apply_edit(*actions[result])
            elif result and result==clear:
                self.app.edits.clear()
                self.refresh_draft()
        menu.deleteLater()

    def resize_area(self,pos):
        self.transform()
        q=self.model(pos)
        rect=QRectF(self.anchor,q).normalized()
        coords=[round(x,6) for x in rect.getCoords()]
        if hasattr(self,'editor'):
            self.editor.rubber=coords
        else:
            self.app.region=coords
        self.update()

    def pick(self,e):
        self.transform()
        pt=self.model(e.position())
        hits=net_hits(self.data,self.layer,pt.x(),pt.y(),self.scale)
        if len(hits)>1:
            menu=QMenu(self)
            for net,where in hits.items():
                menu.addAction((net+'  ·  '+where).replace('&','&&')).setData(net)
            action=menu.exec(e.globalPosition().toPoint())
            menu.deleteLater()
            if action is None:
                return
            name=action.data()
        else:
            name=next(iter(hits),'')
        self.app.select_net(name)

    def mousePressEvent(self,e):
        self.press=None
        if hasattr(self,'editor'):
            self.transform()
            if e.button()==Qt.MouseButton.RightButton:
                hits=self.candidates(e.position())
                if hits:
                    self.editor.refs.setCurrentText(hits[0])
            elif e.button()==Qt.MouseButton.LeftButton:
                self.anchor=self.model(e.position())
            else:
                self.drag=e.position()
            return
        if self.pair:
            self.drag=e.position()
            if e.button()==Qt.MouseButton.LeftButton:
                self.press=e.position()
            return
        if self.app.zone.isChecked() and not self.app.proc and self.data:
            if e.button()==Qt.MouseButton.RightButton:
                self.app.clear_region()
                return
            if e.button()==Qt.MouseButton.LeftButton:
                self.transform()
                self.anchor=self.model(e.position())
                self.setCursor(Qt.CursorShape.CrossCursor)
                return
        if self.moving:
            return
        if self.app.edit.isChecked() and self.data:
            refs=self.candidates(e.position())
            if e.button()==Qt.MouseButton.RightButton:
                self.edit_menu(refs,e.globalPosition().toPoint())
                return
            if e.button()==Qt.MouseButton.LeftButton and refs:
                if len(refs)>1 and self.hot in refs and self.hot in self.app.edits:
                    refs=[self.hot]
                if len(refs)>1:
                    self.app.coords.setText(self.app.t('Выберите слой или откройте меню ПКМ','Select a layer or right-click for options'))
                    return
                ref=refs[0]
                if self.reason(ref) or self.app.edits.get(ref,{}).get('lock'):
                    self.app.coords.setText(self.reason(ref) or self.app.t('Зафиксировано','Locked'))
                    return
                if self.data['traces'] or self.data['vias']:
                    self.app.coords.setText(self.app.t('Перемещение до трассировки','Move parts before routing'))
                    return
                self.moving=(ref,self.model(e.position()),self.data['parts'][ref]['xy'])
                self.setCursor(Qt.CursorShape.SizeAllCursor)
                return
        if (e.button()==Qt.MouseButton.LeftButton and not self.app.edit.isChecked()
                and not self.app.zone.isChecked() and self.data):
            self.press=e.position()
        self.drag=e.position()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def move_part(self,pos):
        ref,origin,xy=self.moving
        delta=self.model(pos)-origin
        point=[round(xy[0]+delta.x(),3),round(xy[1]+delta.y(),3)]
        if delta.manhattanLength()<.0005:
            point=list(xy)
        self.apply_edit(ref,point)
        self.app.coords.setText(f'{ref}   X {point[0]:.3f}   Y {point[1]:.3f} mm')

    def mouseReleaseEvent(self,e):
        if self.anchor is not None and e.button()==Qt.MouseButton.LeftButton:
            self.resize_area(e.position())
            self.anchor=None
            if hasattr(self,'editor'):
                self.editor.add()
            else:
                self.app.preview_region()
        if self.moving and e.button()==Qt.MouseButton.LeftButton:
            self.move_part(e.position())
            self.moving=None
        click=self.press is not None and (e.position()-self.press).manhattanLength()<4
        self.press=None
        self.drag=None
        self.unsetCursor()
        if click and self.data and e.button()==Qt.MouseButton.LeftButton:
            self.pick(e)

    def mouseDoubleClickEvent(self,e):
        self.fit()

    def mouseMoveEvent(self,e):
        if self.anchor is not None:
            self.resize_area(e.position())
        elif self.moving:
            self.move_part(e.position())
        elif self.drag is not None:
            if self.press is not None and (e.position()-self.press).manhattanLength()<4:
                return
            self.press=None
            self.pan+=e.position()-self.drag
            self.drag=e.position()
            self.sync_view()
        elif self.data:
            self.transform()
            a=self.model(e.position())
            text=f'X {a.x():.2f}   Y {a.y():.2f} mm'
            for ref,c in self.data['parts'].items():
                l,t,r,b=c['box']
                if l<=a.x()<=r and t<=a.y()<=b and self.layer in ('*',c['side']+'.Cu'):
                    text=f"{ref}   {c['value']}    {c['angle']:g}°    "+text
                    break
            self.app.coords.setText(text)

    def paintEvent(self,event):
        p=QPainter(self)
        light=QApplication.instance().property('light')
        background='#f4f8fb' if light else '#09131b'
        p.fillRect(self.rect(),QColor(background))
        p.setPen(QColor('#c4d4de' if light else '#1f333f'))
        for x in range(12,self.width(),22):
            for y in range(12,self.height(),22):
                p.drawPoint(x,y)
        d=self.data
        if not d:
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.transform()
        s=self.scale
        p.translate(self.center)
        p.scale(s*self.sign,s)
        p.translate(-self.mid)
        shape=QPainterPath()
        for ring in d['contours']:
            if ring:
                shape.moveTo(*ring[0])
                for pt in ring[1:]:
                    shape.lineTo(*pt)
                shape.closeSubpath()
        p.setPen(QPen(QColor('#58bba5'),1.4/s))
        p.setBrush(QColor('#113b38'))
        p.drawPath(shape)
        edge=d.get('edges',{})
        if not d['contours']:
            for a,b in edge.get('lines',[]):
                p.drawLine(QPointF(*a),QPointF(*b))
        p.setBrush(Qt.BrushStyle.NoBrush)
        query=self.find.upper()
        def matches(name):
            return name==self.exact if self.exact else bool(query and query in name.upper())
        live=d.get('live') if not self.pair and getattr(self.app,'live_view',None) and self.app.live_view.isChecked() else None
        changed=self.diff is not None
        traces=enumerate(d['traces'])
        if self.exact:
            traces=sorted(traces,key=lambda item:item[1][0]==self.exact)
        for index,(net,layer,x,y,u,v,w) in traces:
            if self.layer not in ('*',layer):
                continue
            col=QColor(COLORS.get(layer,'#c59aff'))
            if self.app.region and d is self.app.base and index in self.app.region_colors:
                col=QColor(self.app.region_colors[index])
            if live and live['net'] and net==live['net']:
                col=QColor('#7cffee')
            if changed:
                col=QColor('#466469')
            if query or self.exact:
                col=QColor('#fff070' if matches(net) else '#284547')
            p.setPen(QPen(col,max(.7/s,w),Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(x,y),QPointF(u,v))
        if changed:
            for net,layer,x,y,u,v,w in self.diff['traces']:
                if self.layer in ('*',layer) and (not self.exact or matches(net)):
                    p.setPen(QPen(QColor(self.tint),max(1.6/s,w),Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
                    p.drawLine(QPointF(x,y),QPointF(u,v))
        labels=[]
        holes=[]
        moves=self.app.motion.moves if not self.pair and hasattr(self.app,'motion') and d is self.app.active else {}
        for ref,c in d['parts'].items():
            visible=self.layer in ('*',c['side']+'.Cu')
            if ref in moves:
                p.save()
                mx,my,turn=self.app.motion.transform(p,ref,s,visible)
                if visible:
                    labels.append((ref,mx,my-17/s,True))
            hit=ref in moves or not self.exact and (ref==self.hot or (query and query==ref.upper()))
            x,y,r,b=c['box']
            if visible:
                p.setPen(QPen(QColor('#ffe480' if hit else '#648f90'),(2 if hit else 1)/s))
                p.setBrush(QColor('#69784b66' if hit else '#03151f58'))
                p.drawRect(QRectF(x,y,r-x,b-y))
                if hit or (min(r-x,b-y)*s>12 and max(r-x,b-y)*s>31):
                    if ref not in moves:
                        labels.append((ref,(x+r)/2,(y+b)/2,hit))
            shapes=d.get('pad_shapes',{}).get(ref,[])
            for idx,(num,net,a,t,w,h,angle,hole) in enumerate(c['pads']):
                geom=shapes[idx] if idx<len(shapes) else None
                layer=self.layer
                if hole:
                    dx,dy=geom['drill'] if geom else (hole,hole)
                    if ref in moves:
                        offset=QPointF(a-c['xy'][0],t-c['xy'][1])
                        co,si=math.cos(math.radians(turn)),math.sin(math.radians(turn))
                        holes.append((mx+offset.x()*co-offset.y()*si,my+offset.x()*si+offset.y()*co,angle-turn,dx,dy))
                    else:
                        holes.append((a,t,angle,dx,dy))
                if geom is not None:
                    layers=geom['layers']
                    if layer=='*' and layers:
                        layer=next((key for key in ('F.Cu','B.Cu') if key in layers),next(iter(layers)))
                    if layer not in layers:
                        continue
                elif not (visible or hole):
                    continue
                selected=hit or matches(net)
                col=QColor('#ffee77' if selected else '#efba71' if num=='1' else
                           '#8bbce7' if layer=='B.Cu' else '#a6c6bc')
                if not selected and (self.exact or changed):
                    col=QColor('#426266')
                if self.layer=='*' and layer=='B.Cu' and not selected and not hole:
                    col.setAlpha(150)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                if geom is not None:
                    p.drawPath(pad_path(layers[layer]))
                else:
                    p.save()
                    p.translate(a,t)
                    p.rotate(-angle)
                    p.drawRect(QRectF(-w/2,-h/2,w,h))
                    p.restore()
            if ref in moves:
                p.restore()
        p.setPen(Qt.PenStyle.NoPen)
        sizes=d.get('via_sizes',[])
        for idx,(net,x,y) in enumerate(d['vias']):
            if self.layer!='*' and d.get('via_layers') and idx<len(d['via_layers']) and self.layer not in d['via_layers'][idx]:
                continue
            diameter,drill=sizes[idx] if idx<len(sizes) else (.45,.20)
            color='#f5d58a'
            if self.app.region and d is self.app.base:
                color=self.app.via_colors.get(idx,color)
            if changed:
                color='#597579'
            if query or self.exact:
                color='#fff070' if matches(net) else '#304c50'
            if changed and idx in self.diff['vias'] and (not self.exact or matches(net)):
                color=self.tint
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(x,y),diameter/2,diameter/2)
            holes.append((x,y,0,drill,drill))
        # Drill after all copper, including overlapping pads in thermal arrays.
        p.setBrush(QColor(background))
        for x,y,angle,dx,dy in holes:
            p.save()
            p.translate(x,y)
            p.rotate(-angle)
            r=min(dx,dy)/2
            p.drawRoundedRect(QRectF(-dx/2,-dy/2,dx,dy),r,r)
            p.restore()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor('#ff656a'),2/s))
        for x,y in edge.get('points',[]):
            p.drawEllipse(QPointF(x,y),10/s,10/s)
        markers,hit=self.parallel_mark
        if markers is self.mark:
            if self.layer in ('*',hit['layer']):
                for line,color in [(hit['lines'][0],'#ff6287'),(hit['neighbor'],'#50e6fe')]:
                    p.setPen(QPen(QColor(color),4/s))
                    p.drawLine(QPointF(*line[0]),QPointF(*line[1]))
        else:
            for a,b in self.mark:
                p.drawEllipse(QPointF(a,b),max(.38,8/s),max(.38,8/s))
        if not self.pair and self.app.edit.isChecked():
            for ref,c in d['parts'].items():
                if self.layer not in ('*',c['side']+'.Cu'):
                    continue
                change=self.app.edits.get(ref,{})
                locked=self.reason(ref) or change.get('lock')
                if not (locked or change):
                    continue
                x,y,r,b=c['box']
                color=QColor('#ffcc62' if locked else '#55eacb')
                p.setPen(QPen(color,2/s))
                p.drawRect(QRectF(x,y,r-x,b-y))
                if locked:
                    p.save()
                    p.translate(r,y)
                    p.scale(self.sign/s,1/s)
                    p.setPen(QPen(color,2))
                    p.drawRoundedRect(QRectF(-3,-9,6,9),3,3)
                    p.fillRect(QRectF(-5,-5,10,8),color)
                    p.restore()
        for ref in self.app.contact_refs:
            if ref not in d['parts']:
                continue
            old=self.app.base['parts'][ref]
            cur=d['parts'][ref]
            for layer,x,y,r,bottom in self.app.base.get('contact_windows',{}).get(ref,[]):
                if self.layer not in ('*',layer):
                    continue
                p.save()
                p.translate(*cur['xy'])
                p.rotate(old['angle']-cur['angle'])
                p.translate(-old['xy'][0],-old['xy'][1])
                p.setPen(QPen(QColor('#ff85d3'),2/s,Qt.PenStyle.DashLine))
                p.setBrush(QColor(255,100,194,48))
                p.drawRect(QRectF(x,y,r-x,bottom-y))
                p.restore()
        if hasattr(self,'editor') or getattr(self.app,'access',None):
            from access_gui import draw
            draw(self,p)
        if self.app.region and not hasattr(self,'editor'):
            x,y,r,b=self.app.region
            box=QRectF(x,y,r-x,b-y)
            shade=QPainterPath()
            shade.addRect(p.transform().inverted()[0].mapRect(QRectF(self.rect())))
            shade.addRect(box)
            p.fillPath(shade,QColor(3,10,19,120))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor('#082335'),4/s))
            p.drawRect(box)
            p.setPen(QPen(QColor('#70ffdc'),2/s,Qt.PenStyle.DashLine))
            p.drawRect(box)
            for corner in (box.topLeft(),box.topRight(),box.bottomLeft(),box.bottomRight()):
                p.fillRect(QRectF(corner.x()-3/s,corner.y()-3/s,6/s,6/s),QColor('#e9fff9'))
        heat=self.app.heat if live and self.app.heat_view.isChecked() and d is self.app.active else None
        if heat:
            visible_count=live_race.paint_heat(p,heat,self.layer)
            p.save()
            p.resetTransform()
            caption=self.app.t('Карта · проход ','Map · pass ')+str(heat['step'])+f"   {visible_count} / {heat['total']}   ·   1 mm²"
            p.setFont(QFont('DejaVu Sans',9,QFont.Weight.Bold))
            p.fillRect(9,9,p.fontMetrics().horizontalAdvance(caption)+20,28,QColor('#092130'))
            p.setPen(QColor('#ffbc73' if visible_count else '#65dfc2'))
            p.drawText(19,28,caption)
            p.restore()
        elif live and live['hits']:
            p.setPen(QPen(QColor('#ff5362'),1.2/s))
            p.setBrush(QColor(255,42,68,120))
            radius=max(.06,3.5/s)
            for x,y,layer in live['hits']:
                if self.layer in ('*',layer) or layer=='via':
                    p.drawEllipse(QPointF(x,y),radius,radius)
        p.resetTransform()
        p.setFont(QFont('DejaVu Sans',8,QFont.Weight.Bold))
        drawn=[]
        for ref,x,y,hit in sorted(labels,key=lambda v:not v[-1]):
            pt=self.center+QPointF((x-self.mid.x())*self.sign,y-self.mid.y())*s
            w=p.fontMetrics().horizontalAdvance(ref)+7
            rect=QRectF(pt.x()-w/2,pt.y()-8,w,16)
            if not self.rect().intersects(rect.toRect()) or any(rect.intersects(other) for other in drawn):
                continue
            drawn.append(rect)
            p.fillRect(rect,QColor('#09202ae0'))
            p.setPen(QColor('#ffdc74' if hit else '#e6fff9'))
            p.drawText(rect,Qt.AlignmentFlag.AlignCenter,ref)


def row(parent,vertical=False):
    box=QVBoxLayout() if vertical else QHBoxLayout()
    box.setSpacing(7)
    parent.addLayout(box)
    return box


def panel(parent, width=None, scroll=False):
    w=QFrame()
    w.setObjectName('panel')
    if width:
        w.setFixedWidth(width)
    if scroll:
        area=QScrollArea()
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidgetResizable(True)
        area.setWidget(w)
        area.setFixedWidth(width+area.verticalScrollBar().sizeHint().width())
        parent.addWidget(area)
    else:
        parent.addWidget(w)
    box=QVBoxLayout(w)
    box.setContentsMargins(14,14,14,14)
    box.setSpacing(9)
    return box


def label(parent,text='',style=''):
    obj=QLabel(text)
    obj.setObjectName(style)
    obj.setTextFormat(Qt.TextFormat.PlainText)
    parent.addWidget(obj)
    return obj


OPT_STAGES={
    'baseline':('Входной DRC','Input DRC'),
    'straight':('Выпрямление','Straightening'),
    'vias':('Переходы','Via reduction'),
    'finish':('Повторное выпрямление','Second pass'),
    'bends':('Повороты','Bends'),
    'terminals':('Выходы площадок','Pad exits'),
    'smooth':('Устранение зубцов','Smoothing'),
    'width':('Ширина питания','Power widths'),
    'necks':('Узкие места','Necks'),
    'precise':('Проверка ширины','Width checks'),
    'final':('Итоговый DRC','Final DRC')
}


class Window(QWidget):
    def __init__(self,board=None,*,scroll_panels=True):
        super().__init__()
        self.setWindowTitle('PCB Assist '+desktop_options.VERSION)
        self.setWindowIcon(QIcon(str(ASSETS/'pcb-assist.svg')))
        self.setAcceptDrops(True)
        self.resize(1340,830)
        self.settings=QSettings('PCB Assist','Desktop')
        self.lang=self.settings.value('lang','RU')
        self.labels=[]
        self.edits={}
        self.access={}
        self.decoupling={}
        self.signal_settings=None
        self.power_widths={}
        self.power_targets={}
        self.region=None
        self.region_info=(0,0)
        self.region_colors={}
        self.via_colors={}
        self.race=None
        self.standings=None
        self.results_dialog=None
        self.replaced=None
        self.outcome=None
        self.rule_set=None
        self.profile_locks=set()
        self.files={}
        self.proc=None
        self.usual=None  # minutes that a run with new places takes as a rule
        self.phase='empty'
        self.rejects=[]
        self.marker_timeout=QTimer(self)
        self.marker_timeout.setSingleShot(True)
        self.marker_timeout.timeout.connect(self.clear_marks)
        self.src=self.base=self.active=self.root=self.result=None
        self.routing=False  # the tracks of this run are being made, or are finished
        self.findings=[]
        self.passes=[]
        self.last_part=''
        self.started=None
        self.pending_resume=None
        self.pausing=False
        self.stopping=False
        self.previewing=False
        self.repaired=False
        self.moved=0
        self.placed_refs=set()
        self.layers=2
        self.grid_limit=0
        self.attempt=''
        self.opt_stage='baseline'
        self.opt_stages=list(OPT_STAGES)
        self.frame=None
        outer=QVBoxLayout(self)
        outer.setContentsMargins(14,10,14,12)
        top=row(outer)
        logo=label(top)
        logo.setPixmap(self.windowIcon().pixmap(36,36))
        label(top,'PCB Assist','brand')
        top.addSpacing(12)
        self.title=label(top,'','muted')
        self.title.setMinimumWidth(100)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        top.setStretchFactor(self.title,1)
        self.status=label(top,'','tag')
        self.language=QComboBox()
        self.language.addItems(LANGUAGES)
        self.language.setCurrentText(self.lang)
        self.language.currentTextChanged.connect(self.switch)
        top.addWidget(self.language)
        self.options_btn=QPushButton('⚙')
        self.options_btn.setAccessibleName('Appearance / Оформление')
        top.addWidget(self.options_btn)
        self.updates=desktop_options.Updates(self,STYLE)
        self.options_btn.clicked.connect(self.updates.dialog)
        self.history_btn=self.button(top,'История…','History…',lambda:run_history.show(self))
        self.compare_btn=self.button(top,'Сравнить…','Compare…',self.compare_layouts)
        self.wizard_context=None
        self.wizard_pending=False
        self.demo_btn=self.button(top,'Демо','Demos',lambda:demos.choose(self))
        self.wizard_btn=self.button(top,'Мастер','Wizard',self.open_wizard)
        self.open_btn=self.button(top,'＋  Открыть плату','＋  Open board',self.choose)
        main=row(outer)
        main.setSpacing(10)
        outer.setStretchFactor(main,1)
        left=panel(main,241,scroll_panels)
        self.heading(left,'Проект','Project')
        self.info=label(left,'','muted')
        self.info.setWordWrap(True)
        self.config_btn=self.button(left,'Файлы и папка…','Files and folder…',self.options)
        controls=row(left)
        self.rules_btn=self.button(controls,'Настройки','Settings',self.configure)
        self.edit=self.button(controls,'Правка','Edit',self.edit_mode)
        self.edit.setCheckable(True)
        engineering=row(left)
        self.mechanics_btn=self.button(engineering,'Механика…','Mechanics…',self.mechanics)
        self.decouple_btn=self.button(engineering,'Развязка…','Decouple…',self.decouple)
        analysis=row(left)
        self.signals_btn=self.button(analysis,'Сигналы…','Signals…',self.signals)
        self.power_btn=self.button(analysis,'Питание…','Power…',self.power)
        self.circuits_btn=self.button(left,'Кварцы и DC/DC…','Crystals and DC/DC…',self.circuits)
        pair_row=row(left)
        self.pair_btn=self.button(pair_row,'Пара…','Pair…',self.pair_route)
        self.smooth_btn=self.button(pair_row,'Сгладить…','Straighten…',self.straighten)
        self.length_btn=self.button(left,"Выравнивание длин…","Match lengths…",self.match_lengths)
        self.replace_btn=self.button(left,'Переставить детали…','Rearrange parts…',self.rearrange)
        self.config_note=label(left,'','muted')
        self.config_note.setWordWrap(True)
        left.addSpacing(6)
        self.heading(left,'Этапы','Workflow')
        self.repair=self.checkbox(left,'Замкнуть на копии','Close gaps on copy')
        self.edge_note=label(left,'','muted')
        self.edge_note.setWordWrap(True)
        self.repair.toggled.connect(self.enable)
        self.place=self.checkbox(left,'Расстановка','Placement')
        self.rotate=self.checkbox(left,'Повороты','Rotations')
        self.auto_sides=self.checkbox(left,'Автовыбор F/B','Auto side F/B')
        self.escape=self.checkbox(left,'Проверка выходов','Pad escape check')
        self.adaptive=self.checkbox(left,'Пробная трассировка','Trial routing')
        self.route=self.checkbox(left,'Трассировка','Routing')
        self.layer_btn=self.button(left,'Сигнальные слои…','Signal layers…',self.pick_layers)
        self.live_view=self.checkbox(left,'Живая трассировка','Live routing')
        self.live_view.setChecked(True)
        self.live_view.toggled.connect(self.live_changed)
        self.heat_view=self.checkbox(left,'Карта конфликтов','Conflict map')
        self.heat_view.setChecked(True)
        self.heat_view.toggled.connect(lambda:self.canvas.update())
        area_row=row(left)
        self.zone=self.checkbox(area_row,'В рамке','In selection')
        self.clear_zone=self.button(area_row,'Сброс','Clear',self.clear_region)
        self.area_note=label(left,'','muted')
        self.area_note.setWordWrap(True)
        self.zone.toggled.connect(self.area_mode)
        self.reroute=self.checkbox(left,'Переразвести копию','Reroute copy')
        self.optimize=self.checkbox(left,'Оптимизация меди','Optimize copper')
        self.contact_refs=[]
        controls=row(left)
        self.detour=self.checkbox(controls,'Автообход','Auto detour')
        self.budget=QSpinBox()
        self.budget.setRange(-1,999999)
        self.budget.setValue(-1)
        controls.addWidget(self.budget)
        self.detour.toggled.connect(self.enable)
        self.lock_note=self.text(label(left,'','muted'),'Фиксация по профилю и позиции на плате. DRC включён.','Profile and on-board locks apply. DRC is enabled.')
        self.lock_note.setWordWrap(True)
        seedrow=row(left)
        self.text(label(seedrow,'','muted'),'Seed поиска','Router seed')
        self.seed=QSpinBox()
        self.seed.setRange(0,2147483647)
        self.seed.setValue(7)
        seedrow.addWidget(self.seed)
        self.race_btn=self.button(left,'Соревнование…','Seed race…',self.setup_race)
        left.addStretch()
        self.elapsed=label(left,'00:00','muted')
        self.go=self.button(left,'▶   Запустить','▶   Run',self.start,'primary')
        controls=row(left)
        self.pause_btn=self.button(controls,'Ⅱ  Пауза','Ⅱ  Pause',self.pause_run)
        self.stop_btn=self.button(controls,'■   Остановить','■   Stop',self.stop,'stop')
        mid=row(main,True)
        main.setStretchFactor(mid,1)
        nav=row(mid)
        self.side=QComboBox()
        self.side.currentIndexChanged.connect(self.side_change)
        nav.addWidget(self.side)
        self.search=QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(76)
        self.search.textChanged.connect(self.search_change)
        self.search.returnPressed.connect(self.find_part)
        nav.addWidget(self.search,1)
        self.before=self.button(nav,'До','Before',lambda:self.show_board(True))
        self.after=self.button(nav,'После','After',lambda:self.show_board(False))
        for b in (self.before,self.after):
            b.setCheckable(True)
        self.after.setChecked(True)
        self.button(nav,'−','−',lambda:self.canvas.magnify(.78))
        self.button(nav,'+','+',lambda:self.canvas.magnify(1.28))
        self.button(nav,'Вписать','Fit',lambda:self.canvas.fit())
        self.art_btn=self.button(nav,'Постер…','Artwork…',lambda:artwork.dialog(self))
        self.view3d=self.button(nav,"3D","3D",lambda:viewer3d.show(self))
        self.busy=busy.Banner(self,mid)
        split=QSplitter(Qt.Orientation.Vertical)
        self.canvas=Board(self)
        self.motion=live_race.Motion(self.canvas)
        self.watch_seed=None
        self.heat=None
        self.heat_stamp=None
        split.addWidget(self.canvas)
        logs=QWidget()
        lower=QVBoxLayout(logs)
        lower.setContentsMargins(0,3,0,0)
        strip=row(lower)
        self.heading(strip,'Журнал','Log')
        strip.addStretch()
        self.coords=label(strip,'','muted')
        self.coords.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        strip.setStretchFactor(self.coords,4)
        self.coords.setAlignment(Qt.AlignmentFlag.AlignRight|Qt.AlignmentFlag.AlignVCenter)
        self.log=QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(700)
        lower.addWidget(self.log)
        split.addWidget(logs)
        split.setSizes([560,150])
        split.setStretchFactor(0,1)
        mid.addWidget(split,1)
        right=panel(main,251,scroll_panels)
        self.summary=label(right,'','value')
        self.stage=label(right,'','muted')
        self.stage.setWordWrap(True)
        self.progress=QProgressBar()
        self.progress.setRange(0,len(OPT_STAGES))
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(7)
        self.progress.setStyleSheet('QProgressBar{background:#28404e;border:none;border-radius:3px}QProgressBar::chunk{background:#67dcc8;border-radius:3px}')
        right.addWidget(self.progress)
        self.metrics=[]
        for ru,en in [('Длина, мм','Length, mm'),('Переходные','Vias'),('Обрывы','Open connections'),
                      ('Ошибки DRC','DRC errors'),('Предупреждения','Warnings'),('По схеме','Schematic issues')]:
            box=row(right)
            self.text(label(box,'','muted'),ru,en)
            box.addStretch()
            self.metrics.append(label(box,'—','head'))
        self.heading(right,'Конфликты по проходам','Conflicts per pass')
        self.chart=Chart()
        right.addWidget(self.chart)
        self.pass_note=label(right,'','muted')
        self.pass_note.setWordWrap(True)
        self.heading(right,'Замечания','Findings')
        self.issues=QListWidget()
        self.issues.setMinimumHeight(60)
        self.issues.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Expanding)
        self.issues.currentRowChanged.connect(self.locate)
        right.addWidget(self.issues,1)
        self.variants_btn=self.button(right,'Сравнение вариантов…','Compare variants…',self.show_outcome)
        self.dashboard_btn=self.button(right,'Итоги и карта…','Dashboard…',self.dashboard)
        self.kicad=self.button(right,'Открыть в KiCad','Open in KiCad',self.open_pcb)
        self.html=self.button(right,'HTML-отчёт','HTML report',lambda:self.open_path(self.report/'index.html'))
        self.stack_btn=self.button(right,"Стек и импеданс…","Stackup and impedance…",self.edit_stack)
        self.finish_btn=self.button(right,'Автодоводка…','Auto-finish…',self.auto_finish)
        self.fab=self.button(right,"Производство…","Fabrication…",self.export_fab)
        self.assembly_btn=self.button(right,"Сборка…","Assembly…",self.export_assembly)
        self.solder=self.button(right,"Помощник по пайке","Soldering assistant",self.export_solder)
        self.results_btn=self.button(right,'Таблица seed','Seed results',self.show_race)
        self.crash=None
        self.crash_btn=self.button(right,'Отчёт о сбое…','Crash report…',lambda:crash_report.show(self))
        self.crash_btn.hide()
        self.folder=self.button(right,'Папка результата','Output folder',lambda:self.open_path(self.root))
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(180)
        self.switch(self.lang)
        self.open_btn.setShortcut(QKeySequence.StandardKey.Open)
        for b in (self.place,self.route,self.reroute,self.optimize,self.adaptive):
            b.toggled.connect(self.enable)
        self.load_board(Path(board) if board else HOME/'examples/contours/divider.kicad_pcb')

    def t(self,ru,en):
        return translate(self.lang,ru,en)

    def text(self,w,ru,en):
        self.labels.append((w,ru,en))
        w.setText(self.t(ru,en))
        return w

    def heading(self,parent,ru,en):
        return self.text(label(parent,'','head'),ru,en)

    def button(self,parent,ru,en,action,style=''):
        w=QPushButton()
        w.setObjectName(style)
        w.clicked.connect(lambda:action())
        parent.addWidget(w)
        return self.text(w,ru,en)

    def checkbox(self,parent,ru,en):
        w=QCheckBox()
        parent.addWidget(w)
        return self.text(w,ru,en)

    def switch(self,lang):
        self.lang=lang
        self.updates.badge()
        self.live_view.setToolTip(self.t('Анимация расстановки, трассировки и миниатюр. Отключение не влияет на расчёт.',
                                          'Animate placement, routing and thumbnails. Disabling previews does not affect computation.'))
        self.heat_view.setToolTip(self.t('Плотность за последний завершённый проход. Красный — максимум. Без карты видны первые 3000 точек.',
                                          'Last completed pass density. Red marks the peak. Turn off for the first 3000 points.'))
        if self.settings.value('lang')!=lang:
            self.settings.setValue('lang',lang)
        for w,ru,en in self.labels:
            w.setText(self.t(ru,en))
        self.seed.setToolTip(self.t('Начальное число генератора случайных чисел','Initial random seed'))
        self.auto_sides.setToolTip(self.t('Для свободных SMD без трассировки. Ограничения в 3D → Корпус.',
                                          'Loose SMDs on unrouted boards. Constraints in 3D → Enclosure.'))
        self.place.setToolTip(self.t('Нужен профиль с правилами place и плата без дорожек',
                                     'Requires a placement profile and a board without tracks'))
        self.config_btn.setToolTip('\n'.join(v for v in self.files.values() if v))
        self.search.setPlaceholderText(self.t('U1, цепь…','U1, net…'))
        current=self.side.currentData()
        self.side.blockSignals(True)
        self.side.clear()
        self.side.addItem(self.t('Все слои','All layers'),'*')
        self.side.addItem(self.t('Верх','Top'),'F.Cu')
        if self.layers in (4,6,8):
            for layer in self.inner_layers():
                self.side.addItem(layer,layer)
        self.side.addItem(self.t('Низ ↔','Bottom ↔'),'B.Cu')
        self.side.setCurrentIndex(max(0,self.side.findData(current)))
        self.side.blockSignals(False)
        self.side_change()
        if self.standings and self.results_dialog:
            self.results_dialog.refresh(self.standings)
        if self.outcome and self.outcome.isVisible():
            number=self.outcome.number
            self.show_outcome(self.outcome.root)
            if number in self.outcome.pick:
                self.outcome.choose(number)
        self.stats()
        self.enable()

    def stats(self):
        states={'area':('В рамке','Area routing'),'race':('Соревнование','Seed race'),'no_winner':('Нет победителя','No winner'),
                'detour':('Автообход','Auto detour'),'optimize':('Оптимизация меди','Optimizing copper'),'empty':('Выберите плату','Choose board'),'preview':('Чтение','Loading'),
                'ready':('Готов к запуску','Ready'),'place':('Расстановка','Placing'),
                'route':('Трассировка','Routing'),'audit':('Проверка','Checking'),
                'start':('Подготовка','Preparing'),'done':('Завершено','Finished'),
                'review':('Есть замечания','Review needed'),'error':('Ошибка','Error'),
                'replace':('Новые места','New places'),'kept':('Осталась прежняя','Places kept'),'refused':('Отказ','Refused'),
                'paused':('Пауза','Paused'),'stop':('Остановка','Stopping'),'stopped':('Остановлено','Stopped')}
        self.progress.setVisible(self.phase=='replace' or self.phase=='optimize' and not self.result)
        self.status.setText(self.t(*states[self.phase]))
        self.status.setStyleSheet('background:#593932;color:#ffd299' if self.phase in ('error','review','stopped','no_winner','refused') else '')
        self.pause_btn.setEnabled(bool(self.proc and not self.previewing and not self.stopping
            and not self.pausing and self.phase in ('route','race')))
        if self.pausing:
            self.status.setText(self.t('Сохраняю…','Saving…'))
        self.busy.refresh()  # after the state above, which it repeats
        if not self.base:
            self.info.setText('—')
            self.summary.setText('—')
            self.stage.clear()
            self.config_note.clear()
            self.pass_note.clear()
            for w in self.metrics:
                w.setText('—')
            return
        w,h=self.base['bounds'][2:]
        self.info.setText(f'{w:.2f} × {h:.2f} mm   ·   {self.layers} '+self.t('сл.','layers')+
                          '\n'+str(len(self.base['parts']))+self.t(' деталей',' parts')+
                          '   ·   '+str(self.base['net_count'])+self.t(' цепей',' nets'))
        self.config_note.setText((f'Grid {self.layers}' if self.layers in (2,4,6,8) else 'KiCad')+
                                 '   ·   '+self.t('Файлов','Files')+f"   {sum(bool(v) for v in self.files.values())}")
        a=self.active
        drc=a.get('drc',{})
        length=f"{a['length']:.2f}".replace('.',self.t(',','.'))
        for obj,value in zip(self.metrics,[length,len(a['vias']),*[drc.get(k) for k in ('opens','errors','warnings','parity')]]):
            obj.setText('—' if value is None else str(value))
        if self.result:
            n=drc['opens']
            if self.job['route'] and not n:
                head='100 %'
            elif self.job['route'] and self.initial_opens:
                head=f'{max(0,1-n/self.initial_opens)*100:.1f} %'
            else:
                head=self.t('Итоги','Results')
            detail=self.side_line(a) or (self.t('Связность по KiCad','KiCad connectivity') if self.job['route'] else self.t('Проверка KiCad','KiCad audit'))
        elif self.standings and self.phase in ('race','no_winner'):
            rows=self.standings['rows']
            finished=sum(r['state'] in ('ok','review','failed') for r in rows)
            head=f'{finished} / {len(rows)}'
            detail=self.t('Варианты','Attempts')+' · '+self.t('процессы ','workers ')+str(self.standings['workers'])
        elif self.phase=='replace':
            head=self.replace_step
            detail=self.t(*replace_gui.STAGES[self.replace_stage])
        elif self.phase=='area':
            head=self.area_progress
            detail=self.last_part
        elif self.phase=='detour':
            head=self.t('Автообход','Auto detour')
            detail=self.t('Проверка вариантов в KiCad','Checking candidates in KiCad')
        elif self.phase=='optimize':
            head=f'{self.opt_stages.index(self.opt_stage)+1} / {len(self.opt_stages)}'
            self.progress.setValue(self.opt_stages.index(self.opt_stage))
            detail=self.t(*OPT_STAGES[self.opt_stage])
        elif self.phase=='place':
            head=str(self.moved)+'  '+self.last_part
            detail=self.t('Установлено · деталь','Placed · component')
        elif a.get('live') and self.phase=='route' and self.live_view.isChecked():
            frame=a['live']
            head=f"{frame['step']} / {self.grid_limit}"
            if frame['net']=='@spokes':
                detail=self.t('Сохраняю мостики · повреждено площадок','Keeping thermal spokes · damaged pads')+f" · {frame['routed']}"
            elif frame['total']<0:
                detail=self.t('Цепей за проход','Nets this pass')+f" · {frame['routed']} · {frame['net']}"
            else:
                detail=self.t('Конфликты','Conflict points')+f" · {frame['total']}"
                if not self.heat_view.isChecked() and len(frame['hits'])<frame['total']:
                    detail+=self.t(' · показано ',' · shown ')+str(len(frame['hits']))
        elif self.passes:
            head=f'{len(self.passes)} / {self.grid_limit}'
            detail=self.t('Пробная медь','Draft copper')+f' · {self.attempt} · Seed {self.seed.value()}'
        else:
            head=self.t('Параметры','Board metrics')
            detail=self.t('Вся плата','Entire board')
        if self.standings and self.phase=='race' and self.attempt:
            detail+=f' · Seed {self.attempt}'
        if self.standings and self.result:
            detail=f"★ Seed {self.standings['winner']} · "+self.t('Победитель','Winner')+(f'\n{line}' if (line:=self.side_line(a)) else '')
        self.summary.setText(head)
        self.stage.setToolTip(detail)
        self.stage.setText(detail)
        self.pass_note.setText((f'{self.passes[-1][0]} '+self.t('точек','points')+
                               f'  ·  {self.passes[-1][1]} '+self.t('цепей','nets')) if self.passes else '—')

    def clear_region(self):
        self.region=None
        self.region_colors={}
        self.via_colors={}
        self.area_note.setToolTip('')
        self.canvas.anchor=None
        self.canvas.update()
        self.enable()

    def area_mode(self,checked):
        if checked:
            self.edit.setChecked(False)
            self.show_board(True)
        self.clear_region()

    def preview_region(self):
        self.region_colors={}
        if not self.region:
            return self.enable()
        x,y,r,b=self.region
        if r-x<.1 or b-y<.1:
            return self.clear_region()
        self.show_board(True)
        base=self.base
        locked=set(base.get('area_locks',[]))
        names=set()
        held=0
        for i,(net,layer,a,c,d,e,w) in enumerate(base['traces']):
            if max(a,d)+w/2<x or min(a,d)-w/2>r or max(c,e)+w/2<y or min(c,e)-w/2>b:
                continue
            if i in locked or min(min(a,d)-x,r-max(a,d),min(c,e)-y,b-max(c,e))<=w/2:
                self.region_colors[i]='#ffac77'
                held+=1
            else:
                self.region_colors[i]='#71f8dc'
                names.add(net)
        self.via_colors={}
        locked_vias=set(base.get('via_locks',[]))
        for i,(net,a,c) in enumerate(base['vias']):
            radius=base['via_sizes'][i][0]/2
            if a+radius<x or a-radius>r or c+radius<y or c-radius>b:
                continue
            keep=i in locked_vias or min(a-x,r-a,c-y,b-c)<=radius
            self.via_colors[i]='#ffac77' if keep else '#71f8dc'
        self.region_info=(len(names),held)
        self.area_note.setToolTip(', '.join(sorted(names)))
        self.enable()
        self.canvas.update()

    def enable(self):
        idle=self.proc is None
        ready=idle and bool(self.base)
        copper=bool(self.base and (self.base['traces'] or self.base['vias']))
        self.history_btn.setEnabled(idle)
        self.open_btn.setEnabled(idle)
        self.demo_btn.setEnabled(idle)
        self.art_btn.setEnabled(bool(ready and self.canvas.data))
        self.view3d.setEnabled(bool(ready and self.src))
        self.wizard_btn.setEnabled(idle)
        for button,featured in ((self.wizard_btn,ready),(self.open_btn,idle and not self.base)):
            style='primary' if featured else ''
            if button.objectName()!=style:
                button.setObjectName(style)
                button.style().unpolish(button)
                button.style().polish(button)
                button.updateGeometry()
        finished=bool(self.result and self.active and (self.active.get('traces') or self.active.get('vias')))
        self.finish_btn.setEnabled(bool(ready and (copper or finished) and self.layers in (2,4)))
        self.compare_btn.setEnabled(ready)
        self.config_btn.setEnabled(ready)
        self.rules_btn.setEnabled(ready and self.layers in (2,4))
        self.rules_btn.setText(self.t('Настройки','Settings')+(' •' if self.rule_set else ''))
        self.mechanics_btn.setEnabled(bool(ready and not self.zone.isChecked()))
        count=len(self.access.get('zones',[]))+len(self.access.get('ports',{}))
        self.mechanics_btn.setText(self.t('Механика','Mechanics')+(' •' if count else '…'))
        self.decouple_btn.setEnabled(bool(ready and self.src.with_suffix('.kicad_sch').is_file()))
        self.decouple_btn.setText(self.t('Развязка','Decouple')+(' •' if self.decoupling.get('pairs') else '…'))
        self.decouple_btn.setToolTip(self.t('Нужна одноимённая схема KiCad','Requires a matching KiCad schematic'))
        self.signals_btn.setEnabled(bool(ready and self.layers in (2,4) and self.base.get('traces') and not self.edits))
        self.power_btn.setEnabled(bool(ready and self.layers in (2,4) and not (self.base.get('traces') and self.edits)))
        self.circuits_btn.setEnabled(bool(ready and not self.edits and self.src.with_suffix('.kicad_sch').is_file()))
        self.circuits_btn.setToolTip(self.t('Исходная плата и схема без несохранённых правок',
                                           'Opened board and schematic without pending edits'))
        self.power_btn.setToolTip(self.t('Исходная плата без ручных правок','Opened source without manual edits')
                                  if self.base and self.base.get('traces') else
                                  self.t('Ток и ширина важных цепей до разводки','Current and width of important nets before routing'))
        self.edit.setEnabled(ready)
        self.edit.setText(self.t('Правка','Edit')+f' ({len(self.edits)})')
        self.edit.setToolTip(self.t('ЛКМ — переместить, ПКМ — фиксация и поворот',
                                    'Drag to move, right-click to lock or rotate'))
        edge=self.base.get('edges',{}) if self.base else {}
        status=edge.get('status','ok')
        self.repair.setVisible(status=='ready')
        self.repair.setEnabled(ready and status=='ready')
        self.edge_note.setVisible(status!='ok')
        if status=='ready':
            gaps=', '.join(f"{f['gap_mm']*1000:.1f}" for f in edge['fixes'][:4])
            text=self.t('Зазоры','Gaps')+f" ({len(edge['fixes'])}) · {gaps} "+self.t('мкм','µm')
            if self.repaired and self.repair.isChecked():
                text+=self.t(' · исправлено',' · repaired')
            elif not self.repair.isChecked():
                text+=self.t(' · только аудит',' · audit only')
        else:
            text=self.t('Edge.Cuts · нужна ручная проверка. Доступен аудит.',
                        'Edge.Cuts · manual check required. Audit only.')
        self.edge_note.setText(text)
        self.edge_note.setStyleSheet('color:#965100' if QApplication.instance().property('light') else 'color:#ffca80')
        self.repair.setToolTip(self.t('До 0,05 мм включительно. Оригинал сохраняется.',
                                     'Up to 0.05 mm inclusive. Original file stays intact.'))
        has_profile=('place' in self.rule_set['profile'] if self.rule_set else self.has_rules())
        has_profile=has_profile or bool(self.access.get('ports') or self.decoupling.get('pairs'))
        staged=bool(copper and self.layers in (4,6,8) and
                    self.base['locked']==len(self.base['traces'])+len(self.base['vias']))
        self.place.setEnabled(ready and self.layers in (2,4,6,8) and (not copper or staged) and has_profile)
        self.adaptive.setVisible(self.layers in (2,4,6,8))
        self.adaptive.setEnabled(self.place.isEnabled() and self.place.isChecked() and not staged)
        self.adaptive.setToolTip(self.t('Пробные проходы и до трёх корректировок расстановки.',
                                        'Trial passes and up to three placement adjustments.'))
        if staged and self.place.isChecked():
            self.adaptive.setChecked(True)
            self.escape.setChecked(False)
        self.rotate.setEnabled(self.place.isEnabled() and self.place.isChecked())
        self.auto_sides.setEnabled(self.rotate.isEnabled() and not copper)
        self.escape.setEnabled(self.rotate.isEnabled() and not staged and self.layers in (2,4,6,8))
        self.route.setEnabled(ready and self.layers in (2,4,6,8))
        self.layer_btn.setVisible(self.layers in (6,8))
        self.layer_btn.setEnabled(ready)
        self.layer_btn.setToolTip(self.t('Проверьте опорные слои. Только сквозные переходы.',
                                         'Check reference planes. Through vias only.'))
        need_copy=copper and (self.layers==2 or (self.layers in (4,6,8) and
                  len(self.base['traces'])+len(self.base['vias'])>self.base['locked']))
        self.reroute.setVisible(need_copy)
        self.reroute.setEnabled(ready and self.route.isChecked() and need_copy and
                                (self.layers in (4,6,8) or not self.base['locked']))
        self.reroute.setToolTip(self.t('На копии снимаются только незакреплённые дорожки и переходные.',
                                       'Only unlocked tracks and vias are removed on the copy.'))
        self.optimize.setVisible(self.layers in (2,4,6,8))
        self.optimize.setEnabled(ready and self.layers in (2,4,6,8) and (self.route.isChecked() or copper))
        two=self.layers==2
        self.detour.setVisible(two)
        self.budget.setVisible(two)
        self.detour.setEnabled(bool(ready and two and self.route.isChecked()
                                    and self.src.with_suffix('.kicad_sch').is_file()))
        self.budget.setEnabled(self.detour.isEnabled() and self.detour.isChecked())
        self.budget.setPrefix(self.t('Перех. ','Vias '))
        self.budget.setSpecialValueText(self.t('Авто','Auto'))
        self.budget.setToolTip(self.t('Лимит переходных. Авто — профиль, исходное число при переразводке или +1.',
                                      'Via limit. Auto uses profile, original reroute count or +1.'))
        self.detour.setToolTip(self.t('Grid 2 со схемой. Включает оптимизацию перед обходом.',
                                      'Grid 2 with schematic. Enables optimization before detour.'))
        if self.budget.isEnabled():
            self.optimize.setChecked(True)
            self.optimize.setEnabled(False)
        self.optimize.setToolTip(self.t('После трассировки или отдельно для готовой платы. Сравнение в HTML.',
                                        'After routing or on an existing layout. Compare in HTML.'))
        self.race_btn.setEnabled(self.route.isEnabled() and self.layers in (2,4,6,8))
        self.results_btn.setVisible(bool(self.standings))
        self.race_btn.setText(self.t('Соревнование','Seed race')+
                              (' · '+str(len(self.race['seeds'].split(','))) if self.race else '…'))
        self.race_btn.setToolTip(self.race['seeds'] if self.race else self.t('Настроить список seed','Configure seeds'))
        self.seed.setEnabled(self.route.isEnabled() and
                             ((self.route.isChecked() and not self.race) or
                              (not self.route.isChecked() and self.place.isChecked() and self.adaptive.isChecked())))
        outline_ok=status=='ok' or (status=='ready' and self.repair.isChecked())
        audit_only=not any(w.isChecked() and w.isEnabled() for w in (self.route,self.place,self.optimize))
        self.go.setEnabled(ready and (outline_ok or audit_only) and not (self.route.isChecked() and need_copy and not (self.reroute.isEnabled() and self.reroute.isChecked())))
        local=self.zone.isChecked()
        self.zone.setVisible(copper and self.layers in (2,4))
        self.zone.setEnabled(bool(ready and self.layers in (2,4) and copper and not self.edits and status=='ok' and
                                  self.src.with_suffix('.kicad_sch').is_file()))
        self.zone.setToolTip(self.t('Требуется схема, замкнутый контур и отсутствие ручных правок.',
                                    'Requires a schematic, closed outline and no pending manual edits.'))
        self.pair_btn.setEnabled(bool(ready and self.layers in (2,4) and status=='ok' and not self.edits
                                       and not self.base.get('has_arcs') and not local))
        self.length_btn.setEnabled(bool(ready and (copper or self.result) and self.layers in (2,4) and not self.edits and not local))
        self.smooth_btn.setVisible(copper and self.layers in (2,4))
        self.smooth_btn.setEnabled(bool(ready and self.layers in (2,4) and copper and not self.edits and status=='ok'
                                        and (not local or self.region)))
        blocked=self.rearrange_blocked()
        self.replace_btn.setEnabled(bool(ready and not blocked))
        self.replace_btn.setToolTip(blocked or self.t('Новые места для деталей на копии. Разъёмы остаются. Опытная функция.',
                                                      'New places for the parts on a copy. Connectors stay. Experimental.'))
        self.variants_btn.setVisible(bool(self.replaced))
        self.variants_btn.setEnabled(bool(ready and self.replaced))
        self.clear_zone.setVisible(local)
        self.clear_zone.setEnabled(ready and bool(self.region))
        self.area_note.setVisible(local)
        if local:
            for control in (self.route,self.reroute,self.optimize,self.adaptive,self.place,self.rotate,self.auto_sides,
                            self.escape,self.race_btn,self.edit,self.detour,self.budget):
                control.setEnabled(False)
            self.reroute.hide()
            self.seed.setEnabled(ready)
            self.go.setEnabled(bool(self.zone.isEnabled() and self.region and self.region_info[0]))
            if self.region:
                x,y,r,b=self.region
                nets,held=self.region_info
                self.area_note.setText(f'{r-x:.2f} × {b-y:.2f} mm · '+self.t('все слои','all layers')+
                    self.t('\nЦепей внутри {nets} · защищено отрезков {held}',
                           '\nNets inside {nets} · retained segments {held}').format(nets=nets,held=held))
            else:
                self.area_note.setText(self.t('Выделите рамку ЛКМ. ПКМ — сброс. Все слои.',
                                              'Drag to select. Right-click to clear. All layers.'))
        self.stop_btn.setEnabled(not idle and not self.stopping and not self.previewing)
        self.before.setEnabled(bool(self.base))
        self.after.setEnabled(bool(self.base))
        self.folder.setEnabled(bool(self.root))
        self.kicad.setEnabled(bool(self.result))
        self.dashboard_btn.setEnabled(bool(ready))
        self.html.setEnabled(bool(self.result))
        self.assembly_btn.setEnabled(bool(ready and self.src))
        self.solder.setEnabled(bool(ready and self.src))
        self.stack_btn.setEnabled(bool(ready and self.src and self.layers in (2,4,6,8)))
        self.fab.setEnabled(bool(ready and self.src))

    def inner_layers(self):
        return [f'In{i}.Cu' for i in range(1,self.layers-1)]

    def pick_layers(self):
        dialog=QDialog(self)
        dialog.setWindowTitle(self.layer_btn.text())
        layout=QVBoxLayout(dialog)
        layout.addWidget(QLabel(self.t('F.Cu и B.Cu всегда включены. Снимите галочки с опорных слоёв.',
                                       'F.Cu and B.Cu are always on. Uncheck reference planes.')))
        checks={}
        for name in self.inner_layers():
            nets=self.base['multilayer']['planes'].get(name,[])
            box=QCheckBox(name+'   '+', '.join(nets))
            box.setChecked(name in self.signal_layers)
            layout.addWidget(box)
            checks[name]=box
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec():
            self.signal_layers=['F.Cu',*[n for n,c in checks.items() if c.isChecked()],'B.Cu']
            self.log.appendPlainText('Grid · '+', '.join(self.signal_layers))

    def side_change(self):
        self.canvas.layer=self.side.currentData() or '*'
        self.canvas.update()

    def dashboard(self,record=None):
        from dashboard_gui import Dashboard
        if record:
            request=dict(board=record['board'],report=record['report'],root=record['folder'])
        elif self.result and not self.before.isChecked():
            request=dict(board=str(self.src),report=str(self.report),root=str(self.root))
        else:
            try:
                rules=self.rule_set['grid'] if self.rule_set else (
                    read(Path(self.files['grid'])) if self.files.get('grid') else {})
                request=dict(board=str(self.src),sha256=self.base.get('sha256'),
                             targets=self.power_targets or self.power_widths,gap=rules.get('gap_mm'))
            except (ValueError,OSError,AttributeError) as exc:
                QMessageBox.warning(self,'PCB Assist',str(exc))
                return
        dialog=Dashboard(self,self.t,request)
        dialog.exec()
        dialog.deleteLater()

    def compare_layouts(self):
        from layout_dialog import Comparison
        Comparison(self,Board,HOME).exec()

    def select_net(self,name):
        self.search.setText(name)
        self.canvas.exact=name
        self.canvas.hot=''
        self.canvas.update()

    def search_change(self,text):
        self.canvas.exact=''
        self.canvas.find=text.strip()
        self.canvas.update()

    def find_part(self):
        if not self.canvas.data:
            return
        for name,p in self.canvas.data['parts'].items():
            if name.upper()==self.canvas.find.upper():
                self.side.setCurrentIndex(self.side.findData(p['side']+'.Cu'))
                self.canvas.focus(*p['xy'])
                break

    def edit_mode(self):
        if not self.edit.isChecked():
            self.show_board(False)
            return
        self.before.setChecked(False)
        self.after.setChecked(False)
        self.canvas.hot=''
        self.canvas.mark=[]
        self.canvas.refresh_draft()
        self.coords.setText(self.t('ЛКМ — переместить · ПКМ — фиксация, поворот, сброс',
                                   'Drag to move · Right-click to lock, rotate or reset'))

    def signals(self):
        from signal_dialog import SignalDialog
        try:
            grid=self.files.get('grid')
            rules=self.rule_set['grid'] if self.rule_set else (read(Path(grid)) if grid else {})
            dialog=SignalDialog(self,self.base,rules,self.signal_settings)
        except (OSError,ValueError,TypeError,AttributeError) as exc:
            QMessageBox.warning(self,'PCB Assist',str(exc))
            return
        if dialog.exec():
            self.signal_settings=dialog.values()
            self.start(signals=self.signal_settings,stitch=dialog.stitch)

    def has_rules(self):
        """Whether the profile file has more in it than the answers about important nets, which a result gets beside it."""
        path=self.files.get('profile')
        try:
            return bool(path and read(Path(path)).keys()-{'power_widths','important_nets'})
        except (OSError,ValueError,AttributeError):
            return True  # the run tells what is wrong with it

    def profile_now(self):
        """(profile, grid) of the next run."""
        if self.rule_set:
            return self.rule_set['profile'],self.rule_set['grid']
        profile=read(Path(self.files['profile'])) if self.files.get('profile') else {}
        return profile,read(Path(self.files['grid'])) if self.files.get('grid') else profile.get('escape',{})

    def important(self,owner=None,typed=None):
        """Ask for the currents of the important nets. The answers go into the settings of the next runs. The answers, None after Cancel.

        typed: power_widths that the user has written in the wizard since.
        """
        from important_gui import Questions
        from power import validate
        try:
            profile,grid=self.profile_now()
            saved,chosen=profile.get('important_nets',{}),validate(self.power_widths)
            if typed is not None:
                if saved:
                    saved=net_answers.follow(net_answers.validate(saved),chosen,typed)
                chosen=typed
            dialog=Questions(owner or self,self,self.base,saved,chosen,grid)
        except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
            QMessageBox.warning(self,'PCB Assist',str(exc))
            return None
        answers=None
        if dialog.exec():
            answers=dialog.result_answers
            before,profile=profile,copy.deepcopy(profile)
            for key,value in [('important_nets',answers if answers['nets'] else None),('power_widths',dialog.result_widths)]:
                profile.pop(key,None)
                if value:
                    profile[key]=value
            grid=dict(grid,class_widths=True) if dialog.widen else grid
            self.power_widths=dict(dialog.result_widths)
            self.power_targets={}
            if self.rule_set or profile!=before or dialog.widen:
                self.rule_set=dict(profile=profile,grid=copy.deepcopy(grid),link=bool(self.rule_set and self.rule_set['link']))
            self.log.appendPlainText(self.t('Важные цепи','Important nets')+' · '+
                                     (', '.join(f'{n} {v:g} mm' for n,v in sorted(self.power_widths.items())) or '—'))
            self.stats()
            self.enable()
        dialog.deleteLater()
        return answers

    def power(self):
        from power_dialog import PowerDialog
        from power import validate
        if not self.base.get('traces'):
            self.important()
            return
        try:
            grid=self.files.get('grid')
            rules=self.rule_set['grid'] if self.rule_set else (read(Path(grid)) if grid else {})
            dialog=PowerDialog(self,self.base,validate(self.power_targets or self.power_widths),rules.get('power',[]))
        except (OSError,ValueError,TypeError,AttributeError) as err:
            QMessageBox.warning(self,'PCB Assist',str(err))
            return
        if dialog.exec():
            self.power_targets=dialog.selected()  # Of this run only. The router follows power_widths.
            self.start(dialog.mode)

    def circuits(self,checked=False,*,folder=None):
        from circuits_gui import Circuits
        dialog=Circuits(self,folder)
        dialog.exec()
        dialog.deleteLater()

    def decouple(self):
        from decouple_gui import Decoupling
        try:
            cfg=(self.rule_set['profile'] if self.rule_set else
                 read(Path(self.files['profile'])) if self.files.get('profile') else {})
            dialog=Decoupling(self,cfg)
        except (OSError,ValueError,TypeError,AttributeError) as err:
            QMessageBox.warning(self,'PCB Assist',str(err))
            return
        if dialog.exec():
            self.decoupling=dialog.selection
            if dialog.loose and not (self.base['traces'] or self.base['vias']):
                self.place.setChecked(True)
            self.enable()

    def mechanics(self):
        from access_gui import AccessDialog
        try:
            profile=(self.rule_set['profile'] if self.rule_set else
                     read(Path(self.files['profile'])) if self.files.get('profile') else {})
            dialog=AccessDialog(self,Board,profile)
        except (ValueError,TypeError,KeyError,OSError) as exc:
            QMessageBox.warning(self,'PCB Assist',str(exc))
            return
        if dialog.exec():
            self.access=dialog.data
            if any(s.get('auto') for s in self.access['ports'].values()) and not (self.base['traces'] or self.base['vias']):
                self.place.setChecked(True)
            self.canvas.update()
            self.enable()

    def read_locks(self):
        if self.layers in (6,8):
            self.signal_layers=self.base['multilayer']['signal_layers']
            if self.files.get('grid'):
                try:
                    names=read(Path(self.files['grid'])).get('signal_layers',self.signal_layers)
                    if not isinstance(names,list) or not all(isinstance(n,str) for n in names):
                        raise ValueError('Invalid signal_layers')
                    self.signal_layers=names
                except (ValueError,OSError,AttributeError) as exc:
                    self.log.appendPlainText(str(exc))
            self.log.appendPlainText('Grid · '+', '.join(self.signal_layers))

        self.access={}
        self.decoupling={}
        self.signal_settings=None
        self.power_widths={}
        self.power_targets={}
        self.contact_refs=[]
        if self.layers==2:
            try:
                profile=read(Path(self.files['profile'])) if self.files.get('profile') else {}
                cfg=read(Path(self.files['grid'])) if self.files.get('grid') else profile.get('escape',{})
                self.contact_refs=[r for r in cfg.get('contact_refs',[]) if isinstance(r,str)]
            except (AttributeError,ValueError,OSError,TypeError):
                pass
        try:
            cfg=read(Path(self.files['profile'])) if self.files.get('profile') else {}
            self.signal_settings=cfg.get('signal_check')
            self.power_widths=cfg.get('power_widths',{})
            self.power_targets={}
            self.profile_locks=set(cfg.get('fixed',{}))
            from access import validate
            validate(cfg.get('access',{}))
            self.access=copy.deepcopy(cfg.get('access',{}))
            if isinstance(cfg.get('decoupling'),dict):
                self.decoupling=copy.deepcopy(cfg['decoupling'])
        except (AttributeError,ValueError,OSError,TypeError):
            self.profile_locks=set(self.base['parts'])
        self.canvas.update()

    def show_board(self,before,smooth=False):
        self.edit.setChecked(False)
        self.canvas.moving=None
        self.before.setChecked(before)
        self.after.setChecked(not before)
        self.canvas.data=self.base if before else self.active
        self.canvas.hot='' if before else self.last_part
        self.canvas.mark=[]
        self.aim(smooth)
        self.canvas.update()

    def aim(self,smooth=False):
        """Parts beside the board are shown with it until they have their places. Routing is shown on the board alone."""
        data=self.canvas.data
        if data:
            self.canvas.aim(board_frame.frame(self.base['bounds'],data['parts'],self.routing and data is not self.base),smooth)

    def start_routing(self):
        if not self.routing:
            self.routing=True
            self.aim(smooth=True)

    def open_wizard(self):
        if self.proc:
            return
        if not self.base:
            self.choose()
            self.wizard_pending=bool(self.proc)
            return
        from wizard_gui import Wizard
        try:
            dialog=Wizard(self)
            dialog.exec()
            dialog.deleteLater()
        except (OSError,ValueError,KeyError,TypeError) as exc:
            QMessageBox.warning(self,'PCB Assist',str(exc))

    def choose(self):
        start=self.closed_result() or (self.src.parent if self.src else Path.home())
        name,_=QFileDialog.getOpenFileName(self,self.t('Открыть плату','Open board'),str(start),'KiCad (*.kicad_pcb)')
        if name:
            self.load_board(Path(name))

    def dragEnterEvent(self,e):
        urls=e.mimeData().urls()
        if self.proc is None and urls and urls[0].toLocalFile().endswith('.kicad_pcb'):
            e.acceptProposedAction()

    def dropEvent(self,e):
        if self.proc is None:
            self.load_board(Path(e.mimeData().urls()[0].toLocalFile()))

    def setup_race(self):
        from race_gui import Setup
        dialog=Setup(self)
        if dialog.exec():
            self.race=dialog.options
            if self.race:
                self.route.setChecked(True)
            self.enable()
        dialog.deleteLater()

    def show_race(self):
        from race_gui import Standings
        if self.standings:
            if not self.results_dialog:
                self.results_dialog=Standings(self)
            self.results_dialog.refresh(self.standings)
            self.results_dialog.show()
            self.results_dialog.raise_()

    def configure(self):
        from settings_editor import Settings
        try:
            if self.rule_set is None:
                profile=read(Path(self.files['profile'])) if self.files.get('profile') else {}
                grid=read(Path(self.files['grid'])) if self.files.get('grid') else profile.get('escape',{})
            else:
                profile,grid=self.rule_set['profile'],self.rule_set['grid']
            dialog=Settings(self,self.base,profile,grid,self.escape.isChecked(),self.lang,
                            linked=bool(self.rule_set and self.rule_set['link']))
        except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError) as exc:
            QMessageBox.warning(self,'PCB Assist',str(exc))
            return
        if dialog.exec():
            cfg,grid,check=dialog.result_values
            previous=self.place.isEnabled()
            self.rule_set=dict(profile=cfg,grid=grid,link=dialog.mode.currentIndex()==1)
            self.contact_refs=grid.get('contact_refs',[]) if self.layers==2 else []
            self.signal_settings=cfg.get('signal_check')
            self.power_widths=cfg.get('power_widths',{})
            self.power_targets={}
            self.profile_locks=set(cfg.get('fixed',{}))
            self.escape.setChecked(check)
            if 'place' not in cfg:
                self.place.setChecked(False)
            elif (check or (not previous and cfg['place'])) and not (self.base['traces'] or self.base['vias']):
                self.place.setChecked(True)
            self.canvas.update()
            self.stats()
            self.enable()
        dialog.deleteLater()

    def options(self):
        dlg=QDialog(self)
        dlg.setWindowTitle(self.t('Настройки запуска','Run settings'))
        dlg.resize(690,340)
        layout=QVBoxLayout(dlg)
        inputs={}
        for key,title in [('profile',self.t('Профиль','Profile')),('grid',self.t('Правила сетки','Grid rules')),
                          ('critical','critical.json'),('routing','routing.json'),('output',self.t('Каталог запусков','Runs directory'))]:
            if (self.layers!=4 and key=='routing') or (self.layers not in (4,6,8) and key=='critical'):
                continue
            r=row(layout)
            label(r,title).setFixedWidth(150)
            line=QLineEdit(str(self.output) if key=='output' else self.files[key])
            line.setClearButtonEnabled(True)
            inputs[key]=line
            r.addWidget(line)
            button=QPushButton('…')
            button.setFixedWidth(42)
            r.addWidget(button)
            def browse(checked=False,key=key,line=line):
                p=str(self.src.parent)
                name=(QFileDialog.getExistingDirectory(dlg,'',p) if key=='output' else
                      QFileDialog.getOpenFileName(dlg,'',p,'JSON (*.json)')[0])
                if name:
                    line.setText(name)
            button.clicked.connect(browse)
        note=label(layout,self.t('Каждый запуск создаёт новую папку. Очистите поле необязательного файла, чтобы отключить его.',
                                 'Each run creates a new directory. Clear an optional field to skip that file.'),'muted')
        note.setWordWrap(True)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.t('Отмена','Cancel'))
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        if dlg.exec():
            out=inputs.pop('output').text().strip()
            files={key:str(Path(w.text().strip()).expanduser().resolve()) if w.text().strip() else ''
                   for key,w in inputs.items()}
            if any(files[k]!=self.files[k] for k in ('profile','grid')):
                if (self.rule_set or self.access or self.decoupling) and QMessageBox.question(self,'PCB Assist',self.t(
                        'Заменить настройки из редактора выбранными файлами?',
                        'Replace editor settings with the selected files?'))!=QMessageBox.StandardButton.Yes:
                    return
                self.rule_set=None
                self.files.update(files)
                self.read_locks()
                try:
                    profile=read(Path(files['profile'])) if files['profile'] else {}
                    self.escape.setChecked(isinstance(profile,dict) and 'escape' in profile)
                except (OSError,ValueError):
                    self.escape.setChecked(False)
                if not self.files['profile']:
                    self.place.setChecked(False)
            self.files.update(files)
            if out:
                self.output=Path(out).expanduser().resolve()
            self.switch(self.lang)

    def reset(self):
        self.motion.clear()
        self.watch_seed=self.heat=self.heat_stamp=None
        self.crash=None
        self.crash_btn.hide()
        self.standings=None
        if self.results_dialog:
            self.results_dialog.hide()
            self.results_dialog.clear_frames()
        self.result=None
        self.replaced=None
        self.replace_stage,self.replace_step='start','…'
        if self.outcome:
            self.outcome.close()
            self.outcome=None
        self.last_part=''
        self.passes=[]
        self.chart.values=[]
        self.chart.update()
        self.findings=[]
        self.rejects=[]
        self.marker_timeout.stop()
        self.issues.clear()
        self.repaired=False
        self.moved=0
        self.placed_refs=set()
        self.grid_limit=0
        self.attempt=''
        self.opt_stage='baseline'
        self.opt_stages=list(OPT_STAGES)
        self.initial_opens=None
        self.frame=None
        self.log.clear()
        self.elapsed.setText('00:00')
        self.coords.clear()
        self.started=None
        self.show_board(False)

    def load_board(self,path):
        if self.proc:
            return
        self.zone.setChecked(False)
        self.edits.clear()
        self.access={}
        self.decoupling={}
        self.signal_settings=None
        self.power_widths={}
        self.power_targets={}
        self.race=None
        self.rule_set=None
        self.profile_locks.clear()
        self.src=path.resolve()
        self.base=self.active=self.root=None
        self.routing=False
        self.canvas.slide.stop()
        self.canvas.around=None
        self.reset()
        self.canvas.fit()
        self.title.setText(self.src.name)
        self.title.setToolTip(str(self.src))
        self.output=run_workspace.results()
        if HOME/'examples' in self.src.parents or demos.BASE in self.src.parents:
            self.title.setText('DEMO   /   '+self.src.name)
        self.files={}
        self.search.clear()
        self.phase='preview'
        self.launch('preview',self.src)

    def loaded(self,data):
        self.enclosure=None
        self.model_heights={}
        self.auto_sides.setChecked(False)
        self.base=data
        if data['contours']:
            xs,ys=zip(*data['contours'][0])
            data['bounds']=[min(xs),min(ys),max(xs)-min(xs),max(ys)-min(ys)]
        self.active=copy.deepcopy(data)
        self.layers=data['layers']
        for key in ['profile','grid','critical','routing']:
            name='grid2' if key=='grid' and self.layers==2 else key
            f=self.src.with_name(name+'.json')
            self.files[key]=str(f) if f.is_file() and (self.layers==4 or key in ('profile','grid') or (self.layers in (6,8) and key=='critical')) else ''
        if not self.files['grid'] and self.layers==2 and (
                data.get('sha256')=='52eb29fc377892dded0f40131e0fa043a0f4de0000e1c5daeded3670ab2782d6'
                or self.src==(HOME/'icesio/original/icesio_V2.kicad_pcb').resolve()):
            example=HOME/'examples/icesio-grid2.json'
            if example.is_file():
                self.files['grid']=str(example)
        if (not self.files['grid'] and self.layers==4 and
                data.get('sha256')=='2fd8ec940924a3fbebc317671595d95e1b7b3fce0f9ccea1b7109145da5dccd3'):
            self.files['grid']=str(HOME/'examples/pro-v06-grid.json')
        self.repair.setChecked(data['edges']['status']=='ready')
        self.place.setChecked(False)
        self.route.setChecked(False)
        self.rotate.setChecked(True)
        self.reroute.setChecked(False)
        self.adaptive.setChecked(False)
        self.detour.setChecked(False)
        self.budget.setValue(-1)
        self.optimize.setChecked(False)
        try:
            cfg=read(Path(self.files['profile'])) if self.files['profile'] else {}
            auto=any(s.get('auto') for s in cfg.get('access',{}).get('ports',{}).values())
            self.place.setChecked(bool(cfg.get('place') or auto) and not (data['traces'] or data['vias']))
            self.escape.setChecked('escape' in cfg)
        except (ValueError,OSError,AttributeError) as exc:
            self.log.appendPlainText(str(exc))
            self.escape.setChecked(False)
        self.read_locks()
        self.seed_key='route-seeds/'+hashlib.sha256(str(self.src).encode()).hexdigest()
        default=42 if self.layers in (4,6,8) else 7 if self.layers==2 else 61
        self.seed.setValue(self.settings.value(self.seed_key,default,type=int))
        self.side.setCurrentIndex(0)
        self.show_board(False)
        self.switch(self.lang)
        self.phase='ready'
        self.log.appendPlainText(str(self.src))
        edge=data['edges']
        if edge['status']!='ok':
            self.log.appendPlainText(self.edge_note.text())
            for f in edge['fixes']:
                x,y=f['old_nm']
                self.log.appendPlainText(f"Edge.Cuts   X {x/1e6:.6f}   Y {y/1e6:.6f}   Δ {f['gap_mm']:.6f} mm")
        for row in data.get('repeats',[]):
            self.log.appendPlainText('△ '+self.repeat_text(row))
        if self.files['grid']:
            self.log.appendPlainText(self.files['grid'])
        self.log.appendPlainText(self.t('Работаем на копии. Выберите этапы и нажмите «Запустить».',
                                        'Working on a copy. Choose steps and press Run.'))

    def pair_route(self):
        from pair_dialog import PairDialog
        dialog=PairDialog(self,self.base)
        if dialog.exec():
            self.start(pair=dialog.values())
        dialog.deleteLater()

    def rearrange_blocked(self):
        """Why this board cannot get new places now, or ''. The rest is found by the window itself."""
        if not self.base:
            return ''
        if self.layers!=2:
            return self.t('Только для двухслойных плат','Only for two-layer boards')
        if self.edits:
            return self.t('Сначала сохраните или отмените правку деталей','Save or undo the changes of the parts first')
        if self.zone.isChecked():
            return self.t('Снимите галочку «В рамке»: детали переставляются на всей плате',
                          'Turn “In selection” off: parts are rearranged on the whole board')
        status=self.base.get('edges',{}).get('status','ok')
        if status!='ok' and self.closed_result():
            return self.t('Контур замкнут в результате, а здесь открыт исходный файл. Нажмите «Открыть плату» и выберите результат',
                          'The outline is closed in the result, but the original file is open here. Press “Open board” and choose the result')
        if status=='ready':
            return self.t('Сначала замкните контур: отметьте «Замкнуть на копии», нажмите «Запустить» и откройте результат',
                          'Close the outline first: tick “Close gaps on copy”, press “Run” and open the result')
        if status!='ok':
            return self.t('Сначала замкните контур платы','Close the board outline first')
        return ''

    def closed_result(self):
        """The result of a run that closed the outline of this board. The window still has the original open."""
        return self.result if self.repaired and self.result and self.result.is_file() else None

    def rearrange(self):
        dialog=replace_gui.Rearrange(self,self.job_inputs())
        if dialog.exec():
            self.usual=dialog.usual
            self.start(replace=dialog.values())
        dialog.deleteLater()

    def show_outcome(self,root=None):
        """The table of a run with new places. root: of an earlier run from the history, whose boards can only be opened."""
        try:
            dialog=replace_gui.Outcome(self,root or self.root,None if root and (root!=self.root or not self.replaced) else self.show_variant)
        except (OSError,ValueError,KeyError,TypeError) as exc:
            QMessageBox.warning(self,'PCB Assist',str(exc))
            return
        if self.outcome:
            self.outcome.close()
        self.outcome=dialog
        dialog.show()  # beside the main window, which shows the chosen board

    def show_variant(self,number):
        """Show a board of the run with new places: a number of its table, None for the board of the user."""
        rows={0:self.replaced.get('present')}|{row['number']:row.get('routed') for row in self.replaced.get('tries',())}
        if number is None:
            self.result=self.report=None
            self.findings=[]
            self.issues.clear()
            self.active=copy.deepcopy(self.base)
        else:
            board=self.root/rows[number]['board']
            try:
                active=read(board.parent/'metrics.json')['active']
            except (OSError,ValueError,KeyError) as exc:
                QMessageBox.warning(self,'PCB Assist',str(exc))
                return
            self.result,self.report,self.active=board,board.parent,active
            self.read_findings(self.active)
        self.last_part=''
        self.show_board(False)
        self.stats()
        self.enable()

    def straighten(self):
        dialog=QDialog(self)
        dialog.setWindowTitle(self.t('Сглаживание дорожек','Straighten tracks'))
        box=QVBoxLayout(dialog)
        frame=self.region if self.zone.isChecked() else None
        scope=self.t('Вся плата','Entire board') if not frame else self.t('Рамка','Selection')+' · '+', '.join(f'{v:.2f}' for v in frame)+' mm'
        box.addWidget(QLabel(scope+self.t(' · все слои',' · all layers')))
        combo=QComboBox()
        combo.addItem(self.t('Все подходящие цепи','All eligible nets'),'')
        for name in sorted({t[0] for t in self.base['traces'] if t[0]}):
            combo.addItem(name,name)
        combo.setCurrentIndex(max(0,combo.findData(self.canvas.exact)))
        box.addWidget(combo)
        note=QLabel(self.t('Копия открытого исходника. Сохраняются переходы, слои, ширины и участки на границе рамки. Защищённые цепи пропускаются.',
                           'Copy of the opened source. Vias, layers, widths and boundary segments stay fixed. Protected nets are skipped.'))
        note.setWordWrap(True)
        box.addWidget(note)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        box.addWidget(buttons)
        if dialog.exec():
            selection={'rect':list(frame)} if frame else {}
            if combo.currentData():
                selection['net']=combo.currentData()
            self.start(straighten=selection)
        dialog.deleteLater()

    def job_inputs(self):
        """The board and the settings of this window for a run."""
        job=dict(board=str(self.src),layers=self.layers,seed=self.seed.value(),**self.files)
        if self.layers in (6,8):
            job['signal_layers']=self.signal_layers
        if self.rule_set:
            job['settings']=copy.deepcopy(self.rule_set)
        if self.decoupling:
            job['decoupling']=copy.deepcopy(self.decoupling)
        if self.access:
            job['access']=copy.deepcopy(self.access)
        job['edits']=copy.deepcopy(self.edits)
        job['sha256']=self.base.get('sha256')
        return job

    def start(self,power_mode=None,signals=None,straighten=None,stitch=None,pair=None,functions=None,auto_grid=False,replace=None):
        button=self.replace_btn if replace else self.pair_btn if pair else self.smooth_btn if straighten is not None else self.power_btn if power_mode or signals else self.go
        if not button.isEnabled():
            return
        self.job=self.job_inputs()
        if auto_grid:
            self.job['auto_grid']=True
        self.job['fixes']=self.base['edges']['fixes']
        for key in ('place','rotate','escape','route','reroute','repair','optimize'):
            obj=getattr(self,key)
            self.job[key]=obj.isEnabled() and obj.isChecked()
        if self.auto_sides.isEnabled() and self.auto_sides.isChecked():
            self.job.update(auto_sides=True,enclosure=copy.deepcopy(self.enclosure),
                            heights=dict(self.model_heights))
        self.job['adaptive']=self.job['place'] and self.adaptive.isChecked()
        if replace:
            self.job.update(replace=replace,place=False,rotate=False,route=False,adaptive=False,
                            repair=False,escape=False,reroute=False,optimize=False)
        elif pair:
            self.job.update(diff_pair=pair,place=False,rotate=False,route=False,adaptive=False,
                            repair=False,escape=False,reroute=False,optimize=False)
        elif straighten is not None:
            self.job.update(straighten=straighten,place=False,rotate=False,route=False,adaptive=False,
                            repair=False,escape=False,reroute=False,optimize=False)
        elif signals:
            self.job.update(signal_check=signals,place=False,rotate=False,route=False,adaptive=False,
                            repair=False,escape=False,reroute=False,optimize=False)
            if stitch is not None:
                self.job['stitch']=stitch
        elif power_mode:
            self.job.update(power_mode=power_mode,power_widths=self.power_targets,
                            place=False,rotate=False,route=False,adaptive=False,escape=False,
                            reroute=False,optimize=power_mode=='widen')
        elif self.budget.isEnabled():
            self.job.update(detour=True,optimize=True,via_limit=None if self.budget.value()<0 else self.budget.value())
        if not replace and not pair and straighten is None and not signals and not power_mode and self.zone.isChecked():
            self.job.update(area=list(self.region),route=True,reroute=False,optimize=False,place=False,
                            adaptive=False,escape=False,repair=False)
        elif self.race and self.job['route']:
            self.job['race']=dict(self.race)
        try:
            root=self.output/(self.src.stem+'-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
            root=run_workspace.start(root)
            if functions is not None:
                (root/'blocks.json').write_text(json.dumps(functions,ensure_ascii=False,indent=2))
            (root/'job.json').write_text(json.dumps(self.job,indent=2))
        except OSError as err:
            crash_report.capture(self,'start',str(err),run=False)
            QMessageBox.warning(self,'PCB Assist',str(err))
            return
        self.begin_run(root)

    def begin_run(self,root):
        self.root=root
        self.destination=self.output/root.name
        run_history.remember(self.settings,root,self.job['board'],'running',self.job)
        self.search.clear()
        self.active=copy.deepcopy(draft(self.base,self.edits))
        self.routing=False
        self.reset()
        if self.job['reroute']:
            self.active.update(traces=[],vias=[],via_sizes=[],length=0)
        self.initial_copper={k:self.active[k] for k in ('traces','vias','via_sizes','length')}
        self.started=time.monotonic()
        self.phase='start'
        self.log.appendPlainText(str(root))
        self.launch('run',root)

    def launch(self,cmd,path):
        self.previewing=cmd=='preview'
        self.buffer=b''
        self.proc=QProcess(self)
        desktop_runtime.session(self.proc)
        self.proc.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self.consume)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.failed)
        self.proc.setWorkingDirectory(str(HOME if self.previewing else self.root))
        environment=QProcessEnvironment.systemEnvironment()
        for name in ('TMPDIR','TMP','TEMP'):
            environment.insert(name,str(Path.home()/'tmp' if self.previewing else self.root.parent))
        self.proc.setProcessEnvironment(environment)
        self.proc.start(sys.executable,['-B','-u',str(SRC/'gui_worker.py'),cmd,str(path)])
        self.stats()
        self.enable()

    def failed(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            self.log.appendPlainText('FailedToStart · '+self.proc.errorString())
            self.finished(1)

    def consume(self,end=False):
        if self.proc is None:
            return
        buf=self.buffer+bytes(self.proc.readAllStandardOutput())
        lines=buf.split(b'\n')
        self.buffer=lines.pop()
        if end and self.buffer:
            lines.append(self.buffer)
            self.buffer=b''
        for line in lines:
            msg=line.decode('utf8','replace').rstrip()
            if not msg:
                continue
            if msg.startswith('@pcb '):
                try:
                    self.receive(json.loads(msg[5:]))
                except (ValueError,OSError,KeyError,TypeError) as exc:
                    self.log.appendPlainText(str(exc))
            else:
                self.log.appendPlainText(msg)
                if self.root:
                    with (self.root/'run.log').open('a') as f:
                        print(msg,file=f)

    def receive(self,event):
        kind=event.pop('event')
        if kind=='preview':
            self.loaded(event['data'])
        elif kind=='paired':
            a,b=event['length_mm']
            self.log.appendPlainText(self.t('Пара · новые участки','Pair · new spans')+
              f" · {a:.3f} / {b:.3f} mm · Δ {event['skew_mm']:.3f} mm · ∥ {event['percent']:.1f}% · g {event['gap_mm']:.3f} mm")
        elif kind=='stitched':
            msg={'single':self.t('Нужны две заливки на разных слоях','Need pours on two layers'),
                 'limit':self.t('Лимит переходов исчерпан','Via limit reached'),
                 'fixed':self.t('Земля закреплена','Ground is frozen'),
                 'space':self.t('Нет места для сшивки','No eligible sites'),
                 'guard':self.t('Изменения отклонены проверкой','Changes rejected by audit'),
                 'added':self.t('Добавлено переходов','Added vias')}
            self.log.appendPlainText(f"{event['net']} · {msg[event['reason']]} · {event['count']}")
        elif kind=='straightened':
            a,b=event['before'],event['after']
            self.log.appendPlainText(self.t('Улучшено участков','Improved paths')+f" · {event['count']}"+
                self.t('   Зубцы','   Teeth')+f" {a['teeth']} → {b['teeth']}"+
                self.t('   Короткие','   Short')+f" {a['short']} → {b['short']}"+
                self.t('   Отклонено попыток','   Rejected trials')+f" · {event['declined']}")
        elif kind=='retained':
            self.initial_copper=event['copper']
            self.active.update(self.initial_copper)
            self.canvas.update()
            self.log.appendPlainText(self.t('Сохранено закреплённых элементов','Locked items retained')+
                                     ' · '+str(event['count']))
            if event['reuse']:
                self.log.appendPlainText(self.t('Используем существующую зону','Reusing existing zone'))
        elif kind=='corrected':
            self.active['contours']=event['rings']
            self.active.pop('edges',None)
            self.repaired=True
            self.enable()
            self.canvas.update()
            self.log.appendPlainText(self.t('Стыков исправлено на копии','Gaps closed on copy')+
                                     ' · '+str(event['count'])+' · corrected/')
        elif kind=='reject':
            ref=event['ref']
            self.highlight(event['targets'])
            self.canvas.mark.extend([[x,y] for num,x,y in event['pins']
                                     if ref+'.'+num in event['targets']])
            self.rejects.append((ref,event['targets'],self.canvas.mark[:]))
            self.marker_timeout.start(1200)
            self.canvas.update()
        elif kind=='part':
            self.last_part=event.pop('ref')
            if self.live_view.isChecked() and not self.stopping:
                self.motion.add(self.last_part,self.active['parts'][self.last_part],event)
            self.active['pad_shapes'][self.last_part]=event.pop('shapes')
            self.active['parts'][self.last_part].update(event)
            self.placed_refs.add(self.last_part)
            self.moved=len(self.placed_refs)
            if self.after.isChecked():
                self.canvas.hot=self.last_part
                self.canvas.update()
        elif kind=='area_summary':
            self.log.appendPlainText(self.t('Изменено участков','Changed runs')+f" · {event['changed']}"+
                                     self.t(' · Сохранено объектов меди',' · Retained copper items')+
                                     f" · {event['retained']}")
        elif kind=='area_skip':
            self.log.appendPlainText(self.t('Без изменений. Увеличьте рамку или проверьте начало сетки.',
                                             'No change. Enlarge the selection or check the grid origin.'))
        elif kind=='area' and not self.stopping:
            self.phase='area'
            self.start_routing()
            self.area_progress=f"{event['step']} / {event['total']}"
            self.last_part=event['net']
        elif kind=='adaptive':
            if self.stopping:
                return
            self.phase='place'
            message=self.t('Проба','Trial')+f" {event['round']}/3 · Seed {event['seed']}"
            if 'testing' in event:
                self.last_part=event['testing']
                self.canvas.hot=self.last_part
                self.canvas.update()
                message+=f" · {event['testing']} #{event['number']}"
            if 'scores' in event:
                def score(values):
                    return self.t('нет выхода','blocked') if values[0] else f'{values[1]} / {values[2]}'
                message+=' · '+self.t('цепи / точки','nets / points')+' · '+' → '.join(map(score,event['scores']))
            if 'move' in event:
                move=event['move']
                why=move['reason']
                self.canvas.mark=[why['xy']]
                self.marker_timeout.start(1800)
                self.canvas.update()
                signals=self.job.get('signal_layers',['F.Cu','In2.Cu','B.Cu'])
                layer=[*signals,self.t('переход','via')][why['layer']]
                message+=f" · {move['ref']} {move['before']} → {move['after']} · {why['net']} {layer} {why['xy']}"
            self.log.appendPlainText(message)
        elif kind in ('snapshot','retry'):
            self.motion.clear()
            self.watch_seed=self.heat=self.heat_stamp=None
            if self.results_dialog:
                self.results_dialog.clear_frames()
            if kind=='retry':
                self.standings=None
                self.passes=[]
                self.frame=None
                self.chart.values=[]
                self.chart.update()
                self.phase='place'
                self.attempt=''
                self.log.appendPlainText(self.t('Повтор с новой расстановкой','Retry with revised placement'))
            data=read(self.root/event['folder']/'metrics.json')['active']
            self.initial_opens=data['drc']['opens']
            self.active=data
            self.last_part=''
            self.show_board(self.before.isChecked(),smooth=True)
        elif kind=='accepted':
            if not self.stopping:
                self.active.update(event['copper'])
                self.active.pop('drc',None)
                self.canvas.update()
        elif kind=='optimization':
            if not self.stopping:
                self.phase='optimize'
                self.opt_stage=event['stage']
                self.log.appendPlainText(self.t(*OPT_STAGES[self.opt_stage]))
        elif kind=='race' and not self.stopping:
            first=self.standings is None
            self.standings=event['summary']
            self.phase='race'
            self.start_routing()
            self.grid_limit=self.standings['limit']
            self.results_btn.show()
            if first:
                self.log.appendPlainText(self.t('Соревнование · процессов ','Seed race · workers ')+
                                         str(self.standings['workers']))
            if self.results_dialog and self.results_dialog.isVisible():
                self.results_dialog.refresh(self.standings)
            winner=self.standings['winner']
            if winner is not None:
                self.seed.setValue(winner)
                self.passes=[]
                self.read_passes(self.root/'trials'/str(winner))
                self.log.appendPlainText(self.t('Победитель','Winner')+f' · Seed {winner}')
            elif self.standings.get('finished'):
                self.log.appendPlainText(self.t('Нет победителя. Откройте таблицу seed.',
                                                'No winner. Open Seed results.'))
        elif kind=='one_side':
            self.log.appendPlainText(self.t('Вся медь платы на одной стороне. Сначала ищу путь только на ней, до {minutes} мин.',
                'All copper of the board is on one side. First only that side is tried, for up to {minutes} min.').replace('{minutes}',str(event['minutes'])))
        elif kind=='both_sides':
            self.log.appendPlainText(self.t('На одной стороне не получилось. Развожу на двух.','One side is not enough. Now both sides are used.'))
        elif kind=='windows':
            self.log.appendPlainText(self.t('Проверено контактных окон','Contact windows checked')+f" · {event['count']}")
        elif kind=='verified':
            changed=event['selected'].startswith('try-')
            self.log.appendPlainText(self.t('Обход принят','Detour accepted') if changed else
                                     self.t('Обход не потребовался','No detour needed'))
        elif kind=='replace':
            if self.stopping:
                return
            self.phase='replace'
            self.replace_stage,total=event['stage'],event.get('total',0)
            self.replace_step=f"{event['done']} / {total}" if total else '…'
            self.progress.setRange(0,total)
            self.progress.setValue(event.get('done',0))
            self.log.appendPlainText(self.t(*replace_gui.STAGES[self.replace_stage])+(' · '+self.replace_step if total else ''))
        elif kind=='replaced':
            self.replaced=read(self.root/event['file'])
            if self.replaced.get('chosen'):
                self.show_variant(self.replaced['chosen'])
        elif kind=='done':
            self.motion.clear()
            self.heat=self.heat_stamp=None
            self.report=self.root/event['folder']
            data=read(self.report/'metrics.json')['active']
            self.read_findings(data)
            for line in [*filter(None,[self.side_line(data)]),*self.asked_lines(data)]:
                self.log.appendPlainText(line)
            self.active=data
            self.result=self.root/event['pcb']
            self.last_part=''
            self.show_board(False,smooth=True)
        elif not self.stopping:
            self.phase=kind
            if kind in ('route','optimize','detour'):
                self.start_routing()
            if kind=='optimize':
                self.opt_stages=event.get('stages',list(OPT_STAGES))
                self.progress.setRange(0,len(self.opt_stages))
                self.opt_stage='baseline'
                if self.root and self.job['route']:
                    self.active=read(self.root/event.get('folder','route/report')/'metrics.json')['active']
                    self.show_board(self.before.isChecked())
                self.log.appendPlainText(self.t('Оптимизация и проверка DRC…','Optimizing and checking DRC…'))
            if kind=='route':
                self.heat=self.heat_stamp=None
                self.grid_limit=event['limit']
                self.attempt=f"{event['attempt']}/{event['total']}"
                self.seed.setValue(event['seed'])
                if event['attempt']>1:
                    self.log.appendPlainText(self.t('Остались конфликты. Новый seed.',
                                                    'Conflicts remain. Trying another seed.'))
                    self.passes=[]
                    self.frame=None
                    self.chart.values=[]
                    self.chart.update()
                    self.active.pop("live",None)
                    self.active.update(self.initial_copper)
                    self.canvas.update()
                self.log.appendPlainText(self.t('Попытка ','Attempt ')+self.attempt+f" · Seed {event['seed']}")
                self.active.pop('drc',None)
                self.log.appendPlainText(self.t('Сборка и запуск движка…','Compiling and starting router…'))
        self.stats()

    def repeat_text(self,row):
        return self.t('Повторяющиеся обозначения','Repeated references')+f" · {row['ref'] or '—'} ×{len(row['parts'])}"

    def side_line(self,data):
        """Said with the result when the tracks of a single-sided board needed the other side, else ''."""
        found=route_note.one_side(data) if self.job.get('route') else None
        return self.t('На одной стороне не получилось, разведено на двух. Переходных: {vias}',
                      'One side was not enough, the board is routed on both. Vias: {vias}').replace('{vias}',str(found[1])) if found else ''

    def asked_lines(self,data):
        """What became of the answers about important nets, a line for each of them."""
        t,lines,left=self.t,[],[]
        for net,row in (data.get('asked') or {}).get('nets',{}).items():
            got='' if row['weakest'] is None else ' · '+t('слабее всего','weakest')+f" {row['weakest']:g} mm ≈ {row['amps']:.2g} A"
            if row['state']=='unknown':
                left.append(net+('' if row['weakest'] is None else f" {row['weakest']:g} mm ≈ {row['amps']:.2g} A"))
            elif row['need']:
                answer=row['answer']
                wanted=f"{answer['amps']:g} A" if 'amps' in answer else f"{answer['width_mm']:g} mm"
                if 'amps' in answer and None not in row['need'].values():
                    wanted+=' → '+' / '.join(dict.fromkeys(f'{mm:g}' for mm in row['need'].values()))+' mm'
                lines.append(f'{net} · {wanted} · '+(
                    t('дорожек нет','no tracks') if row['state']=='none' else t('нужна заливка','needs a copper area')+got if row['state']=='area' else
                    t('в заливке','in a copper area') if row['share'] is None else t('в полную ширину','at full width')+f" {row['share']}%{got}"+
                    (' · '+t('переходным мало меди','too little copper in vias')+f" {len(row['small'])}" if row['small'] else '')))
        if left:
            lines.append(t('Ток не указан','No current given')+' · '+', '.join(left))
        return [t('Важные цепи','Important nets')+' · '+line for line in lines]

    def read_findings(self,data):
        drc=read(self.report/'drc.json')
        self.parallel_hits={}
        self.findings=[]
        self.issues.clear()
        self.marker_timeout.stop()
        for ref,targets,points in self.rejects:
            self.issues.addItem('↷ '+ref+'   '+targets[0])
            self.issues.item(len(self.findings)).setToolTip(' '.join(targets))
            self.findings.append(points)
        rows=drc['violations']+drc.get('schematic_parity',[])+drc.get('unconnected_items',[])
        for v in sorted(rows,key=lambda a:a.get('severity')!='error'):
            title=v.get('description',v.get('type','?'))
            about=drc_key.items(v)
            desc=[x.get('description','') for x in about]
            pts=[(a['pos']['x'],a['pos']['y']) for a in about if 'pos' in a]
            sym={'error':'!','warning':'△'}.get(v.get('severity'),'·')
            self.issues.addItem(sym+' '+v.get('type',title))
            self.issues.item(len(self.findings)).setToolTip('\n'.join([title,*desc]))
            self.findings.append(pts)
        for issue in data['issues']:
            self.issues.addItem(str(issue))
            self.findings.append([])
        limited=data.get('drc',{}).get('limited')
        if limited:
            self.issues.addItem('△ '+self.t('Возможен лимит выдачи KiCad','KiCad listing may be capped')+' · '+', '.join(limited['types'])+
                                (' · '+self.t('Ошибки дорожек тоже могут быть скрыты','Errors of tracks may be hidden as well') if limited['hidden'] else ''))
            self.findings.append([])
        for row in data.get('gaps',[]):
            self.issues.addItem('△ '+self.t('Широкий зазор уменьшился','A wide gap has shrunk')+f" · {' ↔ '.join(row['nets'])} · {row['mm']:.2f} < {row['least']:.2f} mm")
            self.findings.append([])
        for row in data.get('repeats',[]):
            self.issues.addItem('△ '+self.repeat_text(row))
            self.issues.item(len(self.findings)).setToolTip(', '.join(row['parts'])+'\n'+', '.join(row['nets']))
            self.findings.append([data['parts'][ref]['xy'] for ref in row['parts']])

        classes=data.get('widths',{}).get('classes')
        if classes:
            self.log.appendPlainText(self.t('Ширина классов цепей, доля в полную ширину','Net class widths, share at full width')+' · '+
                ', '.join(f"{name} {row['target']:g} mm {int(100*row['full']/(row['length'] or 1))}%" for name,row in classes.items()))
        asked=data.get('asked') or {}
        for net,row in asked.get('nets',{}).items():
            for via in row['small']:
                self.issues.addItem(f"↔ {net} · "+self.t('переходным мало меди','too little copper in vias')+f" · {via['have']:g} < {via['need']:g} mm")
                self.findings.append([via['xy']])
            for spot in row['places']:
                self.issues.addItem(f"{'🔒' if spot['locked'] else '↔'} {net} · {spot['layer']} · {spot['width']:g} < {spot['need']:g} mm · {spot['mm']:.1f} mm"+
                                    ''.join(' · '+name for name in spot['pads'][:3])+(' · '+self.t('тесно','no room') if spot['tight'] else ''))
                self.issues.item(len(self.findings)).setToolTip(', '.join(spot['pads']))
                points=[p for x,y,a,b in spot['lines'] for p in ((x,y),(a,b))]
                self.findings.append([[(min(v)+max(v))/2 for v in zip(*points)],*points])
        for net,row in data.get('power',{}).items():
            if net_answers.told(asked,net,row['target']):
                continue
            self.log.appendPlainText(f"{net} · {row['below']:.3f} mm < {row['target']:g} mm")
            for seg in row['segments']:
                x,y,a,b=seg['xy']
                flag='🔒' if seg['locked'] else '↔'
                self.issues.addItem(f"{flag} {net} · {seg['layer']} · {seg['width']:g} < {row['target']:g} mm")
                self.findings.append([((x+a)/2,(y+b)/2),(x,y),(a,b)])

        if 'diff_pair' in data:
            summary=data['diff_pair']
            cfg,measure=summary['settings'],summary['result']
            for key,path,length in zip(('plus','minus'),measure['paths'],measure['length_mm']):
                self.issues.addItem(f"∥ {cfg[key]} · {length:.3f} mm · {cfg['layer']}")
                points=[[x/1e6,y/1e6] for x,y in path]
                self.findings.append([[sum(v)/len(points) for v in zip(*points)],*points])
        if 'signals' in data:
            r=data['signals']
            log=self.log.appendPlainText
            log(self.t('Соседство / просветы','Proximity / openings')+f" · {len(r['near'])} / {len(r['gaps'])}")
            if not r['comparable']:
                log(self.t('Соседство не проверено. Нужны обе группы дорожек.',
                           'Proximity unchecked. Both track groups are required.'))
            if r['missing']:
                log(self.t('Нет дорожек · ','No tracks · ')+', '.join(r['missing']))
            for layer,mm in r['unreferenced'].items():
                log(layer+self.t(' · без соседней заливки земли',' · no adjacent ground fill')+f' · {mm:.2f} mm')
            grounds=r.get('ground_vias',[])
            log(self.t('Земляные переходы','Ground vias')+f" · {len(grounds)} · "+', '.join(r.get('ground_layers',[])))
            labels={'unknown':self.t('Опора не определена','Reference unknown'),
                    'shared':self.t('Общая опора','Shared reference'),
                    'near':self.t('Близкий переход','Nearby bridge'),
                    'far':self.t('Дальний переход','Distant bridge'),
                    'missing':self.t('Нет прямого перехода','No direct bridge')}
            def finding(title,pts):
                self.issues.addItem(title)
                self.issues.item(len(self.findings)).setToolTip(title)
                self.findings.append(pts)
            rows=r.get('returns',[])
            log(' · '.join(f"{text} {sum(h['state']==state for h in rows)}"
                           for state,text in labels.items() if any(h['state']==state for h in rows)))
            old={(n,x,y) for n,x,y in self.base['vias']}
            for via in grounds:
                x,y=via['xy']
                if (via['net'],x,y) not in old:
                    finding(f"＋ {via['net']} · {x:.2f}, {y:.2f}",[via['xy']])
            for hit in rows:
                title='↩ '+hit['net']+' · '+labels[hit['state']]
                if hit['distance'] is not None:
                    title+=f" · {hit['distance']:.2f} mm"
                finding(title+' · '+' / '.join(hit['layers']),hit['focus'])
            parallel=r.get('parallel',[])
            log(self.t('Параллельные участки','Parallel runs')+f' · {len(parallel)}')
            for hit in parallel+r['near']+r['gaps']:
                a,b=hit['lines'][0] if 'ratio' in hit else hit.get('focus') or max(hit['lines'],key=lambda line:math.dist(*line))
                label=hit['net']+' · '+hit['layer']
                if 'other' in hit:
                    label+=f" ↔ {hit['other']} · {hit['gap']:.3f} mm"
                else:
                    label+=f" → {hit['ref']} · {hit['mm']:.3f} mm"+(' · via' if hit['via'] else '')
                if 'ratio' in hit:
                    label=f"∥ {hit['net']} ↔ {hit['other']} · {hit['layer']} · {hit['mm']:.2f} mm · g {hit['gap']:.3f} mm · L/g {hit['ratio']:.1f}"
                    self.parallel_hits[len(self.findings)]=hit
                self.issues.addItem(label)
                self.issues.item(len(self.findings)).setToolTip(label)
                self.findings.append([[(x+y)/2 for x,y in zip(a,b)],a,b])

            for via in grounds:
                x,y=via['xy']
                marker='⚠' if via.get('incomplete') else '●'
                spacing=via.get('spacing')
                info='' if spacing is None else self.t(' · сосед ',' · nearest ')+f'{spacing:.2f} mm'
                finding(f"{marker} {via['net']} · {x:.2f}, {y:.2f} · "+' / '.join(via['layers'])+info,[via['xy']])

    def locate(self,index):
        if index<0 or index>=len(self.findings):
            return
        pts=self.findings[index]
        if pts:
            self.show_board(False)
            hit=getattr(self,'parallel_hits',{}).get(index)
            self.side.setCurrentIndex(max(0,self.side.findData(hit['layer'])) if hit else 0)
            self.canvas.mark=pts
            if hit:
                self.canvas.parallel_mark=(pts,hit)
                center=[sum(v)/4 for v in zip(*hit['focus'])]
                self.canvas.focus(*center)
                canvas=self.canvas
                spans=[max(v)-min(v)+1.5 for v in zip(*hit['focus'])]
                scale=min(canvas.width()/spans[0],canvas.height()/spans[1])*.82
                canvas.magnify(scale/canvas.scale,QPointF(canvas.width()/2,canvas.height()/2))
            else:
                self.canvas.focus(*pts[0])

    def clear_marks(self):
        self.canvas.mark=[]
        self.canvas.update()

    def highlight(self,targets):
        if not self.active:
            return
        pts=[]
        for target in targets:
            ref,_,pin=target.partition('.')
            for p in self.active['parts'].get(ref,{}).get('pads',[]):
                if p[0]==pin:
                    pts.append(p[2:4])
        self.canvas.mark=pts
        self.canvas.update()

    def read_passes(self,folder):
        log=folder/'route/passes.log'
        if not log.exists():
            return
        rows=[]
        for line in log.read_text(errors='replace').splitlines():
            match=re.match(r'^(\d+) (\d+) (\d+)(?: |$)',line)
            if match:
                rows.append(tuple(map(int,match.groups()[1:])))
        if rows!=self.passes:
            if len(rows)<len(self.passes) and not (folder/'route/paths').exists():
                # A new try of the router. The copper of the last one is gone.
                self.heat=None
                self.active.pop('live',None)
                self.active.update(self.initial_copper)
                self.canvas.update()
            self.passes=rows
            self.chart.values=[r[0] for r in rows]
            self.chart.update()

    def live_changed(self,enabled):
        self.heat_view.setEnabled(enabled)
        if not enabled:
            self.motion.clear()
            if self.results_dialog:
                self.results_dialog.clear_frames()
        if enabled:
            self.frame=None
        self.canvas.update()
        self.stats()

    def poll_paths(self):
        folder=self.root
        if self.standings:
            if self.standings.get('finished'):
                return
            seed=live_race.frame_for(self.standings['rows'],self.watch_seed)
            live=next((r for r in self.standings['rows'] if r['seed']==seed),None)
            if live is None:
                return
            folder=folder/'trials'/str(live['seed'])
            if self.attempt!=str(live['seed']):
                self.heat=self.heat_stamp=None
                self.attempt=str(live['seed'])
                self.passes=[]
                self.frame=None
                self.chart.values=[]
                self.chart.update()
                self.active.pop('live',None)
                self.active.update(self.initial_copper)
                self.active.pop('drc',None)
                self.canvas.update()
        self.read_passes(folder)
        paths=folder/'live.paths'
        if self.live_view.isChecked() and paths.exists() and not self.result:
            stamp=paths.stat().st_mtime_ns
            if stamp!=self.frame:
                cfg=read(folder/'route'/('grid2.json' if self.layers==2 else 'grid.json'))
                dimensions=folder/'route'/'routing-rules.json'
                if dimensions.is_file():
                    cfg.update(read(dimensions)['effective'])
                data=paths_frame(paths.read_text(),cfg['origin'],cfg.get('via_mm',.45),cfg.get('drill_mm',.20),cfg.get('signal_layers'))
                for field in self.initial_copper:
                    data[field]=self.initial_copper[field]+data[field]
                self.active.update(data)
                self.frame=stamp
                self.canvas.update()
            heat=folder/'live.paths.heat'
            if heat.exists() and (hstamp:=heat.stat().st_mtime_ns)!=self.heat_stamp:
                cfg=read(folder/'route'/('grid2.json' if self.layers==2 else 'grid.json'))
                self.heat=live_race.heat_frame(heat.read_text(),cfg['origin'],cfg.get('signal_layers'))
                self.heat_stamp=hstamp
                self.canvas.update()
        if not self.standings and not self.stopping:
            if (folder/'route/paths').exists():
                self.phase='audit'
            elif self.phase=='audit' and (folder/'route/passes.log').exists():
                self.phase='route'  # the next track width of the net classes

    def tick(self):
        if not self.proc or not self.started:
            return
        seconds=int(time.monotonic()-self.started)
        self.elapsed.setText(f'{seconds//60:02d}:{seconds%60:02d}')
        self.busy.refresh()
        if self.job['route'] and self.phase not in ('optimize','detour') and not self.result:
            try:
                self.poll_paths()
            except (ValueError,KeyError,OSError,IndexError) as e:
                self.log.appendPlainText(str(e))
        self.stats()

    def pause_run(self):
        if not self.pause_btn.isEnabled():
            return
        try:
            (self.root/'pause.request').touch(exist_ok=False)
        except OSError as exc:
            QMessageBox.warning(self,'PCB Assist',str(exc))
            return
        self.pausing=True
        self.log.appendPlainText(self.t('Сохранение после текущего прохода. Дождитесь статуса «Пауза».',
                                        'Saving after this pass. Wait for Paused.'))
        self.stats()

    def resume_run(self,previous):
        if self.proc:
            return
        try:
            run_state.verify(previous)
            job=read(previous/'job.json')
            self.pending_resume=(previous,job)
            self.load_board(previous/'source'/Path(job['board']).name)
        except (ValueError,OSError,KeyError,TypeError) as exc:
            self.pending_resume=None
            QMessageBox.warning(self,'PCB Assist',str(exc))

    def continue_preview(self,previous,job):
        self.output=previous.parent
        self.job=job
        self.edits=job.get('edits',{})
        self.seed.setValue(job['seed'])
        self.race=job.get('race')
        self.files={k:str(previous/'source'/(k+'.json')) if (previous/'source'/(k+'.json')).is_file()
                    else '' for k in run_state.FILES}
        self.rule_set=job.get('settings')
        if self.rule_set:
            self.power_widths=copy.deepcopy(self.rule_set['profile'].get('power_widths',{}))
        root=self.output/(self.src.stem+datetime.now().strftime('-resume-%Y%m%d-%H%M%S-%f'))
        try:
            root=run_workspace.start(root)
            run_state.publish(root/'job.json',job)
            run_state.publish(root/'continue.json',{'from':str(previous)})
        except OSError as exc:
            QMessageBox.warning(self,'PCB Assist',str(exc))
            return
        self.begin_run(root)
        self.log.appendPlainText(self.t('Продолжение из ','Resuming from ')+str(previous))

    def stop(self):
        if not self.proc or self.stopping:
            return
        self.motion.clear()
        self.stopping=True
        self.phase='stop'
        self.enable()
        self.stats()
        pid=int(self.proc.processId())
        if pid>1:
            try:
                desktop_runtime.stop(pid)
            except ProcessLookupError:
                self.proc.terminate()
        else:
            self.proc.kill()

    def finished(self,code,*unused):
        if self.proc is None:
            return
        self.consume(True)
        self.motion.clear()
        stage=self.phase
        if unused and unused[0]==QProcess.ExitStatus.CrashExit:
            code=code or -1
        self.tick()
        if self.stopping:
            self.phase='stopped'
            if self.standings:
                for row in self.standings['rows']:
                    if row['state'] not in ('ok','review','failed'):
                        row['state']='stopped'
                self.standings['winner']=None
                self.standings['stopped']=True
                try:
                    (self.root/'stopped.json').write_text(json.dumps(self.standings,indent=2))
                except OSError as exc:
                    self.log.appendPlainText(str(exc))
                if self.results_dialog:
                    self.results_dialog.refresh(self.standings)
            self.stopping=False
        elif code==run_state.PAUSED and not self.previewing and (self.root/'paused.json').is_file():
            self.phase='paused'
            self.wizard_context=None

        elif not code and self.standings and self.standings.get('finished') and self.standings['winner'] is None:
            self.phase='no_winner'
            self.passes=[]
            self.chart.values=[]
            self.chart.update()
            self.active=copy.deepcopy(self.base)
            self.show_board(True)
        elif not code and self.replaced:
            self.phase={'recommended':'done','refused':'refused'}.get(self.replaced['outcome'],'kept')
        elif code or not (self.base if self.previewing else self.result):
            self.phase='error'
        elif not self.previewing:
            d=self.active['drc']
            review=bool(self.active['issues'] or d['errors'] or d['parity'] or
                        (d['opens'] and not self.active.get('stage')))
            limit=self.active.get('via_limit')
            if isinstance(limit,int):
                count=len(self.active['vias'])
                review=review or count>limit
                self.log.appendPlainText(self.t('Переходные','Vias')+f' · {count} / {limit}'+
                    (self.t(' · превышение',' · over limit') if count>limit else ''))
            if self.job['route'] and not review and 'area' not in self.job:
                self.settings.setValue(self.seed_key,self.seed.value())
                self.settings.sync()
                self.log.appendPlainText(self.t('Сохранён seed','Saved seed')+f' · {self.seed.value()}')
            self.phase='review' if review else 'done'

        if self.phase in ('error','stopped') and self.root:
            log=self.root/'route/passes.log'
            if log.exists():
                tail=log.read_text(errors='replace').splitlines()[-4:]
                self.log.appendPlainText('\n'.join(tail))
            self.log.appendPlainText(self.t('Промежуточные данные. Готового результата нет.',
                                            'Intermediate data only. No final result.'))
            self.result=self.replaced=None
        if self.phase=='error':
            crash_report.capture(self,stage,code=code)
        self.pausing=False
        if not self.previewing:
            work=self.root
            try:
                run_workspace.publish(work,self.destination)
            except (OSError,ValueError,KeyError,TypeError) as exc:
                self.log.appendPlainText(self.t('Не удалось сохранить в ','Could not save to ')+
                                         str(self.destination)+' · '+str(exc))
                self.log.appendPlainText(self.t('Рабочая копия осталась в ','Working copy retained in ')+str(work))
                self.phase='error'
                crash_report.capture(self,'publish',str(exc))
            else:
                self.root=self.destination
                if self.result:
                    self.result=self.root/self.result.relative_to(work)
                    self.report=self.root/self.report.relative_to(work)
                if self.crash and self.crash['folder'].is_relative_to(work):
                    self.crash['folder']=self.root/self.crash['folder'].relative_to(work)
                self.log.appendPlainText(self.t('Результат','Result')+' → '+str(self.result or self.root))
                if self.phase=='paused':
                    self.log.appendPlainText(self.t('Сохранено. Продолжить через «История…».',
                                                   'Saved. Open History to resume.'))
            run_history.remember(self.settings,self.root,self.job['board'],self.phase,self.job,
                                 self.result,self.report if self.result else None,previous=work)
        elif self.phase=='ready' and not self.pending_resume:
            recent=self.settings.value('history/projects',[],type=list)
            self.settings.setValue('history/projects',[str(self.src),*[p for p in recent if p!=str(self.src)][:49]])
        self.proc.deleteLater()
        self.proc=None
        self.stats()
        self.enable()
        if self.replaced and not self.previewing:
            self.show_outcome()

        if self.pending_resume:
            request=self.pending_resume
            self.pending_resume=None
            if self.phase=='ready':
                self.continue_preview(*request)
            return
        if self.wizard_pending:
            self.wizard_pending=False
            if self.phase=='ready':
                QTimer.singleShot(0,self.open_wizard)
        elif self.wizard_context:
            from wizard_gui import Result
            context,self.wizard_context=self.wizard_context,None
            self.wizard_result=Result(self,context)
            self.wizard_result.open()

    def open_path(self,path):
        url=QUrl.fromLocalFile(str(path))
        if Path(path).suffix.lower()=='.html':
            url.setFragment(self.lang.lower())
        QDesktopServices.openUrl(url)

    def edit_stack(self):
        from stackup_gui import StackDialog
        dialog=StackDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def match_lengths(self):
        from length_gui import LengthDialog
        dialog=LengthDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def auto_finish(self, result=False):
        from finish_gui import FinishDialog
        dialog=FinishDialog(self,result or bool(self.result and not (self.base['traces'] or self.base['vias'])))
        dialog.exec()
        dialog.deleteLater()

    def export_fab(self):
        from fabrication_gui import FabricationDialog
        FabricationDialog(self).exec()

    def export_assembly(self):
        from assembly_gui import AssemblyDialog
        dialog=AssemblyDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def export_solder(self):
        from solder_gui import ExportDialog
        ExportDialog(self).exec()

    def open_pcb(self,path=None):
        try:
            subprocess.Popen(['pcbnew',str(path or self.result)],start_new_session=True)
        except OSError as e:
            QMessageBox.warning(self,'KiCad',str(e))

    def closeEvent(self,event):
        if self.proc:
            event.ignore()
            if not self.stopping and not self.pausing:
                self.stop()
            QTimer.singleShot(200,self.close)
        else:
            event.accept()


def main():
    window=None
    crash_report.hook(lambda:window)
    app=QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE.replace('CHECK',(ASSETS/'check.svg').as_posix()))
    window=Window(sys.argv[1] if len(sys.argv)>1 else None)
    window.show()
    return app.exec()


if __name__=='__main__':
    sys.exit(main())
