"""Offline routing-driven placement comparison. No network or project assets."""
from html import escape
import math


def curve(lines, width):
    return ' '.join(f'{10+520*i/width:.2f},{147-137*math.log10(1+y)/6:.2f}'
                    for i,y in enumerate(lines))


def chart(a,b):
    if not a and not b:
        return ''
    w=max(len(a),len(b),2)-1
    return f'''<svg viewBox="0 0 545 158" role="img" aria-label="Конфликты по проходам">
    <path d="M10 10V147H530 M10 78H530" stroke="#446074" fill="none"/>
    <polyline points="{curve(a,w)}" stroke="#ffb76b"/>
    <polyline points="{curve(b,w)}" stroke="#58e6cc"/></svg>
    <div>Конфликтные точки · логарифмическая шкала · проходы 1–{w+1}</div>'''


def row(label,m,run):
    cells=[label]
    if m:
        cells.extend([m['vias'],round(m['mm'],2),m['bends'],m['opens'],m['errors'],
                      m['warnings'],m['parity']])
    else:
        cells.extend([None]*7)
    cells.extend([run.get('passes'),run.get('conflicts'),run.get('code')])
    return '<tr>'+''.join('<td>'+('—' if c is None else escape(str(c)))+'</td>' for c in cells)+'</tr>'


def render(boards):
    page=['''<!doctype html><html lang="ru"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>PCB Assist · Сравнение расстановок</title><style>
    body{background:#09151e;color:#e6f0fa;max-width:1100px;margin:3vw auto;padding:14px;
    font:16px/1.5 system-ui}section{background:#112431;margin:22px 0;padding:20px;border-radius:16px}
    h1,h2{line-height:1.25}p,div{color:#b4ccde}strong,tr:nth-child(4){color:#58e6cc}
    tr:nth-child(3){color:#ffb76b}table{width:100%;border-collapse:collapse;white-space:nowrap}
    td,th{text-align:right;border-bottom:1px solid #365269;padding:9px;font-variant-numeric:tabular-nums}
    td:first-child,th:first-child{text-align:left}svg{max-width:680px;width:100%;display:block}
    polyline{stroke-width:2;fill:none}details{margin-top:18px}</style>
    <h1>PCB Assist · Расстановка и трассировка</h1>
    <p>Сравниваем с исходной платой и контрольной трассировкой. Контроль и кандидат используют один движок и seed.
    Прочерк означает, что измерения нет. Код 0 означает завершение поиска. Ошибки, обрывы и
    расхождения проверяет KiCad отдельно. При timeout показан последний завершённый проход.</p>''']
    for name,data in boards.items():
        move=data.get('move')
        page.append(f"<section><h2>{escape(name)}</h2><strong>{escape(data['status'])}</strong>"
                    f" · seed {data['seed']} · сохранён {escape(data['best'])}")
        if data.get('connected_copy'):
            page.append('<p>Связный вариант для проверки · '+escape(data['connected_copy'])+'</p>')
        if data.get('stages'):
            page.append('<p>Проходы и число проб · '+', '.join(str(s['budget'])+' × '+str(len(s['attempts'])) for s in data['stages'])+'</p>')
        if move:
            page.append(f"<p>{escape(move['ref'])} · X, Y в мм и угол · {move['start']} → {move['target']}</p>")
        page.append('<div style="overflow:auto"><table><tr>'+''.join('<th>'+s+'</th>' for s in
            ['Вариант','Переходные','мм','Изгибы','Обрывы','DRC','Предупр.','Схема','Проходы','Конфликты','Код'])+'</tr>')
        page.append(row('Автор',data['original'],{}))
        for label,key in [('Контроль','control'),('Кандидат','candidate')]:
            page.append(row(label,data.get(key+'_metrics'),data.get(key) or {}))
        page.append('</table></div>')
        page.append(chart(data.get('control_curve',[]),data.get('candidate_curve',[])))
        for test in data.get('trials',[]):
            page.append('<div>'+escape(str(test['ref']))+' · '+escape(str(test['target']))+
                        ' · конфликтных точек '+escape(str(test['conflicts']))+'</div>')
        page.append('</section>')
    page.append('<p>incomplete — нет результата кандидата. rescued — восстановлена связность при неудаче контроля. control_only — нет улучшения относительно исходной платы. rejected — проверка или цель не пройдена. '
                'diagnostic — требуется разбор DRC или схемы. improved — проверенное улучшение относительно контроля и оригинала.</p></html>')
    return ''.join(page)
