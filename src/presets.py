"""Single-file presets for the four project settings tabs."""
from copy import deepcopy
import json
from pathlib import Path
import re

from board_rules import FOUR
from grid_rules import DEFAULTS, class_widths, number, settings

FORMAT='pcb-assist.settings/1'
SUFFIX='.pcbprofile.json'
PLACEMENT={'step':.1,'gap':.2,'no_smd_drill':False}
TWO={k:v for k,v in DEFAULTS.items() if k.endswith('_mm') or k=='passes'}


def write(path,data):
    text=json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)+'\n'
    with path.open('x',encoding='utf8') as stream:
        stream.write(text)


def read(path):
    data=json.loads(path.read_text(encoding='utf8'))
    json.dumps(data,allow_nan=False)
    return data


def identity(dialog):
    value=dialog.data.get('sha256','')
    if not re.fullmatch('[0-9a-f]{64}',value):
        raise ValueError(dialog.t('Повторно откройте плату.','Reopen the board.'))
    return value


def capture(dialog,kind,name):
    profile,grid,_=dialog.values()
    data=dict(format=FORMAT,kind=kind,name=name.strip(),layers=dialog.layers)
    if not data['name'] or kind not in ('board','template'):
        raise ValueError(dialog.t('Укажите имя профиля.','Enter a profile name.'))
    if kind=='board':
        data.update(sha256=identity(dialog),mode=dialog.mode.currentIndex(),profile=profile,grid=grid)
    else:
        defaults=TWO if dialog.layers==2 else FOUR
        data.update(profile={k:profile.get(k,v) for k,v in PLACEMENT.items()},
                    grid={k:grid.get(k,v) for k,v in defaults.items()})
        if dialog.layers==2 and class_widths(grid):
            data['grid']['class_widths']=True
            if 'width_mm' not in grid:
                del data['grid']['width_mm']
    return data


def prepare(dialog,data):
    """Validate in a separate editor before changing any visible control."""
    from settings_editor import Settings
    t=dialog.t
    invalid=t('Некорректный профиль настроек.','Invalid settings profile.')
    keys={'format','kind','name','layers','profile','grid'}
    if not isinstance(data,dict) or data.get('format')!=FORMAT or not keys<=data.keys():
        raise ValueError(invalid)
    if type(data['layers'])!=int or data['layers']!=dialog.layers or dialog.layers not in (2,4):
        raise ValueError(t('Число слоёв не совпадает.','Layer count mismatch.'))
    if not isinstance(data['name'],str) or not data['name'].strip():
        raise ValueError(invalid)
    p,g=deepcopy(data['profile']),deepcopy(data['grid'])
    if not isinstance(p,dict) or not isinstance(g,dict):
        raise ValueError(invalid)
    if data['kind']=='board':
        if data.keys()!=keys|{'mode','sha256'}:
            raise ValueError(invalid)
        if data['sha256']!=identity(dialog):
            raise ValueError(t('Профиль другой платы или ревизии. Используйте шаблон.',
                               'Different board or revision. Use a template.'))
        mode=data['mode']
        if type(mode)!=int or mode not in (0,1,2) or ('escape' in p)!=bool(mode):
            raise ValueError(invalid)
    elif data['kind']=='template':
        dims=TWO if dialog.layers==2 else FOUR
        names=set(dims)
        if dialog.layers==2 and g.get('class_widths') is True:
            names=(names|{'class_widths'})-({'width_mm'}-g.keys())
        if data.keys()!=keys or p.keys()!=PLACEMENT.keys() or g.keys()!=names:
            raise ValueError(invalid)
        current,rules,_=dialog.values()
        mode=dialog.mode.currentIndex()
        # Avoid creating empty placement rules on routing-only projects.
        for key,value in p.items():
            if key in current or value!=PLACEMENT[key]:
                current[key]=value
        for key in ('width_mm','class_widths'):
            rules.pop(key,None)
        rules.update(g)
        p,g=current,rules
    else:
        raise ValueError(invalid)
    if (not number(p.get('step',.1)) or not number(p.get('gap',.2))
            or type(p.get('no_smd_drill',False))!=bool):
        raise ValueError(invalid)
    if dialog.layers==2:
        settings(g)
    else:
        dims={k:g.get(k,v) for k,v in FOUR.items()}
        settings({k:v for k,v in dims.items() if k in TWO})
        for key in ('digital_gap_mm','power_gap_mm'):
            if not number(dims[key]) or not 0<dims[key]<=1:
                raise ValueError(invalid)
    # Validate list types before Qt invokes change callbacks during construction.
    for obj in (p,g,p.get('escape',{})):
        if not isinstance(obj,dict):
            raise ValueError(invalid)
        for key in ('watch','planes','first_nets','last_nets','contact_refs','start',
                    'power','digital','sensitive','pair','partial','mounts','connected'):
            names=obj.get(key,[])
            if not isinstance(names,list) or not all(isinstance(x,str) for x in names):
                raise ValueError(invalid)
    for key in ('place','fixed'):
        if not isinstance(p.get(key,{}),dict) or p.get(key,{}).keys()-dialog.data['parts'].keys():
            raise ValueError(invalid)
    if mode==2 and dialog.layers==2:
        settings(p['escape'])
    test=Settings(None,dialog.data,p,g,bool(mode),dialog.lang,linked=mode==1)
    try:
        profile,grid,_=test.values()
        return profile,grid,mode
    finally:
        test.deleteLater()


def differences(before,after,prefix,t):
    labels={
        'step':('Шаг расстановки, мм','Placement step, mm'),
        'gap':('Зазор, мм','Gap, mm'),
        'no_smd_drill':('Проверка сверловки под SMD','Check SMD drill overlap'),
        'width_mm':('Ширина дорожки, мм','Track width, mm'),
        'class_widths':('Ширина из классов цепей','Widths from net classes'),
        'side':('Стороны дорожек','Track sides'),
        'wide_gaps':('Сохранять широкие зазоры между цепями','Keep wide gaps between nets'),
        'gap_mm':('Зазор меди, мм','Copper clearance, mm'),
        'power_gap_mm':('Зазор питания, мм','Power clearance, mm'),
        'digital_gap_mm':('Цифровой зазор, мм','Digital clearance, mm'),
        'edge_mm':('Отступ от края, мм','Edge clearance, mm'),
        'via_mm':('Диаметр переходного, мм','Via diameter, mm'),
        'drill_mm':('Сверло, мм','Drill diameter, mm'),
        'via_limit':('Лимит переходных','Via limit'),
        'origin':('Начало сетки','Grid origin'),
        'passes':('Проходы','Passes'),
        'title':('Название','Title'),
    }
    def display(v):
        if v is None:
            return '—'
        if isinstance(v,bool):
            return t('Да','Yes') if v else t('Нет','No')
        if isinstance(v,list):
            return ', '.join(map(str,v)) or '[]'
        return str(v)
    def walk(a,b,label):
        if a==b:
            return
        if isinstance(a,dict) or isinstance(b,dict):
            if a is None:
                a={}
            if b is None:
                b={}
            if isinstance(a,dict) and isinstance(b,dict) and (a or b):
                for key in sorted(a.keys()|b.keys()):
                    title=t(*labels[key]) if key in labels else key
                    yield from walk(a.get(key),b.get(key),label+' · '+title)
                return
        yield f'{label}    {display(a)}  →  {display(b)}'
    yield from walk(before,after,prefix)


def choose(dialog,saving):
    from PyQt6.QtWidgets import QFileDialog,QMessageBox,QPlainTextEdit,QDialog,QVBoxLayout,QDialogButtonBox
    from PyQt6.QtCore import Qt
    from settings_editor import note
    t=dialog.t
    folder=Path.home()/'PCB-Assist'/'profiles'
    title=t('Профили настроек','Settings profiles')
    pattern='PCB Assist (*'+SUFFIX+')'
    try:
        if saving:
            folder.mkdir(parents=True,exist_ok=True)
            kind=dialog.preset_kind.currentData()
            path=QFileDialog.getSaveFileName(dialog,t('Новый профиль','New profile'),
                str(folder/(kind+'-'+str(dialog.layers)+'L'+SUFFIX)),pattern,
                options=QFileDialog.Option.DontConfirmOverwrite)[0]
            if not path:
                return
            if not path.endswith(SUFFIX):
                path+=SUFFIX
            data=capture(dialog,kind,Path(path).name[:-len(SUFFIX)])
            prepare(dialog,data)
            write(Path(path),data)
            dialog.preset_note.setText(t('Сохранено · ','Saved · ')+path)
            return
        path=QFileDialog.getOpenFileName(dialog,title,str(folder if folder.exists() else Path.home()),pattern)[0]
        if not path:
            return
        data=read(Path(path))
        staged=prepare(dialog,data)
        old=(*dialog.values()[:2],dialog.mode.currentIndex())
        names=[t('Расстановка','Placement'),t('Трассировка','Routing'),t('Проверка выходов','Pad escape')]
        def displayed(state):
            profile,grid,mode=state
            modes=[t('Отключено','Off'),t('Как при трассировке','Use routing rules'),
                   t('Отдельные правила','Custom rules')]
            shown={**(TWO if dialog.layers==2 else FOUR),**grid}
            if dialog.layers==2 and 'width_mm' not in grid:
                shown.update(class_widths=class_widths(grid))
                if shown['class_widths']:
                    del shown['width_mm']
            return {**PLACEMENT,**profile},shown,modes[mode]
        changes=[line for k,a,b in zip(names,displayed(old),displayed(staged)) for line in differences(a,b,k,t)]
        preview=QDialog(dialog)
        preview.setWindowTitle(title)
        preview.resize(680,400)
        box=QVBoxLayout(preview)
        caption=note(f"{data['name']}  ·  {dialog.layers}L  ·  "+dialog.preset_kind.itemText(
            dialog.preset_kind.findData(data['kind'])))
        caption.setTextFormat(Qt.TextFormat.PlainText)
        box.addWidget(caption)
        body=QPlainTextEdit()
        body.setReadOnly(True)
        body.setPlainText('\n'.join(changes) or t('Нет изменений','No changes'))
        box.addWidget(body)
        box.addWidget(note(t('Загрузить в редактор? Для запуска потребуется нажать «Применить».',
                             'Load into the editor? Click Apply afterwards to use these settings.')))
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(t('Загрузить','Load'))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(t('Отмена','Cancel'))
        buttons.accepted.connect(preview.accept)
        buttons.rejected.connect(preview.reject)
        box.addWidget(buttons)
        if preview.exec():
            dialog.stage(staged)
            dialog.preset_kind.setCurrentIndex(dialog.preset_kind.findData(data['kind']))
            dialog.preset_note.setText(t('Загружено · ','Loaded · ')+data['name'])
        preview.deleteLater()
    except FileExistsError:
        QMessageBox.warning(dialog,title,t('Файл уже есть. Укажите новое имя.','File exists. Choose another name.'))
    except (ValueError,OSError,KeyError,TypeError,AttributeError,IndexError,OverflowError,RecursionError) as exc:
        QMessageBox.warning(dialog,title,str(exc))
