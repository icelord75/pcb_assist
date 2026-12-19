import json
from pathlib import Path
import pytest
from solder_export import export_board, instruction_for

ROOT=Path(__file__).resolve().parents[1]


@pytest.fixture
def helper(tmp_path):
    (tmp_path/'solder-helper').mkdir()
    (tmp_path/'solder.html').write_text("<!--BOARD-->")
    (tmp_path/'solder-helper/export_board.py').write_text("""
import json
LIST='solder-projects.js'
def export(path,settings):
    return dict(settings,format=1,parts=[dict(ref="D1",dnp=False,polar=dict(type="check"))],orders=[])
def dump(data):
    return json.dumps(data)
def add_to_list(root,folder,board,title):
    from pathlib import Path
    p=Path(root)/LIST
    entries=json.loads(p.read_text()) if p.exists() else []
    entries.append([folder,board,title])
    p.write_text(json.dumps(entries))
""")
    return tmp_path


def test_variants(helper):
    src=helper/'a.kicad_pcb'
    src.write_text('abc')
    cfg=src.with_suffix('.solder.json')
    cfg.write_text('{"id":"original","title":"Test"}')
    result=helper/'run'/src.name
    result.parent.mkdir()
    result.write_text('xyz')
    assert instruction_for(result,src)==cfg
    def save(board):
        return export_board(helper,board,helper/'out',cfg,False)
    a,b,c=save(src),save(src),save(result)
    assert a['id']==b['id']!='original' and c['id']!=b['id']
    assert a['check']==['D1'] and a['title']=='Test'
    assert not (helper/'solder-projects.js').exists()
    assert cfg.read_text()=='{"id":"original","title":"Test"}'
    assert a['html']!=b['html'] and Path(a['html']).is_file()
    assert not src.with_suffix('.solder.js').exists()


def test_catalog_backup(helper):
    index=helper/'solder-projects.js'
    index.write_text('[]')
    board=helper/'a.kicad_pcb'
    board.write_text('abc')
    result=export_board(helper,board,helper/'out',None,True)
    folder,stem,title=json.loads(index.read_text())[0]
    assert (helper/folder/(stem+'.kicad_pcb')).read_text()=='abc'
    assert json.loads((helper/folder/(stem+'.solder.json')).read_text())['id']==result['id']
    assert next(helper.glob(index.name+'.bak-*')).read_text()=='[]'
    (helper/'solder.html').write_text('bad')
    with pytest.raises(ValueError):
        export_board(helper,board,helper/'out',None,True)
    assert len(json.loads(index.read_text()))==1


def test_export_dialog(helper):
    import os
    import subprocess
    import sys
    pytest.importorskip('PyQt6')
    script="""
from gui import *
from PyQt6.QtTest import QTest
from solder_gui import ExportDialog
app=QApplication([])
root=Path(sys.argv[1])
w=Window()
w.show()
def wait(predicate):
    for _ in range(500):
        QTest.qWait(20)
        if predicate(): return
    raise AssertionError('UI timeout')
wait(lambda:not w.proc)
assert w.solder.isEnabled()
w.output=root/'out'
for language in ('RU','EN'):
    w.switch(language)
    w.result=root/"copy.kicad_pcb"
    w.result.write_text("test")
    d=ExportDialog(w)
    d.show()
    assert Path(d.boards.currentData())==w.result
    d.boards.setCurrentIndex(1)
    assert Path(d.boards.currentData())==w.src
    assert not d.catalog.isChecked()
    d.root.setText(str(root))
    d.run.click()
    wait(lambda:d.isEnabled())
    assert d.open.isVisible() and 'D1' in d.status.text(), d.status.text()
    d.reject()
    assert not d.isVisible()
    w.result=None
"""
    subprocess.run([sys.executable,'-B','-c',script,str(helper)],cwd=ROOT,timeout=40,check=True,
                   env=dict(os.environ,QT_QPA_PLATFORM='offscreen',XDG_CONFIG_HOME=str(helper)))


def test_bundled_catalog_is_separate(tmp_path):
    from solder_export import BUNDLED
    demo=BUNDLED/'solder-projects.js'
    initial=demo.read_bytes()
    board=ROOT/'examples/divider/divider.kicad_pcb'
    one=export_board(BUNDLED,board,tmp_path,None,False)
    assert one['fit']==4
    assert 'id="embedded"' in Path(one['html']).read_text()
    catalog=tmp_path/'solder-catalog'
    assert not catalog.exists()
    two=export_board(BUNDLED,board,tmp_path,None,True)
    assert Path(two['html']).is_relative_to(catalog/'solder-exports')
    assert (catalog/'solder.html').is_file()
    assert 'divider' in (catalog/'solder-projects.js').read_text()
    assert demo.read_bytes()==initial
