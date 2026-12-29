"""Manufacturing checks. KiCad checks actual filled copper on a separate snapshot."""
from collections import Counter
import drc_key
from html import escape
from html_ui import attribute, pair, page as localized_page
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

LABELS = {
    'trace_mm':'Ширина дорожки / Track width', 'gap_mm':'Зазор / Clearance',
    'zone_gap_mm':'Заливки / Pour clearance', 'edge_mm':'Фрезеровка / Milled edge',
    'via_hole_mm':'Отверстие via / Via hole', 'via_ring_mm':'Поясок via / Via ring',
    'via_pad_mm':'Площадка via / Via pad', 'pad_ring_mm':'Поясок PTH / PTH ring',
    'plated_mm':'Металлизированное отверстие / Plated hole',
    'finished_pth_mm':'Готовое отверстие / Finished PTH', 'drill_mm':'Сверло / Tool',
    'hole_spacing_mm':'Между отверстиями / Hole spacing',
    'npth_mm':'Диаметр NPTH / NPTH diameter','npth_gap_mm':'Медь у NPTH / NPTH to copper',
    'inner_hole_mm':'Отверстие на внутренних слоях / Inner hole clearance',
    'aspect_limits':'Отношение толщины к диаметру / Aspect ratio',
    'mask_copper_mm':'Маска и медь / Mask to copper',
    'silk_stroke_mm':'Штрих / Legend stroke', 'silk_height_mm':'Высота текста / Legend height',
    'min_board_mm':'Толщина платы / Board thickness',
}

RULE_NAMES = dict(LABELS, clearance='Зазор / Clearance',
    mask_bridge_allowed='Общее окно / Shared opening',
    copper_edge_clearance='Край платы / Board edge',
    hole_clearance='Медь у отверстия / Hole clearance',
    text_height='Высота текста / Text height', text_thickness='Штрих текста / Text stroke',
    annular_width='Поясок / Annular ring', solder_mask_bridge='Маска / Mask',
    hole_to_hole='Между отверстиями / Hole spacing',
    unconnected_items='Обрыв / Open', via_max_mm='Диаметр via / Via diameter',
    shorting_items='Замыкание / Short', tracks_crossing='Пересечение дорожек / Crossing tracks',
    zones_intersect='Наложение заливок / Overlapping pours', invalid_outline='Контур платы / Board outline',
    through_hole_pad_without_hole='Вывод без отверстия / Pad without hole',
    item_on_disabled_layer='Отключённый слой / Disabled layer',
    disabled_checks='Проверки отключены / Checks disabled',
    custom_rules='Особые правила / Custom rules', schematic='Схема / Schematic',
    pad_copper='Вывод без меди / Pad without copper')

# A board with any of these is scrap. The project may hide them, the order archive may not.
ELECTRICAL = ('shorting_items','tracks_crossing','zones_intersect','unconnected_items','invalid_outline',
              'through_hole_pad_without_hole','item_on_disabled_layer')
# KiCad leaves these off in new projects or in its project templates, so their absence says nothing.
OFF_BY_DEFAULT = {'footprint_filters_mismatch','footprint_type_mismatch','missing_courtyard',
                  'npth_inside_courtyard','pth_inside_courtyard','track_not_centered_on_via',
                  'tuning_profile_track_geometries'}
EXCLUDED = 'Исключено вручную / Excluded by hand'
DROPPED = ('KiCad не смог прочитать файл .kicad_dru и не применил ни одного правила из него. '
           'Исправьте файл в окне «Параметры платы», раздел «Особые правила» / '
           'KiCad could not read the .kicad_dru file and applied none of its rules. '
           'Fix the file in Board Setup, Custom Rules')
BAD_SHEET = ('KiCad не читает файл схемы: он пуст, повреждён или записан более новой версией. Плата не сверена со схемой / '
             'KiCad cannot read the schematic file: it is empty, damaged or saved by a newer version. '
             'The board was not compared with the schematic')
LOST_SHEET = ('KiCad не находит файл листа. Плата сверена не со всей схемой / '
              'KiCad cannot find the sheet file. The board was compared with a part of the schematic')
FAR_SHEET = 'Лист вне папки проекта не сверен / A sheet outside the project folder was not compared'
NO_READER = ('Эта установка KiCad не открывает схемы. Плата не сверена со схемой / '
             'This KiCad installation cannot open schematics. The board was not compared with the schematic')
NO_RING = 'Отверстие не оставляет меди вокруг себя / The hole leaves no copper around it'


def coverage(report):
    p = report['profile']
    report['missing'] = [key for key in LABELS if key not in p and not (
        (key=='inner_hole_mm' and report.get('layers')==2) or
        (key=='min_board_mm' and 'thickness_mm' in p))]
    report['assumptions'] = [
        'Размеры отверстий KiCad номинальные. Уточните сверло и готовый диаметр. / Confirm tool and finished sizes.',
        'Сверьте стек, исходную фольгу, допуски и перемычки маски. / Confirm stack, starting foil, tolerances and mask webs.']
    if p.get('edge_process')=='milled':
        report['assumptions'].append('Фрезеровка, маска H-9100. Скрайбирование не проверено. / Milling, H-9100 mask. V-score unchecked.')


def aspect(profile, thickness):
    return next(ratio for high,ratio in profile['aspect_limits'] if high is None or thickness<=high)


def add(r, source, rule, detail, points=(), warning=False, layer=''):
    level = 'warnings' if warning else 'errors'
    r[level].append(rule+' · '+detail)
    r.setdefault('findings',[]).append(dict(source=source,rule=rule,detail=detail,
        points=list(points),level=level,layer=layer))


def minimum(r,key,value,name='',pos=None,layer='',warning=False):
    limit = r['profile'].get(key)
    if limit is not None and value+1e-8<limit:
        add(r,'DFM',key,f'{name} · {value:g} < {limit:g} mm',
            [pos] if pos is not None else [],warning,layer)


def drc_findings(report,data):
    for group in ('violations','unconnected_items','schematic_parity'):
        for item in data[group]:
            add_item(report,item,'DRC',group=='violations' and item['severity']=='warning'
                     and item['type'] not in ELECTRICAL)


def add_item(report,item,source,warning=False):
    objects = drc_key.items(item)
    points = [[o['pos']['x'],o['pos']['y']] for o in objects if 'pos' in o]
    detail = ' · '.join([item['description'],*(o['description'] for o in objects)])
    layers = set(re.findall(r'\b(?:F|B|In\d+)\.Cu\b',detail))
    if item.get('excluded'):
        # The user accepted this very place in KiCad. Keep it visible, but do not block.
        warning = True
        detail = ' · '.join(filter(None,[detail,item.get('comment'),EXCLUDED]))
    add(report,source,item['type'],detail,points,warning,layers.pop() if len(layers)==1 else '')


def schematic(pcb,r):
    """Make sure KiCad reads every sheet. It skips the comparison with a damaged schematic in silence,
    and a damaged sub-sheet simply counts as empty. Returns False when no comparison is possible."""
    from assist import sheet_refs,skipped_sheets,top_sheets
    def opens(sheet,alone=True):
        with tempfile.TemporaryDirectory() as folder:
            if alone:  # kicad-cli refuses a file with another extension, but reads such a sub-sheet.
                sheet = shutil.copyfile(sheet,Path(folder)/'sheet.kicad_sch')
            return subprocess.run(['kicad-cli','sch','export','netlist','-o',str(Path(folder)/'a.net'),str(sheet)],
                                  capture_output=True).returncode==0

    def short(path):
        try:
            return os.path.relpath(path,pcb.parent)
        except ValueError:  # Another drive on Windows.
            return str(path)

    def absent(path,ref):
        # The snapshot takes only regular files of the project folder.
        origin = Path(skipped.get(short(path),''))
        if not origin.is_file():
            text = LOST_SHEET
        else:
            text = FAR_SHEET if opens(origin) else BAD_SHEET
        add(r,'DRC','schematic',(ref or '""')+' · '+text,warning=text==FAR_SHEET)

    skipped = skipped_sheets(pcb.parent)
    before = len(r['errors'])
    top = Path(os.path.normpath(pcb.with_suffix('.kicad_sch')))
    whole = opens(top,alone=False)
    if not whole:
        with tempfile.TemporaryDirectory() as folder:
            sample = Path(folder)/'sample.kicad_sch'
            sample.write_text('(kicad_sch (version 20231120) (generator "eeschema")'
                              ' (uuid "00000000-0000-4000-8000-000000000001") (paper "A4") (lib_symbols))\n')
            working = opens(sample)
        if not working:
            # Some hosts have KiCad without the schematic editor. The schematic is not to blame,
            # and DRC would stop at --schematic-parity.
            add(r,'DRC','schematic',NO_READER,warning=True)
            return False
    sheets = []
    def visit(folder,refs):
        for ref in dict.fromkeys(refs):
            path = Path(os.path.normpath(folder/ref))
            if not path.is_file():
                absent(path,ref)
            elif path not in sheets:
                sheets.append(path)

    visit(pcb.parent,top_sheets(pcb))
    for sheet in sheets:
        if not (whole and sheet==top) and not opens(sheet):
            add(r,'DRC','schematic',short(sheet)+' · '+BAD_SHEET)
            if sheet==top:
                return False
            continue
        visit(sheet.parent,sheet_refs(sheet))
    if not whole and len(r['errors'])==before:
        add(r,'DRC','schematic',top.name+' · '+BAD_SHEET)
    return whole


def custom_rules(board,pcb,root):
    """Whether KiCad applies the project's own rules: 'none', 'applied' or 'dropped'.

    One mistake makes KiCad drop the whole file in silence. A rule that always fails is added to a
    copy. If it stays silent, so does the rest of the file. An almost empty board is enough, because
    only the layers of the board matter when the rules are read.
    """
    import pcbnew as k
    from board_rules import expressions
    path = pcb.with_suffix('.kicad_dru')
    if not path.is_file():
        return 'none'
    try:
        if all(rule[:1]==['version'] for rule in expressions(path.read_text(encoding='utf-8',errors='replace'))):
            return 'none'
    except ValueError:
        pass  # Let KiCad decide.
    canary = 'pcb-assist-canary'
    small = k.BOARD()
    small.SetCopperLayerCount(board.GetCopperLayerCount())
    small.SetEnabledLayers(board.GetEnabledLayers())
    for layer in board.GetEnabledLayers().Seq():
        small.SetLayerName(layer,board.GetLayerName(layer))
    small.Add(k.FOOTPRINT(small))
    with tempfile.TemporaryDirectory(dir=root) as folder:
        copy = Path(folder)/pcb.name
        k.SaveBoard(str(copy),small)
        project = json.loads(pcb.with_suffix('.kicad_pro').read_text())
        project['board']['design_settings'].setdefault('rule_severities',{})['assertion_failure'] = 'error'
        copy.with_suffix('.kicad_pro').write_text(json.dumps(project))
        copy.with_suffix('.kicad_dru').write_bytes(path.read_bytes()+(
            f'\n(rule "{canary}" (condition "A.Type == \'Footprint\'") (constraint assertion "1 == 2"))\n').encode())
        target = Path(folder)/'canary.json'
        subprocess.run(['kicad-cli','pcb','drc','--format','json','--severity-all','-o',str(target),str(copy)],
                       check=True,capture_output=True)
        found = json.loads(target.read_text())['violations']
    return 'applied' if any(canary in item['description'] for item in found) else 'dropped'


def bare_sides(pad,pads):
    """Outer layers where a plated pad should have copper, but its hole leaves none next to itself.

    Another pad of the same net in the footprint counts too: thermal vias lie on an exposed pad.
    Tracks and pours do not, they cannot replace the ring.
    """
    import pcbnew as k
    error,sliver,reach = 1000,10000,50000
    result = []
    for layer in (k.F_Cu,k.B_Cu):
        if not pad.FlashLayer(layer):
            continue
        near = k.SHAPE_POLY_SET()
        hole = k.SHAPE_POLY_SET()
        pad.TransformHoleToPolygon(near,reach,error,k.ERROR_OUTSIDE)
        pad.TransformHoleToPolygon(hole,0,error,k.ERROR_INSIDE)
        near.BooleanSubtract(hole)
        for other in [pad]+[p for p in pads if p.GetNetCode()==pad.GetNetCode()]:
            if not other.FlashLayer(layer):
                continue
            copper = k.SHAPE_POLY_SET()
            other.TransformShapeToPolygon(copper,layer,0,error,k.ERROR_INSIDE)
            copper.BooleanIntersection(near)
            # Drop slivers below 0.02 mm: rounding of the outlines, not copper.
            copper.Inflate(-sliver,k.CORNER_STRATEGY_CHAMFER_ALL_CORNERS,error)
            if copper.Area()>0:
                break
        else:
            result.append(layer)
    return result


def inspect(board,r,pcb):
    import pcbnew as k
    from stackup import Board
    profile = r['profile']
    thickness = r['measurements']['thickness_mm']
    minimum(r,'min_board_mm',thickness)
    if 'thickness_mm' in profile and abs(thickness-profile['thickness_mm'])>1e-6:
        add(r,'DFM','thickness_mm',f"{thickness:g} ≠ {profile['thickness_mm']:g} mm")
    try:
        stack = Board(pcb.read_text())
        if stack.explicit:
            r['stack_um'] = {x['name']:x['um'] for x in stack.rows}
            from stackup import total
            if abs(total(stack.rows)-1000*thickness)>.01:
                add(r,'DFM','stack',f'{total(stack.rows):g} ≠ {1000*thickness:g} µm',warning=True)
        else:
            r['assumptions'].append('Стек не записан / No explicit stackup')
    except ValueError as e:
        r['assumptions'].append(str(e))
    if 'aspect_limits' in profile:
        r['aspect_max'] = aspect(profile,thickness)

    def hole(obj,d,name,plated):
        pt = list(k.ToMM(obj.GetPosition()))
        minimum(r,'drill_mm',d,name,pt,warning=True)
        if not plated:
            minimum(r,'npth_mm',d,name,pt)
            return
        minimum(r,'finished_pth_mm',d,name,pt,warning=True)
        if not isinstance(obj,k.PCB_VIA):
            minimum(r,'plated_mm',d,name,pt)
        if 'aspect_max' in r and d>0 and thickness>d*r['aspect_max']+1e-8:
            add(r,'DFM','aspect_limits',f"{name} · {thickness/d:.3f} > {r['aspect_max']}",[pt])

    for item in board.GetTracks():
        pt = list(k.ToMM(item.GetPosition()))
        name = item.GetNetname()
        if not isinstance(item,k.PCB_VIA):
            minimum(r,'trace_mm',k.ToMM(item.GetWidth()),name,pt,board.GetLayerName(item.GetLayer()))
            continue
        d = k.ToMM(item.GetDrillValue())
        diameter = min(k.ToMM(item.GetWidth(l)) for l in board.GetEnabledLayers().CuStack())
        minimum(r,'via_hole_mm',d,name,pt)
        minimum(r,'via_ring_mm',(diameter-d)/2,name,pt)
        minimum(r,'via_pad_mm',diameter,name,pt)
        if 'via_max_mm' in profile and d>profile['via_max_mm']:
            add(r,'DFM','via_max_mm',f"{name} · {d:g} > {profile['via_max_mm']:g} mm",[pt],True)
        hole(item,d,name,True)
    for fp in board.GetFootprints():
        if fp.AllowSolderMaskBridges():
            add(r,'DFM','mask_bridge_allowed',fp.GetReference()+' · Проверить общее окно / Review shared opening',
                [list(k.ToMM(fp.GetPosition()))],True)
        for pad in fp.Pads():
            d = min(k.ToMM(pad.GetDrillSize()))
            if d>0:
                name = fp.GetReference()+'.'+pad.GetNumber()
                plated = pad.GetAttribute()!=k.PAD_ATTRIB_NPTH
                hole(pad,d,name,plated)
                sides = bare_sides(pad,fp.Pads()) if plated and pad.GetNetCode()>0 else []
                if sides:
                    sides = [board.GetLayerName(layer) for layer in sides]
                    add(r,'DFM','pad_copper',' · '.join([name,pad.GetNetname(),', '.join(sides),NO_RING]),
                        [list(k.ToMM(pad.GetPosition()))],layer=sides[0] if len(sides)==1 else '')
    if 'silk_stroke_mm' in profile:
        shapes = list(board.GetDrawings())
        for fp in board.GetFootprints():
            shapes.extend(fp.GraphicalItems())
        for obj in shapes:
            if isinstance(obj,k.PCB_SHAPE) and obj.GetLayer() in (k.F_SilkS,k.B_SilkS):
                width = k.ToMM(obj.GetWidth())
                if width>0:
                    side = 'F.Cu' if obj.GetLayer()==k.F_SilkS else 'B.Cu'
                    minimum(r,'silk_stroke_mm',width,board.GetLayerName(obj.GetLayer()),
                            list(k.ToMM(obj.GetPosition())),side,warning=True)


def same_place(item):
    return item['type'],bool(item.get('excluded')),tuple(sorted(o['uuid'] for o in item.get('items',[])))


def quiet_rules(path):
    """Names of custom rules that tell KiCad to keep silent."""
    from board_rules import expressions
    if not path.is_file():
        return []
    try:
        rules = expressions(path.read_text(encoding='utf-8',errors='replace'))
    except ValueError:
        # KiCad drops every custom rule of such a file and says nothing.
        return ['файл не читается / unreadable file']
    return [str(rule[1]) for rule in rules if isinstance(rule,list) and rule[:1]==['rule'] and len(rule)>1
            and any(part in (['severity','ignore'],['severity','exclusion']) for part in rule[2:])]


def process_drc(pcb,root,r,first):
    """Supplement the original DRC without refilling under manufacturing rules.

    The custom rules are replaced and the electrical checks are forced on, so nothing in the project
    can hide a short or an open. Copper cut by a hole or by the board edge is always shown.
    first is the original report. Its findings are not repeated.
    """
    work = root/'clearance'
    work.mkdir()
    shutil.copyfile(pcb,work/pcb.name)
    pro = pcb.with_suffix('.kicad_pro')
    project = json.loads(pro.read_text())
    cfg = project['board']['design_settings']
    rules = cfg['rules']
    levels = cfg.setdefault('rule_severities',{})
    ignored = {name for name,level in levels.items() if level=='ignore'}
    p = r['profile']
    types = set()
    for key,setting,rule in [
        ('gap_mm','min_clearance','clearance'),
        ('edge_mm','min_copper_edge_clearance','copper_edge_clearance'),
        ('hole_spacing_mm','min_hole_to_hole','hole_to_hole'),
        ('mask_copper_mm','solder_mask_to_copper_clearance','solder_mask_bridge'),
        ('silk_height_mm','min_text_height','text_height'),
        ('silk_stroke_mm','min_text_thickness','text_thickness')]:
        if key in p:
            rules[setting] = max(rules.get(setting,0),p[key])
            levels[rule] = 'error'
            types.add(rule)
    r['clearance_drc_mm'] = rules['min_clearance']
    # Explicit minimum avoids attributing unrelated net-class defaults to the vendor.
    custom = ['(version 1)', f'(rule "DFM Gap" (constraint clearance (min {p["gap_mm"]}mm)))']
    for key,label,where,kind,code in [
        ('zone_gap_mm','Pour',"(condition \"A.Type == 'Zone' || B.Type == 'Zone'\")",'clearance','clearance'),
        ('inner_hole_mm','Inner','(layer inner)','hole_clearance','hole_clearance'),
        ('npth_gap_mm','NPTH',"(condition \"A.Pad_Type == 'NPTH, mechanical' || B.Pad_Type == 'NPTH, mechanical'\")",'hole_clearance','hole_clearance'),
        ('pad_ring_mm','Pad',"(condition \"A.Type == 'Pad'\")",'annular_width','annular_width')]:
        if key in p:
            custom.append(f'(rule "DFM {label}" {where} (constraint {kind} (min {p[key]}mm)))')
            levels[code] = 'error'
            types.add(code)
    # A minimum of zero leaves only copper that a hole or the edge really cuts.
    cuts = {'hole_clearance':'min_hole_clearance','copper_edge_clearance':'min_copper_edge_clearance'}
    cuts = {name:setting for name,setting in cuts.items() if name not in types}
    for name,setting in cuts.items():
        rules[setting] = 0
        levels[name] = 'warning'
    off = [name+(' (только предел завода / factory limit only)' if name in types else '')
           for name in sorted(ignored-OFF_BY_DEFAULT-set(ELECTRICAL))]
    if r.get('custom_rules')!='dropped':
        off += [f'.kicad_dru: {name}' for name in quiet_rules(pcb.with_suffix('.kicad_dru'))]
    if off:
        add(r,'DRC','disabled_checks',', '.join(off),warning=True)
    levels.update(dict.fromkeys(ELECTRICAL,'error'))
    (work/pro.name).write_text(json.dumps(project))
    (work/pcb.with_suffix('.kicad_dru').name).write_text('\n'.join(custom)+'\n')
    target = root/'clearance.json'
    subprocess.run(['kicad-cli','pcb','drc','--format','json','--all-track-errors','--severity-all',
                    '-o',str(target),str(work/pcb.name)],check=True)
    check = json.loads(target.read_text())
    known = {same_place(item) for item in first['violations']}
    # KiCad may name other objects for the same open, so pairs cannot be compared. Both runs see
    # the same copper. The first list is empty only without opens or with the check turned off.
    opens = [] if first['unconnected_items'] else check['unconnected_items']
    for item in check['violations']+opens:
        if item['type'] in types or item['type']=='invalid_rule':
            add_item(r,item,'DFM')
        elif item['type'] in (*ELECTRICAL,*cuts) and same_place(item) not in known:
            add_item(r,item,'DFM',item['type'] in cuts)
    r['process_rules'] = sorted(types)
    listed = check['violations']+check['unconnected_items']
    # KiCad 10 stops at 499 clearance errors and opens, at 199 of any other kind.
    r['limited'] = [key for key,count in Counter(x['type'] for x in listed).items()
                    if key in types|set(ELECTRICAL)
                    and count>=(499 if key in ('clearance','unconnected_items') else 199)]
    for key in r['limited']:
        if all(x.get('excluded') for x in listed if x['type']==key):
            add(r,'DFM',key,'Список KiCad заполнен исключёнными местами, остальные могут быть скрыты / '
                            'KiCad listing is full of excluded places, others may be hidden')
    if r['limited']:
        r['assumptions'].append('Возможен лимит выдачи KiCad / KiCad listing may be capped · '+', '.join(r['limited']))


def silk_section(s):
    if not s:
        return ''
    reasons = {'no_space':'Нет места / No space','protected':'Защищено / Protected',
               'conflict':'Конфликт DRC / DRC conflict'}
    def details(label,items):
        lines = []
        for c in items:
            description = [escape(v) for v in (c['ref'],c['text'] or '',c['layer'],str(c['xy']))]
            if 'reason' in c:
                description.append(pair(reasons[c['reason']]))
            else:
                if c['xy']!=c['new_xy']:
                    description.append('→ '+escape(str(c['new_xy'])))
                for field,caption in [('height','Высота / Height'),('stroke','Штрих / Stroke')]:
                    if field in c and c[field]!=c['old_'+field]:
                        description.append(f"{pair(caption)} {escape(str(c['old_'+field]))} → {escape(str(c[field]))}")
            lines.append('<li title="'+escape(c['uuid'])+'">'+' · '.join(filter(None,description))+'</li>')
        return f'<details><summary>{pair(label)} ({len(lines)})</summary><ol>{"".join(lines)}</ol></details>'
    a,b = s['before'],s['after']
    return f"""<h2>{pair('Шелкография / Silkscreen')} · mm</h2>
<p><a href="before/dfm.html">{pair('До / Before')}</a> → <a href="after/dfm.html">{pair('После / After')}</a>
 · {pair('Ошибки / Errors')} {a['errors']} → {b['errors']} · {pair('Предупреждения / Warnings')} {a['warnings']} → {b['warnings']}</p>
<p>{pair('Копия / Copy')} · {escape(s['board'])}</p>
<p>{pair('Надписи / Labels')} {s['labels']} · {pair('Линии и дуги / Lines and arcs')} {s['graphics']}</p>
{details('Сдвинуты / Moved',[c for c in s['changes'] if c['xy']!=c['new_xy']])}
{details('Все изменения / All edits',s['changes'])}
{details('Пропущены / Skipped',s['skipped'])}
<details><summary>{pair('Библиотеки / Libraries')} ({len(s['library_warnings'])})</summary>
<pre>{escape(chr(10).join(s['library_warnings']))}</pre></details>"""


def write_report(root,r):
    r.setdefault('findings',[])
    r['findings'].sort(key=lambda f:f['level']=='warnings')
    r['counts'] = dict(Counter(f['source']+' · '+f['rule'] for f in r['findings']))
    def esc(value):
        return escape(str(value))
    def lines(values):
        items=[]
        for value in values:
            label,sep,rest=value.partition(' · ')
            items.append('<li>'+pair(label)+esc(sep+rest)+'</li>')
        return ''.join(items)
    def detail(f):
        for suffix in ('Проверить общее окно / Review shared opening',EXCLUDED,DROPPED,BAD_SHEET,LOST_SHEET,
                       FAR_SHEET,NO_READER,NO_RING):
            if f['detail'].endswith(suffix):
                return esc(f['detail'][:-len(suffix)])+pair(suffix)
        return esc(f['detail'])
    rows = []
    for f in r['findings']:
        xy = ' · '.join(f'{x:g}, {y:g}' for x,y in f['points'])
        rows.append('<tr class="'+f['level']+'">'+''.join('<td>'+v+'</td>' for v in
                    (esc(f['source']),pair('Ошибки / Errors' if f['level']=='errors' else 'Предупреждения / Warnings'),
                     pair(RULE_NAMES.get(f['rule'],f['rule'])),esc(f['layer']),xy,detail(f)))+'</tr>')
    p = r.get('profile',{})
    head = 'Проверка завершена / Checked' if r.get('complete') else 'Неполная проверка / Incomplete'
    page = f"""<!doctype html><meta charset="utf-8"><title>PCB Assist · DFM</title>
<style>body{{background:#101923;color:#deeaf3;font:15px system-ui;margin:3%}}
input,select{{font:inherit;background:#193045;color:#fff;border:1px solid #48657a;padding:.6em;border-radius:.5em}}
h1,a{{color:#62dfc0}}td,th{{padding:6px;text-align:left;border-bottom:1px solid #304050}}
th{{background:#193045;position:sticky;top:0}}.errors td:nth-child(2){{color:#ff967c}}
.warnings td:nth-child(2){{color:#ffcc71}}td{{overflow-wrap:anywhere}}</style>
<h1>PCB Assist · DFM · {esc(p.get('id',''))}</h1><p>{esc(r.get('source',''))}</p>
<p>{pair(head)} · {pair('Ошибки / Errors')} {len(r['errors'])} · {pair('Предупреждения / Warnings')} {len(r['warnings'])}</p>
{silk_section(r.get('silk'))}
<p>{esc(p.get('source',''))}</p><ul>{lines(r.get('assumptions',[]))}</ul>
<details open><summary>{pair('Нет нормы / Missing limits')}</summary>{', '.join(pair(LABELS[k]) for k in r.get('missing',[]))}</details>
<details><summary>{pair('Профиль и измерения / Profile and measurements')}</summary>
<pre>{esc(json.dumps([p,r.get('measurements'),r.get('stack_um')],ensure_ascii=False,indent=2))}</pre></details>
<ul>{lines(f'{k} × {v}' for k,v in r['counts'].items())}</ul>
<input type="search" {attribute('Поиск','Search')} placeholder="Поиск" id="q">
<select id="level"><option value="" {attribute('Все','All')}>Все</option><option value="errors" {attribute('Ошибки','Errors')}>Ошибки</option>
<option value="warnings" {attribute('Предупреждения','Warnings')}>Предупреждения</option></select> <span id="count"></span>
<table><thead><tr><th>{pair('Источник / Source')}<th>{pair('Уровень / Level')}<th>{pair('Правило / Rule')}<th>{pair('Слой / Layer')}<th>XY mm<th>{pair('Подробности / Details')}</tr></thead>
<tbody>{''.join(rows)}</tbody></table>
<script>
const q=document.querySelector('#q'), level=document.querySelector('#level');
function filterRows() {{
 let count=0;
 for(const row of document.querySelectorAll('tbody tr')) {{
   row.hidden=(level.value && row.className!==level.value) ||
     !row.textContent.toLowerCase().includes(q.value.toLowerCase());
   if (!row.hidden) count++;
 }}
 document.querySelector('#count').textContent=count;
}}
q.oninput=level.onchange=filterRows;
document.addEventListener('pcb-language',filterRows);
filterRows();
</script>"""
    (root/'dfm.html').write_text(localized_page(page),encoding="utf-8")
    (root/'report.json').write_text(json.dumps(r,ensure_ascii=False,indent=2)+'\n')
