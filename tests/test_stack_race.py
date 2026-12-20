"""Use the GUI worker end-to-end with two seeds and non-contiguous signal layers."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pcbnew as k
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('layers', [6, 8])
def test_stack_race(tmp_path, layers):
    source = ROOT/'examples/divider'
    board = k.LoadBoard(str(source/'divider.kicad_pcb'))
    board.SetCopperLayerCount(layers)
    board.FindFootprintByReference('C1').SetPosition(k.VECTOR2I(k.FromMM(130), k.FromMM(60)))
    inner = f'In{layers-2}.Cu'
    for layer in board.GetEnabledLayers().CuStack():
        if k.LayerName(layer) == inner:
            continue
        zone = k.ZONE(board)
        zone.SetIsRuleArea(True)
        zone.SetLayer(layer)
        zone.SetDoNotAllowTracks(True)
        zone.SetDoNotAllowVias(False)
        zone.SetDoNotAllowPads(False)
        zone.SetDoNotAllowFootprints(False)
        zone.SetDoNotAllowZoneFills(False)
        outline = zone.Outline()
        outline.NewOutline()
        for x,y in [(112,50),(113,50),(113,64),(112,64)]:
            outline.Append(k.FromMM(x), k.FromMM(y))
        board.Add(zone)
    pcb = tmp_path/'divider.kicad_pcb'
    k.SaveBoard(str(pcb), board, True)
    for ext in ('.kicad_pro','.kicad_sch'):
        shutil.copy2((source/pcb.name).with_suffix(ext), pcb.with_suffix(ext))
    job = dict(board=str(pcb), layers=layers, profile=str(source/'profile.json'),
               grid='', critical='', routing='', place=True, rotate=True, escape=True,
               adaptive=layers==8, auto_grid=True, signal_layers=['F.Cu',inner,'B.Cu'],
               seed=42, route=True, reroute=False, optimize=True,
               race=dict(seeds='42, 7', workers=2, goal='balanced'))
    (tmp_path/'job.json').write_text(json.dumps(job))
    subprocess.run([sys.executable,'-B',ROOT/'src/gui_worker.py','run',tmp_path],
                   check=True, timeout=300)
    race = json.loads((tmp_path/'race.json').read_text())
    assert race['finished'] and race['winner'] in (7,42)
    assert {r['seed'] for r in race['rows']} == {7,42}
    for row in race['rows']:
        assert row['state']=='ok' and '/optimized/' in row['folder']
        assert row['opens']==row['errors']==row['parity']==0
        result = k.LoadBoard(str(tmp_path/row['pcb']))
        assert result.GetCopperLayerCount()==layers
        cap = result.FindFootprintByReference("C1")
        assert k.ToMM(cap.GetPosition())[0]<110 and cap.GetOrientationDegrees()%180==90
        used = {k.LayerName(t.GetLayer()) for t in result.GetTracks() if t.GetClass()!='PCB_VIA'}
        assert inner in used and used <= set(job['signal_layers'])
        assert result.FindFootprintByReference('J1').GetPosition()==board.FindFootprintByReference('J1').GetPosition()


def test_stack_worker_budget():
    from seed_race import workers
    bounds = [0,0,180,148]
    slots = [workers(4,4,bounds,n,cpus=4,memory=36<<30) for n in (4,6,8)]
    assert slots[0]>slots[1]>slots[2]


@pytest.mark.parametrize('layers',[6,8])
def test_stack_wizard(tmp_path, layers):
    import os
    source = ROOT/'examples/divider'
    pcb = tmp_path/'divider.kicad_pcb'
    board = k.LoadBoard(str(source/pcb.name))
    board.SetCopperLayerCount(layers)
    board.FindFootprintByReference('C1').SetPosition(k.VECTOR2I(k.FromMM(130), k.FromMM(60)))
    k.SaveBoard(str(pcb), board, True)
    for name in ['divider.kicad_pro','divider.kicad_sch','profile.json']:
        shutil.copy2(source/name,tmp_path/name)
    script = """
import sys,time
from gui import QApplication, Window
from wizard_gui import Wizard
app=QApplication([])
def wait(fn):
    until=time.monotonic()+55
    while not fn():
        app.processEvents()
        time.sleep(.02)
        assert time.monotonic()<until
w=Window(sys.argv[1])
w.show()
wait(lambda:w.proc is None)
assert w.wizard_btn.isEnabled() and w.race_btn.isEnabled()
assert w.place.isEnabled() and w.layer_btn.isVisible()
w.place.setChecked(True)
w.route.setChecked(True)
assert w.rotate.isEnabled() and w.escape.isEnabled() and w.adaptive.isEnabled()
assert w.optimize.isEnabled() and w.optimize.isVisible()
d=Wizard(w)
d.show()
wait(lambda:d.baseline is not None)
d.action.setCurrentIndex(d.action.findData('place'))
d.goal.setCurrentIndex(1)
assert d.go.isEnabled() and d.race['seeds']=='42, 7', d.error.text()
d.reject()
w.close()
"""
    subprocess.run([sys.executable,'-B','-c',script,str(pcb)],check=True,timeout=130,
                   env=dict(os.environ,QT_QPA_PLATFORM='offscreen',
                            XDG_CONFIG_HOME=str(tmp_path),PYTHONPATH=str(ROOT/'src')))
