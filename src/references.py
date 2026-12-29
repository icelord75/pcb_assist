"""One stable name for each footprint, also where a board repeats a reference or leaves it empty."""
from collections import Counter, defaultdict
import pcbnew as k


def order(fp):
    """Position first, then content. KiCad may reorder footprints on save, and boards without stored
    ids get new UUIDs at every load, so neither can number the parts."""
    x,y = fp.GetPosition()
    return (y,x,fp.IsFlipped(),fp.GetOrientationDegrees(),str(fp.GetFPID().GetLibItemName()),fp.GetValue(),
            sorted((p.GetNumber(),p.GetNetname(),*p.GetPosition(),*p.GetSize(),*p.GetDrillSize()) for p in fp.Pads()))


def display_refs(board):
    """[(name, footprint)] in board order. A unique reference is its own name, others get a number:
    J8#1, REF**#2, #1. Names serve reports and comparisons only, the project is never re-annotated."""
    fps = list(board.GetFootprints())
    names = [fp.GetReference() for fp in fps]
    groups = defaultdict(list)
    for i,ref in enumerate(names):
        groups[ref].append(i)
    for ref,members in groups.items():
        if len(members)>1:
            free = (name for n in range(1,len(fps)+len(members)) if (name:=f'{ref}#{n}') not in groups)
            for i,name in zip(sorted(members,key=lambda i:order(fps[i])),free):
                names[i] = name
    return list(zip(names,fps))


def repeats(board):
    """Shared references that matter electrically: [{ref, parts, nets}].

    Holes, logos and marks are ordinary: a part without a reference or with a single pad number
    counts only with a net."""
    groups = defaultdict(list)
    for name,fp in display_refs(board):
        ref = fp.GetReference()
        if name!=ref:
            nets = {p.GetNetname() for p in fp.Pads()}-{''}
            pins = {p.GetNumber() for p in fp.Pads() if p.GetAttribute()!=k.PAD_ATTRIB_NPTH}
            groups[ref].append((int(name.rpartition('#')[2]),name,nets,len(pins)>1))
    rows = []
    for ref,parts in sorted(groups.items()):
        if not ref or ref[-1] in '*?':
            parts = [part for part in parts if part[2]]
        elif not any(nets or component for *_,nets,component in parts):
            continue
        if parts:
            rows.append(dict(ref=ref,parts=[part[1] for part in sorted(parts)],
                             nets=sorted(set().union(*(part[2] for part in parts)))))
    return rows


def named(cfg):
    """References and REF.pad names that a profile or grid file selects. pads_only is a rule for every
    part with that reference, not a selection."""
    place,links = cfg.get('place',{}),cfg.get('decoupling',{}).get('pairs',{})
    refs = {*place,*links,*(rule['pair'][1] for rule in place.values()),*(pair[1] for pair in links.values() if isinstance(pair,list) and len(pair)==3),
            *(ref for key in ('fixed','contact_refs') for ref in cfg.get(key,())),
            *(ref for ref,_ in cfg.get('no_vias',())),*(ref for group in cfg.get('groups',()) for ref in group),
            *cfg.get('access',{}).get('ports',())}
    pads = {name for key in ('offsets','mounts','connected') for name in cfg.get(key,())}
    if 'escape' in cfg:
        refs,pads = (outer|inner for outer,inner in zip((refs,pads),named(cfg['escape'])))
    return refs,pads


def check_refs(board, *settings):
    """Refuse settings that name one of several footprints with the same reference.

    A repeat that no setting names is no obstacle."""
    parts = display_refs(board)
    extra = [(name,fp) for name,fp in parts if name!=fp.GetReference()]
    if not extra:
        return
    # The names from the report are refused as well: the project has no such references.
    shared = {ref for name,fp in extra for ref in (name,fp.GetReference())}
    pads = Counter(name for _,fp in parts for name in {fp.GetReference()+'.'+p.GetNumber() for p in fp.Pads()})
    twice = {name for name,n in pads.items() if n>1} | {name+'.'+p.GetNumber() for name,fp in extra for p in fp.Pads()}
    for cfg in settings:
        refs,pins = named(cfg)
        refs |= {name for name,_ in extra}.intersection(cfg.get('pads_only',()))
        wrong = sorted(refs&shared)+sorted(pins&twice)
        if wrong:
            raise ValueError('Ambiguous reference: '+', '.join(wrong)+
                             '. Several footprints share it. Give each its own reference in KiCad')
