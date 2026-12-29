"""Short UI and CLI strings for through-hole placement. No Qt or pcbnew imports."""
from ui_language import LANGUAGES

TEXT = {
    'mode': ('Режим расстановки','Placement mode','Platzierungsmodus','布局模式'),
    'rules': ('Сетка для соревнования','Grid rules for race','Rasterregeln für Vergleich','比较所用布线规则'),
    'best': ('Рекомендация','Recommendation','Empfehlung','推荐'),
    'race': ('Соревнование расстановок','Placement race','Platzierungsvergleich','布局比较'),
    'title': ('Профиль расстановки деталей за контуром','Placement profile for parked parts',
              'Platzierungsprofil für ausgelagerte Bauteile','为板框外的元件生成布局配置'),
    'board': ('Плата KiCad','KiCad board','KiCad-Platine','KiCad 电路板'),
    'output': ('Новый файл JSON','New JSON file','Neue JSON-Datei','新建 JSON 文件'),
    'step': ('Шаг сетки, мм','Grid pitch in mm','Raster in mm','网格间距（毫米）'),
    'gap': ('Зазор, мм','Spacing in mm','Abstand in mm','间隙（毫米）'),
    'tht': ('Включить выводные детали без смены стороны','Include through-hole parts on their original side',
            'THT-Bauteile auf ihrer ursprünglichen Seite einbeziehen','包含通孔元件，保留原安装面'),
    'ink': ('Место для надписей не зарезервировано. Проверьте шелкографию.',
            'Board text areas were not reserved. Check silkscreen.',
            'Textflächen nicht reserviert. Bestückungsdruck prüfen.','未为板上文字预留空间。请检查丝印。'),
    'preview': ('Предпросмотр SMD + THT…','Preview SMD + THT…','SMD + THT Vorschau…','预览 SMD + THT…'),
    'failed': ('Расстановка невозможна','Placement unavailable','Platzierung nicht möglich','无法放置元件'),
    'manual': ('Сначала разместите вручную','Place manually first','Zuerst manuell platzieren','请先手动放置'),
    'space': ('Нет места для','No free area for','Kein Platz für','空间不足'),
    'anchor': ('Нет привязки к установленным деталям','No placed net anchor for',
               'Keine Verbindung zu platzierten Bauteilen','没有与已放置元件相连的网络'),
    'bare': ('Нужна неразведённая плата без областей правил','Requires an unrouted board without rule areas',
             'Unverdrahtete Platine ohne Regelbereiche erforderlich','需要没有规则区域且未布线的电路板'),
}


def tr(lang,key):
    return TEXT[key][LANGUAGES.index(lang)]


def diagnostic(lang,message):
    for prefix,key in [('No free area for ','space'),('No placed net anchor for ','anchor'),
                       ('Locked outside board: ','manual'),('Position ports and switches first: ','manual'),
                       ('Place through-hole and mechanical parts first: ','manual'),
                       ('Repeated references, place these parts by hand: ','manual')]:
        if message.startswith(prefix):
            return tr(lang,key)+' · '+message[len(prefix):]
    if message.startswith('Requires an unrouted project'):
        return tr(lang,'bare')
    if message.endswith(('place ports, switches and mechanics manually','mixed, mechanical or unnumbered pads')):
        return tr(lang,'manual')+' · '+message.split(':',1)[0]+' · '+message.split(': ',1)[-1]
    return tr(lang,'failed')+' · '+message
