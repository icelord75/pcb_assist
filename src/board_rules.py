"""Resolve router dimensions in mm from loaded KiCad project rules."""
import functools
import json
import math
from pathlib import Path
import re
import shutil
import tempfile
from grid_rules import STEP, DEFAULTS, number, settings

FOUR = dict(width_mm=.1, gap_mm=.11, power_gap_mm=.15, digital_gap_mm=.11,
            via_mm=.45, drill_mm=.2, edge_mm=.25)


def keep_legacy_rules(src, pcb):
    """KiCad 5 keeps design rules inside the board. Newer files expect them in .kicad_pro.

    Resaving a copy without that project silently replaces them with KiCad defaults,
    so DRC would judge the copy by foreign minimums. Write the project next to it.
    """
    project = pcb.with_suffix('.kicad_pro')
    if src.with_suffix('.kicad_pro').exists() or project.exists():
        return False
    if not re.search(r'\((?:trace_min|via_min_size|net_class)\s', src.read_text(encoding='utf-8',errors='replace')):
        return False
    import pcbnew as k
    with tempfile.TemporaryDirectory() as folder:
        # Convert a scratch copy: KiCad may write settings next to the board it loads.
        scratch = Path(folder)/'source'
        saved = Path(folder)/'saved'
        scratch.mkdir()
        saved.mkdir()
        shutil.copyfile(src,scratch/pcb.name)
        board = k.LoadBoard(str(scratch/pcb.name))
        if not k.SaveBoard(str(saved/pcb.name),board) or not (saved/project.name).is_file():
            raise ValueError('Could not preserve legacy board rules')
        shutil.copyfile(saved/project.name,project)
    return True


UNITS = dict(mm=1, mil=.0254, um=.001)
UNITS['in'] = 25.4
UNITS['"'] = 25.4


def expressions(text):
    """Parse the S-expressions of a .kicad_dru file. Comments start with # at line start."""
    text = '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('#'))
    stack = [[]]
    for token in re.finditer(r'"((?:[^"\\]|\\.)*)"|([()])|([^\s()"]+)', text):
        quoted,mark,word = token.groups()
        if mark == '(':
            stack.append([])
        elif mark == ')':
            if len(stack) < 2:
                raise ValueError('Unbalanced custom rules')
            stack[-2].append(stack.pop())
        else:
            stack[-1].append(word if quoted is None else quoted)
    if len(stack) != 1:
        raise ValueError('Unbalanced custom rules')
    return stack[0]


def millimetres(value):
    m = re.fullmatch(r'([\d.]+)(mm|mil|um|in|")', value)
    if not m:
        raise ValueError(f'Unsupported dimension {value!r}')
    return float(m[1])*UNITS[m[2]]


COPPER = ('track','via')
# Minimums for one object. KiCad uses the last matching rule.
SINGLE = dict(track_width=('track','width_mm'), via_diameter=('via','via_mm'),
              hole_size=('via','drill_mm'), annular_width=('via','ring_mm'))
# Minimums between two objects, checked in either order.
PAIR = dict(clearance='gap_mm', edge_clearance='edge_mm',
            hole_clearance='hole_mm', hole_to_hole='hole_to_hole_mm')


def applies(condition, kind=None):
    """Whether a rule concerns a new track or plated via. None means undecidable here.

    kind names the object of a single-object rule. Without it the rule describes a pair,
    where either side may be new copper.
    """
    if not condition:
        return True
    if '||' in condition:
        return None
    known = True
    sides = dict(a=set(COPPER),b=set(COPPER))
    for term in condition.split('&&'):
        term = re.sub(r'\s+','',term).lower().replace('"',"'")
        while term.startswith('(') and term.endswith(')') and term.count('(')==term.count(')'):
            term = term[1:-1]
        type_is = re.fullmatch(r"([ab])\.type(==|!=)'(\w+)'",term)
        if type_is:
            side,op,name = type_is.groups()
            sides[side] = {v for v in sides[side] if (v==name)==(op=='==')}
        elif term in ('a.isplated()','!a.isplated()') and kind:
            if (kind=='via') != (term[0]!='!'):
                return False
        elif re.match(r'a\.(pad_type|fabrication_property)==',term) and kind:
            return False
        elif not kind and re.fullmatch(r"!?[ab]\.isplated\(\)|[ab]\.pad_type=='[^']*'|[ab]\.net[!=]=[ab]\.net",term):
            pass  # Narrows the pair. Applying the minimum to every pair is stricter, never looser.
        elif term not in ('b.type==a.type','a.type==b.type'):
            known = None
    if kind:
        return known if kind in sides['a'] else False
    return known if sides['a'] or sides['b'] else False


def parse_custom(text, layers=2):
    """Minimums from custom rules that certainly concern new outer tracks and through vias.

    Undecidable conditions are listed instead of guessed. Pair rules use the largest value,
    because the other object is not known yet.
    """
    found,ignored = {},[]
    for rule in expressions(text):
        if not isinstance(rule,list) or rule[:1] != ['rule']:
            continue
        name = rule[1] if len(rule)>1 and isinstance(rule[1],str) else '?'
        parts = [part for part in rule[2:] if isinstance(part,list) and part]
        fields = {part[0]:part[1] for part in parts if part[0]!='constraint' and len(part)>1}
        if fields.get('severity') in ('ignore','warning','exclusion'):
            continue
        layer = fields.get('layer')
        if layer not in (None,'outer','F.Cu','B.Cu') and not (layer=='inner' and layers>2):
            continue
        for part in parts:
            low = [v[1] for v in part[2:] if isinstance(v,list) and v[:1]==['min'] and len(v)==2]
            if part[0]!='constraint' or not low or part[1] not in {**SINGLE,**PAIR}:
                continue
            kind,key = SINGLE.get(part[1],(None,PAIR.get(part[1])))
            state = applies(fields.get('condition'),kind)
            if state is False:
                continue
            try:
                value = millimetres(low[0])
            except ValueError:
                state = None
            if state is None:
                ignored.append(f'{name}: {part[1]}')
            elif kind and layer in (None,'outer'):
                found[key] = value
            else:
                found[key] = max(found.get(key,0),value)
    return found,ignored


@functools.lru_cache(maxsize=8)
def _custom(path, stamp, layers):
    return parse_custom(Path(path).read_text(encoding='utf-8',errors='replace'),layers)


def custom_rules(board):
    """Read the .kicad_dru that KiCad applies to this board file."""
    name = board.GetFileName() if hasattr(board,'GetFileName') else ''
    path = Path(name).with_suffix('.kicad_dru') if name else None
    if not path or not path.is_file():
        return {},[]
    try:
        return _custom(str(path),path.stat().st_mtime_ns,board.GetCopperLayerCount())
    except ValueError as exc:
        # The final KiCad check still reads the file. Do not refuse routing here.
        return {},[f'{path.name}: {exc}']


def resolve(board, cfg, layers, out=None, source=None):
    """Settings raised to the minimums of the project. source says where the width comes from, for routing-rules.json."""
    custom,ignored = custom_rules(board)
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
    for key in gaps:
        gaps[key] = max(gaps[key], custom.get('gap_mm',0)*1e6)
    for key, value in gaps.items():
        actual[key] = max(actual[key], value/1e6)
    actual['width_mm'] = max(actual['width_mm'], ((s.m_TrackMinWidth+999)//1000)/1000)
    actual['edge_mm'] = max(actual['edge_mm'], s.m_CopperEdgeClearance/1e6)
    actual['drill_mm'] = max(actual['drill_mm'], s.m_MinThroughDrill/1e6)
    for key in ('width_mm','edge_mm','drill_mm'):
        actual[key] = max(actual[key], custom.get(key,0))
    # The engine accepts whole micrometres.
    actual['width_mm'] = math.ceil(round(actual['width_mm']*1000,6))/1000
    ring = max(s.m_ViasMinAnnularWidth, round(custom.get('ring_mm',0)*1e6))
    diameter = round(actual['drill_mm']*1e6)+max(1,2*ring)
    actual['via_mm'] = max(actual['via_mm'], max(diameter,s.m_ViasMinSize)/1e6, custom.get('via_mm',0))
    hole = max(getattr(s, 'm_HoleClearance', 0)/1e6, custom.get('hole_mm',0))
    separation = max(getattr(s, 'm_HoleToHoleMin', 0)/1e6, custom.get('hole_to_hole_mm',0))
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
    if cfg.get('class_widths') and layers==2:
        # A via beside a diagonal track. Settings of a single width keep the gap they had before.
        gap = actual['gap_mm']
        for width in 3*((actual['via_mm']+actual['width_mm'])/2,actual['width_mm']):
            gap = diagonal_gap(gap,width,exact=True)
        if gap>actual['gap_mm']:
            reasons.append('gap_mm: diagonal sampling at a via')
            actual['gap_mm'] = gap
    if out:
        (out/'routing-rules.json').write_text(json.dumps(dict(requested=requested,effective=actual,hole_mm=hole,hole_to_hole_mm=separation,reasons=reasons,
                                                             custom=custom,ignored_custom=ignored,**(dict(width_source=source) if source else {})),indent=2)+'\n')
        if actual != requested:
            print('KiCad ·',actual,flush=True)
        if ignored:
            print('Custom rules left to the final DRC ·','; '.join(ignored),flush=True)
    settings({key: actual[key] for key in ('width_mm','edge_mm','via_mm','drill_mm','gap_mm')})
    if max(actual[key] for key in gaps)>1:
        raise ValueError('Grid clearance exceeds 1 mm')
    return actual


def rule_gap(board):
    """The largest clearance in mm that the rules of the board ask of its copper, 0 if they set none or leave it open.

    Default always counts: copper without a net belongs to it.
    """
    custom,ignored = custom_rules(board)
    if any(re.search(r': (hole_)?clearance$|^[^:]*\.kicad_dru: ',row) for row in ignored):
        return 0
    path = Path(board.GetFileName()).with_suffix('.kicad_dru') if board.GetFileName() else None
    if path and path.is_file() and re.search(r'\bphysical_(hole_)?clearance\b',path.read_text(encoding='utf-8',errors='replace')):
        return 0
    classes = {str(name): c.GetClearance() for name,c in board.GetAllNetClasses().items()}
    names = {'Default'}|{str(pad.GetNetClassName()) for pad in board.GetPads() if pad.GetNetname()}
    used = [classes.get(name,max(classes.values(),default=0)) for name in names]
    return max(board.GetDesignSettings().m_MinClearance/1e6,max(used)/1e6,custom.get('gap_mm',0))


def diagonal_gap(gap, width, exact=False):
    """Cover the half-tick projection of a grid point onto a diagonal track. exact adds no more than it takes."""
    limit = gap + width
    n = math.floor((limit-1e-9)*math.sqrt(2)/STEP)
    # Only odd offsets have a midpoint between two adjacent diagonal ticks.
    if n%2 and math.hypot(n//2,n//2+1)*STEP >= limit-1e-9:
        if exact:
            return math.ceil((math.hypot(n//2,n//2+1)*STEP-width)*1000+.01)/1000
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
    custom,_ = custom_rules(board)
    a,b,r = drill_segment(item)
    emit('hole',item.GetNetCode() or -1,*ticks(a),*ticks(b),r,
         max(settings.m_HoleClearance/1e6,custom.get('hole_mm',0)),
         max(settings.m_HoleToHoleMin/1e6,custom.get('hole_to_hole_mm',0)))
