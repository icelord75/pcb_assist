from optimize import check_key,allow_input,protected_items
from collections import Counter
import pytest


def test_input_gate():
    issue={'type':'clearance','severity':'error','items':[dict(uuid='x',pos={'x':1,'y':2})]}
    report=dict(violations=[issue],schematic_parity=[issue],unconnected_items=[])
    assert allow_input(report,[],2)
    assert not allow_input(report,[],4)
    assert not allow_input(report,['drill'],2)
    assert not allow_input(dict(report,unconnected_items=[issue]),[],2)
    assert protected_items(report)=={'x'}
    assert check_key(issue)!=check_key(dict(issue,items=[dict(uuid='y')]))
    assert check_key(issue)!=check_key(dict(issue,items=[dict(uuid='x',pos={'x':2,'y':2})]))


def test_local_project_files(tmp_path):
    from assist import snapshot
    board=tmp_path/'a.kicad_pcb'
    board.touch()
    (tmp_path/'a-eagle-import.kicad_sym').write_text('symbols')
    (tmp_path/'empty.kicad_wks').touch()
    dst=tmp_path/'copy'
    dst.mkdir()
    snapshot(board,dst)
    assert (dst/'a-eagle-import.kicad_sym').read_text()=='symbols'
    assert (dst/'empty.kicad_wks').is_file()


def test_mask_exception_is_local():
    def bridge(item,kind='solder_mask_bridge'):
        return dict(type=kind,severity='error',items=[dict(uuid='mask'),dict(uuid=item)])
    assert check_key(bridge('a'),{'mask'})==check_key(bridge('b'),{'mask'})
    assert check_key(bridge('a'),{'other'})!=check_key(bridge('b'),{'other'})
    assert check_key(bridge('a','clearance'),{'mask'})!=check_key(bridge('b','clearance'),{'mask'})


def test_mask_fills():
    from optimize import k,same_fills
    def rect(x):
        s=k.SHAPE_POLY_SET()
        s.NewOutline()
        for a,b in ((x,0),(x+1000,0),(x+1000,1000),(x,1000)):
            s.Append(a,b)
        return {'a':s}
    assert same_fills(rect(0),rect(0))
    assert not same_fills(rect(0),rect(10))


def test_two_layer_gui(tmp_path):
    import os,sys,subprocess
    from pathlib import Path
    pytest.importorskip('PyQt6')
    subprocess.run([sys.executable,'-B','-c',"""
import time,sys
from pathlib import Path
from gui import QApplication,Window
app=QApplication([])
w=Window()
w.show()
def wait():
    end=time.monotonic()+150
    while w.proc and time.monotonic()<end:
        app.processEvents()
        time.sleep(.025)
    assert not w.proc,w.log.toPlainText()
wait()
assert w.layers==2 and w.optimize.isVisible()
w.output=Path(sys.argv[1])
w.route.setChecked(True)
w.optimize.setChecked(True)
assert w.optimize.isEnabled() and w.go.isEnabled()
w.go.click()
wait()
assert w.result and w.result.is_file(),w.log.toPlainText()
assert w.result.parent==w.root/'optimized/report'
assert w.opt_stages==['baseline','straight','vias','bends','terminals','smooth','final']
assert not w.active['drc']['opens'] and not w.active['drc']['errors']
w.close()
""",str(tmp_path)],cwd=Path(__file__).resolve().parents[1],check=True,
        env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(tmp_path)),timeout=180)
