"""Drawing only. KiCad returns copper outlines in absolute board coordinates."""
import pcbnew as k
from board_outline import ring


def pad_geometry(pad, board):
    drill=list(k.ToMM(pad.GetDrillSize()))
    layers={}
    if pad.GetAttribute()!=k.PAD_ATTRIB_NPTH:
        for layer in board.GetEnabledLayers().CuStack():
            if not pad.IsOnLayer(layer):
                continue
            polygon=k.SHAPE_POLY_SET()
            pad.TransformShapeToPolygon(polygon,layer,0,k.FromMM(.003))
            rings=[]
            for i in range(polygon.OutlineCount()):
                rings.append(ring(polygon.COutline(i)))
                rings.extend(ring(polygon.CHole(i,j)) for j in range(polygon.HoleCount(i)))
            if rings:
                layers[board.GetLayerName(layer)]=rings
    return dict(drill=drill,layers=layers)
