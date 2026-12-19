"""Width targets in mm. Geometry only, no current or thermal model."""


def validate(targets):
    if not isinstance(targets,dict):
        raise ValueError('Expected power_widths object')
    for name,value in targets.items():
        if (not isinstance(name,str) or not name or type(value) not in (float,int)
                or not .001 <= value <= 10):
            raise ValueError(f'Invalid power_widths target for {name} (0.001–10 mm)')
    return targets


def audit(board,targets):
    result={n:dict(target=w,minimum=None,total=0,below=0,locked=0,segments=[])
            for n,w in validate(targets).items()}
    for t in board.GetTracks():
        name=t.GetNetname()
        if name not in result or t.GetClass() not in ('PCB_TRACK','PCB_ARC'):
            continue
        row=result[name]
        width=t.GetWidth()/1e6
        length=t.GetLength()/1e6
        row['total']+=length
        row['minimum']=min(row['minimum'] or width,width)
        if width>=row['target']:
            continue
        row['below']+=length
        if t.IsLocked():
            row['locked']+=length
        a,b=t.GetStart(),t.GetEnd()
        row['segments'].append(dict(layer=board.GetLayerName(t.GetLayer()),width=width,
            mm=length,xy=[a.x/1e6,a.y/1e6,b.x/1e6,b.y/1e6],locked=t.IsLocked(),
            arc=t.GetClass()=='PCB_ARC'))
    for row in result.values():
        for key in ('total','below','locked'):
            row[key]=round(row[key],6)
        row['segments'].sort(key=lambda s:(s['width'],-s['mm']))
    return result
