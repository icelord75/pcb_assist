"""Guided setup. The ordinary GUI worker owns the actual routing job."""
import copy
import json
from pathlib import Path
import re
import sys

from PyQt6.QtCore import Qt, QProcess, QPointF, QRectF
from PyQt6.QtGui import QColor, QPen, QBrush, QPainter, QPolygonF
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QLabel,
    QPushButton, QComboBox, QCheckBox, QGraphicsScene, QGraphicsView,
    QPlainTextEdit, QLineEdit, QGridLayout)

import fabrication
import crash_report
import wizard
import grid_rules
import net_answers
import roles
from tht_text import diagnostic, tr
from manual import pose, draft

PRESETS=[
    ('DIY','DIY','Ручная пайка. Проверить доступ к контактам и нормы завода.',
     'Hand assembly. Review contact access and process limits.'),
    ('Силовая электроника','Power electronics','Проверить ширину и сужения. Для нагрева нужны ток, медь и допустимый перегрев.',
     'Review widths and neckdowns. Heating needs current, copper and temperature rise.'),
    ('Аналоговая электроника','Analog electronics','Проверить развязку и соседство чувствительных цепей с источниками помех.',
     'Review decoupling and proximity between sensitive nets and noise sources.'),
    ('Цифровая электроника','Digital electronics','Проверить тактирование и пары. Для импеданса нужны стек и цель из спецификации.',
     'Check clocks and pairs. Impedance requires a stackup and specification target.'),
    ('Автомобильная электроника','Automotive electronics','Проверить питание, датчики и разъёмы. Нужны рабочие токи и размеры кабелей.',
     'Check power, sensors and ports. Confirm operating currents and cable dimensions.'),
    ('Эксперт','Expert','Настройки открывают полный редактор. Ручные правила сохраняют приоритет.',
     'Settings opens the full editor. Manual rules retain priority.')]
ACTIONS={'place':('Расставить по профилю и развести','Place by profile and route'),
         'finish':('Дотрассировать','Finish routing'),
         'reroute':('Переразвести копию','Reroute copy')}


def label(layout,text=''):
    obj=QLabel(text)
    obj.setTextFormat(Qt.TextFormat.PlainText)
    obj.setWordWrap(True)
    layout.addWidget(obj)
    return obj


def button(layout,text,callback):
    obj=QPushButton(text)
    obj.setAutoDefault(False)
    obj.clicked.connect(lambda:callback())
    layout.addWidget(obj)
    return obj


def typed_widths(text,names):
    """{net: mm} of "Net=width, …". The name of a net may hold commas and equal signs itself."""
    result={}
    text=text.strip()
    while text:
        for name in sorted((n for n in names if text.startswith(n)),key=len,reverse=True):
            if found:=re.match(r'\s*=\s*(\d+(?:[.,]\d+)?|[.,]\d+)\s*(?:,\s*|$)',text[len(name):]):
                result[name]=float(found[1].replace(',','.'))
                text=text[len(name)+found.end():]
                break
        else:
            if text[0]!=',':
                raise KeyError(text.split(',')[0])
            text=text[1:].lstrip()  # an entry that has been deleted
    return result


def read(path):
    return json.loads(Path(path).read_text()) if path else {}


class BoardMap(QGraphicsView):
    def resizeEvent(self,event):
        super().resizeEvent(event)
        if self.scene():
            self.fitInView(self.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)


class Wizard(QDialog):
    def __init__(self,w):
        super().__init__(w)
        self.w=w
        t=self.t=w.t
        self.setWindowTitle(t('Мастер разводки','Routing wizard')+' · '+w.src.name)
        self.resize(960,720)
        self.base=w.base
        self.baseline=None
        self.roles=None
        self.approved={}
        self.proposal=None
        self.widths,self.readable={},False
        self.planner=QProcess(self)
        self.planner.finished.connect(self.preview_ready)
        self.planner.errorOccurred.connect(self.preview_error)
        self.radius=4.0
        self.hashes=wizard.verify_inputs(wizard.inputs(w))
        self.schematic=w.src.with_suffix('.kicad_sch').is_file()
        main=QVBoxLayout(self)
        head=QHBoxLayout()
        main.addLayout(head)
        _,_,width,height=self.base['bounds']
        title=label(head,f'{w.src.stem}   ·   {width:.2f} × {height:.2f} mm   ·   {w.layers}L   ·   '+
                    str(len(self.base['parts']))+t(' деталей',' parts'))
        title.setStyleSheet('font-size:18px;color:#68e2c7;font-weight:bold')
        self.begin=QCheckBox(t('Я новичок','Beginner mode'))
        self.begin.setChecked(True)
        head.addWidget(self.begin)
        self.blocks=button(head,t('Узлы…','Blocks…'),self.edit_blocks)
        self.blocks.setEnabled(False)
        self.analysis=label(main,t('Проверяю копию в KiCad…','Running KiCad checks on a copy…'))
        body=QHBoxLayout()
        main.addLayout(body,1)
        left=QVBoxLayout()
        right=QVBoxLayout()
        body.addLayout(left,3)
        body.addLayout(right,2)
        self.preset=QComboBox()
        for ru,en,*_ in PRESETS:
            self.preset.addItem(t(ru,en))
        left.addWidget(self.preset)
        head.setStretch(0,1)
        self.tip=label(left)
        form=QFormLayout()
        left.addLayout(form)
        self.action=QComboBox()
        total=len(w.base['traces'])+len(w.base['vias'])
        self.outside=wizard.outside_refs(self.base)
        for key in wizard.tasks(w.layers,total,w.base['locked'],w.place.isEnabled()):
            if self.outside and key!='place':
                continue
            self.action.addItem(t(*ACTIONS[key]),key)
        if self.outside and not self.action.count() and not total and w.layers in (2,4,6,8):
            self.action.addItem(t(*ACTIONS['place']),'place')
        form.addRow(t('1  Задача','1  Task'),self.action)
        controls=QHBoxLayout()
        left.addLayout(controls)
        self.strategy=QComboBox()
        for name in ('Balanced','Grid','Compact'):
            self.strategy.addItem(name,name.lower())
        self.strategy.addItem(tr(w.lang,'race'),'race')
        self.strategy.setToolTip(tr(w.lang,'mode'))
        controls.addWidget(self.strategy)
        self.tht=button(controls,tr(self.w.lang,'preview'),self.preview)
        self.tht.setVisible(bool(self.outside and not total and self.action.count()))
        self.strategy.setVisible(not self.tht.isHidden())
        if total and w.layers in (2,4) and not self.outside:
            from local_wizard import LocalDialog, strings
            self.improve=button(left,strings(w.lang)['title']+'…',lambda:LocalDialog(self).exec())
        self.fixed=QLineEdit()
        form.addRow(t('2  Фиксация','2  Fix in place'),self.fixed)
        self.fab=QComboBox()
        self.fab.addItem(t('Правила проекта','Project rules'))
        for p in fabrication.profiles():
            if w.layers in p['layers']:
                self.fab.addItem(p['vendor']+' · '+p['service'],p)
        self.fab.setMinimumWidth(200)
        self.fab.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        form.addRow(t('3  Проверить DFM','3  Check DFM'),self.fab)
        self.goal=QComboBox()
        for key,ru,en in [('fast','Быстро · один вариант','Fast · one run'),
                          ('balanced','Баланс · два варианта','Balanced · two runs'),
                          ('vias','Меньше переходных · два варианта','Fewest vias · two runs')]:
            self.goal.addItem(t(ru,en),key)
        form.addRow(t('4  Цель','4  Goal'),self.goal)
        self.power=QLineEdit()
        self.power.setPlaceholderText(t('Цепь=ширина мм, … · из расчёта тока и нагрева','Net=width mm, … · from current and rise calculations'))
        self.power.setText(', '.join(f'{n}={v}' for n,v in w.power_widths.items()))
        self.power.textChanged.connect(self.refresh)
        left.addWidget(self.power)
        self.signal=QCheckBox(t('Проверить соседство и возврат по предложенным цепям',
                                'Screen suggested nets for coupling and return paths'))
        self.signal.setChecked(True)
        left.addWidget(self.signal)
        self.nets=label(left)
        tools=QHBoxLayout()
        left.addLayout(tools)
        self.ports=button(tools,t('Механика…','Mechanics…'),lambda:self.edit(w.mechanics))
        self.caps=button(tools,t('Развязка…','Decoupling…'),lambda:self.edit(w.decouple))
        self.net_roles=button(tools,t('Роли цепей…','Net roles…'),self.edit_signals)
        self.currents=button(tools,t('Важные цепи…','Important nets…'),self.edit_currents)
        self.currents.setToolTip(t('Ток и ширина важных цепей до разводки','Current and width of important nets before routing'))
        self.currents.setVisible(w.layers in (2,4))
        self.help=label(left)
        self.help.setStyleSheet('background:#193448;padding:10px;border-radius:7px;color:#bce4fa')
        self.summary=label(left)
        left.addStretch()
        self.map=BoardMap()
        self.map.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.map.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scene=QGraphicsScene(self)
        self.map.setScene(self.scene)
        self.map.setBackgroundBrush(QBrush(QColor('#091720')))
        self.map.setRenderHint(QPainter.RenderHint.Antialiasing)
        right.addWidget(self.map,1)
        self.colors=QCheckBox(t('Функциональные узлы','Functional blocks'))
        self.colors.setEnabled(False)
        self.colors.toggled.connect(self.refresh)
        right.addWidget(self.colors)
        self.key=QLabel()
        self.key.setWordWrap(True)
        right.addWidget(self.key)
        self.side_note=label(right,t('Обе стороны сверху · золотой — фиксация, голубой — контакты',
                      'Both sides from top · gold locks, blue contacts'))
        self.locks=label(right)
        self.error=label(main)
        self.error.setStyleSheet('color:#ffbd85')
        bar=QHBoxLayout()
        main.addLayout(bar)
        button(bar,t('Настройки…','Settings…'),self.configure)
        self.channels=button(bar,t('Карта…','Map…'),self.show_channels)
        self.auto_grid=QCheckBox(t('Автосетка','Auto grid'))
        self.auto_grid.setChecked(True)
        self.auto_grid.setToolTip(t('После расстановки выбрать лучшее смещение сетки 0,05 мм только для копии.',
                                   'After placement choose a better 0.05 mm grid phase for this copy only.'))
        bar.addWidget(self.auto_grid)
        button(bar,t('Не знаю','Not sure'),self.defaults)
        bar.addStretch()
        button(bar,t('Отмена','Cancel'),self.reject)
        self.go=button(bar,t('Запустить на копии','Run on copy'),self.run)
        self.go.setObjectName('primary')
        self.go.setEnabled(False)
        self.required=set(w.base.get('protected_refs',[]))|w.profile_locks|set(w.edits)
        refs=[ref for ref,part in w.base['parts'].items()
              if re.match(r'^(J|P|H|SW|USB)\d',ref) or 'mountinghole' in part['fp'].lower()]
        self.recommended=', '.join(sorted(set(refs)-self.required))
        self.fixed.setText(self.recommended)
        self.fixed.textChanged.connect(self.refresh)
        for obj in (self.goal,self.preset,self.fab,self.action):
            obj.currentIndexChanged.connect(self.refresh)
        self.begin.toggled.connect(self.refresh)
        self.cancelled=False
        self.reported=False
        self.check=QProcess(self)
        self.check.finished.connect(self.checked)
        self.check.errorOccurred.connect(self.check_error)
        self.check.start(sys.executable,['-B',wizard.__file__,str(w.src)])
        self.refresh()

    def local(self,ru,en,de,zh):
        return dict(RU=ru,EN=en,DE=de,ZH=zh).get(self.w.lang,en)

    def preview(self):
        if self.proposal:
            self.proposal=None
            self.refresh()
            return
        self.tht.setEnabled(False)
        self.error.setText(self.local('Подбираю позиции…','Finding positions…',
                                      'Positionen werden gesucht…','正在计算位置…'))
        self.strategy.setEnabled(False)
        self.preview_grid=copy.deepcopy(self.grid)
        request=dict(mode=self.strategy.currentData(),grid=self.preview_grid)
        self.planner.start(sys.executable,['-B',wizard.__file__,'--tht',str(self.w.src),'--stdin'])
        self.planner.write(json.dumps(request).encode())
        self.planner.closeWriteChannel()

    def preview_error(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            self.tht.setEnabled(True)
            self.strategy.setEnabled(True)
            self.error.setText(self.planner.errorString())

    def preview_ready(self,code,*args):
        if self.cancelled:
            return
        self.tht.setEnabled(True)
        self.strategy.setEnabled(True)
        output=bytes(self.planner.readAllStandardOutput())
        log=bytes(self.planner.readAllStandardError()).decode(errors='replace')
        try:
            wizard.verify_inputs(wizard.inputs(self.w),self.hashes)
            if code:
                raise ValueError(log.strip().split('\n')[-1].removeprefix('ValueError: ')[:240])
            data=json.loads(output)
            dialog=QDialog(self)
            dialog.setWindowTitle(self.tht.text())
            layout=QVBoxLayout(dialog)
            label(layout,self.local('Проверьте список. Под THT резервируются обе стороны.',
                'Review the list. Both sides are reserved under THT parts.',
                'Liste prüfen. Unter THT-Bauteilen bleiben beide Seiten reserviert.',
                '请核对列表。通孔元件下方的两面均预留空间。'))
            entries=data.get('entries',[data])
            choice=QComboBox()
            panels=QHBoxLayout()
            layout.addLayout(panels)
            for item in entries:
                col=QVBoxLayout()
                panels.addLayout(col)
                name=item['mode'].capitalize()
                if item['mode']==data.get('winner'):
                    name+='  ★ '+tr(self.w.lang,'best')
                label(col,name)
                if 'error' in item:
                    label(col,diagnostic(self.w.lang,item['error']))
                    continue
                scene=QGraphicsScene(dialog)
                view=QGraphicsView(scene)
                view.setFixedSize(302,204)
                view.setRenderHint(QPainter.RenderHint.Antialiasing)
                view.setBackgroundBrush(QColor('#0c202a'))
                col.addWidget(view)
                for ring in self.base['contours']:
                    scene.addPolygon(QPolygonF([QPointF(*p) for p in ring]),QPen(QColor('#54d3bd'),.1))
                for ref,part in self.base['parts'].items():
                    x,y,r,b=item['boxes'].get(ref,part['box'])
                    fill='#e8b55b' if ref not in item['boxes'] else '#afa3ff' if ref.startswith('U') else '#4bc2ac'
                    obj=scene.addRect(x,y,r-x,b-y,QPen(QColor('#0c202a'),.08),QBrush(QColor(fill)))
                    obj.setToolTip(ref)
                view.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                view.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
                view.fitInView(scene.itemsBoundingRect().adjusted(-1,-1,1,1),Qt.AspectRatioMode.KeepAspectRatio)
                label(col,self.local('Связи, оценка','Estimated tree','Geschätzte Länge','估算连线')+
                      f" · {item['mm']:.1f} mm")
                label(col,self.local('Ровность','Regularity','Regelmäßigkeit','规整度')+
                      (f" · {item['order']} %" if item['comparable'] else ' · —'))
                label(col,self.local('Шаг','Pitch','Raster','间距')+f" · {item['profile']['step']} mm")
                if 'blocked' in item:
                    note=label(col,self.local('Без выхода','Blocked nets','Blockierte Netze','受阻网络')+
                               f" · {len(item['blocked'])}")
                    note.setToolTip(', '.join(item['blocked']))
                if not item.get('blocked'):
                    choice.addItem(name,item['mode'])
            layout.addWidget(choice)
            note=label(layout)
            table=QPlainTextEdit()
            table.setReadOnly(True)
            layout.addWidget(table)
            def update_list():
                entry=next((e for e in entries if e['mode']==choice.currentData()),None)
                if not entry:
                    note.setText(self.local('Нет допустимых вариантов','No eligible layouts',
                                            'Keine zulässige Platzierung','没有可用布局'))
                    return
                rows=entry['rows']
                note.setText(f"{len(rows)} / {len(self.base['parts'])} · "+
                    self.local('Остальные закреплены','Others stay fixed','Übrige bleiben fixiert','其他元件保持固定')+
                    ('  ·  '+tr(self.w.lang,'ink') if entry['profile'].get('review_silkscreen') else ''))
                table.setPlainText('Ref   ·   SMD/THT   ·   F/B   ·   X / Y (mm)   ·   °\n'+
                    '\n'.join(f'{ref}   ·   {kind}   ·   {side}   ·   {x:g} / {y:g}   ·   {angle:g}°'
                              for ref,kind,side,x,y,angle in rows))
            choice.currentIndexChanged.connect(update_list)
            for i in range(choice.count()):
                if choice.itemData(i)==data.get('winner'):
                    choice.setCurrentIndex(i)
            update_list()
            bar=QHBoxLayout()
            layout.addLayout(bar)
            button(bar,self.t('Отмена','Cancel'),dialog.reject)
            apply=button(bar,self.local('На этот запуск','Use for this run','Für diesen Lauf','仅用于本次运行'),dialog.accept)
            apply.setEnabled(bool(choice.count()))
            dialog.resize(990 if len(entries)>1 else 550,660)
            if dialog.exec() and choice.count():
                mode=choice.currentData()
                self.proposal=next(e['profile'] for e in entries if e['mode']==mode)
            dialog.deleteLater()
            self.refresh()
        except (ValueError,KeyError,OSError) as exc:
            self.error.setText(diagnostic(self.w.lang,str(exc)))

    def check_error(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            self.check_failure('FailedToStart · '+self.check.errorString(),1)

    def check_failure(self,message,code):
        if self.cancelled or self.reported:
            return
        self.reported=True
        self.analysis.setText('DRC · '+message[-300:])
        if crash_report.capture(self.w,'wizard-check',message,code,run=False):
            button(self.layout(),self.t('Отчёт о сбое…','Crash report…'),lambda:crash_report.show(self.w))

    def checked(self,code,*args):
        if self.cancelled or self.reported:
            return
        try:
            if code:
                raise ValueError(bytes(self.check.readAllStandardError()).decode(errors='replace')[-450:])
            d=json.loads(bytes(self.check.readAllStandardOutput()))
            report=d.pop('roles',None)
            if report and 'parts' in report:
                self.roles=report
                self.blocks.setToolTip(self.t('Сверено выводов','Matched pins')+f" · {report['matched']}")
            else:
                self.blocks.setText(self.t('Узлы недоступны','Blocks unavailable'))
                self.blocks.setToolTip(report['error'] if report else self.t('Нет схемы','No schematic'))
            self.baseline=d
            self.analysis.setText(self.t('До','Before')+f"   ·   DRC {d['errors']}   ·   "+
                self.t('Обрывы','Opens')+f" {d['opens']}   ·   "+self.t('Предупреждения','Warnings')+
                f" {d['warnings']}   ·   "+self.t('По схеме','Parity')+' '+
                (str(d['parity']) if self.schematic else self.t('нет схемы','no schematic')))
            self.refresh()
        except (ValueError,KeyError) as exc:
            self.check_failure(str(exc),code)

    def show_channels(self):
        from congestion_gui import Channels
        dialog=Channels(self)
        dialog.exec()
        dialog.deleteLater()

    def options_for_links(self):
        if not self.roles or self.baseline['parity']!=0 or self.action.currentData()!='place':
            return {}
        return roles.available(self.roles['parts'],self.cfg,self.base,
                               self.required|self.extra|self.contacts,
                               set(self.w.access.get('ports',{}))|set(self.w.edits),self.w.decoupling)

    def edit_blocks(self):
        from roles_gui import Blocks
        dialog=Blocks(self)
        if dialog.exec():
            self.roles=dialog.report
            self.approved=dialog.approved
            self.radius=dialog.radius.value()
            self.refresh()
        dialog.deleteLater()

    def configure(self):
        self.w.configure()
        if self.w.rule_set:
            self.power.setText(', '.join(f'{n}={v}' for n,v in self.w.power_widths.items()))
        self.required=set(self.base.get('protected_refs',[]))|self.w.profile_locks|set(self.w.edits)
        self.refresh()

    def edit(self,fn):
        fn()
        self.refresh()

    def typed(self):
        """The power_widths in the field, ValueError when it cannot be read."""
        import power
        names={pad[1] for p in self.base['parts'].values() for pad in p['pads'] if pad[1]}
        try:
            return power.validate(typed_widths(self.power.text(),names))
        except KeyError as exc:
            raise ValueError(self.t('Проверьте имя цепи','Check net name')+' · '+exc.args[0]) from None

    def edit_currents(self):
        try:
            typed=self.typed()
        except ValueError as exc:  # The window would write over what stands there.
            self.error.setText(self.t('Сначала исправьте поле с шириной','Correct the width field first')+' · '+str(exc))
            self.power.setFocus()
            return
        if self.w.important(self,typed) is not None:
            self.power.setText(', '.join(f'{n}={v}' for n,v in self.w.power_widths.items()))
            self.refresh()

    def edit_signals(self):
        from signal_dialog import SignalDialog
        dialog=SignalDialog(self.w,dict(self.base,net_classes=self.classes),self.grid,self.signals)
        dialog.add.hide()
        dialog.run.setText(self.t('Применить','Apply'))
        if dialog.exec():
            self.w.signal_settings=dialog.values()
            self.signal.setChecked(True)
            self.refresh()

    def defaults(self):
        self.fixed.setText(self.recommended)
        self.goal.setCurrentIndex(0)
        self.fab.setCurrentIndex(0)
        self.action.setCurrentIndex(0)
        self.begin.setChecked(True)
        self.refresh()

    def resizeEvent(self,e):
        super().resizeEvent(e)
        self.fit()

    def fit(self):
        bounds=QRectF(*self.base['bounds']).adjusted(-1,-1,1,1)
        self.scene.setSceneRect(bounds)
        self.map.fitInView(bounds,Qt.AspectRatioMode.KeepAspectRatio)

    def draw(self,refs):
        self.scene.clear()
        data=draft(self.base,self.w.edits)
        for ring in data['contours']:
            self.scene.addPolygon(QPolygonF([QPointF(x,y) for x,y in ring]),QPen(QColor('#50c8ae'),.08))
        from visuals import category,CATEGORIES
        self.colors.setEnabled(bool(self.roles))
        colored=self.colors.isChecked() and bool(self.roles)
        rows=roles.assigned(self.roles,self.cfg,self.w.decoupling,self.approved) if colored else {}
        self.key.setVisible(colored)
        self.side_note.setVisible(not colored)
        self.key.setText('　'.join(f'<span style="color:{color}">■ {self.t(ru,en)}</span>'
                                  for color,ru,en in CATEGORIES.values()))
        if colored:
            self.key.setText(self.key.text()+'<br>'+self.t('Оценка по схеме · контур обозначает защиту',
                                                           'Schematic estimate · outlines mark protection'))
        for ref,p in data['parts'].items():
            if ref in self.outside:
                continue
            x,y,u,v=p['box']
            color='#71bafd' if ref in self.contacts else '#ffca72' if ref in refs else '#375865'
            pen=QPen(QColor('#112737'),.06)
            tip=ref+' · '+p['value']+' · '+p['side']
            if colored:
                if ref in refs or ref in self.contacts:
                    pen=QPen(QColor(color),.18)
                color,ru,en=CATEGORIES[category(ref,rows)]
                tip+=' · '+self.t(ru,en)+' · '+rows.get(ref,{}).get('block','')
            item=self.scene.addRect(x,y,u-x,v-y,pen,QBrush(QColor(color)))
            item.setToolTip(tip)
        from access import corridor
        zones=[z[1:] for z in self.w.access.get('zones',[])]
        for ref,port in self.w.access.get('ports',{}).items():
            part=data['parts'][ref]
            zones.append(corridor(part['box'],part['angle'],port))
        zones.extend(rule['cable'] for rule in self.cfg.get('fixed',{}).values() if 'cable' in rule)
        for x,y,u,v in zones:
            self.scene.addRect(x,y,u-x,v-y,QPen(QColor('#ff9566'),.13),QBrush(QColor(255,120,60,56)))
        self.fit()

    def refresh(self,*args):
        w,t=self.w,self.t
        self.go.setEnabled(False)
        self.error.clear()
        task=self.action.currentData()
        placing=task=='place'
        self.fixed.setEnabled(placing)
        self.tip.setText(t(*PRESETS[self.preset.currentIndex()][2:]))
        self.help.setVisible(self.begin.isChecked())
        self.help.setText(t('1. Начните с текущей расстановки. В режиме переразводки снимается только незакреплённая медь копии.\n'
            '2. Фиксация сохраняет место и угол. При расстановке введите обозначения через запятую.\n'
            '3. Завод добавляет проверку результата. Если он неизвестен, оставьте правила проекта.\n'
            '4. Один запуск быстрее. Два позволяют сравнить качество и требуют схемы.',
            '1. Keep the current placement first. Rerouting removes unlocked copper from the copy.\n'
            '2. Locks preserve position and angle. For placement enter comma-separated references.\n'
            '3. A vendor adds a final check. Keep project rules if undecided.\n'
            '4. One run is faster. Two compare quality and require a schematic.'))
        try:
            self.channels.setEnabled(False)
            self.blocks.setEnabled(False)
            self.extra=set()
            self.contacts=set()
            self.cfg=self.saved=w.rule_set['profile'] if w.rule_set else read(w.files['profile'])
            # A generated profile must never silently replace manual constraints.
            can_plan=not (self.cfg.keys()-{'important_nets','power_widths'} or self.approved or w.edits or w.access.get('ports') or
                          w.access.get('zones') or w.decoupling.get('pairs'))
            if not can_plan:
                self.proposal=None
            self.tht.setEnabled(can_plan and self.planner.state()==QProcess.ProcessState.NotRunning)
            self.strategy.setEnabled(self.tht.isEnabled() and not self.proposal)
            self.tht.setToolTip('' if can_plan else self.local('Нужна плата без ручных правил и правок',
                'Requires a board without manual rules or edits','Nur ohne manuelle Regeln oder Änderungen',
                '请使用没有手动规则或编辑的电路板'))
            self.tht.setText(self.local('Сбросить SMD + THT','Reset SMD + THT','SMD + THT zurücksetzen','重置 SMD + THT')
                if self.proposal else tr(self.w.lang,'preview'))
            if self.proposal:
                self.cfg=self.proposal
            grid=w.rule_set['grid'] if w.rule_set else read(w.files['grid']) or self.cfg.get('escape',{})
            raw=grid
            if w.layers==2:
                grid=grid_rules.settings(grid)
            elif w.base['locked'] and not w.files.get('critical') and not grid.get('partial'):
                raise ValueError(t('Нужны правила закреплённой меди','Locked copper rules required'))
            if self.hashes[str(w.src)]!=w.base['sha256']:
                raise ValueError(t('Переоткройте плату','Reopen board'))
            self.grid=grid
            self.raw_grid=raw  # For the run: a default written as a width would switch the net classes off.
            if self.proposal and self.preview_grid!=grid:
                raise ValueError(self.local('Сетка изменена. Сбросьте предпросмотр.','Grid changed. Reset preview.',
                                            'Raster geändert. Vorschau zurücksetzen.','网格已更改，请重置预览。'))
            self.channels.setEnabled(bool(self.base.get("contours")) and w.layers in (2,4,6,8))
            grid_rules.priorities(grid)
            from settings_editor import check_classes
            check_classes(grid)
            import signal_check
            kind=self.preset.currentIndex()
            self.net_roles.setVisible(kind in (2,3,4,5))
            self.net_roles.setEnabled(False)
            self.caps.setEnabled(w.decouple_btn.isEnabled())
            self.ports.setEnabled(w.mechanics_btn.isEnabled())
            # Widths from the questions or the profile reach the router, so they are in sight whatever the kind of board.
            asks=kind in (1,4,5) or bool(self.power.text().strip()) or self.power.hasFocus()
            self.power.setVisible(asks)
            self.signal.setVisible(kind in (2,3,4,5))
            names={pad[1] for p in self.base['parts'].values() for pad in p['pads'] if pad[1]}
            self.widths={}
            self.readable=False
            if asks:
                self.widths=self.typed()
            self.readable=True
            classes={n:self.base.get('net_classes',{}).get(n,'') for n in names}
            self.classes=classes
            self.signals=w.signal_settings or signal_check.suggest(classes,grid)
            signal_check.validate(self.signals)
            self.net_roles.setEnabled(True)
            shown=', '.join(self.signals.get('analog',[])+self.signals.get('digital',[]))
            self.nets.setVisible(kind in (2,3,4,5))
            self.nets.setText(shown[:90]+('…' if len(shown)>90 else '') if shown else t('Цепи не определены','No nets identified'))
            self.nets.setToolTip(shown)
            self.contacts=set(grid.get('contact_refs',[]))
            if self.contacts-set(self.base.get('contact_windows',{})):
                raise ValueError(t('Нет контактных окон для ','No contact windows for ')+', '.join(sorted(self.contacts)))
            self.extra=set(self.fixed.text().replace(',',' ').split())-self.required if placing else set()
            refs=self.extra|self.required|self.contacts
            self.draw(refs)
            self.locks.setText(t('Защита','Protected')+' · '+(', '.join(sorted(refs)) or '—')+
                       '\n'+t('Закреплено элементов меди','Locked copper items')+f" · {w.base['locked']}")
            self.race=wizard.race_settings(self.goal.currentData(),w.seed.value(),self.schematic)
            files=', '.join(Path(v).name for v in w.files.values() if v)
            use_probe=placing and (bool(self.contacts) or bool(self.base['locked']) or w.adaptive.isChecked())
            stages=[t('Сглаживание','Smoothing')]
            if placing:
                stages.insert(0,t('Пробная расстановка','Trial placement') if use_probe else t('Расстановка','Placement'))
            self.auto_detour=bool(w.layers==2 and self.schematic and self.baseline is not None
                                  and self.baseline['parity']==0)
            if self.auto_detour:
                stages.append(t('Автообход','Auto-detour'))
            elif w.layers==2 and self.schematic and self.baseline is not None:
                stages.append(t('Автообход отключён из-за расхождений со схемой',
                                'Auto-detour off due to schematic differences'))
            if self.fab.currentData():
                stages.append('DFM')
            self.summary.setText((files or t('Базовые правила сетки','Default grid rules'))+
                '\nEdge.Cuts · '+w.base['edges']['status']+'   ·   Seed '+(self.race['seeds'] if self.race else str(w.seed.value()))+
                '\n'+' · '.join(stages))
            if refs-w.base['parts'].keys():
                raise ValueError('REF · '+', '.join(sorted(refs-w.base['parts'].keys())))
            current=draft(self.base,w.edits)['parts']
            self.blocks.setEnabled(bool(self.roles))
            self.effective=roles.approved_profile(self.cfg,self.base,self.approved,self.options_for_links(),self.radius)
            if self.roles:
                self.blocks.setText(t('Узлы','Blocks')+f" · {len(self.roles['parts'])}"+(f'  +{len(self.approved)}' if self.approved else ''))
            bad=set(wizard.misplaced(current,self.effective.get('place',{})))
            self.pinned=set(self.base.get('preplaced',[]))|refs
            if bad and (not placing or bad & self.pinned):
                self.error.setText(t('Расстояние, сторона или угол вне профиля. Проверьте фиксацию',
                                     'Distance, side or angle outside profile. Review locks')+' · '+', '.join(sorted(bad)))
            if self.outside:
                self.help.setText('1. '+t('Детали за контуром. Сначала расставим их по профилю.','Parts outside the outline. Place these using the profile first.')+'\n'+self.help.text().split('\n',1)[-1])
                self.error.setText(t('За контуром, нужна расстановка','Outside board, placement required')+' · '+', '.join(self.outside))
                missing=set(self.outside)-set(self.effective.get('place',{}))
                if missing or refs.intersection(self.outside) or not placing:
                    raise ValueError(self.error.text()+' · '+t('Проверьте правила и фиксацию','Check placement rules and locks'))
                if self.proposal:
                    self.error.clear()
                    self.summary.setText(self.proposal.get('placement_mode','compact').capitalize()+' · '+str(len(self.proposal['place']))+'\n'+self.summary.text())
            if not task or w.zone.isChecked() or (placing and not w.place.isEnabled() and not self.approved and not self.proposal):
                raise ValueError(t('Проверьте слои, локальный режим и блокировки','Review layers, local mode and locks'))
            if w.base['edges']['status']!='ok' and not (w.repair.isEnabled() and w.repair.isChecked()):
                raise ValueError('Edge.Cuts')
            if not self.schematic:
                self.error.setText(t('Без схемы нет проверки соответствия и автообхода.','No parity or auto-detour without a schematic.'))
            self.go.setEnabled(self.baseline is not None)
        except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError) as exc:
            self.error.setText(str(exc))

    def run(self):
        w=self.w
        self.refresh()
        if not self.go.isEnabled():
            return
        try:
            wizard.verify_inputs(wizard.inputs(w),self.hashes)
            if self.hashes[str(w.src)]!=w.base['sha256']:
                raise ValueError(self.t('Переоткройте плату','Reopen board'))
            task=self.action.currentData()
            original=w.rule_set
            sides,adaptive=w.auto_sides.isChecked(),w.adaptive.isChecked()
            saved,answers=self.saved.get('power_widths',{}),self.saved.get('important_nets')
            if answers and self.widths!=saved:
                answers=net_answers.follow(answers,saved,self.widths)
            answers={key:value for key,value in [('important_nets',answers),('power_widths',self.widths)] if value}
            if self.approved or self.proposal or self.widths!=saved:
                profile={key:value for key,value in self.effective.items() if key not in ('important_nets','power_widths')}
                w.rule_set=dict(profile={**profile,**answers},grid=self.raw_grid,link=bool(original and original.get('link')))
                w.enable()
            try:
                self.launch(task)
            finally:
                w.rule_set=original
                if self.proposal:
                    w.auto_sides.setChecked(sides)
                    w.adaptive.setChecked(adaptive)
                w.enable()
        except (ValueError,OSError) as exc:
            self.error.setText(str(exc))

    def launch(self,task):
        w=self.w
        w.place.setChecked(task=='place')
        w.rotate.setChecked(True)
        if self.proposal:
            w.auto_sides.setChecked(False)
            w.adaptive.setChecked(False)
        elif task=='place' and self.contacts and w.adaptive.isEnabled():
            w.adaptive.setChecked(True)
        w.route.setChecked(True)
        w.reroute.setChecked(task=='reroute')
        w.escape.setChecked(task=='place' and w.escape.isEnabled())
        w.optimize.setChecked(True)
        w.detour.setChecked(self.auto_detour)
        w.race=self.race
        w.enable()
        if not w.go.isEnabled():
            raise ValueError(self.t('Запуск заблокирован','Run blocked'))
        ctx=dict(before={**self.baseline,**wizard.metrics(w.base)},task=task,preset=self.preset.currentIndex(),
                 goal=self.goal.currentData(),fab=(self.fab.currentData() or {}).get('id'),
                 widths=self.widths,signals=self.signals if self.signal.isChecked() else None,
                 inputs=self.hashes,summary=self.summary.text(),tip=self.tip.text())
        positions=draft(self.base,w.edits)['parts']
        auto=set(w.access.get('ports',{}))
        pinned=(self.pinned-auto if task=='place' else set(positions))|self.required|self.extra
        ctx['protected']={ref:{k:positions[ref][k] for k in ('xy','side','angle')} for ref in pinned}
        old=w.edits
        w.edits=copy.deepcopy(old)
        try:
            for ref in self.extra|(self.contacts-self.required if task=='place' else set()):
                w.edits[ref]=dict(pose(w.base['parts'][ref]),lock=True)
            report=None
            if self.roles:
                report=dict(self.roles,parts=roles.assigned(self.roles,self.cfg,w.decoupling,self.approved),
                            approved=self.approved,radius_mm=self.radius)
            w.start(functions=report,auto_grid=self.auto_grid.isChecked())
        finally:
            w.edits=old
        if w.proc:
            w.wizard_context=ctx
            self.accept()

    def reject(self):
        self.cancelled=True
        if self.planner.state()!=QProcess.ProcessState.NotRunning:
            self.planner.kill()
            self.planner.waitForFinished(2000)
        if self.check.state()!=QProcess.ProcessState.NotRunning:
            self.check.kill()
            self.check.waitForFinished(2000)
        super().reject()


class Result(QDialog):
    def __init__(self,w,ctx):
        super().__init__(w)
        self.w=w
        self.ctx=ctx
        t=self.t=w.t
        self.setWindowTitle(t('Мастер · результат','Wizard · result'))
        self.resize(860,615)
        layout=QVBoxLayout(self)
        self.title=label(layout,w.status.text())
        self.title.setStyleSheet('font-size:20px;font-weight:bold;color:#ffce80')
        self.details=QPlainTextEdit()
        self.details.setReadOnly(True)
        layout.addWidget(self.details)
        self.details.setPlainText(t(*PRESETS[ctx['preset']][:2])+' · '+t(*ACTIONS[ctx['task']])+
                                  '\n'+ctx['tip']+'\n'+ctx['summary']+'\n')
        if w.root:
            for file in sorted(Path(w.root).glob('forecast-*/tuning.json')):
                try:
                    result=read(file)
                    message={'fixed-via':t('Сохранены закреплённые переходы','Fixed via roots preserved'),
                             'baseline':t('Исходная сетка','Original grid'),
                             'improved':t('Улучшена оценка выходов','Better anchor score')}.get(
                                 result['reason'],t('Подбор пропущен','Tuning skipped'))
                    self.details.appendPlainText(t('Сетка','Grid')+' · '+message+' '+str(result.get('selected','')))
                except (OSError,ValueError,KeyError):
                    pass
        self.bar=QHBoxLayout()
        layout.addLayout(self.bar)
        button(self.bar,t('К плате','Back to board'),self.accept)
        self.process=None
        self.reported=False
        if not w.result:
            if w.crash:
                self.report_button()
            if w.standings:
                for row in w.standings['rows']:
                    self.details.appendPlainText(f"Seed {row['seed']} · "+', '.join(row.get('reasons',[])+row.get('issues',[])))
            self.details.appendPlainText(w.log.toPlainText()[-1400:])
            if w.standings:
                self.action(t('Варианты','Candidates'),w.show_race)
            return
        ctx['result']=str(w.result)
        ctx['after']={**w.active['drc'],**wizard.metrics(w.active)}
        ctx['issues']=w.active['issues']
        matrix=QGridLayout()
        layout.insertLayout(1,matrix)
        def cell(row,col,text,color):
            value=QLabel(str(text) if text is not None else '—')
            value.setStyleSheet('font-weight:600;padding:3px 12px;background:#192c3d;color:'+color)
            if col:
                value.setAlignment(Qt.AlignmentFlag.AlignCenter)
            matrix.addWidget(value,row,col)
        for col,text in enumerate((t('Показатель','Metric'),t('До','Before'),t('После','After'))):
            cell(0,col,text,'#99bcdc')
        for i,(key,ru,en) in enumerate([('opens','Обрывы','Opens'),('errors','Ошибки DRC','DRC errors'),
                          ('warnings','Предупреждения','Warnings'),('parity','По схеме','Parity'),
                          ('length','Длина, мм','Length, mm'),('vias','Переходные','Vias'),('bends','Изгибы','Bends')],1):
            a=ctx['before'].get(key)
            b=ctx['after'].get(key) if a is not None else None
            cell(i,0,t(ru,en),'#dbeafe')
            cell(i,1,a,'#b7cfdf')
            color='#dbeafe' if i>4 or b is None else '#ffca72' if b else '#68e2c7'
            cell(i,2,b,color)
        self.details.appendPlainText(str(w.result))
        self.hits=QComboBox()
        self.hits.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.hits.hide()
        layout.insertWidget(3,self.hits)
        self.title.setText(t('Проверяю защиту и профиль…','Verifying protection and preset…'))
        try:
            (w.root/'wizard.json').write_text(json.dumps(ctx,ensure_ascii=False,indent=2))
        except OSError as exc:
            self.review_failure(str(exc),None)
            self.title.setText(str(exc))
            return
        self.process=QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.review_error)
        self.bar.itemAt(0).widget().setEnabled(False)
        self.process.errorOccurred.connect(lambda _:self.bar.itemAt(0).widget().setEnabled(True))
        self.process.start(sys.executable,['-B',wizard.__file__,'--review',str(w.root)])

    def report_button(self):
        button(self.bar,self.t('Отчёт о сбое…','Crash report…'),lambda:crash_report.show(self.w))

    def review_error(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            self.title.setText(self.process.errorString())
            self.review_failure('FailedToStart · '+self.process.errorString(),1)

    def review_failure(self,message,code):
        if not self.reported:
            self.reported=True
            if crash_report.capture(self.w,'wizard-review',message,code):
                self.report_button()

    def action(self,text,callback):
        def open_action():
            self.accept()
            callback()
        button(self.bar,text,open_action)

    def reject(self):
        if not self.process or self.process.state()==QProcess.ProcessState.NotRunning:
            super().reject()

    def finished(self,code,*args):
        w,t=self.w,self.t
        self.bar.itemAt(0).widget().setEnabled(True)
        add=self.details.appendPlainText
        review=w.phase!='done' or self.ctx['before']['parity'] is None or bool(self.ctx['after']['warnings'])
        if self.ctx['before']['parity'] is None:
            add(t('Схема не проверена','Schematic not checked'))
        try:
            if code:
                raise ValueError(bytes(self.process.readAllStandardOutput()).decode(errors='replace')[-550:])
            info=read(w.root/'wizard-review.json')
            if 'signals' in info or 'power' in info:
                w.read_findings({**w.active,**info})
            add(t('Защита проверена · медь / окна','Protection verified · copper / windows')+
                f"   {info['locked']} / {info['contacts']}")
            asked=w.active.get('asked') or {}
            for line in w.asked_lines(w.active):
                add(line)
            wanted=[row['state'] for row in asked.get('nets',{}).values() if row['need']]
            review |= any(state!='full' for state in wanted)
            if 'power' in info:
                if not info['power'] and not wanted:
                    review=True
                    add(t('Нет целевых ширин. Токи и нагрев не проверены.','No target widths. Current and heating unchecked.'))
                for name,row in info['power'].items():
                    if net_answers.told(asked,name,row['target']):
                        continue
                    add(name+' · '+t('уже цели, мм','below target, mm')+f" {row['below']}")
                    review |= bool(row['below'] or not row['total'])
            if self.ctx['preset'] in (2,3,4,5) and 'signals' not in info:
                review=True
                add(t('Проверка сигналов выключена','Signal check disabled'))
            if 'signals' in info:
                s=info['signals']
                add(t('Соседство / параллельные участки / разрывы опоры','Proximity / parallel runs / reference gaps')+
                    f"   {len(s['near'])} / {len(s['parallel'])} / {len(s['gaps'])}")
                if s['missing'] or s['unreferenced'] or not s['comparable']:
                    review=True
                    add(t('Проверка сигналов неполная','Partial signal screening'))
                review |= bool(s['near'] or s['parallel'] or s['gaps'] or s['unreferenced'] or not s['comparable'])
                for layer,mm in s['unreferenced'].items():
                    add(layer+t(' · без соседней земли',' · no adjacent ground')+f' {mm:.2f} mm')
            if 'circuits' in info:
                report=info['circuits']
                if 'error' in report:
                    review=True
                    self.review_failure(report['error'],code)
                    add(t('Кварцы и DC/DC не проверены · ','Crystal and DC/DC review failed · ')+report['error'])
                else:
                    review |= bool(report['review'])
                    add(t('Кварцы и DC/DC · узлы / проверить','Crystals and DC/DC · blocks / review')+
                        f"   {report['groups']} / {report['review']}")
                    button(self.bar,t('Кварцы и DC/DC','Crystals and DC/DC'),
                           lambda:w.circuits(folder=w.root/'circuits'))
            if 'dfm' in info:
                d=info['dfm']
                add(f"DFM · {self.ctx['fab']} · "+t('ошибки / предупреждения','errors / warnings')+
                    f" {d['errors']} / {d['warnings']}")
                review |= bool(d['errors'] or d['warnings'] or not d['complete'])
                self.action('DFM',lambda:w.open_path(w.root/'wizard-dfm/dfm.html'))
            self.title.setText(t('Проверьте замечания','Review findings') if review else t('Трассировка проверена','Routing verified'))
            if not review:
                self.title.setStyleSheet('font-size:20px;color:#68e2c7')
            self.action(t('Итоги и карта…','Dashboard…'),w.dashboard)
            self.action('KiCad',w.open_pcb)
            if w.active.get('traces') or w.active.get('vias'):
                self.action(t('Автодоводка…','Auto-finish…'),lambda:w.auto_finish(True))
            self.action(t('Производство','Fabrication'),w.export_fab)
            self.action(t('Пайка','Assembly'),w.export_solder)
        except (OSError,ValueError,KeyError) as exc:
            self.review_failure(str(exc),code)
            self.title.setText(t('Проверка не завершена','Checks incomplete'))
            add(str(exc))
        for i,points in enumerate(w.findings):
            if points and i>=len(w.rejects) and not w.issues.item(i).text().startswith(('＋ ','● ')):
                self.hits.addItem(w.issues.item(i).text(),i)
        if self.hits.count():
            self.hits.show()
            self.action(t('К замечанию','Locate'),lambda:w.locate(self.hits.currentData()))
