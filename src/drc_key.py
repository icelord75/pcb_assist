"""What tells one KiCad error from another when two reports are compared."""
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import tempfile

from limited import LIMITS

EMPTY = '00000000-0000-0000-0000-000000000000'
GROUPS = ('violations','unconnected_items','schematic_parity')
LAYER = re.compile(r'\((?:layer|слой) ([^;)]+)')
# In the order of the file an ID belongs to the last object before it. An arc without a width is part of an outline.
OBJECT = re.compile(r'\((?:(segment|via|zone|arc(?=(?:\s+locked|\s*\([^()]*\))*\s*\(width\b))\b|(keepout)\b|'
                    r'(footprint|module|pad|property|dimension|group|image|target|table|barcode|generated|(?:gr|fp)_\w+)\b|'
                    r'(?:uuid|tstamp) "?([0-9a-fA-F-]+)"?)|"(?:[^"\\]|\\.)*"')

# A pad, graphic or text on the solder mask without copper. KiCad gives such an opening the net of the first object it finds
# there. So an error of a track can name the opening and a pad only, and without the pads of its own footprint it is lost.
OPENING = re.compile(r'\(layers? (?![^()]*\.Cu\b)[^()]*\.Mask\b[^()]*\)')

# KiCad 10 stops at 499 findings of these types and at 199 of any other one.
LONG = ('clearance','unconnected_items')
# One search for all of them. It ends when the list of one is full, so the others may lack findings as well.
COPPER = {'clearance','hole_clearance','shorting_items','tracks_crossing'}
# No track, via or fill can cause these. zones_intersect is about the outlines of the zones.
FIXED = {'courtyards_overlap','missing_courtyard','malformed_courtyard','pth_inside_courtyard','npth_inside_courtyard',
         'silk_overlap','silk_edge_clearance','text_height','text_thickness','text_on_edge_cuts','invalid_outline',
         'mirrored_text_on_front_layer','nonmirrored_text_on_back_layer','unresolved_variable','through_hole_pad_without_hole',
         'lib_footprint_issues','lib_footprint_mismatch','footprint','footprint_type_mismatch','footprint_symbol_mismatch',
         'footprint_symbol_field_mismatch','footprint_filters_mismatch','missing_footprint','duplicate_footprints',
         'extra_footprint','net_conflict','zones_intersect'}
# KiCad only warns about these. A full list of them hides no error.
WARNINGS = {'connection_width','copper_sliver','hole_to_hole','holes_co_located','isolated_copper','padstack',
            'silk_over_copper','track_dangling','track_not_centered_on_via','via_dangling'}
# Rules at the end of .kicad_dru win. These silence pads, graphics and text among themselves. Nothing here may name a track,
# a via or a zone. Without a clearance between two pads KiCad does not look for a short there either.
SILENT = {'clearance','hole_clearance','shorting_items','hole_to_hole','copper_edge_clearance','annular_width',
          'drill_out_of_range','items_not_allowed','solder_mask_bridge','creepage'}
KINDS = ('Pad','Graphic','Text','Text Box','Dimension')
QUIET = """
(rule "PCB Assist pairs" (condition "({A}) && ({B})") (constraint clearance (min 0mm)) (constraint hole_clearance (min 0mm))
 (constraint hole_to_hole (min 0mm)) (constraint edge_clearance (min 0mm)){more})
(rule "PCB Assist pads" (condition "A.Type == 'Pad'") (constraint annular_width (min 0mm)) (constraint hole_size (min 0mm)))
(rule "PCB Assist keepouts" (condition "{A} || A.Type == 'Footprint'") (constraint disallow pad hole footprint graphic text)
 (severity ignore))
"""


def objects(text):
    """IDs of all objects in the text of a board, and those of its tracks, arcs, vias and zones. Rule areas do not count."""
    every,copper,last = [],set(),None
    for track,keepout,other,uid in OBJECT.findall(text):
        if uid:
            uid = uid.lower() if '-' in uid else f'{EMPTY[:-12]}{uid.lower():0>12}'  # KiCad 5 writes 8 digits
            every.append(uid)
            if last:
                last = uid
                copper.add(uid)
        elif keepout:
            copper.discard(last)
        elif track or other:
            last = track
    return every,copper


def fixed(violation, every, copper, opened):
    """Whether a finding is only about objects that are neither tracks nor zones. opened: the board has an OPENING."""
    ids = [i.get('uuid') for i in violation.get('items',[])]
    if not ids or opened and violation['type']=='solder_mask_bridge':
        return False
    return all(i in every and i not in copper and i!=EMPTY for i in ids)


def most(name):
    """How many findings of a type KiCad lists."""
    return 499 if name in LONG else 199


def full(report):
    """Types with as many findings as KiCad lists at most."""
    count = Counter(v['type'] for group in GROUPS for v in report.get(group,[]))
    return {name for name,n in count.items() if n>=most(name)}


def cut_errors(report):
    """Types of errors with a full list, for a comparison of two boards whose parts differ. There every pad matters."""
    errors = {v['type'] for v in report['violations'] if v['severity']=='error'}
    return sorted(full(report)&(errors|{'unconnected_items'}))


def hidden(report):
    """Types of errors that this report may lack for tracks, vias and zones."""
    if 'limited' in report:
        return report['limited']['hidden']
    return sorted(full(report)-FIXED-(WARNINGS-set(cut_errors(report))))


def limited(report):
    """dict(types, hidden) for the user if a list of KiCad is full and that matters for tracks, otherwise None."""
    lost = hidden(report)
    return report.get('limited') or (dict(types=lost,hidden=lost) if lost else None)


def quiet(command, project, rules, timeout, openings=True):
    """The report of the same board where pads, graphics and text do not disturb each other, or None.

    openings=False: also without the openings that are drawn on the solder mask. They lie on the paste there, which has no checks.
    """
    pcb = Path(command[-1])
    saved = '--save-board' in command  # then the fill in the file is the one of the first report
    drop = {'--save-board','--schematic-parity',*(['--refill-zones'] if saved else [])}
    pair = [' || '.join(f"{side}.Type == '{kind}'" for kind in KINDS) for side in 'AB']
    more = ''.join(f' (constraint {name} (min 0mm))' for name in ('physical_clearance','physical_hole_clearance','creepage')
                   if name.encode() in rules)
    try:
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder)/pcb.name
            text = pcb.read_bytes()
            # The same for the openings in the mask of one footprint.
            text,n = re.subn(rb'(\(allow_soldermask_bridges_in_footprints )\w+',rb'\1yes',text)
            if not n:
                text = re.sub(rb'\(setup\b',b'(setup (allow_soldermask_bridges_in_footprints yes)',text,count=1)
            if not openings:
                text = OPENING.sub(lambda m:m[0].replace('.Mask','.Paste'),text.decode(errors='surrogateescape')).encode(errors='surrogateescape')
            copy.write_bytes(text)
            if project is not None:
                copy.with_suffix('.kicad_pro').write_bytes(project)
            copy.with_suffix('.kicad_dru').write_bytes((rules.strip() or b'(version 1)')+QUIET.format(
                A=pair[0],B=pair[1],more=more).encode())
            args = [a for a in command[:-1] if a not in drop]
            args[args.index('-o')+1] = target = Path(folder)/'quiet.json'
            subprocess.run([*args,copy],check=True,timeout=timeout,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            return json.loads(target.read_text())
    except (subprocess.SubprocessError,OSError,ValueError):
        return None


def run(command, **options):
    """kicad-cli pcb drc [...] -o REPORT BOARD. Completes the report if KiCad has cut one of its lists.

    A board can have more errors of its own than KiCad lists. Then a second run without them names all errors of tracks,
    vias and zones, and those that are missing are added to the report. "limited" in the report names the types with a full
    list, and as "hidden" those that may still lack errors of tracks. "apart" names those that lack only findings about
    an OPENING, which a third run without the openings has shown. See outside().
    """
    pcb = Path(command[-1])
    project,rules = (file.read_bytes() if file.is_file() else None
                     for file in (pcb.with_suffix('.kicad_pro'),pcb.with_suffix('.kicad_dru')))
    subprocess.run(command,check=True,**options)
    path = Path(command[command.index('-o')+1])
    report = json.loads(path.read_text())
    cut = full(report)
    if not cut&SILENT:
        return
    second = quiet(command,project,rules or b'',options.get('timeout',900))
    text = pcb.read_text(errors='replace')
    opened = {'solder_mask_bridge'} if OPENING.search(text) else set()
    if second:
        every,copper = objects(text)
        every = set(every)
        def same(v):
            return (v['type'],v.get('description'),
                    *sorted((i.get('description',''),*i.get('pos',{}).values()) for i in v.get('items',[])))
        def add(found, types):
            known = Counter(map(same,report['violations']))
            for v in found['violations']:
                if v['type'] in types and not fixed(v,every,copper,opened):
                    if known[same(v)]:
                        known[same(v)] -= 1
                    else:
                        report['violations'].append(v)
        add(second,cut|COPPER if cut&COPPER else cut)
        if opened&cut:
            third = quiet(command,project,rules or b'',options.get('timeout',900),False)
            if third and not opened&full(third):
                add(third,opened)
                report['apart'] = sorted(opened)
    lost = set(hidden(report)) - (SILENT-opened-full(second) if second else set())
    report['limited'] = dict(types=sorted(cut&SILENT|lost),hidden=sorted(lost))
    path.write_text(json.dumps(report,ensure_ascii=False,indent=4))


def refill(pcb, report):
    """Fill the zones of a finished board, save it and write the report. A fill that hangs passes as a rule when it is repeated.

    Raises SubprocessError after the last try. The board is then the one from before.
    """
    files = {file:file.read_bytes() for file in (pcb,pcb.with_suffix('.kicad_pro')) if file.is_file()}
    for limit in LIMITS:
        try:
            return run(['kicad-cli','pcb','drc','--refill-zones','--save-board','--severity-all','--all-track-errors',
                        '--format','json','-o',report,pcb],timeout=limit)
        except subprocess.SubprocessError as exc:
            error = exc
            for file,data in files.items():
                file.write_bytes(data)
            print(f'KiCad has not filled the zones: {exc}',flush=True)
    raise error


def comparable(report, cut, lost):
    """The report without findings that say nothing when the lists of these types are cut in one of two reports."""
    def keep(v):
        return v['type'] not in lost and (v['type'] not in cut or v['type'] not in FIXED and not v.get('fixed'))
    if not cut|lost:
        return report
    return dict(report,**{group:[v for v in report[group] if keep(v)] for group in GROUPS if group in report})


def new(after, before, count, lost=None):
    """Findings of a report that are not in the one before. count makes a Counter of keys from a report.

    Both boards have the same pads. If KiCad has cut a list, findings between pads and other fixed objects do not count.
    Types that may still hide errors of tracks (lost) do not count at all, since KiCad lists others every time.
    """
    cut = full(before)|(full(after)-FIXED)
    cut |= COPPER if cut&COPPER else set()
    cut.discard('unconnected_items')  # an open between two pads is a matter of tracks
    lost = {*hidden(before),*hidden(after)} if lost is None else lost
    return count(comparable(after,cut,lost))-count(comparable(before,cut,lost))


class Openings(dict):
    """{name: (layer, box)} of openings in the mask. whole: all of the board, each with everything that it can reach."""
    whole = False

    def __init__(self, *args):
        super().__init__(*args)
        self.last = {}

    def join(self, rows):
        """Add more boxes. In a whole set, and for an ID that repeats, they get names of their own, so that no box is lost."""
        for name,row in rows.items():
            self[self.free(name) if self.whole or name in self.last else name] = row
        return self

    def free(self, name):
        n = self.last[name] = self.last.get(name,1)+1
        return f'{name} {n}'


def outside(report, guarded):
    """The report without the findings about openings in the mask, whose list was full.

    guarded: Openings of the whole board. Only for a caller that lets no copper in them change: then no track can cause such
    a finding. The others are complete, except between pads, and tracks have no part in those.
    """
    def keep(v):
        return v['type']!='solder_mask_bridge' or not v.get('still') and not any(i.get('uuid') in guarded for i in v.get('items',[]))
    limited = report.get('limited')
    if limited and 'solder_mask_bridge' in report.get('apart',()):
        limited = dict(limited,hidden=[name for name in limited['hidden'] if name!='solder_mask_bridge'])
    return dict(report,violations=list(filter(keep,report['violations'])),**(dict(limited=limited) if limited else {}))


def extra(after, before, count, guarded=()):
    """new() for a decision about copper: a list that may hide errors of tracks counts as an error, and its findings too.

    guarded: what optimize.bad_masks() has found. If those are all openings, see outside().
    """
    if getattr(guarded,'whole',False) and 'solder_mask_bridge' in before.get('apart',()):
        after,before = outside(after,guarded),outside(before,guarded)
    return new(after,before,count,set())+Counter((name,'error','KiCad list is full') for name in hidden(after))


def load(path):
    """A report of kicad-cli for a comparison. Marks objects that share their ID with another one of the board beside it.

    Boards from KiCad 5 repeat the ID of a copied footprint. KiCad then names either of the two, like without an ID.
    Keep the board beside the report: without it no object is marked, and two such reports are not comparable.
    """
    report = json.loads(Path(path).read_text())
    board = Path(path).parent/report.get('source','')
    text = board.read_text(errors='replace') if board.is_file() else ''
    every,copper = objects(text)
    opened = OPENING.search(text)
    count = Counter(every)
    for row in (row for group in GROUPS for row in report.get(group,[])):
        if fixed(row,count,copper,opened):
            row['fixed'] = True
        elif row['type']=='solder_mask_bridge' and fixed(row,count,copper,False):
            row['still'] = True
        for item in row.get('items',[]):
            if count[item.get('uuid')]>1:
                item['shared'] = True
    return report


def layer(violation):
    """Layer of a starved_thermal error, otherwise an empty string.

    For a zone on several layers the items are identical and only the description names the layer.
    The whole description would not do: it also holds the number of spokes, which may change.
    """
    if violation['type']!='starved_thermal':
        return ''
    found = LAYER.search(violation.get('description',''))
    return found[1] if found else ''


def items(violation):
    """The objects to show for a finding.

    KiCad looks every object up by its ID. Files of KiCad 4 and 5 hold objects without one, and a finding
    about a single object has an empty second ID. For both KiCad names any object that has no ID, another
    one after the file has been saved anew. The second one is noise, the first may still be the right one.
    """
    found = violation.get('items',[])
    return found[:1]+[i for i in found[1:] if i.get('uuid')!=EMPTY]


def known(violation):
    """The objects for a comparison of two reports. One without an ID of its own is {}: its name and place mean nothing."""
    return [{} if i.get('uuid')==EMPTY or i.get('shared') else i for i in items(violation)]


def key(violation, layered=True):
    """One line that is equal for the same error in two reports. UUIDs change between copies.

    Every script that compares reports takes the key from here. layered=False gives the key used
    before 24 December 2026. Read the reports with load(), it finds the objects that share an ID.
    """
    parts = sorted((i.get('description',''),i.get('pos',{}).get('x'),i.get('pos',{}).get('y'))
                   for i in (known(violation) if layered else violation.get('items',[])))
    where = layer(violation) if layered else ''
    return json.dumps([violation['type'],parts or violation.get('description'),*filter(None,[where])],ensure_ascii=False)
