"""Bilingual, board-aware profile editor. No KiCad imports in the Qt process."""
from collections import Counter
from copy import deepcopy
import json
import math
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog,
    QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QScrollArea, QTabWidget,
    QVBoxLayout, QWidget)
from grid_rules import priorities, DEFAULTS, class_widths, settings, escape_rules


def write_bundle(folder, profile, grid, layers):
    files = {'profile.json':profile, 'grid2.json' if layers==2 else 'grid.json':grid}
    texts = {k:json.dumps(v, indent=2, ensure_ascii=False, allow_nan=False)+'\n'
             for k,v in files.items()}
    folder.mkdir(exist_ok=False)
    for name,text in texts.items():
        with (folder/name).open('x', encoding='utf8') as f:
            f.write(text)


def number(edit, label, integer=False):
    try:
        text=edit.text().strip().replace(',','.')
        val=int(text) if integer else float(text)
        if math.isfinite(val):
            return val
    except (ValueError,OverflowError):
        pass
    edit.setFocus()
    raise ValueError(label+' ?')


def line(value):
    return QLineEdit(str(value))


def horizontal(*widgets):
    w=QWidget()
    layout=QHBoxLayout(w)
    layout.setContentsMargins(0,0,0,0)
    for obj in widgets:
        layout.addWidget(obj)
    return w


def note(text):
    label=QLabel(text)
    label.setObjectName('muted')
    label.setWordWrap(True)
    return label


def button(title, fn):
    obj=QPushButton(title)
    obj.clicked.connect(lambda:fn())
    obj.setAutoDefault(False)
    return obj


def scroll(widget):
    box=QScrollArea()
    box.setWidgetResizable(True)
    box.setWidget(widget)
    return box


def changed(obj,key,value,default=None):
    if obj.get(key,default)!=value:
        obj[key]=value


class Choices(QWidget):
    """Filter without losing checked names, ordering or project-specific entries."""
    def __init__(self,t, groups, values):
        super().__init__()
        self.groups=groups
        self.values=deepcopy(values)
        self.which=QComboBox()
        self.search=line('')
        self.search.setPlaceholderText(t('Фильтр…','Filter…'))
        self.items=QListWidget()
        self.items.setStyleSheet("""
            QListWidget::item {padding:3px}
            QListWidget::indicator {width:14px;height:14px;border:1px solid #517086;border-radius:3px}
            QListWidget::indicator:checked {background:#65dfc2;border:3px solid #27574f}
        """)
        self.summary=note('')
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        layout=QVBoxLayout(self)
        layout.addWidget(horizontal(self.which,self.search))
        layout.addWidget(self.summary)
        layout.addWidget(self.items)
        self.items.setMinimumHeight(145)
        for key,(name,_) in groups.items():
            self.which.addItem(name,key)
        self.which.currentIndexChanged.connect(self.show_names)
        self.search.textChanged.connect(self.filter_names)
        self.items.itemChanged.connect(self.toggle)
        self.show_names()

    def show_names(self):
        key=self.which.currentData()
        self.items.blockSignals(True)
        self.items.clear()
        selected=set(self.values.get(key,[]))
        for name in sorted(set(self.groups[key][1]) | selected):
            item=QListWidgetItem(name)
            item.setCheckState(Qt.CheckState.Checked if name in selected else Qt.CheckState.Unchecked)
            self.items.addItem(item)
        self.items.blockSignals(False)
        self.filter_names()
        self.update_summary()

    def filter_names(self):
        q=self.search.text().casefold()
        for i in range(self.items.count()):
            a=self.items.item(i)
            a.setHidden(q not in a.text().casefold())

    def update_summary(self):
        names=self.values.get(self.which.currentData(),[])
        self.summary.setText(f'{len(names)}   '+', '.join(names[:10])+(' …' if len(names)>10 else ''))

    def toggle(self,item):
        names=self.values.setdefault(self.which.currentData(),[])
        if item.checkState()==Qt.CheckState.Checked:
            names.append(item.text())
        else:
            names.remove(item.text())
        self.update_summary()

    def copy_to(self,out):
        for key in self.groups:
            changed(out,key,self.values.get(key,[]),[])


def coordinates(layout,t,raw):
    auto=QCheckBox(t('Автоматически','Automatic'))
    xy=[line(v) for v in raw.get('origin',[0,0])]
    fields=horizontal(QLabel('X'),xy[0],QLabel('Y'),xy[1])
    auto.toggled.connect(fields.setDisabled)
    auto.setChecked('origin' not in raw)
    layout.addRow(t('Начало сетки, мм','Grid origin, mm'),horizontal(auto,fields))
    return auto,xy


class Grid(QWidget):
    def __init__(self,t,data,raw,probe=False):
        super().__init__()
        self.raw=deepcopy(raw)
        self.t=t
        self.layers=data['layers']
        self.fields={}
        self.probe=probe
        form=QFormLayout(self)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.auto,self.xy=coordinates(form,t,raw)
        # Settings cannot name one of several parts with the same reference.
        parts={ref:p for ref,p in data['parts'].items() if ref not in data.get('repeated_refs',())}
        pads=sorted({ref+'.'+str(p[0]) for ref,c in parts.items() for p in c['pads'] if p[0]})
        if self.layers==4:
            form.addRow(note(t('Grid 4 · Шаг 0,05 мм. Геометрия дорожек и переходных задана движком. Земля на In1.Cu.',
                               'Grid 4 · 0.05 mm grid. Track and via geometry is fixed by the engine. GND on In1.Cu.')))
            if not probe:
                self.limit=line(raw.get('via_limit',''))
                self.limit.setPlaceholderText(t('Авто · при переразводке по оригиналу','Auto · original count on reroute'))
                form.addRow(t('Лимит переходных','Via limit'),self.limit)
            self.starts=line(', '.join(raw.get('start',[])))
            form.addRow(t('Префиксы старта','Start prefixes'),self.starts)
            form.addRow(note(t('Префиксы обозначений через запятую. Меняйте список уже соединённых площадок только для проверенной меди.',
                               'Comma-separated reference prefixes. Only mark pads as connected for verified copper.')))
            self.special=Choices(t,{'mounts':(t('Монтажные площадки','Mount pads'),pads),
                                    'connected':(t('Уже соединены','Already connected'),pads)},raw)
            form.addRow(self.special)
            return
        form.addRow(note(t('Grid 2 · Размеры в мм. Шаг сетки 0,05 мм.','Grid 2 · Dimensions in mm. Grid pitch 0.05 mm.')))
        for key,ru,en in [('width_mm','Ширина дорожки','Track width'),('gap_mm','Зазор меди','Copper clearance'),
                          ('via_mm','Диаметр переходного','Via diameter'),('drill_mm','Сверло','Drill diameter'),
                          ('edge_mm','Отступ от края','Edge clearance'),('passes','Проходы','Passes')]:
            if key=='passes' and probe:
                continue
            self.fields[key]=line(raw.get(key,DEFAULTS[key]))
            form.addRow(t(ru,en),self.fields[key])
            if key=='width_mm' and not probe:
                self.classes=QCheckBox(t('Ширина из классов цепей KiCad','Widths from KiCad net classes'))
                self.classes.setToolTip(t(
                    'Плата разводится наименьшей шириной среди классов, цепи более широких классов расширяются там, где есть место. Если так развести нельзя, программа вернётся к узкой дорожке. Число в поле задаёт начальную ширину вручную.',
                    'Routing starts with the narrowest class width. Nets of wider classes are widened where there is room. If this fails, the program returns to a narrow track. A number in the field sets the initial width by hand.'))
                form.addRow(self.classes)
                self.width=str(raw.get(key,DEFAULTS[key]))
                self.classes.toggled.connect(self.use_classes)
                if class_widths(raw):
                    self.classes.setChecked(True)
                    self.fields[key].setText(str(raw.get(key,'')))
        if not probe:
            self.side=QComboBox()
            for key,ru,en in [('auto','Как на плате','As on the board'),('both','С двух сторон','Both sides'),
                              ('top','Только сверху','Top only'),('bottom','Только снизу','Bottom only')]:
                self.side.addItem(t(ru,en),key)
            self.side.setCurrentIndex(self.side.findData(raw.get('side','auto')))
            self.side.setToolTip(t(
                'Если вся медь платы лежит на одной стороне, программа до 10 минут ищет путь только на ней. Не вышло — разводит на двух и сообщает об этом. «Только сверху» и «Только снизу» запрещают вторую сторону.',
                'If all copper of the board is on one side, the program looks for a route there for up to 10 minutes. If that fails, it uses both sides and says so. “Top only” and “Bottom only” forbid the other side.'))
            form.addRow(t('Стороны дорожек','Track sides'),self.side)
            self.gaps=QCheckBox(t('Сохранять широкие зазоры между цепями','Keep wide gaps between nets'))
            self.gaps.setChecked(raw.get('wide_gaps',True))
            self.gaps.setToolTip(t(
                'Если группы цепей на плате разделены зазором от 2 мм, например сеть 230 В и управление, новые дорожки его сохранят. Это не проверка изоляции.',
                'If groups of nets on the board are 2 mm or more apart, such as mains and control, new tracks keep that gap. This is no insulation check.'))
            form.addRow(self.gaps)
        self.offsets=deepcopy(raw.get('offsets',{}))
        self.pad=QComboBox()
        self.pad.addItems(sorted(set(pads)|set(self.offsets)))
        self.dx,self.dy=line(''),line('')
        self.pad.currentTextChanged.connect(self.read_offset)
        self.dx.textEdited.connect(self.store_offset)
        self.dy.textEdited.connect(self.store_offset)
        self.read_offset()
        form.addRow(t('Смещение точки выхода','Anchor offset'),
                    horizontal(self.pad,QLabel('ΔX'),self.dx,QLabel('ΔY'),self.dy))
        form.addRow(note(t('Оставьте оба поля пустыми, чтобы убрать смещение.','Clear both fields to remove an offset.')))
        self.refs=Choices(t,{'contact_refs':(t('Контактные окна','Contact windows'),parts)},raw)
        form.addRow(self.refs)
        self.retry=QCheckBox(t('Повторный поиск для контактных окон','Retry contact window routing'))
        self.retry.setChecked(raw.get('contact_retry',False))
        if not probe:
            form.addRow(self.retry)

    def use_classes(self,on):
        field=self.fields['width_mm']
        field.setPlaceholderText(self.t('по классам цепей','from net classes') if on else '')
        if on:
            self.width=field.text() or self.width
            field.clear()
        elif not field.text().strip():
            field.setText(self.width)

    def read_offset(self):
        delta=self.offsets.get(self.pad.currentText(),['',''])
        self.dx.setText(str(delta[0]))
        self.dy.setText(str(delta[1]))

    def store_offset(self):
        key=self.pad.currentText()
        if not self.dx.text().strip() and not self.dy.text().strip():
            self.offsets.pop(key,None)
        elif key:
            self.offsets[key]=[self.dx.text(),self.dy.text()]

    def collect(self):
        out=deepcopy(self.raw)
        if self.auto.isChecked():
            out.pop('origin',None)
        else:
            out['origin']=[number(w,k) for w,k in zip(self.xy,'XY')]
        if self.layers==4:
            if not self.probe:
                if self.limit.text().strip():
                    out['via_limit']=number(self.limit,'via_limit',True)
                    if out['via_limit']<0:
                        raise ValueError('via_limit ≥ 0')
                else:
                    out.pop('via_limit',None)
            if self.starts.text()!=', '.join(self.raw.get('start',[])):
                out['start']=[s.strip() for s in self.starts.text().split(',') if s.strip()]
            self.special.copy_to(out)
        else:
            classes=not self.probe and self.classes.isChecked()
            for key,w in self.fields.items():
                if classes and key=='width_mm':
                    out.pop(key,None)
                    if w.text().strip():
                        out[key]=number(w,key)  # 0.10 too, it is not the default here
                else:
                    changed(out,key,number(w,key,key=='passes'),DEFAULTS[key])
            if not self.probe and class_widths(out)!=classes:
                # Without width_mm the classes are used, so a typed 0.10 is written too.
                out.pop('class_widths',None)
                if not classes:
                    out['width_mm']=number(self.fields['width_mm'],'width_mm')
                if class_widths(out)!=classes:
                    out['class_widths']=classes
            self.refs.copy_to(out)
            changed(out,'contact_retry',self.retry.isChecked(),False)
            if not self.probe:
                changed(out,'side',self.side.currentData(),'auto')
                changed(out,'wide_gaps',self.gaps.isChecked(),True)
            offsets={}
            for name,values in self.offsets.items():
                try:
                    offsets[name]=[float(str(v).replace(',','.')) for v in values]
                except ValueError:
                    raise ValueError(name+' · ΔX / ΔY') from None
            changed(out,'offsets',offsets,{})
            v={**DEFAULTS,**out}
            if v['via_mm']<=v['drill_mm']:
                raise ValueError(self.t('Диаметр сверла должен быть меньше диаметра переходного отверстия.',
                                        'The drill must be smaller than the via diameter.'))
            if v['contact_retry'] and not v['contact_refs']:
                raise ValueError(self.t('Выберите хотя бы одно контактное окно для повторного поиска.',
                                        'Select at least one contact window to retry.'))
            settings(out)
        return out


class Rule(QDialog):
    def __init__(self,parent,ref):
        super().__init__(parent)
        self.owner=parent
        t=parent.t
        self.setWindowTitle(t('Правило расстановки','Placement rule'))
        self.resize(560,360)
        form=QFormLayout(self)
        self.ref=QComboBox()
        self.target=QComboBox()
        self.pin=QComboBox()
        self.ref.addItems([ref] if ref else parent.available())
        self.ref.currentTextChanged.connect(self.pins)
        self.pin.currentIndexChanged.connect(self.targets)
        form.addRow(t('Компонент','Component'),self.ref)
        form.addRow(t('Площадка','Pad'),self.pin)
        form.addRow(t('Цель в той же цепи','Target on the same net'),self.target)
        self.old=parent.rules.get(ref,{})
        self.pins()
        if ref:
            pin,other,num=self.old['pair']
            self.pin.setCurrentIndex(self.pin.findData(str(pin)))
            self.target.setCurrentIndex(next((i for i in range(self.target.count())
                if self.target.itemData(i)==(other,str(num))),-1))
        self.limit=line(self.old.get('max_mm',5))
        form.addRow(t('До цели, мм','Max distance, mm'),self.limit)
        x,y,w,h=parent.data['bounds']
        self.area=[line(n) for n in self.old.get('area',[x,y,x+w,y+h])]
        for i in (0,2):
            form.addRow(t('Область, мм','Area, mm') if not i else '',
                        horizontal(QLabel('X'+str(i//2+1)),self.area[i],
                                   QLabel('Y'+str(i//2+1)),self.area[i+1]))
        default=[0,90,180,270]
        angles=self.old.get('angles',default)
        self.angles={a:QCheckBox(f'{a}°') for a in sorted(set(default+angles))}
        for a,check in self.angles.items():
            check.setChecked(a in angles)
        form.addRow(t('Повороты','Rotations'),horizontal(*self.angles.values()))
        form.addRow(note(t('Сторона берётся с платы. Детали внутри контура остаются на месте. Для них правило проверяет расстояние и угол.',
                           'Side comes from the board. Parts inside the outline stay put. Their rules check distance and angle.')))
        form.addRow(horizontal(button(t('Отмена','Cancel'),self.reject),
                               button(t('Применить','Apply'),self.commit)))

    def pins(self):
        self.pin.clear()
        for pin,net in self.owner.pads.get(self.ref.currentText(),{}).items():
            self.pin.addItem(f'{pin} · {net}',pin)
        self.targets()

    def targets(self):
        self.target.clear()
        ref=self.ref.currentText()
        net=self.owner.pads.get(ref,{}).get(self.pin.currentData())
        for other,pads in sorted(self.owner.pads.items()):
            if other!=ref:
                for pin,name in pads.items():
                    if name==net:
                        self.target.addItem(f'{other}.{pin} · {net}',(other,pin))

    def commit(self):
        try:
            name=self.ref.currentText()
            pin=self.pin.currentData()
            target=self.target.currentData()
            if not name or pin is None or target is None:
                raise ValueError(self.owner.t('Выберите пару площадок одной цепи','Select a pad pair on the same net'))
            area=[number(e,'X / Y') for e in self.area]
            if area[0]>=area[2] or area[1]>=area[3]:
                raise ValueError('X1 < X2, Y1 < Y2')
            limit=number(self.limit,'max_mm')
            angles=[a for a,c in self.angles.items() if c.isChecked()]
            if limit<=0 or not angles:
                raise ValueError(self.owner.t('Нужны угол и расстояние > 0','Select an angle and a positive distance'))
            rule=deepcopy(self.old)
            pair=[pin,*target]
            if list(map(str,rule.get('pair',[])))!=pair:
                rule['pair']=pair
            rule.update(area=area,side=self.owner.data['parts'][name]['side'],max_mm=limit)
            if set(angles)!=set(rule.get('angles',[0,90,180,270])):
                rule['angles']=angles
            self.owner.rules[name]=rule
            self.owner.refresh()
            self.accept()
        except ValueError as exc:
            QMessageBox.warning(self,'PCB Assist',str(exc))


class Placement(QWidget):
    def __init__(self,t,data,profile):
        super().__init__()
        self.t,self.data,self.profile=t,data,profile
        self.rules=deepcopy(profile.get('place',{}))
        self.pads={}
        for ref,part in data['parts'].items():
            if ref in data.get('repeated_refs',()):
                continue
            nums=Counter(str(p[0]) for p in part['pads'])
            self.pads[ref]={str(p[0]):p[1] for p in part['pads'] if p[1] and nums[str(p[0])]==1}
        layout=QVBoxLayout(self)
        self.title=line(profile.get('title',''))
        self.step=line(profile.get('step',.1))
        self.gap=line(profile.get('gap',.2))
        form=QFormLayout()
        form.addRow(t('Название','Title'),self.title)
        form.addRow(t('Шаг, мм','Step, mm'),horizontal(self.step,QLabel(t('Зазор, мм','Gap, mm')),self.gap))
        layout.addLayout(form)
        self.smd=QCheckBox(t('Проверять пересечение сверловки с SMD','Check via drill overlap with SMD pads'))
        self.smd.setChecked(profile.get('no_smd_drill',False))
        layout.addWidget(self.smd)
        layout.addWidget(note(t('Площадка → цель · предел расстояния · разрешённые углы. Двойной щелчок открывает правило.',
                                'Pad → target · distance limit · allowed angles. Double-click a rule to edit.')))
        self.list=QListWidget()
        self.list.itemDoubleClicked.connect(self.edit)
        layout.addWidget(self.list)
        self.add=button(t('Добавить','Add'),lambda:Rule(self,None).exec())
        layout.addWidget(horizontal(self.add,button(t('Изменить','Edit'),self.edit),
                                    button(t('Убрать правило','Remove rule'),self.remove)))
        self.refresh()

    def available(self):
        fixed=set(self.profile.get('fixed',{}))|set(self.data.get('protected_refs',[]))
        return sorted(r for r,p in self.data['parts'].items() if r not in fixed and r not in self.rules
                      and self.pads.get(r) and not any(pad[7] for pad in p['pads']))

    def refresh(self):
        self.list.clear()
        for ref,r in self.rules.items():
            a,b,c=r['pair']
            angles=' '.join(f'{v}°' for v in r.get('angles',[0,90,180,270]))
            self.list.addItem(f"{ref}.{a} → {b}.{c}    ≤ {r['max_mm']} mm    {r['side']}.Cu    {angles}")
        self.add.setEnabled(bool(self.available()))

    def edit(self):
        if self.list.currentRow()>=0:
            Rule(self,list(self.rules)[self.list.currentRow()]).exec()

    def remove(self):
        if self.list.currentRow()>=0:
            del self.rules[list(self.rules)[self.list.currentRow()]]
            self.refresh()

    def collect(self):
        out=deepcopy(self.profile)
        changed(out,'title',self.title.text(),'')
        changed(out,'no_smd_drill',self.smd.isChecked(),False)
        step,gap=number(self.step,'step'),number(self.gap,'gap')
        if step<=0 or gap<0:
            raise ValueError('step > 0, gap ≥ 0')
        if self.rules or 'place' in out or step!=self.profile.get('step',.1) or gap!=self.profile.get('gap',.2):
            out.update(place=deepcopy(self.rules),step=step,gap=gap)
        movable=self.rules.keys()-set(self.data.get('preplaced',[]))-set(out.get('fixed',{}))
        for name in movable:
            if self.rules[name]['pair'][1] in movable:
                raise ValueError(name+self.t(' · цель должна быть неподвижной',' · target must be fixed'))
        return out


def net_groups(t,data,probe=False):
    nets=sorted({p[1] for c in data['parts'].values() for p in c['pads'] if p[1]})
    names=[]
    if data['layers']==4:
        names=[('power','Питание','Power'),('digital','Цифровые','Digital'),
               ('sensitive','Чувствительные','Sensitive'),('pair','Пары','Pairs')]
        if not probe:
            names.append(('partial','Частично разведены','Partially routed'))
    if not probe:
        names.extend([('first_nets','Первыми','Route first'),('last_nets','Последними','Route last'),
                      ('watch','Контроль в отчёте','Watch in report'),
                      ('planes','Исключить из оценки групп','Exclude from group scoring')])
    return {k:(t(ru,en),nets) for k,ru,en in names}


def check_classes(grid):
    for a,b in [('power','digital'),('pair','sensitive')]:
        both=set(grid.get(a,[]))&set(grid.get(b,[]))
        if both:
            raise ValueError(f'{a} / {b} · '+', '.join(sorted(both)))


class Settings(QDialog):
    def __init__(self,parent,data,profile,grid,enabled,lang,linked=False):
        super().__init__(parent)
        self.data=data
        self.lang=lang
        from ui_language import translate
        self.t=t=lambda ru,en: translate(lang,ru,en)
        self.layers=data['layers']
        if not isinstance(profile,dict) or not isinstance(grid,dict):
            raise ValueError(t('Проверьте профиль и правила сетки','Check the profile and grid rules'))
        self.linked=linked
        self.original=deepcopy((profile,grid,enabled))
        self.setWindowTitle(t('Настройки проекта','Project settings'))
        self.resize(820,665)
        self.setStyleSheet("""
            QTabBar::tab {padding:10px 12px; border-bottom:2px solid #314554;}
            QTabBar::tab:selected {background:#15413f; color:#75edd5; border-color:#65dfc2;}
            QTabWidget::pane, QScrollArea {border:0;}
        """)
        self.layout_box=QVBoxLayout(self)
        self.layout_box.addWidget(note(t('Изменения применяются к копии запуска. Исходные файлы сохраняются.',
                                         'Changes apply to run copies. Source files stay intact.')))
        import presets
        self.preset_kind=QComboBox()
        self.preset_kind.addItem(t('Профиль этой платы','This board only'),'board')
        self.preset_kind.addItem(t('Шаблон для плат с тем же числом слоёв','Template for the same layer count'),'template')
        self.preset_kind.setToolTip(t('Профиль хранит настройки четырёх вкладок для этой версии платы. Шаблон переносит общие размеры и параметры без привязок.',
                                        'A profile saves four tabs for this board revision. A template transfers general dimensions and settings without board-specific assignments.'))
        self.preset_note=note('')
        self.preset_note.setTextFormat(Qt.TextFormat.PlainText)
        self.layout_box.addWidget(horizontal(self.preset_kind,
            button(t('Сохранить профиль…','Save profile…'),lambda:presets.choose(self,True)),
            button(t('Загрузить профиль…','Load profile…'),lambda:presets.choose(self,False))))
        self.layout_box.addWidget(self.preset_note)
        self.tabs=QTabWidget()
        self.layout_box.addWidget(self.tabs)
        self.build()
        accept=button(t('Применить','Apply'),self.apply)
        accept.setObjectName('primary')
        self.layout_box.addWidget(horizontal(button(t('Сбросить изменения','Reset changes'),self.build),
                                             button(t('Сохранить как…','Save as…'),self.export),
                                             button(t('Отмена','Cancel'),self.reject),accept))

    def stage(self,candidate):
        profile,grid,mode=candidate
        self.build(candidate=(profile,grid,bool(mode)),linked=mode==1)

    def build(self,*,candidate=None,linked=None):
        if candidate is None:
            self.preset_note.clear()
            candidate=self.original
            linked=self.linked
        t=self.t
        data=self.data
        profile,grid,enabled=deepcopy(candidate)
        index=self.tabs.currentIndex()
        while self.tabs.count():
            old=self.tabs.widget(0)
            self.tabs.removeTab(0)
            old.deleteLater()
        self.placement=Placement(t,data,profile)
        self.tabs.addTab(self.placement,t('Расстановка','Placement'))
        self.grid=Grid(t,data,grid)
        self.tabs.addTab(scroll(self.grid),t('Трассировка','Routing'))
        self.nets=Choices(t,net_groups(t,data),dict(grid,watch=profile.get('watch',[]),planes=profile.get('planes',[])))
        self.nets.layout().insertWidget(0,note(
            t('Классы Grid 4 задают правила трассировки. Частично разведённые цепи должны соответствовать закреплённой меди.',
              'Grid 4 classes control routing. Partial nets must match locked copper.') if self.layers==4 else
            t('В Grid 2 зазор общий, ширина берётся из классов цепей KiCad или из вкладки «Трассировка». Здесь выбираются цепи для отчёта и оценки групп расстановки.',
              'Grid 2 uses one clearance. Widths come from the KiCad net classes or from the Routing tab. Select nets for reports and placement group scoring here.')))
        self.nets.layout().insertWidget(1,note(t('Первыми → обычные → последними. Внутри очереди порядок задаёт seed. Выбирайте одну очередь для каждой цепи.',
            'First → normal → last. Seed shuffles within each tier. Assign each net to at most one tier.')))
        self.tabs.addTab(self.nets,t('Классы цепей','Net classes'))
        pane=QWidget()
        layout=QVBoxLayout(pane)
        self.mode=QComboBox()
        self.mode.addItems([t('Отключено','Off'),t('Как при трассировке','Use routing rules'),
                            t('Отдельные правила','Custom rules')])
        layout.addWidget(self.mode)
        layout.addWidget(note(t('Проверка выполняется при расстановке до трассировки. На четырёх слоях нужна одна плоскость GND на In1.Cu.',
                                'Runs during placement before routing. Four layers require one GND plane on In1.Cu.')))
        initial=deepcopy(profile.get('escape',grid))
        if self.layers==4:
            initial.pop('via_limit',None)
            if 'escape' not in profile:
                initial.pop('partial',None)
        self.custom=Grid(t,data,initial,True)
        if self.layers==4:
            self.probe_nets=Choices(t,net_groups(t,data,True),initial)
            self.custom.layout().addRow(self.probe_nets)
        inner=scroll(self.custom)
        layout.addWidget(inner)
        self.mode.currentIndexChanged.connect(lambda i:inner.setVisible(i==2))
        self.mode.setCurrentIndex((2 if 'escape' in profile and not linked else 1) if enabled else 0)
        inner.setVisible(self.mode.currentIndex()==2)
        self.tabs.addTab(pane,t('Проверка выходов','Pad escape'))
        self.tabs.setCurrentIndex(max(0,index))

    def values(self):
        profile=self.placement.collect()
        grid=self.grid.collect()
        for key in self.nets.groups:
            changed(profile if key in ('watch','planes') else grid,key,self.nets.values.get(key,[]),[])
        priorities(grid)
        check_classes(grid)
        mode=self.mode.currentIndex()
        if mode:
            if self.data['traces'] or self.data['vias'] or profile.get('no_vias'):
                raise ValueError(self.t('Проверка выходов требует плату без дорожек, переходных и no_vias.',
                                        'Escape requires a board without tracks, vias or no_vias rules.'))
            if self.layers==4 and self.data.get('ground_planes')!=1:
                raise ValueError('In1.Cu · 1 × GND')
            profile.setdefault('place',{})
            profile.setdefault('step',number(self.placement.step,'step'))
            profile.setdefault('gap',number(self.placement.gap,'gap'))
            rules=grid
            if mode==2:
                rules=self.custom.collect()
                if self.layers==4:
                    self.probe_nets.copy_to(rules)
                    check_classes(rules)
            profile['escape']=escape_rules(rules,self.layers)
        else:
            profile.pop('escape',None)
        return profile,grid,bool(mode)

    def apply(self):
        try:
            self.result_values=self.values()
        except ValueError as exc:
            QMessageBox.warning(self,self.windowTitle(),str(exc))
            return
        self.accept()

    def export(self):
        try:
            profile,grid,_=self.values()
            path=QFileDialog.getSaveFileName(self,self.t('Новая папка настроек','New settings folder'),
                 'pcb-assist-settings','',options=QFileDialog.Option.DontConfirmOverwrite)[0]
            if not path:
                return
            write_bundle(Path(path),profile,grid,self.layers)
            QMessageBox.information(self,self.windowTitle(),self.t('Настройки сохранены в ','Settings saved in ')+path)
        except FileExistsError:
            QMessageBox.warning(self,self.windowTitle(),self.t('Укажите имя новой папки.','Choose a new folder name.'))
        except (ValueError,OSError) as exc:
            QMessageBox.warning(self,self.windowTitle(),str(exc))
