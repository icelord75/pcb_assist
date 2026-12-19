"""Vector assembly views in page coordinates, with an indexed parts list."""
from math import ceil, hypot
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QColor, QFont, QGuiApplication, QPageSize, QPageLayout,
                         QPainter, QPdfWriter, QPen, QPolygonF)


def draw(path,title,board,parts,t):
    from board_outline import Outline
    from outline_repair import inspect_edges,edges,_move
    app=QGuiApplication.instance() or QGuiApplication(['assembly'])
    scan=inspect_edges(board)
    if scan['status']=='ready':
        _move(edges(board),scan['fixes'])  # private in-memory board only
    try:
        rings=Outline(board).require().rings
    finally:
        if scan['status']=='ready':
            _move(edges(board),scan['fixes'],True)
    xs,ys=zip(*rings[0])
    x0,y0=min(xs),min(ys)
    w,h=max(xs)-x0,max(ys)-y0
    pdf=QPdfWriter(str(path))
    pdf.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    if w>h:
        pdf.setPageOrientation(QPageLayout.Orientation.Landscape)
    pdf.setResolution(144)
    pdf.setTitle(title+' · Assembly')
    painter=QPainter(pdf)
    if not painter.isActive():
        raise OSError(str(path))
    W,H=pdf.width(),pdf.height()
    navy='#142e43'
    teal='#006e70'
    accent='#bf4600'
    center=Qt.AlignmentFlag.AlignCenter
    left=Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter
    def text(x,y,width,height,value,size=18,color=navy,bold=False,align=left):
        font=QFont('DejaVu Sans')
        font.setPixelSize(size)
        font.setBold(bold)
        painter.setFont(font)
        painter.setPen(QColor(color))
        value=painter.fontMetrics().elidedText(value,Qt.TextElideMode.ElideRight,int(width))
        painter.drawText(QRectF(x,y,width,height),align,value)
    def page(num,label):
        if num>1 and not pdf.newPage():
            raise OSError(str(path))
        painter.fillRect(0,0,W,6,QColor(teal))
        text(0,17,W-110,40,label,30,navy,True)
        text(W-85,17,85,40,f'{num:02}',26,teal,True,center)
        text(0,58,W,30,title+f'    /    {w:.2f} × {h:.2f} mm    /    PCB Assist',18,teal)
    sides={'top':t('Верх','Top'),'bottom':t('Низ · вид снизу','Bottom · viewed from below')}
    try:
        for num,side in enumerate(sides,1):
            front=side=='top'
            items=[p for p in parts if p['side']==side]
            reverse=[dict(p,pads=[pad for pad in p['pads'] if pad[1]==side],reverse=True)
                     for p in parts if p['side']!=side and p['kind'] in ('THT','Mixed')]
            page(num,sides[side]+t('    /    монтаж ','    /    fit ')+str(len(items)))
            items+=reverse
            scale=min((W-96)/w,(H-278)/h)
            ox,oy=(W-w*scale)/2,(H-h*scale)/2
            def point(x,y):
                return QPointF(ox+scale*(x-x0 if front else w-x+x0),oy+scale*(y-y0))
            def rect(bounds):
                a,b,c,d=bounds
                return QRectF(point(a,b),point(c,d)).normalized()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            for j,ring in enumerate(rings):
                painter.setPen(QPen(QColor(navy),2))
                painter.setBrush(QColor('#f3f7f9' if not j else 'white'))
                painter.drawPolygon(QPolygonF([point(*xy) for xy in ring]))
            for i in range(6):
                text(ox+(i+.5)*scale*w/6-15,oy-31,30,25,chr(65+i),16,teal,True,center)
            for i in range(8):
                text(ox-34,oy+(i+.5)*scale*h/8-14,28,28,str(i+1),16,teal,True,center)
            for i in range(1,8):
                painter.setPen(QPen(QColor('#acc5ca'),.7,Qt.PenStyle.DashLine))
                painter.drawLine(QPointF(ox,oy+i*scale*h/8),QPointF(ox+w*scale,oy+i*scale*h/8))
                if i<6:
                    painter.drawLine(QPointF(ox+i*scale*w/6,oy),QPointF(ox+i*scale*w/6,oy+h*scale))
            markers=[]
            for p in items:
                body=rect(p['body'])
                c=body.center()
                col=min(5,max(0,int((c.x()-ox)*6/(scale*w))))
                row=min(7,max(0,int((c.y()-oy)*8/(scale*h))))
                p['cell']=chr(col+65)+str(row+1)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(teal),1.6))
                if not p.get('reverse'):
                    painter.drawRect(body)
                for pin,_,bounds in p['pads']:
                    pad=rect(bounds)
                    if pin.upper() in ('1','K','A1','+'):
                        markers.append((pad.center(),pin))
                    painter.fillRect(pad,QColor('#9abcbf'))
                    if p.get('reverse'):
                        painter.setBrush(QColor('white'))
                        painter.drawEllipse(pad.center(),2.5,2.5)
            used=[QRectF(pt.x()-6,pt.y()-6,12,12) for pt,_ in markers]
            for p in sorted(items,key=lambda p:rect(p['body']).width()):
                c=rect(p['body']).center()
                label=p['ref']+('*' if p.get('reverse') else '')
                width=max(30,len(label)*11+9)
                candidates=[]
                for i in range(-8,9):
                    for j in range(-8,9):
                        candidates.append((hypot(i*12,j*12),i,j))
                for distance,i,j in sorted(candidates):
                    box=QRectF(c.x()-width/2+i*12,c.y()-11+j*12,width,22)
                    if QRectF(0,92,W,H-189).contains(box) and not any(b.intersects(box) for b in used):
                        break
                else:
                    raise ValueError('Label density · '+label)
                used.append(box.adjusted(-1,-1,1,1))
                if distance>12:
                    painter.setPen(QPen(QColor(navy),1.2))
                    painter.drawLine(c,box.center())
                painter.fillRect(box,QColor('#ffffff'))
                text(box.x(),box.y(),width,22,label,15,navy,True,center)
            for pt,pin in markers:
                painter.setBrush(QColor(accent))
                painter.setPen(QPen(QColor('white'),1))
                painter.drawEllipse(pt,5,5)
            text(0,H-86,W,30,t('●  Площадка 1, A1, K или + по маркировке KiCad. Сверьте полярность с документацией.',
                                '●  Pad 1, A1, K or + per KiCad. Verify polarity against the datasheet.'),16,accent,True)
            note=t('* Пайка с этой стороны. Масштаб условный.','* Solder this side. Not to scale.')
            if scan['status']=='ready':
                note+=t(' Стыки контура замкнуты только на рисунке.',' Outline gaps closed for drawing only.')
            text(0,H-50,W,30,note,16)
        per=(H-168)//32
        for i in range(ceil(len(parts)/per)):
            page(3+i,t('Указатель компонентов','Component index'))
            fields=['Ref',t('Сторона','Side'),t('Зона','Grid'),t('Номинал','Value'),t('Корпус','Package')]
            x=[0,110,220,302,int(W*.57),W]
            data=[[p['ref'],sides[p['side']].split(' ·')[0],p['cell'],p['value'],p['package']]
                  for p in parts[i*per:(i+1)*per]]
            for j,line in enumerate([fields]+data):
                y=105+j*32
                painter.fillRect(0,y,W,32,QColor(teal if j==0 else '#eef5f6' if j%2 else 'white'))
                for k,value in enumerate(line):
                    text(x[k]+5,y,x[k+1]-x[k]-10,32,value,16,'white' if not j else navy,k==0)
    finally:
        painter.end()
