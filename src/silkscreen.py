"""Correct visible silk on new KiCad snapshots only."""
from collections import Counter
from datetime import date
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys

import fabrication
from stackup import end


def supported(profile):
    values = [profile[key] for key in ('silk_height_mm','silk_stroke_mm') if key in profile]
    return bool(values) and all(type(v) in (int,float) and math.isfinite(v) and 0<v<=10 for v in values)


def uid(obj):
    return obj.m_Uuid.AsString()


def eligible(obj,fp):
    import pcbnew as k
    if obj.GetLayer() not in (k.F_SilkS,k.B_SilkS) or obj.IsLocked() or (fp and fp.IsLocked()):
        return False
    if fp and any(name in str(fp.GetFPID().GetLibItemName()).lower() for name in ('logo','polarity')):
        return False
    if isinstance(obj,k.PCB_TEXT):
        return (obj.IsVisible() and obj.GetText().strip() not in ('','+','-','−','±')
                and not obj.IsKnockout() and obj.GetFont() is None)
    return (isinstance(obj,k.PCB_SHAPE) and obj.GetFillMode()==k.FILL_T_NO_FILL
            and obj.GetShape() in (k.SHAPE_T_SEGMENT,k.SHAPE_T_ARC) and obj.GetWidth()>0)


def objects(board):
    for obj in board.GetDrawings():
        yield obj,None
    for fp in board.GetFootprints():
        for obj in [*fp.GetFields(),*fp.GraphicalItems()]:
            yield obj,fp


def poly(obj,layer,margin=0):
    import pcbnew as k
    geom = k.SHAPE_POLY_SET()
    obj.TransformShapeToPolygon(geom,layer,margin,1000,k.ERROR_OUTSIDE)
    return geom


def obstacles(board,side):
    import pcbnew as k
    mask = k.F_Mask if side==k.F_SilkS else k.B_Mask
    copper = k.F_Cu if side==k.F_SilkS else k.B_Cu
    obstacles = []
    for pad in board.GetPads():
        if pad.IsOnLayer(mask):
            obstacles.append(poly(pad,copper,max(0,pad.GetSolderMaskExpansion(copper))))
        hole = k.SHAPE_POLY_SET()
        if pad.TransformHoleToPolygon(hole,0,1000,k.ERROR_OUTSIDE):
            obstacles.append(hole)
    for t in board.GetTracks():
        if isinstance(t,k.PCB_VIA):
            obstacles.append(t.GetEffectiveHoleShape())
    for obj,fp in objects(board):
        if obj.GetLayer()==mask:
            obstacles.append(poly(obj,mask))
    return [(p.BBox(),p) for p in obstacles if p is not None]


def offsets():
    # Deterministic 0.1 mm search within 1.5 mm of the existing label.
    return sorted(((i*100000,j*100000) for i in range(-15,16) for j in range(-15,16)
                   if i*i+j*j<=225),key=lambda q:q[0]**2+q[1]**2)


def clear(geom,outline,blocks):
    import pcbnew as k
    if not geom.OutlineCount():
        return False
    box = geom.BBox()
    if any(box.Intersects(b) and geom.Collide(p,0) for b,p in blocks):
        return False
    outside = k.SHAPE_POLY_SET(geom)
    outside.BooleanSubtract(outline)
    return outside.OutlineCount()==0


def adjust(board,profile,skip=()):
    import pcbnew as k
    from board_outline import Outline
    outline = Outline(board).inset(0)
    height = k.FromMM(profile.get('silk_height_mm',0))
    stroke = k.FromMM(profile.get('silk_stroke_mm',0))
    changes,issues = {},[]
    for layer in (k.F_SilkS,k.B_SilkS):
        fixed = obstacles(board,layer)
        items = [(o,f) for o,f in objects(board) if o.GetLayer()==layer]
        ink = {}
        for o,_ in items:
            if isinstance(o,k.PCB_TEXT) and not o.IsVisible():
                continue
            if isinstance(o,(k.PCB_TEXT,k.PCB_SHAPE)):
                geom = poly(o,layer)
                if geom.OutlineCount():
                    ink[uid(o)] = geom.BBox(),geom
        # Widen graphics first. Connected line ends are legitimate joins.
        for obj,fp in sorted(items,key=lambda pair:isinstance(pair[0],k.PCB_TEXT)):
            text = isinstance(obj,k.PCB_TEXT)
            if text and (not obj.IsVisible() or not obj.GetText()):
                continue
            if not text and not isinstance(obj,k.PCB_SHAPE):
                continue
            old = obj.GetTextThickness() if text else obj.GetWidth()
            h = obj.GetTextHeight() if text else None
            if (old>=stroke or not stroke) and (not text or h>=height):
                continue
            key = uid(obj)
            origin = obj.GetPosition()
            info = dict(uuid=key,ref=fp.GetReference() if fp else '',layer=board.GetLayerName(layer),
                        text=obj.GetText() if text else None,xy=k.ToMM(origin),old_stroke=k.ToMM(old))
            if key in skip or not eligible(obj,fp):
                issues.append(dict(info,reason='conflict' if key in skip else 'protected'))
                continue
            if text:
                obj.SetTextHeight(max(height,h))
                obj.SetTextThickness(max(stroke,old))
                info.update(old_height=k.ToMM(h),height=k.ToMM(obj.GetTextHeight()))
            else:
                obj.SetWidth(stroke)
            shape = poly(obj,layer)
            nearby = list(fixed)
            for other,(box,polygon) in ink.items():
                if other==key:
                    continue
                if not text and key in ink and ink[key][0].Intersects(box) and ink[key][1].Collide(polygon,0):
                    continue  # Existing joins may remain connected.
                nearby.append((box,polygon))
            candidates = offsets() if text and fp else [(0,0)]
            for dx,dy in candidates:
                moved = k.SHAPE_POLY_SET(shape)
                moved.Move(k.VECTOR2I(dx,dy))
                if clear(moved,outline,nearby):
                    if dx or dy:
                        obj.SetPosition(origin+k.VECTOR2I(dx,dy))
                    ink[key] = moved.BBox(),moved
                    changes[key] = dict(info,stroke=k.ToMM(max(old,stroke)),new_xy=k.ToMM(obj.GetPosition()))
                    break
            else:
                if text:
                    obj.SetTextHeight(h)
                    obj.SetTextThickness(old)
                else:
                    obj.SetWidth(old)
                issues.append(dict(info,reason='no_space'))
    return changes,issues


# Only transfer approved scalar tokens. Keep all non-silk data byte for byte.
BLOCK = re.compile(r'(?m)^[ \t]*(\((?:property|fp_text|gr_text|fp_line|fp_arc|gr_line|gr_arc)\s)')
UUID = re.compile(r'\(uuid "([a-f0-9-]+)"\)')
NUMBER = r'[-+]?\d+(?:\.\d+)?'


def spans(data,changes):
    result = {}
    for m in BLOCK.finditer(data):
        start = m.start(1)
        block = data[start:end(data,start)]
        match = UUID.search(block)
        if not match or match[1] not in changes:
            continue
        key = match[1]
        if key in result or not re.search(r'\(layer "[FB]\.Silk(?:S|screen)"',block):
            raise ValueError('Unexpected layer or duplicate UUID · '+key)
        change = changes[key]
        fields = {}
        if change['text'] is not None:
            if change['old_height']!=change['height']:
                fields['size'] = NUMBER
            if change['old_stroke']!=change['stroke']:
                fields['thickness'] = NUMBER
            if change['xy']!=change['new_xy']:
                fields['at'] = NUMBER+' '+NUMBER
        else:
            fields['width'] = NUMBER
        result[key] = {}
        for field,pattern in fields.items():
            matches = list(re.finditer(r'(?m)^[ \t]*\('+field+' ('+pattern+r')(?=[ )])',block))
            if len(matches)!=1:
                raise ValueError('Unsupported silk syntax · '+key+' · '+field)
            a,b = matches[0].span(1)
            result[key][field] = (start+a,start+b)
    if set(result)!=set(changes):
        raise ValueError('Missing silk UUID')
    return result


def transfer(original,edited,changes):
    source = spans(original,changes)
    target = spans(edited,changes)
    replacements = []
    for key,fields in source.items():
        for name,(a,b) in fields.items():
            i,j = target[key][name]
            replacements.append((a,b,edited[i:j]))
    last = 0
    parts = []
    for a,b,value in sorted(replacements):
        parts.extend((original[last:a],value))
        last = b
    return ''.join(parts)+original[last:]


def verify(path,original,changes):
    import pcbnew as k
    current = path.read_bytes().decode()
    if original!=transfer(current,original,changes):
        raise ValueError('Unexpected changes outside approved silk fields')
    board = k.LoadBoard(str(path))
    found = {}
    for obj,fp in objects(board):
        if uid(obj) in changes:
            c = changes[uid(obj)]
            text = c['text'] is not None
            if (not eligible(obj,fp) or board.GetLayerName(obj.GetLayer())!=c['layer']
                    or (text and (obj.GetText()!=c['text'] or k.ToMM(obj.GetTextHeight())!=c['height']))
                    or k.ToMM(obj.GetTextThickness() if text else obj.GetWidth())!=c['stroke']
                    or any(abs(a-b)>.000002 for a,b in zip(k.ToMM(obj.GetPosition()),c['new_xy']))):
                raise ValueError('Silk readback mismatch · '+uid(obj))
            found[uid(obj)] = True
    if set(found)!=set(changes):
        raise ValueError('Incomplete readback')


def strict_check(pcb,folder):
    """Force silk checks even if the source project hides such warnings."""
    folder.mkdir()
    target = folder/pcb.name
    shutil.copyfile(pcb,target)
    pro = pcb.with_suffix('.kicad_pro')
    cfg = json.loads(pro.read_text())
    settings = cfg['board']['design_settings']
    settings['drc_exclusions'] = []
    for key in ('silk_edge_clearance','silk_over_copper','silk_overlap'):
        settings.setdefault('rule_severities',{})[key] = 'error'
    (folder/pro.name).write_text(json.dumps(cfg))
    report = folder/'check.json'
    subprocess.run(['kicad-cli','pcb','drc','--format','json','-o',report,target],check=True)
    return [i for i in json.loads(report.read_text())['violations'] if i['type'].startswith('silk')]


def conflicts(old,new):
    def signature(item):
        return item['type'],item['severity'],tuple(sorted(p['uuid'] for p in item['items']))
    left = Counter(map(signature,old))
    for item in new:
        key = signature(item)
        if left[key]:
            left[key] -= 1
        else:
            yield item


def fresh(before,after):
    """DRC errors that appeared after the correction. Places excluded by hand do not count."""
    def active(data,section):
        return [item for item in data[section] if not item.get('excluded')]
    for section in ('violations','schematic_parity'):
        yield from conflicts(active(before,section),active(after,section))
    # KiCad may name other objects for the same open in the next run. Compare the number.
    left,now = (active(data,'unconnected_items') for data in (before,after))
    yield from now[len(left):]


def count(report):
    return dict(errors=len(report['errors']),warnings=len(report['warnings']),rules=report['counts'])


def correct(src,root,pid):
    from assist import k,snapshot
    import dfm
    profile = next((p for p in fabrication.profiles() if p['id']==pid),{})
    if not supported(profile):
        raise ValueError('Нет норм шелкографии / No legend limits')
    src,root = src.resolve(),root.resolve()
    root.mkdir(parents=True,exist_ok=False)
    print('DFM · до / before',flush=True)
    # Keep the project, rules and libraries identical throughout the run.
    source = src
    (root/'input').mkdir()
    src = snapshot(source,root/'input')
    before = fabrication.export(src,root/'before',pid,dfm_only=True)
    if not before['complete']:
        raise ValueError(before['errors'][-1])
    original = src.read_bytes()
    digest = sha256(original).hexdigest()
    if digest!=before['source_sha256']:
        raise ValueError('Source changed')
    baseline = strict_check(src,root/'guard')
    skip = set()
    for attempt in range(5):
        work = root/f'trial-{attempt}'
        work.mkdir()
        board = k.LoadBoard(str(src))
        changes,issues = adjust(board,profile,skip)
        print(f'{attempt+1} · правки / edits · {len(changes)}',flush=True)
        generated = work/('edited-'+src.name)
        k.SaveBoard(str(generated),board)
        final = transfer(original.decode(),generated.read_text(),changes)
        candidate = work/src.name
        candidate.write_bytes(final.encode())
        verify(candidate,original.decode(),changes)
        shutil.copyfile(src.with_suffix('.kicad_pro'),candidate.with_suffix('.kicad_pro'))
        new = list(conflicts(baseline,strict_check(candidate,work/'guard')))
        if not new:
            break
        reject = {o['uuid'] for i in new for o in i['items']} & changes.keys()
        if not reject:
            raise ValueError('Неизвестный конфликт / Unmapped conflict')
        skip.update(reject)
    else:
        raise ValueError('Остались конфликты / Remaining conflicts')
    directory = root/'corrected'
    directory.mkdir()
    corrected = snapshot(src,directory)
    if original!=corrected.read_bytes():
        raise ValueError('Source changed')
    shutil.copy2(corrected,str(corrected)+date.today().strftime('.bak-%Y%m%d-silk'))
    corrected.write_bytes(final.encode())
    verify(corrected,original.decode(),changes)
    print('DFM · после / after',flush=True)
    checked = fabrication.export(corrected,root/'after',pid,dfm_only=True)
    if not checked['complete']:
        raise ValueError(checked['errors'][-1])
    drcs = [json.loads((root/stage/'drc.json').read_text()) for stage in ('before','after')]
    for item in fresh(*drcs):
        if not (item['severity']=='warning' and item['type'].startswith('lib_')):
            raise ValueError('New DRC · '+item['description'])
    def blocking(r):
        return Counter((f['source'],f['rule']) for f in r['findings'] if f['level']=='errors')
    if original!=source.read_bytes() or blocking(checked)-blocking(before) or len(checked['errors'])>len(before['errors']):
        raise ValueError('Source changed or new DFM failures')
    report = checked
    if not checked['errors']:
        print('Gerber X2 · Excellon · ZIP',flush=True)
        report = fabrication.export(corrected,root/'export',pid)
        if 'zip' in report:
            report['zip'] = 'export/'+report['zip']
    report['silk'] = dict(input=str(source),input_sha256=digest,before=count(before),after=count(checked),
        board=str(corrected),changes=list(changes.values()),skipped=issues,
        moved=sum(c['xy']!=c['new_xy'] for c in changes.values()),
        labels=sum(c['text'] is not None for c in changes.values()),
        graphics=sum(c['text'] is None for c in changes.values()),
        library_warnings=[f['detail'] for f in report['findings'] if f['rule'].startswith('lib_')])
    dfm.write_report(root,report)
    return report


if __name__=='__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('board',type=Path)
    parser.add_argument('out',type=Path)
    parser.add_argument('profile')
    args = parser.parse_args()
    try:
        result = correct(args.board,args.out,args.profile)
    except Exception as exc:
        sys.exit(str(exc))
    sys.exit(0 if 'zip' in result else 1)
