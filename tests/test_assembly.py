import csv
import zipfile
from pathlib import Path
import pytest
import assembly as a


def test_types():
    assert a.classify(2,0,False,False,'R_0402','10k')=='SMD'
    assert a.classify(2,1,False,False,'USB','USB')=='Mixed'
    assert a.classify(0,2,False,False,'DIP','IC')=='THT'
    assert a.classify(0,0,False,False,'Edge','Gold')=='Contact'
    assert a.classify(1,0,False,False,'pad','')=='Review'
    assert a.classify(40,2,True,True,'LCD','LCD')=='Review'


def test_access():
    assert a.approach(0,0,[],.4)==8
    assert a.approach(0,0,[(-1,-1,1,1)],.4)==0
    assert 0<a.approach(0,0,[(.5,-1,1,1)],.4)<8


def test_export(tmp_path):
    import pcbnew as k
    b=k.BOARD()
    for i in range(1,6):
        f=k.FOOTPRINT(b)
        f.SetReference('R'+str(i))
        f.SetValue('1,2k')
        f.SetPosition(k.VECTOR2I_MM(i*4,10))
        f.SetDNP(i==2)
        f.SetExcludedFromBOM(i==3)
        f.SetExcludedFromPosFiles(i==4)
        for j in range(2):
            p=k.PAD(f)
            p.SetAttribute(k.PAD_ATTRIB_SMD)
            p.SetLayerSet(k.LSET.FrontMask())
            p.SetNumber(str(j+1))
            p.SetPosition(k.VECTOR2I_MM(i*4+j,10))
            f.Add(p)
        b.Add(f)
    board=tmp_path/'test.kicad_pcb'
    k.SaveBoard(str(board),b)
    old=board.read_bytes()
    target=tmp_path/'result'
    files=set(a.FILES)-{'Assembly.pdf'}
    a.export(board,target,files,'EN')
    def rows(name):
        with (target/name).open(encoding='utf-8-sig') as f:
            return list(csv.DictReader(f))
    assert rows('BOM.csv')[0]['Quantity']=='3'
    assert rows('BOM-DNP.csv')[0]['References']=='R2'
    assert [r['Ref'] for r in rows('PickPlace-SMD.csv')]==['R1','R3','R5']
    assert rows('PickPlace-Bottom.csv')==[]
    with zipfile.ZipFile(target/'Assembly.zip') as z:
        assert set(z.namelist())==files-{'Assembly.zip'}
    assert old==board.read_bytes()
    with pytest.raises(FileExistsError):
        a.export(board,target,files,'EN')


def test_solder_side_and_hidden():
    part=dict(side='top',body=(0,0,10,10),fitted=True,
              pads=[(str(i),'top',(x,y,x+1,y+1)) for i,(x,y) in enumerate(
                    [(0,0),(0,9),(9,9),(9,0),(5,5)])]+[('6','bottom',(0,0,1,1))])
    obstacle=dict(side='bottom',body=(-1,-1,2,2),pads=[],fitted=True)
    a.access([part,obstacle],.6)
    assert [r[0] for r in part['tight']]==['4','6']
    assert part['tight'][0][3] and part['tight'][1][2]==0
    obstacle['fitted']=False
    a.access([part,obstacle],.6)
    assert [r[0] for r in part['tight']]==['4']


def test_desktop_assembly(tmp_path):
    import os,subprocess,sys
    root=Path(__file__).resolve().parents[1]
    env=dict(os.environ,QT_QPA_PLATFORM='offscreen',PYTHONPATH=str(root/'src'),XDG_CONFIG_HOME=str(tmp_path))
    subprocess.run([sys.executable,'-B','-c',"""
from assembly_gui import AssemblyDialog
from PyQt6.QtWidgets import QApplication,QWidget
from pathlib import Path
import sys,zipfile
app=QApplication([])
owner=QWidget()
owner.output=Path(sys.argv[1])
owner.t=lambda ru,en:en
owner.lang='EN'
owner.result=Path('examples/divider/divider.kicad_pcb').resolve()
owner.src=Path('missing.kicad_pcb')
dialog=AssemblyDialog(owner)
assert dialog.board.currentData()==str(owner.result)
for name,check in dialog.checks.items():
    assert check.isChecked()
    check.setChecked(name=='Assembly.zip')
assert not dialog.run.isEnabled()
dialog.checks['Assembly.pdf'].setChecked(True)
dialog.run.click()
assert dialog.proc.waitForFinished(20000)
assert dialog.actions[1][0].isEnabled(),dialog.status.text()
with zipfile.ZipFile(dialog.target/'Assembly.zip') as z:
    assert z.namelist()==['Assembly.pdf']
    assert z.read('Assembly.pdf').startswith(b'%PDF')
""",str(tmp_path)],env=env,cwd=root,check=True,timeout=30)
