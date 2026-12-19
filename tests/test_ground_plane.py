import io
import pcbnew as k
import pytest
import grid


@pytest.mark.parametrize('inner,keepout,accepted', [(True,False,True),(False,False,False),(True,True,False)])
def test_shared_ground_zone(monkeypatch, inner, keepout, accepted):
    board = k.BOARD()
    board.SetCopperLayerCount(4)
    net = k.NETINFO_ITEM(board, 'GND')
    board.Add(net)
    zone = k.ZONE(board)
    layers = k.LSET()
    for layer in (k.F_Cu, k.In1_Cu if inner else k.In2_Cu):
        layers.AddLayer(layer)
    zone.SetLayerSet(layers)
    zone.SetNet(net)
    zone.SetIsRuleArea(keepout)
    board.Add(zone)
    def reached_outline(b):
        raise RuntimeError('plane accepted')
    monkeypatch.setattr(grid, 'Outline', reached_outline)
    with pytest.raises(RuntimeError if accepted else ValueError,
                       match='plane accepted' if accepted else 'ground plane'):
        grid.export(board, {}, io.StringIO())
