"""Per-layer current density maps and a self-contained bilingual report."""
import base64
from html import escape
import math
import numpy as np
from PyQt6.QtCore import QPointF,QRectF
from PyQt6.QtGui import QColor,QImage,QPainter,QPen

COLORS=['#28485e','#2777bd','#23ceb6','#f5cd5c','#ff5946']


def scale(j,peak):
    return np.clip(np.log10(np.maximum(j/max(peak,1e-15),.0001))+4,0,4)


def maps(folder,data,rings,pictures):
    pts=[p for group in rings for ring in group for p in ring]
    xs,ys=zip(*pts)
    x,y=min(xs)-1,min(ys)-1
    w,h=max(xs)-x+1,max(ys)-y+1
    zoom=1600/max(w,h)
    colors=np.array([QColor(s).getRgb()[:3] for s in COLORS])
    data['maps']=[]
    layers=list(data['copper_mm'])
    for layer in layers:
        def visible(e):
            return layers.index(e['layer'])<=layers.index(layer)<=layers.index(e['to'])
        edges=[e for e in data['edges'] if visible(e)]
        if not edges and layer not in pictures:
            continue
        peak=max([0.]+[e['density'] for e in edges])
        img=QImage(math.ceil(w*zoom),math.ceil(h*zoom),QImage.Format.Format_RGB32)
        img.fill(QColor('#091720'))
        painter=QPainter(img)
        try:
            painter.scale(zoom,zoom)
            painter.translate(-x,-y)
            if layer in pictures:
                m,mask,j=pictures[layer]
                peak=max(peak,m['peak_density'])
                bins=scale(j,peak)
                rgba=np.empty((*j.shape,4),np.uint8)
                for i in range(3):
                    rgba[:,:,i]=np.interp(bins,np.arange(5),colors[:,i])
                rgba[:,:,3]=mask*255
                overlay=QImage(rgba.data,m['width'],m['height'],rgba.strides[0],QImage.Format.Format_RGBA8888)
                painter.drawImage(QRectF(*m['origin'],m['step']*m['width'],m['step']*m['height']),overlay)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor('#7897aa'),1.6/zoom))
            for group in rings:
                for ring in group:
                    for a,b in zip(ring,ring[1:]+ring[:1]):
                        painter.drawLine(QPointF(*a),QPointF(*b))
            for e in sorted(edges,key=lambda e:e['density']):
                level=scale(e['density'],peak)
                rgb=[int(np.interp(level,np.arange(5),colors[:,i])) for i in range(3)]
                if e['kind']=='via':
                    painter.setPen(QPen(QColor(*rgb),max(.09,2/zoom)))
                    radius=max(e['width']/2,2/zoom)
                    painter.drawEllipse(QPointF(*e['start']),radius,radius)
                else:
                    painter.setPen(QPen(QColor(*rgb),max(e['width'],1.5/zoom)))
                    painter.drawLine(QPointF(*e['start']),QPointF(*e['end']))
        finally:
            painter.end()
        name=f'layer-{len(data["maps"])}.png'
        if not img.save(str(folder/name)):
            raise OSError(name)
        data['maps'].append(dict(layer=layer,file=name,peak=peak,origin=[x,y],px_per_mm=zoom))


def write(folder,data,rings,pictures):
    maps(folder,data,rings,pictures)
    opt=data['options']
    def t(ru,en):
        return f'<span lang="ru">{ru}</span><span lang="en">{en}</span>'
    html=['''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PCB Assist · DC</title><style>body{background:#091720;color:#dcebf6;font:16px/1.5 system-ui;max-width:1180px;margin:3% auto;padding:0 3%}
b,a{color:#67e3c8}strong{color:#ffca72}section{display:grid;grid-template-columns:42% 1fr;gap:22px}img{width:100%;max-height:66vh;object-fit:contain}table{width:100%;border-collapse:collapse;font-size:14px}td,th{border-bottom:1px solid #315069;text-align:left;padding:7px}button{padding:8px 15px;margin:4px;background:#234158;color:white;border:0;border-radius:7px;cursor:pointer}button.active{background:#67e3c8;color:#091720}
html[lang=ru] span[lang=en],html[lang=en] span[lang=ru]{display:none}div{overflow:auto}article{max-height:380px;overflow:auto}
@media(max-width:840px){section{display:block}}</style><button style="float:right" onclick="let d=document.documentElement;d.lang=d.lang==='ru'?'en':'ru'">RU / EN</button>
<b>PCB ASSIST　/　DC</b><h1>''',escape(data['board']+' · '+opt['net']),'</h1><section><div>']
    for i,m in enumerate(data['maps']):
        html.append(f'<button class="tab {"active" if not i else ""}" onclick="selectLayer({i})">{escape(m["layer"])}</button>')
    for i,m in enumerate(data['maps']):
        payload=base64.b64encode((folder/m['file']).read_bytes()).decode('ascii')
        html.append(f'<div class="map" {"" if not i else "hidden"}><img alt="DC" src="data:image/png;base64,{payload}">')
        html.append('<p style="height:12px;background:linear-gradient(to right,'+','.join(COLORS)+')"></p>')
        html.append(t('Плотность тока · шкала слоя','Current density · layer scale')+
                    f'　≤ {m["peak"]*.0001:.3g} … {m["peak"]:.4g} A/mm²</div>')
    html+=['</div><div><h2>',escape(opt['source']),f"　{opt['volts']:g} V　{data['amps']:.5g} A</h2>",
           t('Возврат к опорной точке','Return to reference') if opt.get('return_path') else t('От источника к нагрузкам','Source to loads'),
           ' · ',t('Потери','Loss'),f" <b>{data['loss_mw']:.5g} mW</b>",
           '<table><tr><th>',t('Вывод','Pin'),'<th>A<th>Δ mV<th>V<th>',t('Сетка','Mesh change')]
    for load in data['loads']:
        delta=load.get('change_pct')
        html.append(f"""<tr><td>{escape(load['ref'])}<td>{load['amps']:.5g}<td>{load['mv']:.5g}<td>{load['volts']:.6g}<td>"""+
                    (f'{delta:.2f}%' if delta is not None else '—'))
    html.append('</table>')
    if data['planes']:
        html+=['<p>',t('Шаг заливки','Sheet pitch'),f" {opt['step_mm']} mm"]
        if 'coarse' in data:
            html+=[t(' · изменение ΔV относительно результата на мелкой сетке при сравнении с ',
                     ' · ΔV change relative to fine solution compared with '),str(data['coarse']['step']),' mm']
        html.append('</p>')
    if data.get('coarse_error') or any(p.get('change_pct',0)>5 for p in data['loads']):
        html+=['<strong>',t('Проверьте сходимость на более мелкой сетке','Check convergence with a finer mesh'),'</strong>']
    html+=['<p>',t('Стек KiCad','KiCad stack') if data['stack']['explicit'] else
           t('<strong>Шаблон стека</strong>','<strong>Assumed stack</strong>'),
           ' · '+', '.join(f'{escape(k)} {v*1000:g} µm' for k,v in data['copper_mm'].items()),
           '<br>',t('Стенка отверстия','Hole wall'),f" {opt['wall_um']:g} µm · {opt['temp_c']:g} °C</p>",
           t('Токи заданы пользователем. Карта показывает электрическую нагрузку. Температурное поле и потери внутри компонентов не рассчитываются. Дуги на карте показаны хордами.',
             'Currents are inputs. The map shows electrical loading. Thermal fields and component losses are excluded. Arcs are shown as chords.'),
           '<h3>',t('Участки по плотности тока','Segments by current density'),'</h3><article><table><tr><th>',
           t('Слой','Layer'),'<th>X / Y, mm<th>A<th>A/mm²<th>mV<th>mW']
    for e in sorted(data['edges'],key=lambda x:-x['density']):
        name=e['layer']+(' → '+e['to'] if e['layer']!=e['to'] else '')
        html.append(f"""<tr><td>{escape(name)}<td>{e['start'][0]:.2f} / {e['start'][1]:.2f}<td>{abs(e['amps']):.4g}<td>{e['density']:.4g}<td>{e['mv']:.4g}<td>{abs(e['amps'])*e['mv']:.4g}""")
    html.append('''</table></article><a href="dc.json">JSON</a></div></section>
<script>if(location.hash==='#en')document.documentElement.lang='en';
function selectLayer(i){document.querySelectorAll('.tab').forEach((t,n)=>t.classList.toggle('active',i===n));
document.querySelectorAll('.map').forEach((d,n)=>d.hidden=i!==n)}</script></html>''')
    (folder/'index.html').write_text(''.join(html))
