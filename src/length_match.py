"""Length tuning on a saved board. Geometry in integer nm, reports in mm."""
from collections import defaultdict
from pathlib import Path
from html import escape
import hashlib
import json
import math
import re
import sys

import pcbnew as k
import net_classes
from area import records
from board_outline import Outline
from copper import segment_gap, audit as copper_audit
from decouple import supply
from finish import Finish, audit, clone, extra, load, save, stats
from freeze import check_connections
from optimize import Space, ends, replace, uid

MM=1_000_000


def goal(values,target):
    longest=max(values)
    if target is None:
        return longest
    if not math.isfinite(target) or target<longest:
        raise ValueError('Target below longest trace / Цель короче самой длинной трассы')
    return target


def guarded(name):
    leaf=name.upper().split('/')[-1]
    return (not leaf or leaf.startswith(('+','-')) or supply(leaf) or
            bool(re.search(r'([+-]$|_(P|N|DP|DM)$|^D[PM]$|GND|VSS|VBUS|VOUT|VBAT|^VCC|^VDD|^VLCD|^CFLY|^BUCK_|^VREG_|^VREF|^\d+V\d*$)',leaf)))


def patterns(a,b,extra,pitch):
    """Trapezoids. One local unit is 1 nm or sqrt(2) nm on diagonals."""
    x,y=b[0]-a[0],b[1]-a[1]
    size=max(abs(x),abs(y))
    if not size or (x and y and abs(x)!=abs(y)) or extra<=0:
        return
    dx,dy=x//size,y//size
    unit=math.hypot(dx,dy)
    p=math.ceil(pitch/unit)
    for count in range(1,13):
        half=extra/(2*unit*count)
        # Two 45-degree ramps at each end, with optional vertical legs.
        ramp=min(round(half/(2*math.sqrt(2)-2)),p//2)
        height=round(half+(3-2*math.sqrt(2))*ramp)
        if min(ramp,height)<50000/unit:
            break
        height=max(height,ramp)
        span=4*ramp+p
        spare=size-count*span-(count+1)*p
        if spare<0:
            continue
        for fraction in (.5,.25,.75,0,1,.125,.875,.375,.625):
            start=p+round(spare*fraction)
            for side in (1,-1):
                path=[a]
                for i in range(count):
                    s=start+i*(span+p)
                    for u,v in [(0,0),(ramp,ramp),(ramp,height),(2*ramp,height+ramp),
                                (2*ramp+p,height+ramp),(3*ramp+p,height),
                                (3*ramp+p,ramp),(span,0)]:
                        q=(a[0]+dx*(s+u)-side*dy*v,a[1]+dy*(s+u)+side*dx*v)
                        if q!=path[-1]:
                            path.append(q)
                yield count,path+[b]


def simple(tracks,pads):
    """Single connected chain with distinct terminal pads and degree-two vias."""
    if len(pads)!=2:
        return False
    links=defaultdict(list)
    via=set()
    lines=[]
    for t in tracks:
        a,b=ends(t)
        if t.GetClass()=='PCB_VIA':
            if a in via:
                return False
            via.add(a)
        elif t.GetClass()=='PCB_TRACK' and a!=b:
            for u,v in [(a,b),(b,a)]:
                links[u].append((v,t.GetLayer()))
            lines.append((a,b,t.GetLayer(),t.GetWidth()/2))
        else:
            return False
    tips=[q for q,adj in links.items() if len(adj)==1]
    if len(tips)!=2 or not via.issubset(links):
        return False
    for q,adj in links.items():
        if len(adj)>2 or ((len(set(layer for _,layer in adj))==2)!=(q in via)):
            return False
    matched=[{uid(p) for p in pads if p.IsOnLayer(links[q][0][1]) and p.HitTest(k.VECTOR2I(*q))} for q in tips]
    if any(len(m)!=1 for m in matched) or matched[0]==matched[1]:
        return False
    seen=set()
    stack=[tips[0]]
    while stack:
        q=stack.pop()
        if q not in seen:
            seen.add(q)
            stack.extend(z for z,_ in links[q])
    if len(seen)!=len(links):
        return False
    for i,(a,b,l,r) in enumerate(lines):
        for c,d,m,s in lines[:i]:
            if l==m and not {a,b}.intersection((c,d)) and segment_gap((a,b,0),(c,d,0))<=0:
                return False
    return True


def inventory(board,options):
    grid=options.get('grid') or {}
    skip=set((options.get('critical') or {}).get('copper',{}))
    skip.update((options.get('profile') or {}).get('power_widths',{}))
    for key in ('power','sensitive','pair','partial'):
        skip.update(grid.get(key,[]))
    skip.update(z.GetNetname() for z in board.Zones())
    tracks,pads=defaultdict(list),defaultdict(list)
    for p in board.GetPads():
        pads[p.GetNetname()].append(p)
    for t in board.GetTracks():
        tracks[t.GetNetname()].append(t)
    result={}
    for name,items in sorted(tracks.items()):
        if not name:
            continue
        why=''
        if any(t.IsLocked() for t in items):
            why='locked'
        elif (name in skip or guarded(name)
              or any(net_classes.member(str(t.GetNetClassName()).lower(),{'power'}) for t in items)):
            why='protected'
        elif not simple(items,pads[name]):
            why='topology'
        result[name]=dict(reason=why,mm=sum(math.dist(*ends(t)) for t in items if t.GetClass()=='PCB_TRACK')/MM,
                          vias=sum(t.GetClass()=='PCB_VIA' for t in items))
    return result


def own_clear(path,obstacles,gap,width):
    # The two end stubs lie entirely on the original segment. Check every
    # displaced segment against same-net traces, vias and pad envelopes.
    for a,b in zip(path[1:-2],path[2:-1]):
        for c,d,r in obstacles:
            if r is None:
                if any(c[0]<=q[0]<=d[0] and c[1]<=q[1]<=d[1] for q in (a,b)):
                    return False
                continue
            if segment_gap((a,b,width/2),(c,d,r))<gap-.01:
                return False
    return True


def obstacles(board,track):
    layer=track.GetLayer()
    name=track.GetNetname()
    for t in board.GetTracks():
        if t.GetNetname()!=name or uid(t)==uid(track) or not t.IsOnLayer(layer):
            continue
        w=t.GetWidth(layer) if t.GetClass()=='PCB_VIA' else t.GetWidth()
        yield (*ends(t),w/2)
    for pad in board.GetPads():
        if pad.GetNetname()==name and pad.IsOnLayer(layer):
            box=pad.GetBoundingBox()
            tl=(box.GetLeft(),box.GetTop())
            br=(box.GetRight(),box.GetBottom())
            corners=[tl,(tl[0],br[1]),br,(br[0],tl[1])]
            for a,b in zip(corners,corners[1:]+corners[:1]):
                yield a,b,0
            yield tl,br,None


def tune(board,space,outline,job,name,extra,gap):
    segments=[t for t in board.GetTracks() if t.GetNetname()==name and
              t.GetClass()=='PCB_TRACK' and uid(t) not in job.held]
    for track in sorted(segments,key=lambda t:-math.dist(*ends(t))):
        layer,width=track.GetLayer(),track.GetWidth()
        other=list(obstacles(board,track))
        for count,path in patterns(*ends(track),round(extra*MM),width+gap):
            if not own_clear(path,other,gap,width):
                continue
            if not all(space.clear(track,layer,a,b,width) for a,b in zip(path,path[1:])):
                continue
            xs,ys=zip(*path[1:-1])
            bounds=[v/MM for v in (min(xs),min(ys),max(xs),max(ys))]
            if not outline.fits(bounds,(width/2+space.edge_floor)/MM):
                continue
            info=dict(remove=uid(track),path_nm=path,layer=board.GetLayerName(layer),
                      width_mm=width/MM,turns=count)
            replace(board,space,[track],path,layer)
            return info
    raise ValueError(name+' · No space / Нет места для меандра')


def prepare(job,board,names,target,tol,gap):
    data=inventory(board,job.options)
    if not names or len(set(names))!=len(names) or (len(names)==1 and target is None):
        raise ValueError('Select a group or set a target / Выберите группу или укажите цель')
    for n in names:
        if n not in data or data[n]['reason']:
            raise ValueError('Unavailable / Недоступна · '+n)
    check_connections(board,names,job.report)
    before={n:data[n]['mm'] for n in names}
    target=goal(before.values(),target)
    if not .001<=tol<=10 or not .01<=gap<=10 or target>100000:
        raise ValueError('Invalid limits / Неверные пределы')
    cfg=job.cfg
    space=Space(board,{})
    space.floor=k.FromMM(max(v for key,v in cfg.items() if key.endswith('gap_mm')))
    space.edge_floor=k.FromMM(cfg['edge_mm'])
    space.gap=max(space.gap,space.floor,space.edge_floor)
    gap=max(k.FromMM(gap),space.floor)
    outline=Outline(board).require()
    edits={}
    for name in sorted(names,key=before.get):
        if target-before[name]>tol:
            edits[name]=tune(board,space,outline,job,name,target-before[name],gap)
    return dict(before=before,target=target,tolerance=tol,gap=gap/MM,edits=edits)


def diagrams(info):
    panels=[]
    for n,edit in info['edits'].items():
        pts=edit['path_nm']
        xs,ys=zip(*pts)
        margin=edit['width_mm']*MM*2
        bounds=(min(xs)-margin,min(ys)-margin,max(xs)-min(xs)+2*margin,max(ys)-min(ys)+2*margin)
        view=' '.join(map(str,bounds))
        points=' '.join(f'{x},{y}' for x,y in pts)
        start,end=pts[0],pts[-1]
        panels.append(f"""<figure><figcaption>{escape(n)} · {escape(edit['layer'])} · {edit['width_mm']:g} mm</figcaption>
<svg width="360" height="180" viewBox="{view}" fill="none" stroke-linecap="round" stroke-linejoin="round">
<path d="M{start[0]} {start[1]} L{end[0]} {end[1]}" stroke="#db7329" stroke-width="{margin/3}" stroke-dasharray="{margin} {margin/2}"/>
<polyline points="{points}" stroke="#007772" stroke-width="{margin/2}"/></svg></figure>""")
    return ''.join(panels)


def html(path,info,lang):
    from html_ui import page, tr as t
    title=t('Выравнивание длин','Length matching')
    rows=''
    for name,old in info['before'].items():
        new=info['after'][name]
        rows+=f'<tr><td>{escape(name)}</td><td>{old:.5f}</td><td>{new:.5f}</td><td>{new-old:+.5f}</td></tr>'
    lines=[]
    for key,label in [('errors',t('Ошибки','Errors')),('warnings',t('Предупреждения','Warnings')),
                      ('opens',t('Обрывы','Opens')),('parity',t('По схеме','Parity')),('vias',t('Переходные','Vias'))]:
        a,b=info['initial'][key],info['final'][key]
        lines.append(label+' · '+(f'{a} → {b}' if a is not None else '—'))
    legend=t('Пунктир — исходный участок, зелёная линия — новый. Вид сверху.',
             'Dashed line shows the original segment, green shows its replacement. Top view.')
    path.write_text(page(f"""<!doctype html><meta charset=utf-8><title>PCB Assist · Δ mm</title>
<style>body{{font:18px system-ui;color:#17384a;margin:5%}}table{{border-collapse:collapse}}
figure{{display:inline-block;margin:12px;padding:12px;background:#f0f8f9}}th,td{{padding:10px 22px;border-bottom:1px solid #bdc}}th{{background:#175758;color:white}}</style>
<h1>{title}</h1><p>{escape(info['board'])}</p><h2>{info['target']:.5f} ± {info['tolerance']:g} mm</h2>
<p>{t('Мин. зазор колен','Minimum meander gap')} · {info['gap']:g} mm</p>
<table><tr><th>{t('Цепь','Net')}</th><th>{t('До','Before')}</th><th>{t('После','After')}</th>
<th>Δ mm</th></tr>{rows}</table><h2>KiCad DRC</h2><p>{'<br>'.join(lines)}</p>
<p>{t('Длина осевых линий без высоты переходов. Задержка не рассчитывалась.',
      'Centerline length excludes via height. Delay was not calculated.')}</p><p>{legend if info['edits'] else ''}</p>{diagrams(info)}""",lang),encoding='utf8')


def execute(src,root,opts):
    job=Finish(src,root,opts)
    p=clone(job.current,root/'candidate')
    b=load(p)
    initial_gaps=copper_audit(b,job.rules)['gaps']
    info=prepare(job,b,opts['names'],opts.get('target'),opts['tol'],opts['gap'])
    removed={v['remove'] for v in info['edits'].values()}
    expected=records(b)
    if any(expected.get(i)!=v for i,v in job.initial.items() if i not in removed):
        raise ValueError('Unselected copper changed')
    k.SaveBoard(str(p),b)
    del b
    for refill in (True,False):
        report=audit(p,refill)
        saved=load(p)
        if records(saved)!=expected:
            raise ValueError('Copper changed on disk')
        job.guard(saved,report,set())
        gaps=copper_audit(saved,job.rules)['gaps']
        if len(gaps)!=len(initial_gaps) or any(g['mm']<min(old['mm'],g['limit'])-1e-6
                                               for g,old in zip(gaps,initial_gaps)):
            raise ValueError('Separation rule / Нарушение разнесения цепей')
        check_connections(saved,opts['names'],report)
        found=extra(report,job.report,job.masks)
        if found:
            raise ValueError('New violations / Новые нарушения · '+', '.join(sorted({r[0] for r in found})))
        data=inventory(saved,opts)
        after={n:data[n]['mm'] for n in opts['names']}
        if any(data[n]['reason'] or abs(v-info['target'])>info['tolerance'] for n,v in after.items()):
            raise ValueError('Tolerance or topology / Проверьте допуск и топологию')
        info.update(board=src.name,after=after,initial=job.before,final=stats(saved,report))
        del saved
    save(root/'lengths.json',info)
    html(root/'index.html',info,opts.get('lang','EN'))
    p.parent.rename(root/'result')
    return info


if __name__=='__main__':
    source=Path(sys.argv[1])
    options=json.loads(sys.stdin.readline())
    if len(sys.argv)==2:
        sha=hashlib.sha256(source.read_bytes()).hexdigest()
        result=dict(rows=inventory(load(source),options),sha256=sha)
    else:
        root=Path(sys.argv[2])
        try:
            result=execute(source,root,options)
        except Exception as exc:
            if root.is_dir() and not isinstance(exc,FileExistsError):
                with (root/'failure.json').open('x') as report:
                    json.dump(dict(names=options['names'],error=str(exc)),report,ensure_ascii=False,indent=2)
            raise
    print('@length '+json.dumps(result))
