"""The windows for new places of the parts, without a screen: the list with its answers, a real run, its end and its table."""
import ast
import json
import os
from pathlib import Path
import re
import string
import subprocess
import sys
import time

import pytest
pytest.importorskip('PyQt6')

import replace_words
from place import k
from project_paths import SRC
from test_new_places import sample, saved
from test_replace_parts import part, sheet
from test_width_app import window
from ui_language import catalog

OPEN = """
import replace_gui
from PyQt6.QtCore import Qt,QPoint
from PyQt6.QtTest import QTest
def ask(w):
    d=replace_gui.Rearrange(w,w.job_inputs())
    d.show()
    wait(lambda:d.known or d.error.text())
    return d
def click(d,name):
    d.answer(name)
    wait(lambda:d.known)
def moving(d):
    return [n for n,r in d.rows.items() if r['moves']]
w=Window(sys.argv[1])
w.show()
wait(lambda:w.proc is None)
w.output=Path(sys.argv[1]).parent/'runs'
"""


def groups(tmp_path):
    """J1 and R1 in one group, R2 and R3 in another, R4 below U1, R5 locked, R6 alone."""
    board = sheet()
    for number, refs in enumerate((('J1', 'R1'), ('R2', 'R3'))):
        group = k.PCB_GROUP(board)
        board.Add(group)
        for n, ref in enumerate(refs):
            group.AddItem(part(board, ref, *(('Connector_JST', 'JST') if ref == 'J1' else ('Resistor_SMD', 'R_0603')), 20+20*n, 20+20*number, value='10k'))
    part(board, 'U1', 'Package_SO', 'SOIC-8', 60, 60, size=(12, 12), pads=8)
    part(board, 'R4', 'Resistor_SMD', 'R_0603', 60, 60)
    part(board, 'R5', 'Resistor_SMD', 'R_0603', 80, 20).SetLocked(True)
    part(board, 'R6', 'Resistor_SMD', 'R_0603', 80, 40)
    return saved(tmp_path, board)


def test_answers_take_their_groups_along(tmp_path):
    window(tmp_path, OPEN+"""
source=w.src.read_bytes()
assert w.replace_btn.isEnabled()
d=ask(w)
assert not d.pulse.on; d.ask(); assert d.pulse.on; wait(lambda:not d.reader); assert not d.pulse.on
assert moving(d)==['R2','R3','R4','R6','U1'] and not d.go.isEnabled() and d.checked.isEnabled(),moving(d)
assert d.items['R5'].text(0)=='🔒' and d.tree.topLevelItem(0).text(1)=='R2' and not d.again.isEnabled()
d.checked.click()
assert d.go.isEnabled()
click(d,'R3')                                    # its group stays as well, and the tick was about another list
assert moving(d)==['R4','R6','U1'] and d.fixed=={'R3'} and not d.checked.isChecked() and not d.go.isEnabled()
click(d,'R2')                                    # the other one of the group lets both go again
assert moving(d)==['R2','R3','R4','R6','U1'] and not d.fixed and not d.move
click(d,'U1')                                    # what stays keeps the part below it
assert moving(d)==['R2','R3','R6'] and d.rows['R4']['why']['code']=='shared'
click(d,'R4')
assert moving(d)==['R2','R3','R4','R6'] and d.move=={'R4'} and d.fixed=={'U1'}
d.again.click(); wait(lambda:d.known)
assert moving(d)==['R2','R3','R4','R6','U1']
click(d,'R1')                                    # the connector of the group stays
assert d.move=={'R1'} and not d.rows['J1']['moves'] and d.rows['R1']['moves']
click(d,'R1')
assert not d.move and not d.rows['R1']['moves']
click(d,'J1')                                    # who releases the connector itself takes the group along
assert d.move=={'J1','R1'} and 'обычно' in d.items['J1'].text(3)
d.again.click(); wait(lambda:d.known)
click(d,'R5')                                    # locked
assert not d.move and not d.fixed
# On the map, and in the list by its box.
at=lambda name:d.map.mapFromScene(d.map.shapes[name].rect().center())
QTest.mouseClick(d.map.viewport(),Qt.MouseButton.LeftButton,pos=at('R6')); assert not d.known; wait(lambda:d.known)
assert d.fixed=={'R6'} and d.current()=='R6'
d.items['R6'].setCheckState(0,Qt.CheckState.Checked); assert not d.known; wait(lambda:d.known)
assert not d.fixed and d.map.at(at('R4'))=='R4' and 'R4' in d.hint('R4')
for name in ('R6','U1','R2'):                    # faster than the list can follow
    d.answer(name); app.processEvents()
wait(lambda:d.known and not d.reader)
assert moving(d)==[] and d.error.text() and not d.checked.isEnabled()
d.again.click(); wait(lambda:d.known)
d.search.setText('r2'); assert [n for n,i in d.items.items() if not i.isHidden()]==['R2']
d.search.setText('закреп'); d.search.setText('KiCad'); assert [n for n,i in d.items.items() if not i.isHidden()]==['R5']
d.search.clear()
d.tries.setValue(3); d.minutes.setValue(20); click(d,'R6')
assert d.values()==dict(fixed=['R6'],move=[],tries=3,minutes=20)
d.again.click(); wait(lambda:d.known)
# An answer on its way when the next click comes is about another list.
d.answer('R6'); wait(lambda:d.reader); d.answer('J1')
d.found_=[]; wait(lambda:d.found_.append(d.known) or d.known)
assert d.rows['J1']['moves'] and not d.rows['R6']['moves'] and d.move=={'J1','R1'},(d.move,d.fixed)
folder=Path(d.folder.name); assert folder.is_dir()
d.answer('R6'); app.processEvents()
d.reject()
assert not folder.exists() and w.src.read_bytes()==source
""", groups(tmp_path))


def test_answers_about_parts_that_depend_on_others(tmp_path):
    board = sheet()
    group = k.PCB_GROUP(board)
    board.Add(group)
    for n, ref in enumerate(('J1', 'J2', 'R1')):
        group.AddItem(part(board, ref, *(('Connector_JST', 'JST') if ref != 'R1' else ('Resistor_SMD', 'R_0603')), 20+20*n, 20))
    part(board, 'J3', 'Connector_JST', 'JST', 60, 60, size=(12, 12), pads=8)
    part(board, 'R4', 'Resistor_SMD', 'R_0603', 60, 60)
    part(board, 'U1', 'Package_SO', 'SOIC-8', 30, 60, size=(12, 12), pads=8)
    group = k.PCB_GROUP(board)
    board.Add(group)
    group.AddItem(part(board, 'R2', 'Resistor_SMD', 'R_0603', 30, 60))
    group.AddItem(part(board, 'R3', 'Resistor_SMD', 'R_0603', 80, 20))
    window(tmp_path, OPEN+"""
d=ask(w)
assert moving(d)==['R2','R3','U1'],moving(d)
click(d,'J1'); click(d,'J2')                     # both connectors of a group
assert {'J1','J2','R1'}<=set(moving(d)),(moving(d),d.move)
click(d,'J3')                                    # takes along what is below it
assert 'R4' in moving(d) and 'J3' in moving(d)
click(d,'R4')                                    # which may stay all the same
assert 'R4' not in moving(d),(d.fixed,d.move)
d.again.click(); wait(lambda:d.known)
click(d,'U1'); assert moving(d)==[],moving(d)    # R2 is below it and R3 in the group of R2
click(d,'R3'); assert moving(d)==['R2','R3'],(moving(d),d.move)
d.again.click(); wait(lambda:d.known)
click(d,'R3'); click(d,'U1'); click(d,'R3')      # one click is enough, though U1 was held in between
assert moving(d)==['R2','R3'] and d.fixed=={'U1'},(moving(d),d.move)
# The wide gaps are watched unless the settings say otherwise.
safe=d.safety.text(); d.reject()
w.rule_set=dict(profile={},grid=dict(wide_gaps=False)); d=ask(w)
assert 'настройках' in d.safety.text()!=safe; d.reject()
""", saved(tmp_path, board))


def test_boards_that_cannot_be_rearranged(tmp_path):
    board = sample()
    part(board, 'R50', 'Resistor_SMD', 'R_0603', 140, 20)
    src = saved(tmp_path, board)
    window(tmp_path, OPEN+"""
for lang in ('RU','EN','DE','ZH'):
    w.language.setCurrentText(lang)
    d=ask(w)
    assert 'R50' in d.error.text() and '{' not in d.error.text() and not d.go.isEnabled() and not d.checked.isEnabled()
    d.reject()
w.language.setCurrentText('EN')
w.edits={'R1':dict(xy=[1,1],turns=0,lock=False)}; w.enable()
assert not w.replace_btn.isEnabled() and 'changes' in w.replace_btn.toolTip()
w.start(replace=dict(fixed=[],move=[]))
assert w.proc is None                            # not past the button either
w.edits={}; w.layers=4; w.enable()
assert not w.replace_btn.isEnabled() and 'two-layer' in w.replace_btn.toolTip()
w.layers=2; w.base['edges']['status']='open'; w.enable()
assert not w.replace_btn.isEnabled() and 'outline' in w.replace_btn.toolTip()
w.base['edges']['status']='ok'; w.enable()
assert w.replace_btn.isEnabled()
# The refusal of a run is an answer, no crash.
w.start(replace=dict(fixed=[],move=[],tries=1,minutes=15)); wait(lambda:w.proc is None)
assert w.phase=='refused' and w.crash is None and not w.result and w.outcome.isVisible(),w.log.toPlainText()
assert 'R50' in w.outcome.notes[0].text() and not w.outcome.pick and not w.outcome.kicad.isEnabled()
import run_history
row=run_history.entries(w.settings)[0]
assert row['state']=='refused' and not row['result'] and (Path(row['folder'])/'replace.json').is_file()
""", src)


def test_a_whole_run_and_its_table(tmp_path):
    window(tmp_path, OPEN+"""
source=w.src.read_bytes()
assert not w.busy.isVisible()
w.start(replace=dict(fixed=['R9'],move=[],tries=1,minutes=15))
w.usual=(1,3)
work=w.root; stages=[]; heads=set()
def over():
    if w.phase=='replace' and w.replace_stage not in stages: stages.append(w.replace_stage); assert w.progress.isVisible() and w.summary.text()
    if w.proc and w.phase=='replace':
        heads.add(w.busy.head.text()); assert w.busy.isVisible() and w.busy.pulse.timer.isActive() and w.busy.stop.isEnabled()
    return w.proc is None
wait(over)
assert w.phase in ('done','kept') and w.crash is None,w.log.toPlainText()
assert 'places' in stages and 'route' in stages,stages
assert not w.busy.isVisible() and not w.busy.pulse.timer.isActive()
assert any('готово 0 из 2' in h for h in heads) and len(heads)>=4,heads
assert 'обычно от 1 до 3 мин' in w.busy.note.text() and 'Шаг' in w.busy.note.text() and '{' not in w.busy.note.text(),w.busy.note.text()
assert w.root.is_relative_to(w.output) and not work.exists()
o=w.outcome
assert o.isVisible() and set(o.pick)>={None,0} and w.variants_btn.isVisible() and w.src.read_bytes()==source
assert not (w.root/'replace').exists() and sum(f.stat().st_size for f in w.root.rglob('*') if f.is_file())<2e7
for number in o.boards:
    o.pick[number].click()
    assert w.result==o.board() and w.result.is_file() and w.active['traces'] and w.canvas.data is w.active and w.html.isEnabled() and o.kicad.isEnabled()
    data=json.loads((w.report/'metrics.json').read_text())
    assert data['base']['traces']==w.base['traces'][:len(data['base']['traces'])] or len(data['base']['traces'])==len(w.base['traces'])
    where=lambda b,n:b['parts'][n]['xy']
    assert where(w.active,'R9')==where(w.base,'R9') and where(w.active,'J1')==where(w.base,'J1')
opened=[]
w.open_pcb=opened.append; o.kicad.click(); assert opened==[w.result]
o.pick[None].click()
assert w.result is None and len(w.active['traces'])==len(w.base['traces']) and not w.html.isEnabled() and not o.kicad.isEnabled()
o.close(); w.variants_btn.click(); assert w.outcome is not o and w.outcome.isVisible()
w.outcome.pick[0].click(); w.language.setCurrentText('EN')
o=w.outcome; assert o.pick[None].text()=='Your board' and o.number==0 and w.result==o.board()
w.language.setCurrentText('RU')
o=w.outcome; o.pick[None].click(); report=o.boards[0]['board']; metrics=(w.root/report).parent/'metrics.json'
metrics.rename(metrics.with_suffix('.away')); said=[]; import gui; gui.QMessageBox.warning=lambda *a:said.append(a)
o.pick[0].click(); assert said and w.result is None
metrics.with_suffix('.away').rename(metrics)
board=w.root/report; board.rename(board.with_suffix('.away')); o.pick[0].click(); assert w.result is None and len(said)==1
board.with_suffix('.away').rename(board)
import run_history
row=run_history.entries(w.settings)[0]; assert row['state']==w.phase
root=w.root
w.load_board(w.src); wait(lambda:w.proc is None)
assert w.replaced is None and w.outcome is None and not w.variants_btn.isVisible()
w.show_outcome(root)                             # from the history the boards can be opened only
w.outcome.pick[0].click(); assert w.result is None and w.outcome.board().is_file()
""", saved(tmp_path, sample()))


@pytest.mark.skipif(os.name == 'nt', reason='looks into /proc')
def test_the_run_ends_with_an_application_that_crashed(tmp_path):
    src, root = saved(tmp_path, sample()), tmp_path/'run'
    root.mkdir()
    (root/'job.json').write_text(json.dumps(dict(board=str(src), layers=2, seed=7, profile='', grid='', critical='', routing='', edits={}, sha256='',
                                                 place=False, route=False, optimize=False, replace=dict(fixed=[], move=[], tries=2, minutes=15))))
    application = subprocess.Popen([sys.executable, '-c', '''
import subprocess,sys
subprocess.Popen([sys.executable,'-B','-u',*sys.argv[1:]],stdout=sys.stdout,stderr=subprocess.STDOUT,start_new_session=True).wait()''',
                                    str(SRC/'gui_worker.py'), 'run', str(root)], stdout=subprocess.PIPE, text=True)

    def alive():
        found = []
        for p in Path('/proc').iterdir():
            try:
                if p.name.isdecimal() and str(root) in (p/'cmdline').read_bytes().decode(errors='replace')+' '+os.readlink(p/'cwd'):
                    found.append(p.name)
            except OSError:
                pass
        return found
    said = []
    for line in application.stdout:
        said.append(line)
        if '"route"' in line:
            break
    assert '"route"' in said[-1], ''.join(said)
    end = time.monotonic()+20
    while len(alive()) < 4 and time.monotonic() < end:                  # the routes have started
        time.sleep(.05)
    assert len(alive()) >= 4
    application.kill()
    end = time.monotonic()+10
    while alive() and time.monotonic() < end:
        time.sleep(.2)
    assert not alive()


@pytest.mark.skipif(os.name == 'nt', reason='looks into /proc')
@pytest.mark.parametrize('stage', ['places', 'own', 'route', 'close'])
def test_nothing_survives_the_stop(tmp_path, stage):
    window(tmp_path, OPEN+"""
def alive():
    found=[]
    for p in Path('/proc').iterdir():
        try:
            if p.name.isdecimal() and str(work.parent) in (p/'cmdline').read_bytes().decode(errors='replace')+' '+os.readlink(p/'cwd'):
                found.append((p.name,(p/'cmdline').read_bytes()[:200]))
        except OSError: pass
    return found
source=w.src.read_bytes(); stage=sys.argv[2]
w.start(replace=dict(fixed=[],move=[],tries=2,minutes=15)); work=w.root
wait(lambda:w.phase=='replace' and w.replace_stage==(stage if stage!='close' else 'route') or w.proc is None)
assert w.proc and alive(),w.log.toPlainText()
time.sleep(.3)
if stage=='close': w.close()
else: w.busy.stop.click(); assert w.stopping and not w.busy.stop.isEnabled() and w.busy.head.text()=='Останавливаю…'
wait(lambda:w.proc is None)
end=time.monotonic()+10
while alive() and time.monotonic()<end: time.sleep(.2)
assert not alive(),alive()
assert w.phase=='stopped' and not w.replaced and not w.result and w.crash is None and w.src.read_bytes()==source
if stage=='close': wait(lambda:not w.isVisible())
""", saved(tmp_path, sample()), stage)


def result(**more):
    """A replace.json with everything the table can show."""
    one = dict(length=900.5, vias=12, routed_vias=10, narrowest=.25, small_vias=1, loose=0, opens=0, parity=0, issues=0, errors=dict(copper={}, fixed=[], hidden=[]),
               classes={'Default': dict(length=900, below=3.2, minimum=.2)}, nets={})
    return dict(source='/x/b.kicad_pcb', own=dict(one, length=1000), present=dict(one, board='variants/0/b.kicad_pcb'), chosen=None, answers=dict(tries=2), removed=dict(zone_vias=7), tries=[
        dict(number=1, why=dict(code='longer', new=1010.25, old=1000.5), routed=dict(one, length=1010.25, board='variants/1/b.kicad_pcb')),
        dict(number=2, beaten_why=dict(code='own_vias', new=14, old=12), routed=dict(one, vias=14, board='variants/2/b.kicad_pcb')),
        dict(number=3, why=dict(code='router', text='no way'), routed=dict(failed='no way')), dict(number=4)]) | more


def test_every_outcome_has_its_words(tmp_path):
    cases = dict(ours=result(outcome='ours'), stays=result(outcome='stays', own=None, gaps_why=dict(code='gaps_unknown', cause=dict(code='gaps_open', count=2))),
                 best=result(outcome='recommended', chosen=1, changed=True), bare=result(outcome='recommended', chosen=1, compared=False), refused=dict(source='/x/b.kicad_pcb', outcome='refused', why=dict(code='layers', count=4)),
                 early=dict(source='/x/b.kicad_pcb', outcome='stays', own=None, chosen=None, tries=[dict(number=1, why=dict(code='poor', share=.985))]))
    for name, data in cases.items():
        (tmp_path/name).mkdir()
        (tmp_path/name/'replace.json').write_text(json.dumps(data))
    window(tmp_path, OPEN+"""
root=Path(sys.argv[2]); told={}
for lang in ('RU','EN','DE','ZH'):
    w.language.setCurrentText(lang)
    for name in ('ours','stays','best','bare','refused','early'):
        o=replace_gui.Outcome(w,root/name)
        texts=[o.advice.text(),*(n.text() for n in o.notes),*(r.text() for r in o.reasons)]
        assert all(t and '{' not in t for t in texts),texts
        told[lang,name]=texts
        assert bool(o.pick)==(name not in ('refused','early')) and not o.kicad.isEnabled()  # their files do not exist here
    assert len({tuple(told[lang,n]) for n in ('ours','stays','best','bare','refused','early')})==6
assert told['RU','ours']!=told['EN','ours']!=told['DE','ours']!=told['ZH','ours']
o=replace_gui.Outcome(w,root/'ours'); assert o.cells[None,'length'].text()=='1000' and o.cells[0,'length'].styleSheet()
o=replace_gui.Outcome(w,root/'bare'); assert o.cells[None,'length'].text()=='1000' and not any(c.styleSheet() for c in o.cells.values())
w.language.setCurrentText('RU')
o=replace_gui.Outcome(w,root/'ours')
assert o.cells[0,'below'].text()=='3,2' and any('1010,2' in r.text() and '1000,5' in r.text() for r in o.reasons),[r.text() for r in o.reasons]
assert any('7' in n.text() for n in o.notes) and len(o.reasons)==4
""", saved(tmp_path, sample()), tmp_path)


def test_the_advice_claims_only_what_was_compared(tmp_path):
    one = result()['present']
    lost = dict(failed='no', why=dict(code='router', text='no path'), unroutable=True)
    late = dict(failed='no', why=dict(code='time'))
    never = [dict(number=n, why=dict(code='no_present', cause=dict(code='time')), routed=one) for n in (1, 2)]
    cases = dict(lonely=result(outcome='recommended', chosen=1, compared=False, present=lost), worse=result(outcome='ours', compared=True, present=lost),
                 open=result(outcome='stays', compared=True, present=late, tries=never), stays=result(outcome='stays', compared=True), gone=result(outcome='stays', present={}, compared=True),
                 unknown=result(outcome='ours', compared=False, own=None), cut=result(outcome='stays', compared=True, tries=[dict(number=1, why=dict(code='cut', types='x'), routed=one)]),
                 even=result(outcome='ours', compared=True, own=dict(one, vias=14, routed_vias=10), tries=[dict(number=1, beaten_why=dict(code='own_vias', new=14, old=10), routed=dict(one, vias=14, routed_vias=14))]),
                 bare=result(outcome='recommended', chosen=1, compared=False, own=dict(result()['own'], length=0), gaps_off=True, present=dict(one, small_vias=5)),
                 current=result(outcome='recommended', chosen=1, compared=True, tries=[dict(number=1, routed=dict(one, vias=14, routed_vias=9, small_vias=2)), dict(number=2, routed=one)]))
    for name, data in cases.items():
        (tmp_path/name).mkdir()
        (tmp_path/name/'replace.json').write_text(json.dumps(data))
    window(tmp_path, OPEN+"""
w.language.setCurrentText('EN'); told={}
for root in (Path(sys.argv[2])/n for n in ('lonely','worse','open','stays','gone','unknown','cut','even','bare','current')):
    o=told[root.name]=replace_gui.Outcome(w,root); o.said=' '.join(x.text() for x in (o.advice,*o.notes,*o.reasons))
verdicts={n:o.verdict() for n,o in told.items()}
assert verdicts==dict(lonely='lonely',worse='worse',open='open',stays='stays',gone='stays',unknown='open',cut='open',even='ours',bare='alone',current='recommended'),verdicts
assert 'Give more time' in told['open'].said and 'Give more time' not in told['stays'].said
assert 'no tracks' in told['bare'].said and 'turn this off' in told['bare'].said and 'weak places' not in told['bare'].said
assert '#ffb38a' in told['even'].cells[1,'vias'].styleSheet()
o=told['current']; assert 'weak places' in o.said and 'new 1 is better' in o.said
assert '#73e4ca' in o.cells[1,'vias'].styleSheet()       # 9 of 14 are of the router, the board of the user has 10
assert 'you asked for 2' in told['stays'].said and not any('others were enough' in o.said for o in told.values())
""", saved(tmp_path, sample()), tmp_path)


def test_every_reason_is_translated():
    known, form = catalog(), string.Formatter()
    fields = lambda text: sorted((name, spec) for _, name, spec, _ in form.parse(text) if name)  # noqa: E731
    assert replace_words.RU.keys() == replace_words.TEXT.keys()
    for code, text in replace_words.TEXT.items():
        assert fields(replace_words.RU[code]) == fields(text), code
        assert text in known and all(fields(other) == fields(text) for other in known[text]), code
    tree = ast.parse((SRC/'replace_gui.py').read_text(encoding='utf-8'))
    tables = {node.targets[0].id: ast.literal_eval(node.value) for node in ast.walk(tree) if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') in ('STAGES', 'ADVICE', 'LINES')}
    assert len(tables) == 3
    for table in tables.values():
        for *_, ru, en in table.values() if isinstance(table, dict) else table:
            assert en in known and re.search('[а-яё]', ru), en
    said = {node.args[0].value for path in SRC.glob('*.py') for node in ast.walk(ast.parse(path.read_text(encoding='utf-8')))
            if isinstance(node, ast.Call) and getattr(node.func, 'id', '') == 'say' and isinstance(node.args[0], ast.Constant)}
    assert said <= replace_words.TEXT.keys()


def test_a_closed_outline_leads_to_the_result(tmp_path):
    """The run closes the outline in its result only. The button must say so instead of asking for the same again."""
    board = sample()
    whole = next(d for d in board.GetDrawings() if d.GetLayer() == k.Edge_Cuts)
    corners = whole.GetRectCorners()
    board.Delete(whole)
    for n, corner in enumerate(corners):
        line = k.PCB_SHAPE(board, k.SHAPE_T_SEGMENT)
        line.SetLayer(k.Edge_Cuts)
        line.SetStart(corner)
        line.SetEnd(corners[(n+1) % 4]+k.VECTOR2I(0 if n else 12000, 0))  # 12 µm past the corner
        board.Add(line)
    window(tmp_path, OPEN+"""
from PyQt6.QtWidgets import QFileDialog
w.language.setCurrentText('EN')
source=w.src.read_bytes(); offered=[]
QFileDialog.getOpenFileName=lambda parent,title,start,kinds:(offered.append(Path(start)) or (start if start.endswith('.kicad_pcb') else ''),'')
assert w.base['edges']['status']=='ready' and w.repair.isChecked()
assert not w.replace_btn.isEnabled() and 'Close gaps on copy' in w.replace_btn.toolTip(),w.replace_btn.toolTip()
w.choose(); assert offered==[w.src.parent]
for box in (w.place,w.route): box.setChecked(False)
w.go.click(); wait(lambda:w.proc is None)
assert w.result and w.result.is_file(),w.log.toPlainText()
assert not w.replace_btn.isEnabled()
seen=set()
for lang in ('RU','DE','ZH','EN'):
    w.language.setCurrentText(lang); seen.add(w.replace_btn.toolTip())
assert len(seen)==4 and 'choose the result' in w.replace_btn.toolTip(),seen
result=w.result; w.choose(); wait(lambda:w.proc is None)
assert offered[-1]==result and w.src==result.resolve() and w.base['edges']['status']=='ok'
assert w.replace_btn.isEnabled(),w.replace_btn.toolTip()
w.choose(); assert offered[-1]==w.src.parent       # nothing left to offer
""", saved(tmp_path, board))
