import pytest
from roles import analyze, approved_profile, classify, same_net


def test_slashes():
    assert same_net('Net-(U1-A{slash}B)','Net-(U1-A/B)')
    assert not same_net('/A','A')
    assert not same_net('', '')


def test_roles():
    assert classify('U4','TPS560430','',{'SW','FB','VIN'})=='buck'
    assert classify('U$1','unknown','',{'LCD_C0','LCD_C1'})=='display'
    assert classify('U5','unknown','',{'VO','VI','GND'})=='regulator'
    assert classify('Y1','12MHz','Crystal',set())=='crystal'
    assert classify('AC1','MMA8451QT','',{'INT1','SDA'})=='sensor'
    assert classify('X1','unknown','',set())=='unknown'


def test_shared_rails_and_bus():
    parts={}
    symbols={}
    pins={}
    for ref,fn,net in [('U1','VDD','+3V3'),('U2','VDD','+3V3'),('C1','1','+3V3'),('C2','1','/SCL')]:
        parts[ref]=dict(value=ref,dnp=False,smd=True,pads=[('1',net,fn),('2','GND','VSS')])
        symbols[ref]=dict(value=ref,symbol=ref)
        pins[ref,'1']=(net,fn)
        pins[ref,'2']=('GND','VSS')
    parts['U1']['pads'].append(('3','/SCL','SCL'))
    pins['U1','3']=('/SCL','SCL')
    result=analyze(parts,symbols,pins)['parts']
    assert result['C1']['reason']=='shared'
    assert not result['C1']['block'] and len(result['C1']['options'])==2
    assert not result['C2']['options']
    parts['U2']['dnp']=True
    pins['C1','1']=('/different','1')
    result=analyze(parts,symbols,pins)['parts']
    assert result['U2']['status']=='dnp'
    assert result['C1']['status']=='mismatch' and not result['C1']['options']


def test_binding_guard():
    from roles import available
    base=dict(preplaced=['U1'],parts={'U1':dict(pads=[['9','VCC',10,20]]),
        'C1':dict(side='B',pads=[['1','VCC',50,20]])})
    pair=['1','U1','9']
    rows={'C1':dict(options=[pair])}
    def links(cfg,locked=()):
        return available(rows,cfg,base,locked,{}, {})
    cfg={'place':{}}
    assert not approved_profile(cfg,base,{},links(cfg),4)['place']
    assert approved_profile(cfg,base,{'C1':pair},links(cfg),4)['place']['C1']==dict(
        side='B',pair=pair,area=[6,16,14,24],max_mm=4)
    assert not cfg['place']
    assert not links({'groups':[['C1','C2']]})
    assert not links({'fixed':{'C1':{}}})
    assert not links(cfg,['C1'])
    assert not links({'decoupling':dict(pairs={'C1':pair})})
    assert not links({'place':{'C1':{}}})
    base['parts']['C1']['pads'][0][1]='other'
    with pytest.raises(ValueError):
        approved_profile(cfg,base,{'C1':pair},links(cfg),4)


def test_no_supply_only_group():
    parts={'U1':dict(value='IC',smd=True,dnp=False,pads=[('1','VCC','VDD')]),
           'C1':dict(value='100n',smd=True,dnp=False,pads=[('1','VCC',''),('2','GND','')])}
    symbols={r:dict(value=p['value']) for r,p in parts.items()}
    pins={(r,num):(net,fn) for r,p in parts.items() for num,net,fn in p['pads']}
    cap=analyze(parts,symbols,pins)['parts']['C1']
    assert not cap['block'] and cap['options']==[['1','U1','1']]
    parts['C1']['points']={'1':[0,0]}
    parts['U1']['points']={'1':[2,0]}
    cap=analyze(parts,symbols,pins)['parts']['C1']
    assert (cap['block'],cap['level'])==('U1','low')
    parts['U2']=dict(parts['U1'],points={'1':[2.3,0]})
    symbols['U2']=symbols['U1']
    pins['U2','1']=pins['U1','1']
    assert not analyze(parts,symbols,pins)['parts']['C1']['block']


def test_binding_overlay_preserves_analysis():
    from roles import assigned
    parts={r:dict(status='',pins={'1':('VCC','')}) for r in ['C1','U1','U2']}
    report={'parts':parts}
    pair=['1','U1','1']
    profile={'place':{'C1':{'pair':pair}}}
    decoupling={'pairs':{'C1':['1','U2','1']}}
    assert assigned(report,profile,decoupling,{})['C1']['binding']==pair
    assert assigned(report,{}, {},{'C1':pair})['C1']['reason']=='manual'
    assert 'binding' not in parts['C1']
