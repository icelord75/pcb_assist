"""KiCad-independent validation shared by the desktop and the routers."""
import math

STEP = .05
DEFAULTS = dict(width_mm=.10, gap_mm=.20, via_mm=.50, drill_mm=.20,
                edge_mm=.20, passes=350, offsets={}, contact_refs=[], contact_retry=False)


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def pair(value):
    return isinstance(value, list) and len(value) == 2 and all(map(number, value))


def priorities(raw):
    ranks={}
    for key,rank in [('first_nets',-1),('last_nets',1)]:
        group=raw.get(key,[])
        if not isinstance(group,list):
            raise ValueError(key+' must be a list')
        for name in group:
            if not isinstance(name,str) or not name or any(c.isspace() for c in name) or name in ranks:
                raise ValueError(f'{key}: invalid or duplicate net {name!r}')
            ranks[name]=rank
    return ranks


def settings(raw):
    if not isinstance(raw, dict):
        raise ValueError('Expected a grid2 JSON object')
    extra = raw.keys() - DEFAULTS.keys() - {'origin','first_nets','last_nets'}
    if extra:
        raise ValueError(f'Unknown grid2 options: {sorted(extra)}')
    priorities(raw)
    cfg = {**DEFAULTS, **raw}
    for key, limit in [('width_mm', 2), ('gap_mm', 1), ('via_mm', 2),
                       ('drill_mm', 2), ('edge_mm', 2)]:
        value = cfg[key]
        if not number(value) or not 0 < value <= limit:
            raise ValueError(f'{key}: expected 0 < value <= {limit}')
    if cfg['drill_mm'] >= cfg['via_mm'] or cfg['edge_mm'] < STEP:
        raise ValueError('Require drill_mm < via_mm and edge_mm >= 0.05')
    if round(cfg['drill_mm']*1e6) == 0 or round(cfg['via_mm']*1e6) <= round(cfg['drill_mm']*1e6):
        raise ValueError('Unrepresentable drill or annular ring')
    if cfg['width_mm'] < .001 or not math.isclose(round(cfg['width_mm']*1000), cfg['width_mm']*1000, abs_tol=1e-8):
        raise ValueError('width_mm must be a multiple of 0.001 mm')
    if type(cfg['passes']) is not int or not 1 <= cfg['passes'] <= 10000:
        raise ValueError('passes must be an integer from 1 to 10000')
    if 'origin' in cfg and not pair(cfg['origin']):
        raise ValueError('Expected origin [x,y]')
    if not isinstance(cfg['offsets'], dict) or not all(map(pair, cfg['offsets'].values())):
        raise ValueError('Expected offsets {"REF.pin":[dx,dy]}')
    refs = cfg['contact_refs']
    if not isinstance(refs,list) or not all(isinstance(x,str) and x for x in refs) or len(set(refs))!=len(refs):
        raise ValueError('Expected contact_refs list of unique footprint references')
    if type(cfg['contact_retry']) is not bool or (cfg['contact_retry'] and not refs):
        raise ValueError('contact_retry requires a boolean and contact_refs when enabled')
    return cfg


def escape_rules(grid, layers):
    grid={k:v for k,v in grid.items() if k not in ('first_nets','last_nets')}
    if layers == 2:
        settings(grid)
        return dict(grid)
    if layers not in (4,6,8) or grid.get('partial'):
        raise ValueError('Escape requires 2/4/6/8 layers and no partial nets')
    return {k:v for k,v in grid.items() if k not in ('via_limit','reserved_layers','ground_reference')}
