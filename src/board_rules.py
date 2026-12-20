"""Resolve router dimensions in mm from loaded KiCad project rules."""
import json
import math
from grid_rules import STEP, DEFAULTS, number, settings

FOUR = dict(width_mm=.1, gap_mm=.11, power_gap_mm=.15, digital_gap_mm=.11,
            via_mm=.45, drill_mm=.2, edge_mm=.25)


def resolve(board, cfg, layers, out=None):
    s = board.GetDesignSettings()
    if layers not in (2,4,6,8):
        raise ValueError('Expected 2, 4, 6 or 8 copper layers')
    dims = FOUR if layers >= 4 else DEFAULTS
    keys = [key for key in dims if key.endswith('_mm')]
    requested = {key: cfg.get(key, dims[key]) for key in keys}
    if not all(number(v) and v>0 for v in requested.values()):
        raise ValueError('Expected positive routing dimensions in mm')
    actual = {key:max(value,dims[key]) if layers>=4 else value for key,value in requested.items()}
    classes = {str(name): c.GetClearance() for name,c in board.GetAllNetClasses().items()}
    gaps = {key: s.m_MinClearance for key in keys if key.endswith('gap_mm')}
    active = set()
    for pad in board.GetPads():
        if not pad.GetNetname():
            continue
        key = 'gap_mm'
        if layers >= 4:
            for group in ('power','digital'):
                if pad.GetNetname() in cfg.get(group, []):
                    key = group+'_gap_mm'
                    break
        active.add(key)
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
    hole = getattr(s, 'm_HoleClearance', 0)/1e6
    separation = getattr(s, 'm_HoleToHoleMin', 0)/1e6
    reasons = []
    for key in sorted(active):
        width = actual['width_mm']
        if key=='power_gap_mm':
            width = max(.15,width)
        gap = diagonal_gap(actual[key],width)
        if gap>actual[key]:
            reasons.append(key + ': diagonal sampling')
            actual[key] = gap
    smallest = min(actual[key] for key in active or ['gap_mm'])
    safe = via_floor(actual['via_mm'],actual['drill_mm'],smallest,hole,separation)
    if safe>actual['via_mm']:
        reasons.append('via_mm: drill clearance')
        actual['via_mm'] = safe
    if out:
        (out/'routing-rules.json').write_text(json.dumps(dict(requested=requested,effective=actual,hole_mm=hole,hole_to_hole_mm=separation,reasons=reasons),indent=2)+'\n')
        if actual != requested:
            print('KiCad ·',actual,flush=True)
    settings({key: actual[key] for key in ('width_mm','edge_mm','via_mm','drill_mm','gap_mm')})
    if max(actual[key] for key in gaps)>1:
        raise ValueError('Grid clearance exceeds 1 mm')
    return actual


def diagonal_gap(gap, width):
    """Cover the half-tick projection of a grid point onto a diagonal track."""
    limit = gap + width
    n = math.floor((limit-1e-9)*math.sqrt(2)/STEP)
    # Only odd offsets have a midpoint between two adjacent diagonal ticks.
    if n%2 and math.hypot(n//2,n//2+1)*STEP >= limit-1e-9:
        return round(gap+.01, 6)
    return gap


def via_floor(via, drill, gap, hole, separation):
    # Existing collision stencils use the outer via radius plus copper gap.
    # Ensure that envelope includes the drill clearances, even for narrow rings.
    required = drill + max(2*(hole-gap),separation)
    if via >= required-1e-9:
        return via
    return round(math.ceil((required-1e-9)/STEP)*STEP,6)


def drill_segment(item):
    import pcbnew as k
    hole = item.GetEffectiveHoleShape()
    return k.ToMM(hole.GetStart()), k.ToMM(hole.GetEnd()), k.ToMM(hole.GetWidth())/2


def emit_drill(board, item, emit, ticks):
    settings = board.GetDesignSettings()
    a,b,r = drill_segment(item)
    emit('hole',item.GetNetCode() or -1,*ticks(a),*ticks(b),r,
         settings.m_HoleClearance/1e6,settings.m_HoleToHoleMin/1e6)
