import pytest
from ground import classify,options

def test_reference():
    a=('GND','In1.Cu',1,0)
    b=('GND','B.Cu',2,0)
    assert classify([{a},{a}],[],2)[0]=='shared'
    assert classify([{a},set()],[],2)[0]=='unknown'
    assert classify([{a},{b}],[(1,{a}),(.4,{b})],2)[0]=='missing'
    assert classify([{a},{b}],[(3,{a,b})],2)[0]=='far'
    assert classify([{a},{b}],[(2,{a,b})],2)[0]=='near'

@pytest.mark.parametrize('bad',[{'limit':0},{'limit':True},{'pitch_mm':.1},{'drill_mm':.5},{'via_mm':float('nan')},{'x':2}])
def test_limits(bad):
    with pytest.raises(ValueError):
        options(bad)


def board(layers):
    import pcbnew as k
    b=k.BOARD()
    b.Add(k.NETINFO_ITEM(b,'GND'))
    for layer in layers:
        zone=k.ZONE(b)
        zone.SetLayer(layer)
        zone.SetNet(b.FindNet('GND'))
        zone.SetIslandRemovalMode(k.ISLAND_REMOVAL_MODE_NEVER)
        zone.Outline().NewOutline()
        for x,y in [(0,0),(12,0),(12,12),(0,12)]:
            zone.Outline().Append(k.FromMM(x),k.FromMM(y))
        b.Add(zone)
    return b


def test_ground_pair():
    import pcbnew as k
    from stitch import insert,verify_bridges
    from ground import examine
    from signal_check import validate
    for layers in ([k.F_Cu,k.B_Cu],[k.F_Cu]):
        b=board(layers)
        ids=insert(b,'GND',options({}),[[5,5]])
        k.ZONE_FILLER(b).Fill(b.Zones())
        row,=examine(b,validate({}))['ground_vias']
        assert len(row['fills'])==len(layers)
        if len(layers)==2:
            verify_bridges(b,'GND',ids)
        else:
            with pytest.raises(ValueError):
                verify_bridges(b,'GND',ids)


def test_ground_net_isolation():
    a=('GND','F.Cu','a',0)
    b=('GND','B.Cu','b',0)
    c=('GND','B.Cu','b',1)
    assert classify([{a},{b}],[(.1,{a,c}),(1,{a,b})],2)==('near',1)


def test_dialog():
    from PyQt6.QtWidgets import QApplication,QWidget
    from signal_dialog import SignalDialog
    app=QApplication.instance() or QApplication([])
    parent=QWidget()
    parent.t=lambda ru,en:en
    d=SignalDialog(parent,dict(net_classes={},zone_nets=['GND','AGND']),{},None)
    assert not d.add.isEnabled()
    d.roles['AGND'].setCurrentIndex(0)
    assert d.add.isEnabled()
    d.options['drill_mm'].setValue(.5)
    assert not d.add.isEnabled()
    assert d.stitch is None
