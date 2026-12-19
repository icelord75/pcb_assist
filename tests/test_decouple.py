import pytest
from decouple import supply, propose


@pytest.mark.parametrize('name',['DVDD_10','USB_OTP_VDD_68','AVDD','VCC','IOVDD_11','VDDIO','VIN'])
def test_power(name):
    assert supply(name)


@pytest.mark.parametrize('name',['GPIO3','VREG_FB_65','CS_12','VSS','VOUT','GND','VDD_EN',''])
def test_signal(name):
    assert not supply(name)


def test_choice():
    options=[dict(pair=['1','U1','2'],mm=1),dict(pair=['1','U1','3'],mm=1.05)]
    assert propose(options,None,False)[1]=='ambiguous'
    assert propose(options,[1,'U1',3],False)==(1,'profile')
    assert propose(options,[1,'U1',7],False)[1]=='conflict'
    assert propose(options,None,True)[1]=='ambiguous'


def test_review():
    from decouple import recommendations
    row=dict(value='100n',reason='nearest',options=[dict(pair=['1','U1','1'])],index=0)
    rows=recommendations({'C1':dict(row),'C2':dict(row),'C3':dict(row,value='10u')})
    assert rows['C1']['reason']==rows['C2']['reason']=='duplicate'
    assert rows['C3']['reason']=='review'


def test_via_without_track_on_front():
    from test_assist import sample
    from place import k,pad
    from paths import path_between
    board,_=sample()
    a,b=[pad(board.FindFootprintByReference(r),1) for r in ('R1','R2')]
    layers=k.LSET()
    layers.AddLayer(k.B_Cu)
    b.SetLayerSet(layers)
    via=k.PCB_VIA(board)
    via.SetPosition(a.GetPosition())
    via.SetNet(a.GetNet())
    board.Add(via)
    track=k.PCB_TRACK(board)
    track.SetNet(a.GetNet())
    track.SetLayer(k.B_Cu)
    track.SetStart(a.GetPosition())
    track.SetEnd(b.GetPosition())
    board.Add(track)
    trace=[]
    cache={}
    assert path_between(board,a,b,cache,trace)==[7,1]
    assert trace[0][0]=='F.Cu' and trace[-1][0]=='B.Cu'
    assert path_between(board,b,a,cache)==[7,1]


def test_arc():
    from test_assist import sample
    from place import k,pad
    from paths import path_between
    board,_=sample()
    a,b=[pad(board.FindFootprintByReference(r),1) for r in ('R1','R2')]
    arc=k.PCB_ARC(board)
    arc.SetNet(a.GetNet())
    arc.SetLayer(k.F_Cu)
    arc.SetStart(a.GetPosition())
    arc.SetEnd(b.GetPosition())
    arc.SetMid(a.GetPosition()+k.VECTOR2I(3500000,3500000))
    board.Add(arc)
    assert path_between(board,a,b)==[10.996,0]


def test_match_and_audit():
    from pathlib import Path
    from place import k,pad
    from decouple import discover,prepare,audit
    board=k.LoadBoard(str(Path(__file__).resolve().parents[1]/'examples/contours/divider.kicad_pcb'))
    cap=board.FindFootprintByReference('C1')
    assert cap
    chip=board.FindFootprintByReference('J1')
    vcc=k.NETINFO_ITEM(board,'VDD_TEST')
    board.Add(vcc)
    gnd=k.NETINFO_ITEM(board,'TEST_GROUND')
    board.Add(gnd)
    gnd.SetNetname('GND')
    for fp in [cap,chip]:
        pad(fp,1).SetNet(vcc)
        pad(fp,2).SetNet(gnd)
    pins={(fp.GetReference(),p.GetNumber()):(p.GetNetname(),'VDD_1' if p.GetNumber()=='1' else 'GND')
          for fp in [cap,chip] for p in fp.Pads()}
    rows=discover(board,pins)
    assert rows['C1']['options'][0]['pair']==['1','J1','1']
    pins['J1','1']=('VDD_TEST','CS_1')
    assert not discover(board,pins)
    pins['J1','1']=('VDD_TEST','VDD_1')
    cap.SetDNP(True)
    assert not discover(board,pins)
    cap.SetDNP(False)
    cfg=dict(decoupling=dict(pairs={'C1':['1','J1','1']},track_mm=.01))
    prepare(board,cfg,False)
    issues=[]
    assert audit(board,cfg,issues,{})['C1']['status']=='unknown'
    assert not issues
