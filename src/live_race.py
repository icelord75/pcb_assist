"""Presentation only. Race rows, board snapshots and solver scores stay immutable."""
from collections import Counter
import json
import math
import time

from PyQt6.QtCore import Qt, QRectF, QPointF, QTimer, QLineF
from PyQt6.QtGui import QColor, QPen, QPainter, QPixmap, QPolygonF


def heat_frame(text,origin,layers=None):
    layers=layers or ('F.Cu','In2.Cu','B.Cu')
    head,*lines=text.splitlines()
    step,total=map(int,head.split())
    cells=[]
    for line in lines:
        x,y,z,count=map(int,line.split())
        if not 0<=z<=len(layers) or count<=0:
            raise ValueError('Invalid heat cell')
        cells.append((origin[0]+x,origin[1]+y,(*layers,'via')[z],count))
    if step<1 or sum(c[3] for c in cells)!=total:
        raise ValueError('Incomplete heat frame')
    return dict(step=step,total=total,cells=cells)


def visible_cells(frame,layer):
    counts=Counter()
    for x,y,z,n in frame['cells']:
        if layer in ('*',z) or z=='via':
            counts[x,y]+=n
    return counts


def paint_heat(p,frame,layer):
    counts=visible_cells(frame,layer)
    peak=math.log1p(max(counts.values(),default=1))
    for (x,y),count in counts.items():
        ratio=math.log1p(count)/peak
        p.fillRect(QRectF(x,y,1,1),QColor(255,round(199-166*ratio),46,round(70+130*ratio)))
    return sum(counts.values())


def ranking(rows,winner,goal="balanced"):
    def key(r):
        state=r['state']
        group=0 if r['seed']==winner else {'ok':1,'optimizing':2,'audit':2,'detour':2,
              'routing':3,'queued':4,'paused':5,'review':6}.get(state,7)
        if state=='ok':
            metric='score' if goal=='balanced' else goal
            return group,r.get('gaps',0),r.get(metric,math.inf),r.get('score',math.inf),r.get('warnings',0)
        return group,r.get('conflicts',math.inf),-r.get('step',0)
    return sorted(rows,key=key)


def frame_for(rows,preferred):
    active=[r['seed'] for r in rows if r['state']=='routing']
    return preferred if preferred in active else next(iter(active),None)


def interpolate(src,old,dst,new,t):
    u=t*t*(3-2*t)
    return (src[0]+(dst[0]-src[0])*u,src[1]+(dst[1]-src[1])*u,
            old+math.remainder(new-old,360)*u)


class Motion:
    """Only transform the painter. The actual pad polygons always stay at target."""
    def __init__(self,canvas):
        self.canvas=canvas
        self.moves={}
        self.timer=QTimer(canvas)
        self.timer.setInterval(32)
        self.timer.timeout.connect(self.tick)

    def add(self,ref,old,new):
        if old['xy']==new['xy'] and old['angle']==new['angle']:
            return
        now=time.monotonic()
        # Stagger bursts without delaying routing or queuing obsolete poses.
        start=now+min(.38,len(self.moves)*.065)
        self.moves[ref]=(old['xy'],old['angle'],new['xy'],new['angle'],start)
        self.timer.start()

    def tick(self):
        now=time.monotonic()
        self.moves={r:m for r,m in self.moves.items() if now<m[4]+.44}
        if not self.moves:
            self.timer.stop()
        self.canvas.update()

    def clear(self):
        self.moves.clear()
        self.timer.stop()
        self.canvas.update()

    def transform(self,p,ref,scale,visible):
        a,old,b,new,start=self.moves[ref]
        x,y,angle=interpolate(a,old,b,new,max(0,min(1,(time.monotonic()-start)/.44)))
        if visible:
            p.setPen(QPen(QColor('#71efd6'),1.6/scale,Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawLine(QPointF(x,y),QPointF(*b))
            p.drawEllipse(QPointF(*b),6/scale,6/scale)
        p.translate(x,y)
        p.rotate(new-angle)
        p.translate(-b[0],-b[1])
        return x,y,new-angle


def thumbnail(board,data,heat):
    pix=QPixmap(188,108)
    pix.fill(QColor('#08131c'))
    p=QPainter(pix)
    try:
        x,y,w,h=board['bounds']
        scale=min(178/max(w,.01),98/max(h,.01))
        p.translate(94,54)
        p.scale(scale,scale)
        p.translate(-x-w/2,-y-h/2)
        p.setPen(QPen(QColor('#74acaa'),1/scale))
        for contour in board['contours']:
            p.drawPolygon(QPolygonF([QPointF(*v) for v in contour]))
        groups={}
        for _,layer,a,b,c,d,_ in data['traces']:
            groups.setdefault(layer,[]).append(QLineF(a,b,c,d))
        for layer,lines in groups.items():
            color={'F.Cu':'#db965b','B.Cu':'#548ed3'}.get(layer,'#a5bf64')
            p.setPen(QPen(QColor(color),.75/scale))
            p.drawLines(lines)
        if heat:
            paint_heat(p,heat,'*')
    finally:
        p.end()
    return pix


class Previews:
    def __init__(self):
        self.cache={}
        self.last=0
        self.cursor=0

    def poll(self,w,parse,force=False):
        now=time.monotonic()
        if not force and now-self.last<.55:
            return
        self.last=now
        rows=w.standings['rows']
        pending=[r for r in rows if r['state']!='queued' and
                 self.cache.get(r['seed'],(None,))[0] not in ('ok','review','failed','stopped')]
        if not pending:
            return
        # Bound synchronous reads even for a long seed list.
        self.cursor%=len(pending)
        batch=(pending[self.cursor:]+pending[:self.cursor])[:3]
        self.cursor=(self.cursor+len(batch))%len(pending)
        for r in batch:
            seed=r['seed']
            folder=w.root/'trials'/str(seed)
            final=r.get('folder') and r['state'] in ('ok','review')
            path=w.root/r['folder']/'metrics.json' if final else folder/'live.paths'
            try:
                stamp=path.stat().st_mtime_ns
                old=self.cache.get(seed)
                if old and old[:2]==(r['state'],stamp):
                    continue
                heat=None
                if final:
                    data=json.loads(path.read_text())['active']
                else:
                    cfg=folder/'route'/('grid2.json' if w.layers==2 else 'grid.json')
                    origin=json.loads(cfg.read_text())['origin']
                    data=parse(path.read_text(),origin)
                    cells=folder/'live.paths.heat'
                    if cells.exists():
                        heat=heat_frame(cells.read_text(),origin)
                if not final:
                    for key in ('traces','vias','length'):
                        data[key]=w.initial_copper[key]+data[key]
                pix=thumbnail(w.active,data,heat)
                self.cache[seed]=(r['state'],stamp,pix,len(data['vias']),data['length'])
            except (OSError,ValueError,IndexError,KeyError):
                continue
