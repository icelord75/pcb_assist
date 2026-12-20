"""Standalone geometry report of copper in shared contact openings."""
from html import escape
from html_ui import page, tr
from pathlib import Path
import argparse
import json
import pcbnew as k
from contacts import windows,rectangle,copper,inspect


def render(board,rect,cfg):
    l,x,y,r,d=rect
    w=(r-x)/1e6
    h=(d-y)/1e6
    clip=rectangle(x,y,r,d)
    out=[f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg">']
    pads=[p for p in board.GetPads() if p.GetParentFootprint().GetReference() in cfg['contact_refs']]
    for t in [*board.Zones(),*board.GetTracks(),*pads]:
        if not t.IsOnLayer(l):
            continue
        if isinstance(t,k.ZONE):
            if t.GetIsRuleArea():
                continue
            a=k.SHAPE_POLY_SET(t.GetFilledPolysList(l))
            color='#ef7465'
        else:
            a=copper(t,l)
            color=('#ffac57' if isinstance(t,k.PCB_VIA) else
                   '#f2da9a' if isinstance(t,k.PAD) else '#4dd9d2')
        a.BooleanIntersection(clip)
        for i in range(a.OutlineCount()):
            path=''
            for c in [a.COutline(i)]+[a.CHole(i,j) for j in range(a.HoleCount(i))]:
                pts=[c.CPoint(j) for j in range(c.PointCount())]
                path+='M'+' '.join('%.5f,%.5f'%((p.x-x)/1e6,(p.y-y)/1e6) for p in pts)+'Z'
            out.append(f'<path d="{path}" fill-rule="evenodd" fill="{color}"><title>{escape(t.GetNetname())} · {t.GetClass()}</title></path>')
        if isinstance(t,k.PAD) and a.Area():
            pos=t.GetPosition()
            label=t.GetNumber()
            out.append(f'<text transform="translate({(pos.x-x)/1e6+.05} {h/2}) rotate(-90)" text-anchor="middle" font-size=".155" fill="#132336">{escape(label)}</text>')
    return ''.join(out)+'</svg>'


def run():
    p=argparse.ArgumentParser(description=__doc__)
    for arg in ['before','after','config','output']:
        p.add_argument(arg,type=Path)
    args=p.parse_args()
    cfg=json.loads(args.config.read_text())
    boards=[k.LoadBoard(str(f.resolve())) for f in [args.before,args.after]]
    masks=[windows(b,cfg['contact_refs']) for b in boards]
    if masks[0]!=masks[1]:
        raise ValueError('Mask windows changed')
    stats=[]
    for board in boards:
        k.ZONE_FILLER(board).Fill(board.Zones())
        stats.append({s['window']:s for s in inspect(board,cfg)})
    html=['''<!DOCTYPE html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>PCB Assist · Contacts</title>
<style>body{background:#0a141d;color:#e6edf5;font:16px system-ui;margin:4% auto;width:min(94%,1200px)}h2{margin-top:2em;color:#78e5cc}svg{display:block;width:100%;background:#17313b;border:1px solid #506678;margin:.6em 0 1.5em}small{color:#aac2cf}b{margin-right:1em}p>span{margin-right:2em}p{line-height:1.6}</style>
<h1>'''+tr('Медь в контактных окнах','Copper in contact windows')+'''</h1><p><span style="color:#f2da9a">■ '''+tr('Площадки','Pads')+'''</span><span style="color:#4dd9d2">■ '''+tr('Дорожки','Tracks')+'''</span><span style="color:#ffac57">■ '''+tr('Переходы','Vias')+'''</span><span style="color:#ef7465">■ '''+tr('Заливка','Pour')+'''</span></p>
<small>'''+tr('Наведите курсор на медь, чтобы увидеть цепь. Для каждого окна показан только слой контактов. Сверловка переходов не вычитается.','Hover over copper to see the net. Only the contact layer is shown. Via drills are not subtracted.')+'''</small>''']
    for key,rect in masks[0].items():
        l,x,y,r,d=rect
        html.append(f'<h2>{boards[0].GetLayerName(l)} · {stats[0][key]["pads"]} {tr("площадок","pads")} · {(r-x)/1e6:.4f} × {(d-y)/1e6:.4f} mm</h2>')
        for i,label in enumerate((tr('До','Before'),tr('После','After'))):
            s=stats[i][key]
            html.append(f'<b>{label}</b> {tr("Переходов","Vias")} {len(s["vias"])} · {tr("сегментов вне разрешённых выходов","segments outside allowed exits")} {len(s["foreign_tracks"])} · {tr("заливка","pour")} {s["fill_mm2"]:.5f} mm²')
            html.append(render(boards[i],rect,cfg))
    with args.output.open('x') as f:
        f.write(page(''.join(html)))


if __name__=='__main__':
    run()
