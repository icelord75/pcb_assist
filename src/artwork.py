"""Vector board illustrations from the selected desktop snapshot."""
from datetime import datetime
import math
from pathlib import Path

LAYERS={'In3.Cu':'#ee87ba','In4.Cu':'#67dfd1','In5.Cu':'#e5cc62','In6.Cu':'#d69e85','B.Cu':'#6dacf9','In2.Cu':'#b3d978','In1.Cu':'#c39aef','F.Cu':'#f2a462'}


def color(c,hexcode):
    c.set_source_rgb(*(int(hexcode[i:i+2],16)/255 for i in (1,3,5)))


def polygon(c,rings):
    for ring in rings:
        if ring:
            c.move_to(*ring[0])
            for point in ring[1:]:
                c.line_to(*point)
            c.close_path()


def bounds(data):
    points=[p for r in data['contours'] for p in r]
    if points:
        xs,ys=zip(*points)
        return min(xs),min(ys),max(xs)-min(xs),max(ys)-min(ys)
    return data['bounds']


def line(c,a,b,x,y,width):
    c.set_line_width(width)
    c.move_to(a,b)
    c.line_to(x,y)
    c.stroke()


def board(c,data,layer,rect,paper):
    import cairo
    x,y,w,h=rect
    left,top,bw,bh=bounds(data)
    scale=min(w/bw,h/bh)
    c.save()
    c.translate(x+w/2,y+h/2)
    c.scale(-scale if layer=='B.Cu' else scale,scale)
    c.translate(-left-bw/2,-top-bh/2)
    c.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    if data['contours']:
        polygon(c,data['contours'])
        color(c,'#123d3a')
        c.fill_preserve()
        color(c,'#56b79e')
        c.set_line_width(min(bw,bh)*.002)
        c.stroke()
    else:
        color(c,'#168e82')
        for a,b in data.get('edges',{}).get('lines',[]):
            line(c,*a,*b,.12)
    for side,tone in LAYERS.items():
        if layer not in ('*',side):
            continue
        color(c,tone)
        for net,z,a,b,u,v,width in data['traces']:
            if z==side:
                line(c,a,b,u,v,width)
    holes=[]
    for ref,part in data['parts'].items():
        shapes=data['pad_shapes'][ref]
        for pad,shape in zip(part['pads'],shapes,strict=True):
            num,net,a,b,dx,dy,angle,hole=pad
            if hole:
                holes.append((a,b,angle,*shape['drill']))
            layers=shape['layers']
            z=next((s for s in reversed(LAYERS) if s in layers),None) if layer=='*' else layer
            if z in layers:
                color(c,'#ffe08f' if num=='1' else '#99b9dc' if z=='B.Cu' else '#b5d5c9')
                polygon(c,layers[z])
                c.fill()
    spans=data.get('via_layers',[])
    color(c,'#ffda84')
    for i,(_,a,b) in enumerate(data['vias']):
        if layer!='*' and i<len(spans) and layer not in spans[i]:
            continue
        diameter,drill=data['via_sizes'][i]
        c.arc(a,b,diameter/2,0,2*math.pi)
        c.fill()
        holes.append((a,b,0,drill,drill))
    color(c,paper)
    for a,b,angle,dx,dy in holes:
        c.save()
        c.translate(a,b)
        c.rotate(-math.radians(angle))
        r=min(dx,dy)/2
        line(c,r-dx/2,r-dy/2,dx/2-r,dy/2-r,2*r)
        c.restore()
    c.restore()


def poster(c,data,layer,title,w,h,light,ru):
    import cairo
    paper,ink,accent=('#f5f6f1','#142c38','#087466') if light else ('#0a1721','#eff7f7','#76e5c4')
    color(c,paper)
    c.paint()
    m=min(w,h)*.058
    c.select_font_face('DejaVu Sans',cairo.FONT_SLANT_NORMAL,cairo.FONT_WEIGHT_BOLD)
    def text(x,y,label,size,tone,limit):
        c.set_font_size(size)
        span=c.text_extents(label).x_advance
        if span>limit:
            c.set_font_size(size*limit/span)
        color(c,tone)
        c.move_to(x,y)
        c.show_text(label)
    text(m,m,'PCB ASSIST   /   '+('ПЕЧАТНАЯ ПЛАТА' if ru else 'BOARD ARTWORK'),m*.32,accent,w-2*m)
    text(m,2.23*m,title,m*.93,ink,w-2*m)
    color(c,accent)
    for yy in (2.7*m,h-2.45*m):
        line(c,m,yy,w-m,yy,1)
    board(c,data,layer,(m,3.4*m,w-2*m,h-6.55*m),paper)
    _,_,bw,bh=bounds(data)
    view=layer
    if layer=='*':
        view='Все слои' if ru else 'All layers'
    elif layer=='B.Cu':
        view+='  /  '+('зеркально' if ru else 'mirrored')
    units,count,via=('мм','Детали','Переходные') if ru else ('mm','Parts','Vias')
    labels=[(view,f'{bw:.2f} × {bh:.2f} {units}'),(count,str(len(data['parts']))),(via,str(len(data['vias'])))]
    for i,(name,value) in enumerate(labels):
        x=m+(w-2*m)*(0,.49,.75)[i]
        limit=(w-2*m)*(.47 if not i else .24)
        text(x,h-1.72*m,name,.32*m,accent,limit)
        text(x,h-.89*m,value,.54*m,ink,limit)


def export(data,layer,title,folder,formats=('png','svg','pdf'),size=2400,page='A4',light=False,ru=False):
    import cairo
    if not formats or set(formats)-{'png','svg','pdf'} or not 512<=size<=6000 or page not in ('A4','A3'):
        raise ValueError('Invalid export settings')
    if layer not in ('*',*LAYERS) or (not data['contours'] and not data.get('edges',{}).get('lines')):
        raise ValueError('Missing layer or outline')
    _,_,bw,bh=bounds(data)
    if not all(math.isfinite(i) and i>0 for i in (bw,bh)):
        raise ValueError('Invalid dimensions')
    folder=Path(folder)/datetime.now().strftime('artwork-%Y%m%d-%H%M%S-%f')
    folder.mkdir(parents=True)
    pad=size*.035
    ratio=(size-2*pad)/max(bw,bh)
    w,h=round(ratio*bw+2*pad),round(ratio*bh+2*pad)
    paper='#f5f6f1' if light else '#0a1721'
    for fmt in formats:
        path=str(folder/('poster.pdf' if fmt=='pdf' else 'board.'+fmt))
        if fmt=='pdf':
            pw,ph=(210,297) if page=='A4' else (297,420)
            if bw>bh:
                pw,ph=ph,pw
            pw,ph=pw*72/25.4,ph*72/25.4
            surface=cairo.PDFSurface(path,pw,ph)
        elif fmt=='svg':
            surface=cairo.SVGSurface(path,w,h)
            surface.set_document_unit(cairo.SVG_UNIT_PX)
        else:
            surface=cairo.ImageSurface(cairo.FORMAT_RGB24,w,h)
        try:
            c=cairo.Context(surface)
            if fmt=='pdf':
                poster(c,data,layer,title,pw,ph,light,ru)
                c.show_page()
            else:
                color(c,paper)
                c.paint()
                board(c,data,layer,(pad,pad,w-2*pad,h-2*pad),paper)
                if fmt=='png':
                    surface.write_to_png(path)
        finally:
            surface.finish()
    return folder


def dialog(owner):
    from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QLabel,QCheckBox,QPushButton,
        QComboBox,QLineEdit,QFormLayout,QApplication,QHBoxLayout,QMessageBox)
    t=owner.t
    dlg=QDialog(owner)
    dlg.setWindowTitle(t('Иллюстрация платы','Board artwork'))
    layout=QVBoxLayout(dlg)
    layout.addWidget(QLabel(t('Вся плата без заливок зон и служебных отметок.',
                              'Full board without zone fills or review markers.')))
    form=QFormLayout()
    layout.addLayout(form)
    title=QLineEdit(owner.src.stem)
    form.addRow(t('Название постера','Poster title'),title)
    layer=QComboBox()
    for i in range(owner.side.count()):
        layer.addItem(owner.side.itemText(i),owner.side.itemData(i))
    layer.setCurrentIndex(owner.side.currentIndex())
    form.addRow(t('Слой','Layer'),layer)
    size=QComboBox()
    size.addItems(['1200','2400','4000','6000'])
    size.setCurrentIndex(1)
    form.addRow(t('Длинная сторона, px','Long edge, px'),size)
    page=QComboBox()
    page.addItems(['A4','A3'])
    form.addRow(t('Лист PDF','PDF page'),page)
    paper=QCheckBox(t('Светлый фон','Light background'))
    paper.setChecked(bool(QApplication.instance().property('light')))
    layout.addWidget(paper)
    row=QHBoxLayout()
    layout.addLayout(row)
    options={}
    for key in ('png','svg','pdf'):
        item=QCheckBox(key.upper())
        item.setChecked(True)
        row.addWidget(item)
        options[key]=item
    info=QLabel(str(owner.output))
    info.setWordWrap(True)
    layout.addWidget(info)
    save=QPushButton(t('Экспортировать','Export'))
    save.setObjectName('primary')
    layout.addWidget(save)
    def create():
        selected=[key for key,box in options.items() if box.isChecked()]
        if not selected:
            info.setText(t('Выберите формат','Choose a format'))
            return
        try:
            folder=export(owner.canvas.data,layer.currentData(),title.text().strip() or owner.src.stem,
                          owner.output,selected,int(size.currentText()),page.currentText(),
                          paper.isChecked(),owner.lang=='RU')
        except Exception as exc:
            QMessageBox.warning(dlg,'PCB Assist',str(exc))
            return
        owner.log.appendPlainText(str(folder))
        dlg.accept()
        owner.open_path(folder)
    save.clicked.connect(create)
    dlg.exec()
    dlg.deleteLater()
