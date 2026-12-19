import json
from pathlib import Path

import pytest
from dashboard import analyze, pass_log, summary, route_folder


def board():
    return dict(bounds=[0,0,12,10],contours=[[[0,0],[12,0],[12,10],[0,10]]],
                parts={},vias=[['A',4,4],['A',6,4]],traces=[
                    ['A','F.Cu',2,4,4,4,.3],['A','B.Cu',4,4,6,4,.1],
                    ['A','F.Cu',6,4,8,4,.3]],length=6)


def test_via_pair():
    b=board()
    assert [r['kind'] for r in analyze(b)]==['via']
    for key,val in [('via_locks',[1]),('area_locks',[1]),('zone_nets',['A']),
                    ('parts',{'R1':{'pads':[['1','A',5,4,1,1,0,0]]}})]:
        assert not analyze(dict(b,**{key:val}))
    b['traces'].append(['A','B.Cu',4,4,4,5,.1])
    assert not analyze(b)


def test_width():
    b=board()
    b['traces'].append(['A','F.Cu',8,4,9,4,.15])
    rows=analyze(b,{'A':.2})
    assert sorted(round(r['width'],3) for r in rows if r['kind']=='width')==[.1,.15]
    assert [r['x'] for r in analyze(b) if r['kind']=='width']==[8.5]
    assert summary(b)['opens'] is None


def test_density():
    b=board()
    b['vias']=[]
    b['traces']=[[str(i),'F.Cu',0,.1+i*.25,12,.1+i*.25,.15] for i in range(8)]
    b['contours'].append([[4,0],[6,0],[6,2],[4,2]])
    hits=analyze(b,{},.1)
    assert hits and not any(4<x['x']<6 for x in hits)
    assert all(x['kind']=='busy' and x['layer']=='F.Cu' for x in hits)


def test_correct_seed(tmp_path):
    report=tmp_path/'trials/17/optimized/report'
    report.mkdir(parents=True)
    folder=tmp_path/'trials/17/route'
    folder.mkdir()
    assert route_folder(tmp_path,report)==folder
    (folder/'passes.log').write_text('grid 10 x 20\n0 35 5\nResuming pass 1\n1 0 0\n')
    assert pass_log(folder)==[(0,35,5),(1,0,0)]
    assert pass_log(tmp_path/'route')==[]


def test_merge_widths_only_along_chain():
    b=board()
    b['traces']=[['A','F.Cu',i,1,i+1,1,.1] for i in range(3)]
    b['vias']=[]
    rows=analyze(b,{'A':.3})
    assert len(rows)==1 and rows[0]['mm']==3 and len(rows[0]['segments'])==3
    b['area_locks']=[1]
    assert len(analyze(b,{'A':.3}))==3


def test_drc_no_guessing():
    from dashboard import diagnostics
    issue=dict(type='clearance',severity='error',items=[dict(pos=dict(x=1,y=2))])
    data=dict(violations=[issue,dict(issue,items=[])],unconnected_items=[issue])
    assert [r['kind'] for r in diagnostics(data)]==['open','error']
    assert summary(dict(board(),has_arcs=True))['bends'] is None


def test_dashboard_ui(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import QPointF,Qt
    from PyQt6.QtTest import QTest
    from dashboard_gui import Dashboard
    app=QApplication.instance() or QApplication([])
    b=dict(board(),via_sizes=[[.5,.25],[.5,.25]])
    w=Dashboard(None,lambda ru,en:en)
    w.populate(dict(board=b,rows=analyze(b),name='demo',before=None,after=summary(b),
                    stage='source',passes=[[0,7,2],[1,0,0]],seed=42,result=True,gap=.2))
    w.show()
    app.processEvents()
    assert w.list.count()==1
    initial=w.map.transform().m11()
    pt=w.map.mapFromScene(QPointF(5,4))
    QTest.mouseClick(w.map.viewport(),Qt.MouseButton.LeftButton,pos=pt)
    assert w.list.currentRow()==0 and w.map.transform().m11()>initial
    w.find.setText('missing')
    assert w.list.count()==0
    w.find.clear()
    w.filter.setCurrentIndex(w.filter.findData('width'))
    assert w.list.count()==0
    w.close()


def test_report_input_and_stage(monkeypatch,tmp_path):
    import dashboard
    root=tmp_path/'run'
    folder=root/'trials/17/optimized/report'
    folder.mkdir(parents=True)
    original=board()
    current=dict(original,length=8)
    (folder/'metrics.json').write_text(json.dumps(dict(active=current,base=original)))
    req=dict(board='changed.kicad_pcb',root=str(root),report=str(folder))
    route=root/'trials/17/route'
    route.mkdir()
    (route/'passes.log').write_text('0 7 2\n1 0 0\n')
    d=dashboard.collect(req)
    assert d['before']['length']==6 and d['stage']=='stage' and d['seed']==17
    src=root/'source'
    src.mkdir()
    (src/'changed.kicad_pcb').touch()
    monkeypatch.setattr(dashboard,'checked_source',lambda path,sha:(dict(original,length=10),{}))
    d=dashboard.collect(req)
    assert d['before']['length']==10 and d['after']['length']==8 and d['stage']=='source'
