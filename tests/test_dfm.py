from pathlib import Path
import json
import pytest
import dfm
import fabrication as fab

ROOT = Path(__file__).resolve().parents[1]
PROFILES = {p['id']:p for p in fab.profiles()}
DEMO = ROOT/'examples/divider/divider.kicad_pcb'


def test_profiles():
    assert len(PROFILES)==27
    for p in PROFILES.values():
        assert p['trace_mm']>0 and p['gap_mm']>0
        if p['id'].startswith('rezonit'):
            assert p['edge_mm']==.25 and p['npth_mm']==.5
            assert ('inner_hole_mm' in p)==(p['layers']==[4])
            assert dfm.aspect(p,2.001)==7
            assert dfm.aspect(p,2.5)==7
            assert dfm.aspect(p,2.501)==5
            assert dfm.aspect(p,2)==(10 if p['id'].endswith('adv') else 7)


def test_findings(tmp_path):
    r = dict(errors=[], warnings=[], profile=PROFILES['jlcpcb-2-1'])
    dfm.minimum(r,'trace_mm',.1,'<trace>',[1,-2])
    assert not r['errors']
    dfm.minimum(r,'trace_mm',.099,'<trace>',[1,-2])
    assert r['errors'] and r['findings'][0]['points']==[[1,-2]]
    dfm.coverage(r)
    assert 'edge_mm' in r['missing']
    dfm.write_report(tmp_path,r)
    page=(tmp_path/'dfm.html').read_text()
    assert '&lt;trace&gt;' in page and '<trace>' not in page


def test_no_zip_and_opens(tmp_path):
    original=DEMO.read_bytes()
    r=fab.export(DEMO,tmp_path,'rezonit-2-18-adv',dfm_only=True)
    assert r['errors'] and r['complete'] and not list(tmp_path.glob('*.zip'))
    assert any(f['source']=='DRC' and f['points'] for f in r['findings'])
    assert (tmp_path/'dfm.html').exists() and (tmp_path/'clearance.json').exists()
    assert original==DEMO.read_bytes()


def test_process_gate_and_template(tmp_path,monkeypatch):
    # A clean routed fixture is covered in test_fabrication. Here make sure
    # a process-only failure reaches the export gate, even without opens.
    import assist
    import subprocess
    real=subprocess.run
    def runner(cmd,**kw):
        result=real(cmd,**kw)
        if cmd[:3]==['kicad-cli','pcb','drc'] and '--save-board' in cmd:
            path=Path(cmd[cmd.index('-o')+1])
            data=json.loads(path.read_text())
            data.update(violations=[],unconnected_items=[],schematic_parity=[])
            path.write_text(json.dumps(data))
        return result
    monkeypatch.setattr(subprocess,'run',runner)
    monkeypatch.setattr(fab,'plot',lambda *args:pytest.fail('DFM failed but plot was called'))
    p=dict(PROFILES['jlcpcb-2-1'],npth_mm=10,plated_mm=10)
    monkeypatch.setattr(fab,'profiles',lambda:[p])
    r=fab.export(DEMO,tmp_path,p['id'])
    assert r['complete'] and any(f['rule']=='plated_mm' for f in r['findings'])
    assert not list(tmp_path.rglob('*.zip'))


def test_window_roles(tmp_path):
    import os,sys,subprocess
    pytest.importorskip('PyQt6')
    code="""
import sys,hashlib
from pathlib import Path
from PyQt6.QtWidgets import QApplication,QWidget,QComboBox
from types import SimpleNamespace
from fabrication_gui import FabricationDialog
app=QApplication([])
w=QWidget()
w.src=Path(sys.argv[1])
w.result=Path(sys.argv[2])
w.result.write_bytes(b'test')
w.t=lambda ru,en:en
w.side=QComboBox()
w.side.addItem('All','*')
w.side.addItem('B','B.Cu')
shown=[]
w.show_board=shown.append
w.canvas=SimpleNamespace(focus=lambda x,y:shown.append((x,y)))
for path in [w.src,w.result]:
 d=FabricationDialog(w)
 d.show()
 d.root=path.parent
 d.boards.setCurrentIndex(d.boards.findData(str(path)))
 d.show_results(dict(source=str(path),source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
       findings=[dict(source='DFM',level='errors',rule='trace_mm',detail='/DATA',points=[[1,-2]],layer='B.Cu')]))
 d.groups.setCurrentIndex(1)
 d.query.setText('nothing')
 assert d.results.count()==0
 d.query.setText('data')
 assert d.results.count()==1
 d.locate(d.results.item(0))
 assert w.side.currentData()=='B.Cu'
assert shown==[True,(1,-2),False,(1,-2)]
"""
    subprocess.run([sys.executable,'-B','-c',code,DEMO,tmp_path/'result.kicad_pcb'],
                   env=dict(os.environ,QT_QPA_PLATFORM='offscreen'),check=True,timeout=30)


def test_sheet_on_another_drive(tmp_path, monkeypatch):
    """Windows has no relative path from one drive to another."""
    import dfm
    pcb=tmp_path/'a.kicad_pcb'
    pcb.write_text('')
    pcb.with_suffix('.kicad_sch').write_text('(kicad_sch (sheet (property "Sheetfile" "/other/drive/x.kicad_sch")))')
    real=dfm.os.path.relpath
    def relpath(path,start):
        if not str(path).startswith(str(tmp_path)):
            raise ValueError("path is on mount 'E:', start on mount 'C:'")
        return real(path,start)
    monkeypatch.setattr(dfm.os.path,'relpath',relpath)
    monkeypatch.setattr(dfm.subprocess,'run',lambda *args,**options:dfm.subprocess.CompletedProcess(args,0))
    r=dict(findings=[],errors=[],warnings=[],notes=[])
    dfm.schematic(pcb,r)
    assert any('x.kicad_sch' in str(row) for row in r['findings'])
