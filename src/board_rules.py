"""Resolve router dimensions in mm from loaded KiCad project rules."""
import json
from grid_rules import DEFAULTS, number, settings

FOUR = dict(width_mm=.1, gap_mm=.11, power_gap_mm=.15, digital_gap_mm=.11,
            via_mm=.45, drill_mm=.2, edge_mm=.25)


def resolve(board, cfg, layers, out=None):
    s = board.GetDesignSettings()
    if layers not in (2,4):
        raise ValueError('Expected a two- or four-layer board')
    dims = FOUR if layers == 4 else DEFAULTS
    keys = [key for key in dims if key.endswith('_mm')]
    requested = {key: cfg.get(key, dims[key]) for key in keys}
    if not all(number(v) and v>0 for v in requested.values()):
        raise ValueError('Expected positive routing dimensions in mm')
    actual = {key:max(value,dims[key]) if layers==4 else value for key,value in requested.items()}
    classes = {str(name): c.GetClearance() for name,c in board.GetAllNetClasses().items()}
    gaps = {key: s.m_MinClearance for key in keys if key.endswith('gap_mm')}
    for pad in board.GetPads():
        if not pad.GetNetname():
            continue
        key = 'gap_mm'
        if layers == 4:
            for group in ('power','digital'):
                if pad.GetNetname() in cfg.get(group, []):
                    key = group+'_gap_mm'
                    break
        name = str(pad.GetNetClassName())
        # Composite classes may have no simple name in the SWIG class table.
        clearance = classes[name] if name in classes else max(classes.values(),default=0)
        gaps[key] = max(gaps[key], clearance)
    for key, value in gaps.items():
        actual[key] = max(actual[key], value/1e6)
    actual['width_mm'] = max(actual['width_mm'], ((s.m_TrackMinWidth+999)//1000)/1000)
    actual['edge_mm'] = max(actual['edge_mm'], s.m_CopperEdgeClearance/1e6)
    actual['drill_mm'] = max(actual['drill_mm'], s.m_MinThroughDrill/1e6)
    diameter = round(actual['drill_mm']*1e6)+max(1,2*s.m_ViasMinAnnularWidth)
    actual['via_mm'] = max(actual['via_mm'], max(diameter,s.m_ViasMinSize)/1e6)
    if out:
        (out/'routing-rules.json').write_text(json.dumps(dict(requested=requested,effective=actual),indent=2)+'\n')
        if actual != requested:
            print('KiCad ·',actual,flush=True)
    settings({key: actual[key] for key in ('width_mm','edge_mm','via_mm','drill_mm','gap_mm')})
    if max(actual[key] for key in gaps)>1:
        raise ValueError('Grid clearance exceeds 1 mm')
    return actual
