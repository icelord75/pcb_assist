"""The questions about important nets in the desktop app, from a board without a track to the routed copy."""
import json
import sys

import pytest
pytest.importorskip('PyQt6')

from test_width_app import window

OPEN = """
from important_gui import Questions
from PyQt6.QtTest import QTest
from PyQt6.QtCore import QLocale,Qt
def ask(w,saved=None,chosen=None,grid=None):
    d=Questions(w,w,w.base,saved or {},chosen or {},grid or {})
    wait(lambda:d.facts or d.error.text())
    assert d.facts,d.error.text()
    return d
def pick(row,value):
    row.answer.setCurrentIndex(next(i for i in range(row.answer.count()) if row.answer.itemData(i)==value))
w=Window('examples/divider/divider.kicad_pcb')
wait(lambda:w.proc is None)
"""


def test_answers_become_widths_on_a_board_without_tracks(tmp_path):
    window(tmp_path, OPEN+"""
assert not w.base['traces'] and w.power_btn.isEnabled() and not w.signals_btn.isEnabled()
for lang in ('RU','EN','DE','ZH'):
    w.language.setCurrentText(lang)
    d=ask(w)
    assert [list(r.items) for r in d.rows]==[['/VIN']] and d.go.isEnabled()
    assert '{' not in d.rows[0].item.text(1)
    d.apply()
    assert d.result_answers['nets']=={'/VIN':'unknown'} and d.result_widths=={}  # nothing answered, nothing changed
d=ask(w)
row=d.rows[0]
pick(row,3)
assert row.width.value()==1.35 and d.answers()['nets']=={'/VIN':{'amps':3}}
d.copper.setValue(70)
assert row.width.value()==.7
d.rise.setValue(30)
assert row.width.value()<.7
d.copper.setValue(35); d.rise.setValue(10)
pick(row,.5)
assert row.width.value()==.2 and row.item.text(4)  # the class is wider than needed
d.apply()
assert d.result_widths=={} and d.result_answers['nets']=={'/VIN':{'amps':.5}}
d=ask(w); row=d.rows[0]
pick(row,'amps'); row.amps.setValue(30)
assert row.item.text(4).startswith('33 ') and row.width.value()==0,row.item.text(4)
row.width.setValue(1.2)  # typed over
assert row.value()=={'width_mm':1.2} and row.answer.currentData()=='width'
d.names.setEditText('/MID'); d.add_net()
d.names.setEditText('/VIN'); d.add_net()
d.names.setEditText('nonsense'); d.add_net()
assert [list(r.items) for r in d.rows]==[['/VIN'],['/MID']] and 'nonsense' in d.error.text()
pick(d.rows[1],1)
d.apply()
assert d.result_widths=={'/VIN':1.2,'/MID':.3},d.result_widths
again=ask(w,d.result_answers,d.result_widths)
assert again.answers()==d.result_answers
again=ask(w,d.result_answers,{'/VIN':2.0})  # changed by hand since
assert again.answers()['nets']=={'/VIN':{'width_mm':2.0},'/MID':{'amps':1}}
fine={'/VIN':.2032,'/MID':.0014}
again=ask(w,{},fine); again.apply()
assert again.result_widths==fine  # nothing touched, nothing rounded
again=ask(w,{},{'/RET':1.0})  # a width from elsewhere takes no check mark from the others
assert again.rows[0].checked()==['/VIN']
again.rows[0].item.setCheckState(0,again.rows[0].item.checkState(0).Unchecked)
pick(again.rows[0],3)  # an answer is meant to count
assert again.answers()['nets']=={'/VIN':{'amps':3},'/RET':{'width_mm':1.0}}
for locale in ('ru_RU','de_DE','en_US'):  # the point and the comma are the same
    QLocale.setDefault(QLocale(locale))
    d=ask(w); d.show(); row=d.rows[0]
    for typed in ('1.5','1,5'):
        pick(row,'amps'); row.amps.selectAll(); QTest.keyClicks(row.amps,typed)
        row.amps.interpretText(); assert row.value()=={'amps':1.5},(locale,typed,row.value())
        pick(row,'width'); row.width.selectAll(); QTest.keyClicks(row.width,typed)
        row.width.interpretText(); assert row.value()=={'width_mm':1.5},(locale,typed,row.value())
d=ask(w); d.show(); row=d.rows[0]
for field,typed,least,most in ((row.amps,'40',1,35),(row.width,'12.5',0,10),(d.copper,'700',35,500),(d.rise,'200',10,100)):
    pick(row,'amps' if field is row.amps else 'width')  # Qt would drop the last digit and take 4 for 40
    field.setValue(least); d.error.clear()
    field.selectAll(); QTest.keyClicks(field,typed)
    d.apply()
    assert d.isVisible() and field.value()==most and d.error.text(),(typed,field.value())
row.width.setValue(.8); d.copper.setValue(35); d.rise.setValue(10)
row.width.selectAll(); QTest.keyClick(row.width,Qt.Key.Key_Delete); QTest.mouseClick(d.go,Qt.MouseButton.LeftButton)
assert not d.isVisible() and d.result_widths=={} and d.result_answers['nets']=={'/VIN':'usual'}  # an emptied field takes the width away
d=ask(w); row=d.rows[0]; d.layers=4; pick(row,3); d.update_rows()
d.given['copper']['inner']=35; d.update_rows()
assert '1.35' in row.item.text(4).replace(',','.') and row.width.value()>1.35,row.item.text(4)
pick(row,'amps'); row.amps.setValue(8)
assert '5.' in row.item.text(4).replace(',','.') and row.width.value()==0,row.item.text(4)
again=ask(w,{'nets':{'/VIN':'nonsense'}})
assert again.error.text() and again.answers()['nets']=={'/VIN':'unknown'}
""")


def test_a_row_comes_apart(tmp_path):
    window(tmp_path, OPEN+"""
d=Questions(w,w,w.base,{},{'GND':1.0,'GONE':1.0},{})
d.search.finished.disconnect(d.found)
why=lambda code:[dict(code=code,part='D1',net='A')]
d.start(dict(all=['A','B','C','Z'],classes={},drawn={},pins='board',others=['GND'],follows=True,copper=dict(outer=35,inner=None,known=True),
    nets=[dict(nets=['A','B','C'],confidence='high',reasons=dict(A=why('supply'),B=why('fuse'),C=why('path')),fuses=[dict(part='F1',amps=2.5),dict(part='F2',amps=3)])]))
row=d.rows[0]
assert 'GONE' in d.error.text() and 'GND' not in d.error.text()
d.apply()
assert d.result_widths=={'GND':1.0}  # nobody is asked about it, so it stays
assert row.checked()==['A','B'] and 'F1' in [row.answer.itemText(i) for i in range(row.answer.count()) if row.answer.itemData(i)==2.5][0]
assert sum(row.answer.itemData(i)==3 for i in range(row.answer.count()))==1
pick(row,2.5)
d.tree.setCurrentItem(row.item)
assert not d.split.isEnabled()
d.tree.setCurrentItem(row.items['C'])
assert d.split.isEnabled()
d.split_net()
assert [list(r.items) for r in d.rows]==[['A','B'],['C']]
pick(d.rows[1],'usual')
assert d.answers()['nets']=={'A':{'amps':2.5},'B':{'amps':2.5},'C':'usual'}
d.rows[0].item.setCheckState(0,d.rows[0].item.checkState(0).Unchecked)
assert d.answers()['nets']=={'C':'usual'}
""")


def test_questions_switch_the_class_widths_on(tmp_path):
    window(tmp_path, OPEN+"""
off=dict(class_widths=False)
d=ask(w,grid=off)
assert not d.classes.isHidden()
d.apply()
assert not d.widen  # nothing asked for
d=ask(w,grid=off); pick(d.rows[0],3); d.apply()
assert d.widen
d=ask(w,grid=off); pick(d.rows[0],3); d.classes.setChecked(False); d.apply()
assert not d.widen and d.result_widths=={'/VIN':1.35}
assert not ask(w,d.result_answers,d.result_widths,off).classes.isChecked()  # and is not asked into it the next time
w.base['net_classes']={}
d=Questions(w,w,w.base,{},{},off)
wait(lambda:d.facts)
d.facts['classes']={'/VIN':2.0}
pick(d.rows[0],3); d.apply()
assert d.widen and d.result_widths=={}  # the class does it, so the class has to count
assert ask(w).classes.isHidden()
""")


def test_answers_reach_the_run_of_the_wizard(tmp_path):
    window(tmp_path, OPEN+"""
import important_gui
from wizard_gui import Wizard,typed_widths
assert typed_widths(' A=1, A,B=0.5,C=x=2 ',{'A','A,B','C=x'})=={'A':1,'A,B':.5,'C=x':2}
assert typed_widths(', A=1, , C=x=2,,',{'A','C=x'})=={'A':1,'C=x':2}  # entries deleted in between
class Quick(Questions):
    def exec(self):
        wait(lambda:self.facts)
        pick(self.rows[0],answer)
        self.apply()
        return self.result()
important_gui.Questions=Quick
z=Wizard(w)
wait(lambda:z.baseline is not None)
assert z.power.isHidden()
assert z.go.isEnabled(),z.error.text()
answer=3
z.currents.click()
assert not z.power.isHidden() and z.power.text()=='/VIN=1.35' and z.widths=={'/VIN':1.35} and z.go.isEnabled(),z.error.text()
assert w.rule_set['profile']['important_nets']['nets']=={'/VIN':{'amps':3}}
sent=[]
start=w.start
w.start=lambda **kw:sent.append(json.loads(json.dumps(w.rule_set)))
z.run()
z.power.setText('/VIN=0.8')
z.run()
z.power.setText('')
z.run()
w.start=start
assert [s['profile'].get('power_widths') for s in sent]==[{'/VIN':1.35},{'/VIN':.8},None]
assert [s['profile']['important_nets']['nets']['/VIN'] for s in sent]==[{'amps':3},{'width_mm':.8},'usual']
assert w.rule_set['profile']['power_widths']=={'/VIN':1.35}
z.currents.click()
assert z.power.text()=='/VIN=1.35'
z.power.setText('/VIN=1.35, /MI')  # still typing
assert not z.readable
answer='unknown'
seen=[]
class Look(Questions):
    def exec(self):
        wait(lambda:self.facts)
        seen.append(self.answers()['nets'])
        return 0
important_gui.Questions=Look
z.currents.click()
assert not seen and '/MI' in z.error.text() and z.power.text()=='/VIN=1.35, /MI'  # Apply would write over it
z.power.setText('/VIN=1.35')
z.currents.click()
z.power.setText('')
z.currents.click()
assert seen==[{'/VIN':{'amps':3}},{'/VIN':'usual'}],seen
assert w.rule_set['profile']['power_widths']=={'/VIN':1.35}  # Cancel
z.reject()
w.rule_set=dict(w.rule_set,profile=dict(w.rule_set['profile'],power_widths={'/VIN':'1.5'}))
w.power_widths={'/VIN':'1.5'}
import gui
told=[]
gui.QMessageBox.warning=lambda *a:told.append(a[-1])
assert w.important() is None and 'power_widths' in told[0]
w.close()
""")


def test_answers_before_the_first_track_are_in_the_routed_copy(tmp_path):
    window(tmp_path, OPEN+"""
import important_gui
class Quick(Questions):
    def exec(self):
        wait(lambda:self.facts)
        pick(self.rows[0],answer)
        self.apply()
        return self.result()
important_gui.Questions=Quick
answer=3
w.place.setChecked(False); w.route.setChecked(True)
w.power_btn.click()   # no track: the questions at once
assert w.power_widths=={'/VIN':1.35}
w.start()
wait(lambda:w.proc is None)
assert w.result and w.phase in ('done','review'),w.log.toPlainText()[-900:]
got={t[-1] for t in w.active['traces'] if t[0]=='/VIN'}
assert max(got)==1.35,got
kept=json.loads((w.root/'profile.json').read_text())
assert kept['important_nets']['nets']=={'/VIN':{'amps':3}} and kept['power_widths']=={'/VIN':1.35}
beside=json.loads(__import__('pathlib').Path(w.result).with_name('profile.json').read_text())
assert all(beside[key]==kept[key] for key in ('power_widths','important_nets'))
row=w.active['asked']['nets']['/VIN']
assert row['answer']=={'amps':3} and row['need']=={'outer':1.35} and row['state'] in ('full','short')
told=[line for line in w.log.toPlainText().splitlines() if '/VIN · 3 A → 1.35 mm' in line]
assert len(told)==1 and not any(line.startswith('/VIN · ') for line in w.log.toPlainText().splitlines()),told  # the table of widths says it once
assert w.issues.count()==len(w.findings)
spot=dict(layer='F.Cu',width=.2,need=1.35,mm=2,pads=['J1.1'],tight=True,locked=False,lines=[[1,1,2,1],[2,1,3,1]])
short=dict(row,state='short',total=10,below=2.04,share=79,weakest=.2,amps=.74,places=[spot],small=[dict(xy=[5,5],count=1,need=.75,have=.3)])
frame=dict(w.active,asked=dict(rise=10,copper={},nets={'/VIN':short,'A':dict(row,answer='unknown',need={},state='unknown',weakest=.2,amps=.74),
    'B':dict(row,answer='usual',need={},state='usual'),'C':dict(row,answer={'amps':30},need={'outer':None},state='area'),'D':dict(row,answer={'width_mm':1},state='none',weakest=None,amps=None),'E':dict(row,state='full',total=0,share=None,weakest=None,amps=None)}))
seen=[]
for lang in ('RU','EN','DE','ZH'):
    w.language.setCurrentText(lang)
    lines=w.asked_lines(frame)
    assert len(lines)==5 and '79%' in lines[0] and '0.2 mm ≈ 0.74 A' in lines[0] and '30 A' in lines[1] and lines[-1].endswith('A 0.2 mm ≈ 0.74 A')
    seen.append(lines[0])
assert len(set(seen))==4  # translated
w.read_findings(frame)
last=[w.issues.item(i).text() for i in range(w.issues.count())]
assert len(last)==len(w.findings) and any('J1.1' in text and '0.2 < 1.35 mm' in text for text in last) and any('0.3 < 0.75 mm' in text for text in last)
assert w.findings[-1]==[[2,1],(1,1),(2,1),(2,1),(3,1)]
answer='usual'
w.important()
assert 'power_widths' not in w.rule_set['profile']
w.close()
""")


def test_answers_lie_beside_a_result_that_has_no_profile(tmp_path):
    from gui_worker import keep_answers
    pcb, path = tmp_path/'a.kicad_pcb', tmp_path/'profile.json'
    keep_answers(pcb, dict(power_widths={'A': 1}, place={}))
    assert not path.exists()    # without answers a result stays as it was
    said = dict(power_widths={'A': 1}, important_nets=dict(nets={'A': dict(width_mm=1)}))
    keep_answers(pcb, dict(said, place={}))
    assert json.loads(path.read_text()) == said
    keep_answers(pcb, dict(important_nets=dict(nets={'B': 'usual'})))
    assert json.loads(path.read_text()) == said


def test_power_window_takes_the_widths(tmp_path):
    window(tmp_path, """
from power_dialog import PowerDialog,Qt
class Owner(__import__('PyQt6.QtWidgets').QtWidgets.QWidget):
    t=staticmethod(lambda ru,en:en)
    power_widths={'GND':1.0}
    saved={}
    nets={'VCC':{'amps':3},'GND2':'usual','B':'unknown','unrouted':{'amps':1}}
    def important(self,owner):
        self.saved=dict(important_nets=dict(nets=self.nets))
        return dict(nets=self.nets)
    def profile_now(self):
        return self.saved,{}
w=Owner()
line=lambda net:[net,'F.Cu',0,0,3,4,.1]
d=PowerDialog(w,dict(traces=[line('VCC'),line('GND2'),line('B'),line('GND')]),{'GND2':1,'B':.7,'GND':1.0},[])
d.ask(w)
assert d.selected()=={'VCC':1.35,'B':.7,'GND':1.0}  # nobody is asked about the ground
w.nets={'VCC':'unknown'}
d.ask(w)
assert d.selected()=={'B':.7,'GND':1.0}  # the answer is gone, a target of the user stays
w.nets={'VCC':{'amps':3}}
d.ask(w)
d=PowerDialog(w,dict(traces=[line('VCC'),line('B')]),d.selected(),[])  # opened again after a run
w.nets={'VCC':'unknown'}
d.ask(w)
assert d.selected()=={'B':.7}
""")


def test_every_kind_of_result_keeps_the_answers(tmp_path):
    window(tmp_path, OPEN+"""
kept=lambda:json.loads(__import__('pathlib').Path(w.result).with_name('profile.json').read_text())
said=dict(power_widths={'/VIN':1.35},important_nets={'nets':{'/VIN':{'amps':3}}})
def run(fn):
    w.result=None
    fn()
    wait(lambda:w.proc is None)
    assert w.result,w.log.toPlainText()[-900:]
w.rule_set=dict(profile=said,grid={},link=False)
w.power_widths=dict(said['power_widths'])
w.place.setChecked(False); w.route.setChecked(True)
w.race=dict(seeds='1,2',goal='balanced',workers=2)
run(w.start)
assert 'trials' in str(w.result)
assert kept()==said
routed=w.result
assert w.load_board(routed) is not False
wait(lambda:w.proc is None)
assert w.power_widths==said['power_widths'] and not w.place.isEnabled()  # answers are no placement rules
w.power_targets={'/MID':.6}
run(lambda:w.start('widen'))
assert kept()==said  # and not the targets of that one run
run(lambda:w.start(straighten={}))
assert kept()==said
import signal_check
run(lambda:w.start(signals=dict(signal_check.suggest({},{}),ground=['/RET']),stitch={}))
assert kept()==said
w.close()
""")


def test_the_wizard_ends_with_what_became_of_the_answers(tmp_path):
    window(tmp_path, OPEN+"""
import important_gui
from wizard_gui import Wizard
class Quick(Questions):
    def exec(self):
        wait(lambda:self.facts)
        pick(self.rows[0],3)
        self.names.setEditText('/MID'); self.add_net()
        self.apply()
        return self.result()
important_gui.Questions=Quick
z=Wizard(w)
wait(lambda:z.baseline is not None)
z.action.setCurrentIndex(z.action.findData('finish'))
z.currents.click()
assert z.go.isEnabled(),z.error.text()
z.run()
wait(lambda:w.proc is None and getattr(w,'wizard_result',None))
r=w.wizard_result
wait(lambda:r.process and r.process.state()==r.process.ProcessState.NotRunning)
text=r.details.toPlainText()
assert '/VIN · 3 A → 1.35 mm' in text and '/MID 0.2 mm ≈ 0.74 A' in text,text
assert not any(line.startswith('/VIN · ') for line in text.splitlines()),text   # told once
w.close()
""")
