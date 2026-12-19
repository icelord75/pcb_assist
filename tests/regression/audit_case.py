"""Independent KiCad audit, always using a complete copy of the original project."""
from collections import Counter
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pcbnew as k

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'src'))
from seed_race import corners


def fingerprint(item):
    # Ignore regenerated UUIDs, keep location and affected objects. Compare as multisets.
    objects = sorted((o.get('description',''), o.get('pos',{}).get('x',0),
                      o.get('pos',{}).get('y',0)) for o in item.get('items',[]))
    return json.dumps([item['type'], objects or item.get('description')], ensure_ascii=False)


def audit(pcb):
    dest = pcb.parent/'audit.json'
    parity = pcb.with_suffix('.kicad_sch').is_file()
    cmd = ['kicad-cli','pcb','drc','--all-track-errors','--severity-all','--format','json','-o',dest]
    subprocess.run(cmd + (['--schematic-parity'] if parity else []) + [pcb], check=True)
    data = json.loads(dest.read_text())
    errors = [v for v in data['violations'] if v['severity']=='error']
    board = k.LoadBoard(str(pcb))
    traces, vias, lengths = [], 0, []
    for t in board.GetTracks():
        if t.GetClass() == 'PCB_VIA':
            vias += 1
        else:
            lengths.append(t.GetLength())
            traces.append((t.GetNetname(),t.GetLayer(),*k.ToMM(t.GetStart()),
                           *k.ToMM(t.GetEnd()),t.GetWidth()))
    import hashlib
    copper = sorted((t.GetClass(), t.GetNetname(), t.GetLayer(), tuple(t.GetStart()),
                     tuple(t.GetEnd()), t.GetWidth(k.F_Cu) if t.GetClass()=='PCB_VIA' else t.GetWidth(),
                     t.GetDrillValue() if t.GetClass()=='PCB_VIA' else 0)
                    for t in board.GetTracks())
    metrics = dict(tracks_hash=hashlib.sha256(repr(copper).encode()).hexdigest(),
                   errors=len(errors), opens=len(data['unconnected_items']),
                   warnings=sum(v['severity']=='warning' for v in data['violations']),
                   parity=len(data['schematic_parity']) if parity else None,
                   vias=vias, mm=round(sum(lengths)/1e6,2), bends=corners(traces),
                   short=sum(x<=150000 for x in lengths),
                   types=Counter(v['type'] for v in errors))
    return metrics, Counter(map(fingerprint,errors)), Counter(map(fingerprint,data.get('schematic_parity',[])))


def check(source, root):
    def project(name):
        dest = root/name
        shutil.copytree(source,dest,ignore=shutil.ignore_patterns('~*.lck','*.kicad_prl'))
        pcb, = dest.rglob('*.kicad_pcb')
        return pcb
    before, errors, parity = audit(project('before'))
    result = dict(before=before)
    engine = root/'engine.json'
    if engine.exists():
        result.update(json.loads(engine.read_text()))
    passes = root/'route'/'passes.log'
    if passes.exists():
        for line in passes.read_text(errors='replace').splitlines():
            fields = line.split()
            if len(fields)>=3 and all(i.isdigit() for i in fields[:3]):
                result.update(passes=int(fields[0])+1, conflicts=int(fields[1]))
    metrics = root/'route'/'report'/'metrics.json'
    if result.get('code') in (0,2) and metrics.exists():
        pcb = project('after')
        from datetime import date
        pcb.rename(str(pcb)+date.today().strftime('.bak-%Y%m%d-original'))
        shutil.copy2(root/'route'/pcb.name,pcb)
        after, current, sch = audit(pcb)
        changes = dict(added=list((current-errors).elements()), removed=list((errors-current).elements()),
                       added_parity=list((sch-parity).elements()))
        (root/'changes.json').write_text(json.dumps(changes,indent=2,ensure_ascii=False))
        # KiCad can pick different representative segments for an identical mask bridge.
        same = before['tracks_hash']==after['tracks_hash'] and before['types']==after['types']
        result.update(after=after, added=0 if same else sum((current-errors).values()),
                      changed_markers=sum((current-errors).values()),
                      added_parity=sum((sch-parity).values()),
                      issues=json.loads(metrics.read_text())['active']['issues'])
    (root/'audit-summary.json').write_text(json.dumps(result,indent=2,ensure_ascii=False))


if __name__ == '__main__':
    check(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
