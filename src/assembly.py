"""Assembly export worker. PCB data stays in this process."""
import csv
import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile
from html import escape

FILES=('BOM.csv','BOM-DNP.csv','PickPlace-All.csv','PickPlace-SMD.csv',
       'PickPlace-Top.csv','PickPlace-Bottom.csv','Assembly.pdf','Soldering-access.html','Assembly.zip')


def classify(smd,tht,edges,both,package,value):
    if not smd+tht:
        return 'Contact'
    if (edges and both) or (smd+tht==1 and not value) or re.match(
            r'^(Hole_|MountingHole|TestPoint_Pad|SolderJumper|Fiducial)',package,re.I):
        return 'Review'
    return ('Mixed' if tht else 'SMD') if smd else 'THT'


def box(item):
    b=item.GetBoundingBox(False) if hasattr(item,'GetFPID') else item.GetBoundingBox()
    return tuple(v/1e6 for v in (b.GetLeft(),b.GetTop(),b.GetRight(),b.GetBottom()))


def read_part(fp):
    import pcbnew as k
    from board_outline import owns_edges
    fields={key.lower():v for key,v in fp.GetFieldsShownText().items()}
    package=str(fp.GetFPID().GetLibItemName())
    pads=[]
    smd_sides=set()
    side='bottom' if fp.IsFlipped() else 'top'
    tht=0
    for pad in fp.Pads():
        attr=pad.GetAttribute()
        if attr not in (k.PAD_ATTRIB_SMD,k.PAD_ATTRIB_PTH):
            continue
        if attr==k.PAD_ATTRIB_PTH:
            tht+=1
            face='top' if side=='bottom' else 'bottom'
        else:
            face='top' if pad.IsOnLayer(k.F_Cu) else 'bottom'
            smd_sides.add(face)
        pads.append((pad.GetNumber(),face,box(pad)))
    value=fp.GetValue()
    kind=classify(len(pads)-tht,tht,owns_edges(fp),len(smd_sides)>1,package,value)
    fitted=kind in ('SMD','THT','Mixed') and not fp.IsDNP()
    reason='none'
    if kind=='Review':
        reason='both' if len(smd_sides)>1 else 'single' if not value else 'mechanical'
    return dict(reason=reason,ref=fp.GetReference(),value=value,package=package,footprint=str(fp.GetFPID().GetLibNickname())+':'+package,
                mpn=fields.get('mpn') or fields.get('manufacturer part number',''),
                maker=fields.get('manufacturer',''),lcsc=fields.get('lcsc',''),
                kind=kind,pads=pads,side=side,body=box(fp),xy=k.ToMM(fp.GetPosition()),
                angle=fp.GetOrientationDegrees(),dnp=fp.IsDNP(),fitted=fitted,
                bom=not fp.IsExcludedFromBOM(),pos=not fp.IsExcludedFromPosFiles())


def approach(x,y,blocks,radius):
    """Count 2 mm straight approaches clear of expanded rectangular obstacles."""
    clear=0
    for i in range(8):
        dx,dy=math.cos(i*math.pi/4),math.sin(i*math.pi/4)
        for left,top,right,bottom in blocks:
            lo,hi=0.,2.
            for start,speed,a,b in ((x,dx,left,right),(y,dy,top,bottom)):
                if abs(speed)<1e-8:
                    if not a-radius<=start<=b+radius:
                        lo,hi=1,0
                else:
                    u,v=(a-radius-start)/speed,(b+radius-start)/speed
                    lo,hi=max(lo,min(u,v)),min(hi,max(u,v))
            if lo<=hi:
                break
        else:
            clear+=1
    return clear


def access(parts,diameter):
    for p in parts:
        p['tight']=[]
        if not p['fitted']:
            continue
        for num,side,(l,t,r,b) in p['pads']:
            x,y=(l+r)/2,(t+b)/2
            near=[q['body'] for q in parts if q is not p and q['fitted'] and q['side']==side
                  and q['body'][0]-4<=x<=q['body'][2]+4 and q['body'][1]-4<=y<=q['body'][3]+4]
            # Interior SMD pads inside the envelope of peripheral pads need review.
            hidden=False
            if side==p['side'] and len(p['pads'])>=5:
                same=[v for _,s,v in p['pads'] if s==side]
                hidden=(min(v[0] for v in same)<l-.1 and max(v[2] for v in same)>r+.1
                        and min(v[1] for v in same)<t-.1 and max(v[3] for v in same)>b+.1)
            n=approach(x,y,near,diameter/2)
            if hidden or n<=2:
                p['tight'].append((num or '?',side,n,hidden,x,y))


def positions(board,parts):
    out=subprocess.run(['kicad-cli','pcb','export','pos','--format','csv','--units','mm',
                        '--exclude-dnp','-o','/dev/stdout',str(board)],capture_output=True,check=True)
    rows=list(csv.reader(io.StringIO(out.stdout.decode('utf-8-sig'))))
    header=['Ref','Val','Package','PosX','PosY','Rot','Side']
    wanted={p['ref']:p for p in parts if p['fitted'] and p['pos']}
    found={}
    for row in rows:
        if not row or row[0] not in wanted:
            continue
        ref=row[0]
        p=wanted[ref]
        x,y=p['xy']
        if (ref in found or len(row)!=7 or row[6]!=p['side']
                or math.dist((x,-y),tuple(map(float,row[3:5])))>.00001
                or abs(math.remainder(float(row[5])-p['angle'],360))>.0001):
            raise ValueError('KiCad position mismatch · '+ref)
        found[ref]=row
    if wanted.keys()!=found.keys():
        raise ValueError('Missing KiCad positions · '+', '.join(wanted.keys()-found.keys()))
    return header,found


def write_csv(path,header,rows):
    with path.open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def bom(parts,dnp):
    groups={}
    for p in parts:
        if (p['dnp'] if dnp else p['fitted'] and p['bom']):
            key=tuple(p[k] for k in ('value','footprint','maker','mpn','lcsc','kind'))
            groups.setdefault(key,[]).append(p['ref'])
    return [(len(refs),' '.join(refs),*key) for key,refs in groups.items()]


def report(path,title,parts,diameter,lang):
    from html_ui import page, tr
    rows=[]
    for p in sorted(parts,key=lambda p:not p['tight']):
        reasons=[]
        if not p['fitted']:
            reasons.append('DNP' if p['dnp'] else {
                'both':tr('Контур и площадки с двух сторон. Проверить закупку узла отдельно',
                         'Board outline and pads on both sides. Check separate procurement'),
                'single':tr('Одиночная площадка без номинала','Single pad without value'),
                'mechanical':tr('Механика, метка или контакт на плате','Mechanical, fiducial or board contact'),
                'none':tr('Нет монтажных площадок','No mounting pads')}[p['reason']])
        if not p['bom']:
            reasons.append('KiCad − BOM')
        if not p['pos']:
            reasons.append('KiCad − POS')
        for num,side,n,hidden,x,y in p['tight']:
            flag=tr('внутри корпуса?','under body?') if hidden else tr('тесно','tight')
            reasons.append(f'{escape(str(num))} · {escape(str(side))} · {flag} · {n}/8 · X {x:.2f} Y {-y:.2f}')
        cells=[p['ref'],p['value'],p['package'],p['side'],p['kind']]
        rows.append('<tr>'+''.join('<td>'+escape(v)+'</td>' for v in cells)
                    +'<td>'+'<br>'.join(reasons)+'</td></tr>')
    note=tr('Оценка по габаритам соседей на стороне пайки. Для выводных деталей проверяется обратная сторона. '
           'От центра площадки проверяются 8 направлений на 2 мм. Отмечены ≤2 свободных и возможные скрытые контакты. '
           'Высоты, порядок монтажа и фактическая форма жала не учтены. Review и Contact исключены из комплекта, сверьте вручную.',
           'Estimate using adjacent footprint bounds on the solder side, opposite face for through holes. '
           'Eight 2 mm paths from pad center. Flags at most two clear paths or potential hidden pads. '
           'Height, sequence and actual tip shape unknown. Check excluded Review and Contact entries manually.')
    head=tr('Доступ для пайки','Soldering access')
    totals=tr('Деталей для проверки','Parts to review')+' · '+str(sum(bool(p['tight']) for p in parts))
    path.write_text(page(f"""<!doctype html><meta charset="utf-8"><title>PCB Assist · BOM</title>
<style>body{{font:16px system-ui;color:#173447;margin:4%}}table{{border-collapse:collapse;width:100%}}
th,td{{padding:8px;text-align:left;border-bottom:1px solid #bcc}}th{{position:sticky;top:0;background:#125559;color:white}}
tr:nth-child(even){{background:#eef6f6}}td:last-child{{color:#943c14}}</style>
<h1>{head} · {escape(title)}</h1><h2>{totals} </h2><p>Ø {diameter:g} mm · {note}</p>
<p>KiCad 0,0 · mm · X → Y ↑ · {tr('Углы KiCad, без отражения X','KiCad angles, no X mirroring')}</p>
<table><tr><th>{tr('Поз.','Reference')}</th><th>{tr('Номинал','Value')}</th><th>{tr('Корпус','Package')}</th><th>{tr('Сторона','Side')}</th><th>{tr('Тип','Type')}</th>
<th>{tr('Проверить','Review')}</th></tr>{''.join(rows)}</table>""",lang),encoding='utf8')


def export(board,target,files,lang,diameter=.6):
    import pcbnew as k
    files=set(files)
    if not files-{'Assembly.zip'} or files-set(FILES) or not .1<=diameter<=3:
        raise ValueError('Invalid export settings')
    t=lambda ru,en: ru if lang=='RU' else en
    if not board.is_file():
        raise FileNotFoundError(board)
    target.mkdir(parents=True,exist_ok=False)
    b=k.LoadBoard(str(board))
    parts=sorted(map(read_part,b.GetFootprints()),key=lambda p:re.sub(r'\d+',lambda m:m[0].zfill(9),p['ref']))
    fitted=[p for p in parts if p['fitted']]
    if len(set(p['ref'] for p in fitted))!=len(fitted) or any(not p['ref'] or '?' in p['ref'] for p in fitted):
        raise ValueError(t('Проверьте нумерацию деталей','Check footprint references'))
    access(parts,diameter)
    if any(f.startswith('PickPlace') for f in files):
        header,rows=positions(board,parts)
        for name,select in [('All',lambda p:True),('SMD',lambda p:p['kind']=='SMD'),
                            ('Top',lambda p:p['side']=='top'),('Bottom',lambda p:p['side']=='bottom')]:
            fn='PickPlace-'+name+'.csv'
            if fn in files:
                write_csv(target/fn,header,[rows[p['ref']] for p in fitted if p['pos'] and select(p)])
    for fn in ('BOM.csv','BOM-DNP.csv'):
        if fn in files:
            write_csv(target/fn,['Quantity','References','Value','Footprint','Manufacturer','MPN','LCSC','Type'],
                      bom(parts,fn=='BOM-DNP.csv'))
    if 'Soldering-access.html' in files:
        report(target/'Soldering-access.html',board.stem,parts,diameter,lang)
    if 'Assembly.pdf' in files:
        from assembly_pdf import draw
        draw(target/'Assembly.pdf',board.stem,b,fitted,t)
    if 'Assembly.zip' in files:
        with zipfile.ZipFile(target/'Assembly.zip','x',zipfile.ZIP_DEFLATED) as z:
            for name in sorted(files-{'Assembly.zip'}):
                z.write(target/name,name)
    return dict(fit=len(fitted),smd=sum(p['kind']=='SMD' and p['pos'] for p in fitted),
                dnp=sum(p['dnp'] for p in parts),tight=sum(bool(p['tight']) for p in fitted),
                review=[p['ref'] for p in parts if not p['fitted'] and not p['dnp']])


if __name__=='__main__':
    os.environ['QT_QPA_PLATFORM']='offscreen'
    print(json.dumps(export(Path(sys.argv[1]),Path(sys.argv[2]),json.loads(sys.argv[3]),
                            sys.argv[4],float(sys.argv[5]))))
