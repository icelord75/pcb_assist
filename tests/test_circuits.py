from circuits import discover, flags


def item(role,*pins,status=''):
    return dict(role=role,pins={str(i):p for i,p in enumerate(pins,1)},status=status)


def test_series():
    parts={'Y3':item('crystal',('A',''),('B',''),('GND','')),
           'IC1':item('mcu',('A','XIN_1'),('C','XOUT_2')),
           'R1':item('resistor',('B',''),('C','')),
           'C3':item('cap',('B',''),('GND','')),
           'C4':item('cap',('A',''),('GND',''),status='dnp')}
    group=discover(parts)[0]
    assert ('drive','IC1.2','R1.2') in group['pairs']
    assert ('series','R1.1','Y3.2') in group['pairs']
    assert ('load','Y3.2','C3.1') in group['pairs']
    assert 'load' in group['missing']
    parts['U2']=parts['IC1']
    assert not any(k=='drive' for k,*_ in discover(parts)[0]['pairs'])


def test_switch():
    parts={'IC1':item('buck',('IN','VIN_1'),('GND','GND_2'),('S','SW_3'),('C','BOOT'),('F','FB')),
           'C1':item('cap',('GND',''),('IN','')),
           'C2':item('bypass',('S',''),('C','')),
           'L3':item('inductor',('S',''),('OUT','')),
           'R1':item('feedback',('F',''),('GND',''))}
    g=discover(parts)[0]
    assert ('input','IC1.1','C1.2') in g['pairs']
    assert ('return','C1.1','IC1.2') in g['pairs']
    assert ('bootstrap','IC1.4','C2.2') in g['pairs']
    assert ('switch','IC1.3','L3.1') in g['pairs']
    assert ('feedback','IC1.5','R1.1') in g['pairs']
    parts['C1']['status']='mismatch'
    assert 'input' in discover(parts)[0]['missing']


def test_unknown_return():
    assert flags('return',1,None,None)==['unknown']
    assert 'via' in flags('switch',1,1.3,1)
    assert 'detour' in flags('drive',2,6,0)
    assert not flags('load',1,1.1,0)


def test_direct_oscillator_and_unknown():
    parts={'Y1':item('crystal',('A',''),('B','')),
           'U3':item('mcu',('A','OSC_IN'),('B','OSC_OUT')),
           'C1':item('load',('A',''),('GND','')),
           'C2':item('cap',('GND',''),('B',''))}
    group=discover(parts)[0]
    assert not group['missing']
    assert ('drive','U3.2','Y1.2') in group['pairs']
    assert ('load','Y1.2','C2.2') in group['pairs']
    parts['U3']['status']='mismatch'
    assert 'drive' in discover(parts)[0]['missing']
    parts['Y1']['status']='dnp'
    assert not discover(parts)


def test_report_escapes_names(tmp_path):
    from circuits_report import write
    write(tmp_path,dict(board='<script>bad()</script>',groups=[],skipped=['A&B']))
    html=(tmp_path/'index.html').read_text()
    assert '<script>bad()' not in html and 'A&amp;B' in html


def test_no_matching_circuits_on_divider(tmp_path):
    from pathlib import Path
    from circuits import audit
    import hashlib, shutil
    import pytest
    source=Path(__file__).parents[1]/'examples/divider'
    folder=tmp_path/'source'
    shutil.copytree(source,folder)
    pcb=folder/'divider.kicad_pcb'
    digest=hashlib.sha256(pcb.read_bytes()).hexdigest()
    with pytest.raises(ValueError,match='Board changed'):
        audit(pcb,tmp_path/'invalid','bad')
    result=audit(pcb,tmp_path/'report',digest)
    assert result==dict(groups=0,review=0)
    assert hashlib.sha256(pcb.read_bytes()).hexdigest()==digest
    assert not (folder/'decoupling.xml').exists()
