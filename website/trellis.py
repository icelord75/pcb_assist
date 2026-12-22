"""Reproduce the Trellis Core experiment from its pinned public src directory."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from place import k, position, xy
from board_outline import owns_edges, Outline


def load(folder):
    return k.LoadBoard(str(folder/'trellis_core.kicad_pcb'))


def park(source,dst):
    b = load(source)
    assert len(list(b.GetFootprints())) == 89 and b.GetAreaCount() == 7
    shutil.copytree(source,dst,ignore=shutil.ignore_patterns('*.kicad_pcb','*.kicad_prl'))
    for t in list(b.GetTracks()):
        assert not t.IsLocked()
        b.Delete(t)
    for i in reversed(range(b.GetAreaCount())):
        z = b.GetArea(i)
        if z.GetLayer()==k.F_Cu and not z.GetIsRuleArea():
            assert not z.IsLocked()
            b.Delete(z)
        else:
            z.UnFill()
    i = 0
    for f in sorted(b.GetFootprints(),key=lambda fp:fp.GetReference()):
        if f.GetReference().startswith(('J','H','SW')) or not list(f.Pads()):
            continue
        assert not f.IsLocked() and not owns_edges(f) and not any(p.GetDrillSize().x for p in f.Pads())
        position(f,120+22*(i%9),50+22*(i//9),0)
        i += 1
    assert i==81 and b.GetAreaCount()==2
    k.SaveBoard(str(dst/'trellis_core.kicad_pcb'),b,True)


def run(source,root):
    root.mkdir()
    blank = root/'blank'
    park(source,blank)
    case = root/'first'
    case.mkdir()
    pcb = blank/'trellis_core.kicad_pcb'
    profile = case/'profile.json'
    work = case/'work'

    def call(script,*args):
        subprocess.run([sys.executable,'-B',ROOT/script,*args],cwd=ROOT,check=True)

    call('src/auto_profile.py',pcb,profile)
    call('src/assist.py',pcb,work,'--place','--placement-only','--profile',profile)
    shutil.copyfile(profile,work/'profile.json')
    grid = {key:[] for key in 'power digital sensitive pair partial mounts connected start'.split()}
    (work/'grid.json').write_text(json.dumps(dict(gap_mm=.16,**grid)))
    call('tests/regression/route_case.py',case,'42')
    call('tests/regression/audit_case.py',source,case)
    export(source,root)


def pose(f):
    return tuple(xy(f)),f.GetOrientationDegrees(),f.GetLayer()


def export(source,root):
    case = root/'first'
    report = case/'route/report'
    audit = json.loads((case/'audit-summary.json').read_text())
    assert audit['seed']==42 and audit['layers']==4 and audit['conflicts']==0
    a = json.loads((report/'metrics.json').read_text())['active']
    for rec in (a['drc'],audit['after']):
        assert rec['errors']==rec['opens']==rec['parity']==0
    order = list(json.loads((case/'profile.json').read_text())['place'])
    original,blank,placed,final = map(load,[source,root/'blank',case/'work',case/'route'])
    outline = Outline(blank).require()
    assert set(order)=={f.GetReference() for f in blank.GetFootprints() if not outline.preplaced(f)}
    assert len(order)==81
    for f in final.GetFootprints():
        ref = f.GetReference()
        assert pose(f)==pose(placed.FindFootprintByReference(ref)) and outline.preplaced(f)
        if ref not in order:
            assert pose(f)==pose(original.FindFootprintByReference(ref))==pose(blank.FindFootprintByReference(ref))
    print('Verified',len(order),'placed, 8 fixed, rotated',sum(a['parts'][r]['angle']!=0 for r in order))
    def part(r):
        f = a['parts'][r]
        return [*f['xy'],f['angle'],f['box'],[p[2:] for p in f['pads']]]
    data = dict(outline=a['contours'][0],parts=[part(r) for r in order],
                fixed=[part(r) for r,f in a['parts'].items() if r not in order and f['pads']],
                tracks=[t[1:] for t in a['traces']],vias=[v[1:] for v in a['vias']],
                drc=a['drc'],passes=audit['passes'],mm=audit['after']['mm'])
    with (root/'trellis.json').open('x') as file:
        json.dump(data,file,separators=(',',':'))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    run(args.source.resolve(),args.output.resolve())
