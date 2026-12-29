"""Schematic evidence, functional blocks and opt-in loose SMD placement."""
from collections import defaultdict
from copy import deepcopy
import re
import math
import xml.etree.ElementTree as ET

from decouple import ground, supply

NAMES = {
    'mcu':('Микроконтроллер','Microcontroller'), 'sensor':('Датчик','Sensor'),
    'display':('Дисплей / контакты LCD','Display / LCD contacts'),
    'driver':('Драйвер','Driver'), 'memory':('Память','Memory'),
    'buck':('Импульсный преобразователь','Switching converter'),
    'regulator':('Линейный стабилизатор','Linear regulator'),
    'amplifier':('Операционный усилитель','Op amp'),
    'interface':('Интерфейс','Interface'), 'ic':('Микросхема','IC'),
    'connector':('Разъём','Connector'), 'crystal':('Кварц','Crystal'),
    'protection':('Защита','Protection'), 'led':('Светодиод','LED'),
    'diode':('Диод','Diode'), 'transistor':('Транзистор','Transistor'),
    'inductor':('Катушка','Inductor'), 'resistor':('Резистор','Resistor'),
    'cap':('Конденсатор','Capacitor'), 'bypass':('Фильтр питания','Supply filter'),
    'load':('Нагрузка кварца','Crystal load'), 'feedback':('Обратная связь','Feedback'),
    'switch':('Кнопка / переключатель','Switch'), 'jumper':('Перемычка','Jumper'),
    'test':('Точка подключения','Test point'), 'art':('Графика / механика','Artwork / mechanical'),
    'unknown':('Не определено','Unknown'),
}
ANCHORS={'mcu','sensor','display','driver','memory','buck','regulator','amplifier',
         'interface','ic','connector','crystal','protection','transistor'}
PASSIVES={'resistor','cap','bypass','load','feedback','inductor','diode','led'}
LEVELS={'high':('Высокая','High'),'medium':('Средняя','Medium'),'low':('Низкая','Low'),
        'manual':('Вручную','Manual')}
REASONS={'local':('Локальная цепь','Local net'),'shared':('Несколько узлов','Multiple blocks'),
         'rail':('Общее питание','Shared rail'),'anchor':('Основная деталь','Anchor'),
         'unassigned':('Нет уникальной связи','No unique connection'),
         'mismatch':('Расхождение со схемой','Schematic mismatch'),
         'board':('Только на плате','Board only'),'dnp':('Не устанавливать','Do not populate'),
         'profile':('Привязка профиля','Profile binding'),'manual':('Выбор пользователя','User choice')}


def same_net(board,scheme):
    return bool(board and scheme and (board==scheme or board.replace('{slash}','/')==scheme))


def classify(ref,value,symbol,functions):
    name=(value+' '+symbol).upper()
    pins={re.sub(r'_\d+$','',f.upper()) for f in functions}
    if re.search(r'\b(?:STM32|ATMEGA|ATTINY|RP2[03]\d\d|PIC\d|ESP32|MSP430|NRF52)',name):
        return 'mcu'
    if 'FB' in pins and pins.intersection({'SW','LX','PH'}):
        return 'buck'
    if {'VI','VO','GND'}<=pins or re.search(r'\b(?:L78L|LM78|AMS1117|LM1117)',name):
        return 'regulator'
    for regex,role in [(r'MMA84|BME\d|BMP\d|HMC58|LSM6|MPU60|LIS3|ACCELEROMETER','sensor'),
                       (r'W25Q|24(CW|LC|C)\d|EEPROM|SPI_FLASH','memory'),
                       (r'MCP60|LM358|OPA\d|TL07|OPAMP','amplifier'),
                       (r'USBLC|ESD|TVS','protection'),(r'MAX992|TRANSCEIVER','interface'),
                       (r'NCP562|LED_DRIVER','driver'),(r'CRYSTAL|QUARTZ','crystal'),
                       (r'WIREPAD|TESTPOINT','test'),(r'\bLED','led')]:
        if re.search(regex,name):
            return role
    if sum(f.startswith('LCD_') for f in pins)>=2:
        return 'display'
    prefix=re.split(r'[^A-Z]',ref.upper())[0]
    return {'U':'ic','IC':'ic','J':'connector','P':'connector','CN':'connector',
            'Q':'transistor','T':'transistor','C':'cap','R':'resistor','L':'inductor',
            'D':'diode','SW':'switch','JP':'jumper','TP':'test','Y':'crystal'}.get(prefix,'unknown')


def rail(net):
    return bool(re.fullmatch(r'(?:VCC|VDD|VSS|VBAT|VBUS|VIN|[AD]VDD|[AD]VCC|\+\w+|\d+V\w*)',
                             net.split('/')[-1].upper()))


def scan(pcb):
    from assist import k
    from decouple import schematic
    from references import display_refs
    pins=schematic(pcb)
    symbols={}
    for item in ET.parse(pcb.parent/'decoupling.xml').findall('./components/comp'):
        lib=item.find('libsource')
        symbols[item.get('ref')]=dict(value=item.findtext('value',''),
            symbol=lib.get('part','') if lib is not None else '',
            dnp=any(p.get('name')=='dnp' for p in item.findall('property')))
    board=k.LoadBoard(str(pcb))
    parts={}
    for ref,fp in display_refs(board):
        pads=list(fp.Pads())
        parts[ref]=dict(value=fp.GetValue(),dnp=fp.IsDNP(),
            points={p.GetNumber():list(k.ToMM(p.GetPosition())) for p in pads},
            smd=all(p.GetAttribute()==k.PAD_ATTRIB_SMD for p in pads),
            pads=[(p.GetNumber(),p.GetNetname(),p.GetPinFunction()) for p in pads])
    return analyze(parts,symbols,pins)


def analyze(parts,symbols,pins):
    rows={}
    by_net=defaultdict(list)
    matched=0
    for ref,p in sorted(parts.items()):
        sym=symbols.get(ref,{})
        pads={}
        errors=[]
        for num,net,fn in p['pads']:
            if not num or not net:
                continue
            sch,role=pins.get((ref,num),(None,''))
            if not same_net(net,sch):
                errors.append(num)
            elif num not in pads:
                matched+=1
                pads[num]=(net,role or fn)
        for (owner,num),(net,_) in pins.items():
            if owner==ref and num not in pads and net and not net.startswith('unconnected-'):
                errors.append(num)
        value=sym.get('value') or p['value']
        symbol=sym.get('symbol','')
        role=classify(ref,value,symbol,{fn for net,fn in pads.values()})
        status=''
        if not sym:
            status='board'
            role='art' if not p['pads'] else 'unknown'
        elif p['dnp'] or sym.get('dnp'):
            status='dnp'
        elif errors or value!=p['value']:
            status='mismatch'
        nets={n for n,_ in pads.values() if not ground(n) and not n.startswith('unconnected-')}
        if role=='cap' and any(ground(n) for n,_ in pads.values()):
            if any(rail(n) for n in nets):
                role='bypass'
            elif any(re.search(r'XIN|XOUT|XTAL|OSC_IN|OSC_OUT',n,re.I) for n in nets):
                role='load'
        if role=='resistor' and any(re.search(r'[_/]FB$',n) for n in nets):
            role='feedback'
        anchor=role in ANCHORS and not status
        row=rows[ref]=dict(role=role,value=value,symbol=symbol,status=status,errors=sorted(set(errors)),
            reason=status or ('anchor' if anchor else 'unassigned'),block=ref if anchor else '',
            level='low' if status or role in ('unknown','ic') else 'high' if anchor else 'medium',
            pins=pads,links=[],options=[],smd=p['smd'] and len(p['pads'])==len(pads)==2)
        if not status:
            for num,(net,fn) in pads.items():
                if net in nets:
                    by_net[net].append((ref,num,fn))
    for ref,row in rows.items():
        if row['status'] or row['block']:
            continue
        local=set()
        shared=set()
        for num,(net,_) in row['pins'].items():
            entries=by_net.get(net,[])
            bus=len({r for r,_,_ in entries})>6 or re.search(r'(?:^|[/_])(SCL|SDA)$',net,re.I)
            for other,pin,fn in entries:
                target=rows[other]
                if other==ref or target['role'] not in ANCHORS or bus and not rail(net):
                    continue
                if rail(net):
                    if row['role']!='bypass' or not (supply(fn) or
                            target['role']=='regulator' and fn.split('_')[0]=='VI'):
                        continue
                    shared.add(other)
                else:
                    local.add(other)
                row['links'].append(f'{num} → {other}.{pin} {fn} · {net}')
                if row['role'] in PASSIVES and row['smd']:
                    row['options'].append([num,other,pin])
        # A unique peripheral is a more specific block than a host or breakout header.
        specific={r for r in local if rows[r]['role'] not in ('mcu','connector','ic')}
        if len(specific)==1:
            local=specific
        if len(local)==1:
            row.update(block=next(iter(local)),reason='local',level='medium')
        elif local or shared:
            row.update(reason='shared',level='low')
        if not local and shared:
            # Never infer ownership from power alone. Require nearby, separated pins.
            distances={}
            for num,other,pin in row['options']:
                a=parts[ref].get('points',{}).get(num)
                b=parts[other].get('points',{}).get(pin)
                if a and b:
                    distances[other]=min(math.dist(a,b),distances.get(other,math.inf))
            nearest=sorted((distance,owner) for owner,distance in distances.items())
            if (nearest and nearest[0][0]<=3 and
                    (len(nearest)==1 or nearest[1][0]-nearest[0][0]>=.5)):
                distance,owner=nearest[0]
                row.update(block=owner,reason='rail',level='low')
                row['links'].insert(0,f'{owner} · {distance:.2f} mm')
        row['options'].sort()
    # Join a USB protection device to its sole connector, not to every host on the bus.
    for ref,row in rows.items():
        if row['status'] or row['role']!='protection':
            continue
        ports={r for net,_ in row['pins'].values() if re.search('USB|D[PM]$',net,re.I)
               for r,_,_ in by_net[net] if rows[r]['role']=='connector'}
        if len(ports)==1:
            port=next(iter(ports))
            row.update(block=port,reason='local',level='medium')
            for child in rows.values():
                if child['block']==ref:
                    child['block']=port
    return dict(parts=rows,matched=matched,missing=sorted(symbols.keys()-parts.keys()))


def available(rows,profile,base,locked,ports,decoupling):
    """Only new bindings. Existing rules and placed objects are never candidates."""
    excluded=set(locked)|set(ports)|set(profile.get('place',{}))|set(profile.get('fixed',{}))
    excluded.update(decoupling.get('pairs',{}))
    excluded.update(profile.get('decoupling',{}).get('pairs',{}))
    excluded.update(r for group in profile.get('groups',[]) for r in group)
    pinned=set(base['preplaced'])
    return {ref:[pair for pair in row['options'] if pair[1] in pinned and pair[1] not in ports
                 and sum(str(p[0])==pair[2] for p in base['parts'][pair[1]]['pads'])==1]
            for ref,row in rows.items() if row['options'] and ref not in excluded|pinned}


def approved_profile(profile,base,approved,options,radius):
    out=deepcopy(profile)
    if not approved:
        return out
    if not .1<=radius<=50:
        raise ValueError('Radius · 0.1–50 mm')
    out.setdefault('gap',.15)
    out.setdefault('step',.1)
    for ref,pair in approved.items():
        if pair not in options.get(ref,[]) or ref in out.get('place',{}):
            raise ValueError(f'{ref} · проверьте привязку / review binding')
        num,target,pin=pair
        def point(name,n):
            matches=[p for p in base['parts'][name]['pads'] if str(p[0])==n]
            if len(matches)!=1:
                raise ValueError(f'{name}.{n}')
            return matches[0]
        src=point(ref,num)
        dst=point(target,pin)
        if not src[1] or src[1]!=dst[1]:
            raise ValueError(f'{ref} · net')
        x,y=dst[2:4]
        out.setdefault('place',{})[ref]=dict(pair=list(pair),side=base['parts'][ref]['side'],
            area=[x-radius,y-radius,x+radius,y+radius],max_mm=radius)
    return out


def assigned(report,profile,decoupling,approved):
    """Overlay real placement constraints without modifying the analysis."""
    rows=deepcopy(report['parts'])
    pairs={r:v['pair'] for r,v in profile.get('place',{}).items()}
    for ref,pair in decoupling.get('pairs',{}).items():
        pairs.setdefault(ref,pair)
    for ref,pair in {**pairs,**approved}.items():
        if ref not in rows or len(pair)!=3 or pair[1] not in rows:
            continue
        a,b,c=map(str,pair)
        row=rows[ref]
        peer=rows[b]
        net=row['pins'].get(a,[''])[0]
        if row['status'] or peer['status'] or not net or peer['pins'].get(c,[''])[0]!=net:
            continue
        row.update(block=b,reason='manual' if ref in approved else 'profile',
                   level='manual',binding=[a,b,c])
    return rows
