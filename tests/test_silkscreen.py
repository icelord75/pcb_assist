from pathlib import Path
import pytest
import silkscreen as s
from pcbnew import F_SilkS, F_Cu, PCB_SHAPE, PCB_TEXT, SHAPE_T_SEGMENT, SHAPE_T_POLY, BOARD

DEMO=Path(__file__).resolve().parents[1]/'examples/divider/divider.kicad_pcb'


def test_limits():
    assert not s.supported({})
    assert s.supported({'silk_height_mm':1})
    assert not s.supported({'silk_stroke_mm':float('nan')})
    assert not s.supported({'silk_height_mm':0})


def test_filter():
    b=BOARD()
    obj=PCB_SHAPE(b)
    obj.SetShape(SHAPE_T_SEGMENT)
    obj.SetLayer(F_SilkS)
    assert s.eligible(obj,None)
    obj.SetLocked(True)
    assert not s.eligible(obj,None)
    obj.SetLocked(False)
    obj.SetShape(SHAPE_T_POLY)
    assert not s.eligible(obj,None)
    obj.SetLayer(F_Cu)
    assert not s.eligible(obj,None)


def test_unavailable(tmp_path):
    original=DEMO.read_bytes()
    with pytest.raises(ValueError):
        s.correct(DEMO,tmp_path/'no','jlcpcb-2-1')
    assert DEMO.read_bytes()==original
    assert not (tmp_path/'no').exists()


def test_copy_and_recheck(tmp_path):
    original=DEMO.read_bytes()
    r=s.correct(DEMO,tmp_path/'run','rezonit-2-18-adv')
    assert DEMO.read_bytes()==original
    assert 'zip' not in r and r['errors']
    board=Path(r['silk']['board'])
    assert board.parent==tmp_path/'run/corrected'
    assert next(board.parent.glob('*.bak-*')).read_bytes()==original
    with pytest.raises(ValueError,match='Unexpected changes'):
        s.verify(board,' '+original.decode(),{c['uuid']:c for c in r['silk']['changes']})
    with pytest.raises(FileExistsError):
        s.correct(DEMO,tmp_path/'run','rezonit-2-18-adv')


def test_conflicts():
    a=dict(type='silk_overlap',severity='warning',items=[dict(uuid='a'),dict(uuid='b')])
    b=dict(a,items=a['items'][::-1])
    c=dict(a,severity='error')
    assert list(s.conflicts([a],[b,b,c]))==[b,c]


def test_text_and_motion():
    b=BOARD()
    obj=PCB_TEXT(b)
    obj.SetLayer(F_SilkS)
    obj.SetText('+')
    assert not s.eligible(obj,None)
    obj.SetText('R3')
    assert s.eligible(obj,None)
    obj.SetLocked(True)
    assert not s.eligible(obj,None)
    points=s.offsets()
    assert points[0]==(0,0)
    assert max(x*x+y*y for x,y in points)==1500000**2


def test_mask_and_edge():
    import pcbnew as k
    def rect(x,y):
        p=k.SHAPE_POLY_SET()
        p.NewOutline()
        for i,j in ((0,0),(x,0),(x,y),(0,y)):
            p.Append(i,j)
        return p
    outline=rect(5000000,5000000)
    ink=rect(1000000,1000000)
    ink.Move(k.VECTOR2I(200000,200000))
    assert s.clear(ink,outline,[])
    mask=rect(400000,400000)
    assert not s.clear(ink,outline,[(mask.BBox(),mask)])
    assert not s.clear(ink,mask,[])


def test_dialog_profile_gate(tmp_path):
    import os,subprocess,sys
    code="""
from pathlib import Path
from PyQt6.QtWidgets import QApplication,QWidget
from fabrication_gui import FabricationDialog
import sys
app=QApplication([])
w=QWidget()
w.src=Path(sys.argv[1])
w.result=None
w.t=lambda ru,en:en
d=FabricationDialog(w)
assert not d.fix.isEnabled()
states=set()
for i in range(1,d.options.count()):
    d.options.setCurrentIndex(i)
    expected=bool({'silk_height_mm','silk_stroke_mm'} & d.options.currentData().keys())
    states.add(expected)
    assert d.fix.isEnabled()==expected
    d.busy(True)
    assert not d.fix.isEnabled()
    d.busy(False)
    assert d.fix.isEnabled()==expected
assert states=={True,False}
d.start=lambda **kw:called.append(kw)
called=[]
d.options.setCurrentIndex(next(i for i in range(1,d.options.count()) if d.options.itemData(i)['id']=='rezonit-4-18-adv'))
d.fix.click()
assert called==[{'fix':True}]
"""
    subprocess.run([sys.executable,'-B','-c',code,DEMO],check=True,timeout=30,
                   env=dict(os.environ,QT_QPA_PLATFORM='offscreen'))


def test_transfer_whitelist():
    board='(kicad_pcb\n (fp_line\n  (stroke\n   (width 0.12))\n  (layer "F.SilkS")\n  (uuid "abc"))\n (segment (width 0.12)))'
    edits={'abc':{'text':None}}
    assert s.transfer(board,board.replace('0.12','0.15'),edits)==board.replace('0.12','0.15',1)
    with pytest.raises(ValueError):
        s.transfer(board,board.replace('F.SilkS','F.Cu'),edits)
