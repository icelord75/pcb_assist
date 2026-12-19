"""Offline circuit review. Never embed project strings as executable HTML."""
from html import escape

LABELS={
    'crystal':('Кварц','Crystal'),'buck':('Преобразователь','Converter'),
    'drive':('Генератор','Oscillator'),'series':('После резистора','Series resistor'),
    'driver':('Разные источники','Different drivers'),
    'load':('Нагрузка','Load capacitor'),'input':('Вход · кандидат','Input candidate'),
    'return':('Возврат','Return'),'bootstrap':('Бутстрэп','Bootstrap'),
    'boot_sw':('Бутстрэп · SW','Bootstrap · SW'),'switch':('Дроссель','Inductor'),
    'feedback':('Обратная связь','Feedback'),'unknown':('Путь неизвестен','Unknown route'),
    'spacing':('Расстояние','Spacing'),'detour':('Обход','Detour'),'via':('Переход','Via')}


def tr(ru,en):
    return f'<span lang="ru">{escape(ru)}</span><span lang="en">{escape(en)}</span>'


def drawing(group):
    paths=group['paths']
    if not paths:
        return ''
    points=[pt for p in paths for pt in (p['start'],p['end'],*[q[1:] for q in p['trace']])]
    points.extend(pt for hit in group['near'] for pt in hit['neighbor']+hit['focus'])
    xs,ys=zip(*points)
    width=max(xs)-min(xs)+3
    height=max(ys)-min(ys)+3
    out=[f'<svg viewBox="{min(xs)-1.5} {min(ys)-1.5} {width} {height}">']
    def line(a,b,color,extra=''):
        return f'<line x1="{a[0]}" y1="{a[1]}" x2="{b[0]}" y2="{b[1]}" stroke="{color}" {extra}/>'
    for i,p in enumerate(paths):
        out.append(f'<g data-index="{i}"><title>{escape(p["a"]+" → "+p["b"])}</title>')
        trace=p['trace']
        if trace:
            out.append(line(p['start'],trace[0][1:],'#b6c7cd'))
            out.append(line(p['end'],trace[-1][1:],'#b6c7cd'))
        for a,b in zip(trace,trace[1:]):
            if a[0]!=b[0]:
                out.append(f'<circle cx="{a[1]}" cy="{a[2]}" r=".18" fill="#ffdb70"/>')
            else:
                out.append(line(a[1:],b[1:],{'F.Cu':'#f39b64','B.Cu':'#74b8ff'}.get(a[0],'#a6d977')))
        for pt in (p['start'],p['end']):
            out.append(f'<circle cx="{pt[0]}" cy="{pt[1]}" r=".19" fill="#68e2c7"/>')
        out.append('</g>')
    for i,hit in enumerate(group['near'],len(paths)):
        out.append(f'<g data-index="{i}">'+line(*hit['focus'],'#ff5584')+
                   line(*hit['neighbor'],'#ff5584')+'</g>')
    return ''.join(out)+'</svg>'


def write(folder,data):
    html=['''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PCB Assist · Y / SW</title><style>
body{background:#091720;color:#deedf5;max-width:1320px;margin:3% auto;padding:0 3%;font:16px/1.45 system-ui}
button,a,b{color:#68e2c7}button{background:#193042;border:1px solid #49738b;border-radius:7px;padding:8px 16px;cursor:pointer}
strong{color:#ffca72}section{border-top:1px solid #35586d;margin-top:26px}
svg{background:#112331;border-radius:12px;width:100%;height:380px;stroke-width:.13;stroke-linecap:round}
article{display:grid;grid-template-columns: minmax(290px,2fr) minmax(570px,3fr);gap:20px}
table{border-collapse:collapse;width:100%;font-size:14px}td,th{text-align:left;padding:8px;border-bottom:1px solid #294052}
tbody tr{cursor:pointer}tr.active,tbody tr:hover{background:#254958}g{cursor:pointer}
small,p{color:#acc4d3}html[lang=ru] span[lang=en],html[lang=en] span[lang=ru]{display:none}
@media(max-width:940px){article{display:block;overflow:auto}}</style>
<button style="float:right" onclick="let d=document.documentElement;d.lang=d.lang==='ru'?'en':'ru'">RU / EN</button>
<b>PCB ASSIST　 /　 Y + SW</b><h1>''',escape(data['board']),'</h1>',
          tr('Кварцы и импульсные преобразователи','Crystals and switching converters'),
          '　<a href="circuits.json">JSON</a><p>',
          tr('Выберите строку для подсветки. Повторный щелчок вернёт все ветви. Неизвестный путь может проходить через заливку.',
             'Select a row to highlight a branch. Click again to restore all paths. Unknown paths may use copper pours.'),'</p>']
    if not data['groups']:
        html.append(tr('Подходящих узлов не распознано.','No supported circuits recognized.'))
    for g in data['groups']:
        html.extend(['<section><h2>',escape(g['ref']),' · ',tr(*LABELS[g['role']]),'</h2>'])
        if g['missing']:
            html.extend(['<strong>',tr('Проверить по схеме','Check schematic'),' · ',
                         ', '.join(tr(*LABELS[k]) for k in g['missing']),'</strong>'])
        if any(branch['kind']=='input' for branch in g['branches']):
            html.extend(['<p>',tr('Общая пара VIN и GND даёт список кандидатов. Проверьте назначение каждого по схеме.',
                                  'Shared VIN and GND identify candidates. Confirm their function against the schematic.'),'</p>'])
        for branch in g['branches']:
            total='?' if branch['mm'] is None else f"{branch['mm']:.3f} mm · {branch['vias']} via"
            html.extend(['<p>',escape(branch['ref']),' · ',tr(*LABELS[branch['kind']]),' · ',
                         tr('Сумма двух ветвей','Two-branch total'),'　<b>',total,'</b></p>'])
        html.extend(['<article><div>',drawing(g),'<small>',
                     tr('Сверху · схема путей, дуги показаны хордами. Маркеры без линии означают неизвестный путь.',
                        'Top view · path sketch, arcs drawn as chords. Unjoined points indicate an unknown path.'),
                     '</small><p style="color:#f39b64">F.Cu　<span style="color:#74b8ff">B.Cu</span>　<span style="color:#a6d977">Inner</span>　<span style="color:#ffdb70">Via</span></p></div>',
                     '<table><thead><tr><th>',tr('Участок','Branch'),'<th>',tr('Прямая','Direct'),
                     '<th>',tr('Медь','Copper'),'<th>Via<th>',tr('Проверить','Review'),'</thead><tbody>'])
        for p in g['paths']:
            html.extend(['<tr tabindex="0"><td>',tr(*LABELS[p['kind']]),'<br><b>',
                         escape(p['a']+' → '+p['b']),'</b><br>',escape(p['net']),
                         f"<td>{p['direct']}<td>",str(p['mm'] if p['mm'] is not None else '?'),
                         '<td>',str(p['vias'] if p['vias'] is not None else '?'),'<td><strong>',
                         ', '.join(tr(*LABELS[k]) for k in p['flags']),'</strong></tr>'])
        for hit in g['near']:
            html.extend(['<tr tabindex="0"><td>',escape(hit['net']+' / '+hit['other']),
                         '<td colspan="4"><strong>',tr('Зазор','Gap'),
                         f" {hit['gap']:.3f} mm · ",escape(hit['layer']),'</strong></tr>'])
        html.append('</tbody></table></article></section>')
    html.extend(['<p>',tr('Пороги подсказок, мм. Нагрузка кварца, вход и бутстрэп — 3, дроссель и обратная связь — 5, генератор — 6. Обход длиннее прямой более чем на 60 % и более чем на 1 мм. Соседство на одном слое — зазор менее 0,5 мм.',
                          'Review thresholds in mm. Load caps, input and bootstrap — 3, inductor and feedback — 5, oscillator — 6. Detours exceed straight distance by both 60% and 1 mm. Same-layer proximity uses a gap below 0.5 mm.'),'</p>'])
    html.extend(['<p>',tr('Длины в мм. Внимания требуют обходы, смена слоя и близость переключаемых цепей. Это геометрические подсказки. Длина по заливкам, фактический ток и ЭМС не определялись.',
                          'Lengths in mm. Review detours, layer changes and nearby switching nets. These are geometric hints. Pour paths, actual current and EMC were not evaluated.'),'</p>'])
    if data['skipped']:
        html.extend([tr('Пропущено','Skipped'),' · ',escape(', '.join(data['skipped']))])
    html.append('''<script>
if(location.hash==='#en')document.documentElement.lang='en';
for(const s of document.querySelectorAll('section')){
 const rows=[...s.querySelectorAll('tbody tr')], paths=[...s.querySelectorAll('g')];
 function pick(i){
   const clear=rows[i].classList.contains('active');
   rows.forEach((r,j)=>r.classList.toggle('active',!clear&&j===i));
   paths.forEach((p,j)=>p.style.opacity=clear||j===i?1:0.12);
 }
 rows.forEach((r,i)=>{r.onclick=()=>pick(i);r.onkeydown=e=>{if(e.key==='Enter')pick(i)}});
 paths.forEach((p,i)=>p.onclick=()=>pick(i));
}
</script></html>''')
    (folder/'index.html').write_text(''.join(html))
