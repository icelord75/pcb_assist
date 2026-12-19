"""Render the actual copper around each proposed zone cutout before consent."""
import json
from pathlib import Path

import pcbnew as k
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from optimize import uid


def preview(board,cuts,folder):
    zones={uid(z):z for z in board.Zones()}
    for number,c in enumerate(cuts):
        z=zones[c['zone']]
        layer=z.GetLayer()
        image=QImage(400,400,QImage.Format.Format_RGB32)
        image.fill(QColor('#101d29'))
        g=QPainter(image)
        g.setRenderHint(QPainter.RenderHint.Antialiasing)
        g.translate(200,200)
        scale=200/max(5,2*c['r'])
        g.scale(scale,scale)
        g.translate(-c['x'],-c['y'])
        copper=QPainterPath()
        poly=z.GetFilledPolysList(layer)
        for j in range(poly.OutlineCount()):
            ring=poly.COutline(j)
            for i in range(ring.PointCount()):
                (copper.lineTo if i else copper.moveTo)(*k.ToMM(ring.CPoint(i)))
            copper.closeSubpath()
        g.fillPath(copper,QColor('#236b62'))
        for t in board.GetTracks():
            if not t.IsOnLayer(layer):
                continue
            via=t.GetClass()=='PCB_VIA'
            w=k.ToMM(t.GetWidth(layer) if via else t.GetWidth())
            g.setPen(QPen(QColor('#53e2ae' if t.GetNetname()=='GND' else '#799fc8'),w))
            g.drawLine(QPointF(*k.ToMM(t.GetStart())),QPointF(*k.ToMM(t.GetEnd())))
        g.setPen(Qt.PenStyle.NoPen)
        for pad in board.GetPads():
            if pad.IsOnLayer(layer):
                box=pad.GetBoundingBox()
                g.setBrush(QColor('#ffcf71' if uid(pad)==c['pad'] else '#a1bec0'))
                g.drawEllipse(QRectF(*(k.ToMM(x) for x in (box.GetX(),box.GetY(),box.GetWidth(),box.GetHeight()))))
        g.setBrush(QColor(255,90,80,64))
        g.setPen(QPen(QColor('#ff695c'),.065))
        g.drawRect(QRectF(c['x']-c['r'],c['y']-c['r'],2*c['r'],2*c['r']))
        g.end()
        c['image']=f'cut-{number}.png'
        if not image.save(str(folder/c['image'])):
            raise OSError('Preview export failed')
    (folder/'cuts.json').write_text(json.dumps(cuts,indent=2))
