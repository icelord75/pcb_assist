"""Track widths of the KiCad net classes on two layers: what the router starts with, what a net should get, what it got."""
from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import pcbnew as k
import contacts
import drc_key
import net_classes
import sides
from grid_rules import DEFAULTS, class_widths
from power import validate

NOTE = 'routed-width.json'   # travels beside the board like skipped-sheets.json
DRAWN = '.drawn-widths.json' # travels with the board of the same name: {net: mm} that the user has drawn wider than the class asks for
TRACKS = 'tracks of the board'
TRUNK = .1, 5                # share of a net and mm that make a trunk. Power is a tree: one wide trunk, many thin branches
WIDER = 1.1                  # times the class width. Less is no intention, and every width more makes the choice of the router harder
LIMIT = 2                    # mm, as width_mm
WIDEST = 10                  # mm, as power_widths
PASSES = 120                 # of a try that has a fallback. 145 routed boards needed up to 115
SECONDS,LEAST = 3600,1200    # all tries with a fallback share SECONDS, but each may have LEAST. Large boards needed up to 2545
WINDOW,GAIN,MANY = 10,.8,300 # a try is given up when WINDOW passes leave more than GAIN of MANY conflicts or more.
                             # Of 697 stored runs that ended without conflicts none would have been stopped
NEED = (1000,5),(3000,8),(10000,16) # conflicts, and the fewest passes that any of 1003 solved runs still needed from there
WHOLE = *NEED,(20000,34)     # for the next try. A single board was solved from so many conflicts, too little to stop a try on
PACE = .25                   # a try is given up when that many passes do not fit into the time left, even if each took only
                             # this part of the fastest one so far. In 159 timed runs they took at least 0.62 of it


def project(board):
    return Path(board.GetFileName()).with_suffix('.kicad_pro')


def kept(board):
    """{net: mm} of the file beside the board, {} without it."""
    file = Path(board.GetFileName()).with_suffix(DRAWN) if board.GetFileName() else None
    if not file or not file.is_file():
        return {}
    try:
        return validate(json.loads(file.read_text(encoding='utf-8')))
    except ValueError as error:
        raise ValueError(f'{file.name} cannot be read: {error}') from None


def drawn(board):
    """{net: mm} for nets that the tracks of this board give clearly more than their class.

    The net gets the width of its trunk, see TRUNK, or of half of its length when it is short. So a wide end at a connector
    does not count. The widths that an earlier run chose itself or took from the classes and the profile of that time are no wish of the user.
    What an earlier run has found stays: its result may be narrower.
    """
    note = Path(board.GetFileName()).with_name(NOTE) if board.GetFileName() else None
    earlier = json.loads(note.read_text(encoding='utf-8')) if note and note.is_file() else {}
    aims = earlier.get('widths',{})
    tracks = {}
    for t in board.GetTracks():
        if t.GetClass()!='PCB_VIA' and t.GetNetname() and t.GetLength():
            tracks.setdefault(t.GetNetname(),[]).append((t.GetWidth()/1e6,t.GetLength()/1e6))
    least,result = classes(board),{}
    for name,rows in tracks.items():
        total,covered = sum(length for _,length in rows),0
        for width,length in sorted(rows,reverse=True):
            covered += length
            if covered>=total/2 or covered>=max(TRUNK[0]*total,TRUNK[1]):
                break
        if width!=earlier.get('width_mm') and width>aims.get(name,0)+.0005 and width>=WIDER*least.get(name,DEFAULTS['width_mm'])-1e-6:
            result[name] = round(min(width,WIDEST),4)
    before = kept(board)
    return dict(sorted({name:max(result.get(name,0),before.get(name,0)) for name in {*result,*before}}.items()))


def follows(rules):
    """True when the widths of the board count: the user has given the router no width of its own."""
    return class_widths(rules) and 'width_mm' not in rules


def remember(board, rules, own):
    """Write drawn() beside a copy before its tracks go. Nets of `own`, the power_widths of the profile, have their width from there."""
    found = {name:width for name,width in drawn(board).items() if name not in own} if follows(rules) else {}
    file = Path(board.GetFileName()).with_suffix(DRAWN)
    file.unlink(missing_ok=True)
    if found:
        file.write_text(json.dumps(found,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return found


def wanted(board):
    """{net: mm}: the class width, or what the user has drawn if that is more."""
    result = classes(board)
    for name,width in kept(board).items():
        result[name] = max(width,result.get(name,0))
    return result


def classes(board):
    """{net: class width in mm}. Empty without a project, which snapshot() also writes for KiCad 5 boards."""
    table = net_classes.table(board,project(board)) if board.GetFileName() else {}
    result = {}
    for net in board.GetNetInfo().NetsByNetcode().values():
        width = table.get(str(net.GetNetClassName()),{}).get('track_width',0)
        if net.GetNetname() and width>0:
            result[net.GetNetname()] = width
    return result


def microns(width):
    """Whole micrometres for the router, never below the class."""
    return max(1,math.ceil(round(min(width,LIMIT)*1000,3)))


def plans(board, cfg, explicit, narrow, chosen=None):
    """Tries of the router: [dict(width_mm, source, wide={net: um})], the last one as without net classes.

    chosen: {net: mm} of the user, power_widths of the profile. They come before the class, but change only the room for their nets,
    not the width that all nets start with. When there is no such room, the same width is tried without it before a narrower one:
    a wish for one net must not cost the others their width. The try with the room is an extra one, see extra().
    """
    pads = Counter(p.GetNetname() for p in board.GetPads() if p.IsOnLayer(k.F_Cu) or p.IsOnLayer(k.B_Cu))
    routed = [name for name,count in pads.items() if name and count>1]
    goal = {name:microns(width) for name,width in wanted(board).items() if name in routed}
    def smallest(goal):
        return min(goal.values())/1000 if goal and len(goal)==len(routed) else 0
    own = smallest({name:microns(width) for name,width in classes(board).items() if name in routed})
    aims = {**goal,**{name:microns(width) for name,width in (chosen or {}).items() if name in routed}}
    result = []
    for width in dict.fromkeys([narrow] if explicit else [max(narrow,smallest(goal)),max(narrow,own),narrow]):
        source = ('settings' if explicit else 'net classes' if width==own else TRACKS if width==smallest(goal) else
                  'board minimum' if width>DEFAULTS['width_mm'] else 'default')
        wide,usual = ({name:um for name,um in nets.items() if um>round(width*1000)} for nets in (aims,goal))
        result.append(dict(width_mm=width,source=source,wide=wide))
        if any(um>usual.get(name,0) for name,um in wide.items()):
            result[-1]['extra'] = True
            if usual or width>narrow:  # else the last try is the same
                result.append(dict(width_mm=width,source=source,wide=usual))
    if result[-1]['wide']:
        result.append(dict(width_mm=width,source=source,wide={}))
    return result


def extra(row):
    """True for a try, or its row in the note, that comes on top of those with the class widths and must take no time from them."""
    return row['source']==TRACKS or row.get('extra',False)


def conflicts(log):
    """What each pass has left, from passes.log. Its last line may still be being written."""
    left = []
    for line in log.read_text(errors='replace').splitlines(True):
        row = line.split()
        if line.endswith('\n') and len(row)>2 and all(x.isdecimal() for x in row[:3]):
            left[int(row[0]):] = [int(row[1])]  # a resumed run may repeat a pass
    return left


def stalled(left):
    """True when a router has stopped getting better."""
    if len(left)<=WINDOW:
        return False
    best = min(left[-WINDOW:])
    return min(left)>=MANY and best>=GAIN*min(left[:-WINDOW])


def late(count, fastest, left, table=NEED):
    """True when a router that needs `fastest` seconds for a pass has too little time for this many conflicts."""
    return 0<left<max((need for most,need in table if count>=most),default=0)*fastest*PACE


def share(seconds):
    """The time of a try that has a fallback when the earlier ones have left `seconds`."""
    return max(LEAST,seconds)


def watch(log, limit, clock=time.monotonic):
    """For a router that starts now and has `limit` seconds: a function that names why it is to be given up, or ''.

    late: the rest of the time is too short. slow: what the next try may have is too short as well, so it has no chance either.
    """
    done,began = len(conflicts(log)),clock()  # passes from before a pause say nothing about the speed
    before,fastest = None,0
    def verdict():
        nonlocal done,before,fastest
        left,now = conflicts(log),clock()
        if len(left)>done:
            # The first pass is no measure: it has nothing to rip up, and its time includes the start.
            if before is not None:
                fastest = min(fastest or math.inf,(now-before)/(len(left)-done))
            done,before = len(left),now
            if late(left[-1],fastest,limit-(now-began)):
                return 'slow' if late(left[1],fastest,share(limit-(now-began)),WHOLE) else 'late'
        return 'stalled' if stalled(left) else ''
    return verdict


def width_limit(violation):
    """(limit, actual) in nm of a finding on the width of a track, else (0, 0). The text depends on the language, its numbers do not."""
    if violation['type']!='track_width':
        return 0,0
    found = re.findall(r'(\d+[.,]\d+) (?:mm|мм)',violation['description'])[-2:]
    return tuple(round(float(x.replace(',','.'))*1e6) for x in found) if len(found)==2 else (0,0)


def too_narrow(violation):
    """The minimum in nm that a track is below, 0 for any other finding."""
    least,actual = width_limit(violation)
    return least if actual<least else 0


def too_wide(violation):
    """The maximum in nm that a track is above, 0 for any other finding."""
    most,actual = width_limit(violation)
    return most if 0<most<actual else 0


def narrow_list(report):
    """True when tracks below a minimum alone fill the list of KiCad. It names 199 of them, widening is meant for all."""
    rows = [v for v in report['violations'] if v['type']=='track_width']
    return len(rows)>=drc_key.most('track_width') and all(map(too_narrow,rows))


def without_narrow(report):
    """The report without tracks below a minimum, to compare it with another one when they fill the list of either."""
    result = dict(report,violations=[v for v in report['violations'] if not too_narrow(v)])
    if 'limited' in report:
        result['limited'] = {name:[t for t in types if t!='track_width'] for name,types in report['limited'].items()}
    return result


def hidden(report):
    """Types that may still lack errors of tracks, for a decision about widening."""
    return drc_key.hidden(without_narrow(report) if narrow_list(report) else report)


def problems(pcb, report, widening=False, skipped=()):
    """Errors on tracks and vias, and missing connections. The bare board had none of these errors.

    widening: a track below a minimum does not count. It is widened later, and if its class is below the minimum as well,
    the next try would be no way out: it is narrower still.
    skipped: names, places and layers of pads that the router left out. No width connects them.
    When a list may lack errors of tracks and names one, it counts as full of them: how many it names differs from run to run.
    When it names none, that is no reason to give up a route. The report tells the user about the list.
    """
    board = k.LoadBoard(str(pcb))
    copper = {t.m_Uuid.AsString() for t in board.GetTracks() if t.GetNetname()}  # what has no net came with the board
    data = json.loads(report.read_text())
    pads = [(f'{fp.GetReference()}.{p.GetNumber()}',p) for fp in board.GetFootprints() for p in fp.Pads()] if skipped else []
    # Pads of one footprint may share a number.
    left = {p.m_Uuid.AsString():p.GetNetCode() for p in (
        min((p for name,p in pads if name==ref),key=lambda p:(not p.IsOnLayer(layer),(p.GetPosition()-at).EuclideanNorm()))
        for ref,at,layer in skipped)}
    # One connection for each of them. A second one means that the pads around it are apart as well.
    through = Counter(next((left[i['uuid']] for i in row['items'] if i['uuid'] in left),None) for row in data['unconnected_items'])
    pardon = sum(min(count,through[net]) for net,count in Counter(left.values()).items())
    lost = drc_key.hidden(data)
    found = Counter(v['type'] for v in data['violations'] if v['severity']=='error' and any(i['uuid'] in copper for i in v['items'])
                    and not (widening and too_narrow(v)))
    return len(data['unconnected_items'])-pardon+sum(drc_key.most(name) if name in lost else n for name,n in found.items())


def too_close(pcb, report):
    """Errors for tracks and vias that are too close to other copper or to a hole. The bare board had none."""
    copper = {t.m_Uuid.AsString() for t in k.LoadBoard(str(pcb)).GetTracks() if t.GetNetname()}
    types = {*drc_key.COPPER,'copper_edge_clearance'}
    data = json.loads(report.read_text())
    return sum(
        v['severity']=='error' and v['type'] in types and any(i['uuid'] in copper for i in v['items'])
        for v in data['violations'])


def on_board(board, rules, cfg):
    """cfg with the width this board was routed with, when rules leave it to the net classes.

    The note beside the board names it. Without a note it is the narrowest track, since widening only adds copper.
    Nothing is widened in a contact window, so its own tracks count there: a pair or a track drawn by hand may be narrower.
    """
    if not class_widths(rules) or 'width_mm' in rules:
        return cfg
    tracks = [t for t in board.GetTracks() if t.GetClass()!='PCB_VIA']
    if cfg.get('contact_refs'):
        tracks = contacts.crossing(board,cfg['contact_refs'],tracks) or tracks
    widths = {round(t.GetWidth()/1e6,6) for t in tracks}
    if not widths:
        return cfg
    note = Path(board.GetFileName()).with_name(NOTE) if board.GetFileName() else None
    routed = json.loads(note.read_text(encoding='utf-8'))['width_mm'] if note and note.is_file() else 0
    width = routed if routed in widths else min(widths)
    return dict(cfg,width_mm=max(cfg.get('width_mm',DEFAULTS['width_mm']),width),class_widths=True)


def rules_for(board, cfg, nm):
    """cfg to route anew a track of nm. None if the router cannot keep this width here.

    The router knows whole micrometres only and searches with the next one. exact() gives the track its own width.
    """
    from board_rules import resolve
    nm = math.ceil(nm/1000)*1000
    if not 1000<=nm<=LIMIT*1e6:
        return None
    try:
        cfg = {**cfg,**resolve(board,{**cfg,'width_mm':nm/1e6},2)}
    except ValueError:
        return None
    return cfg if round(cfg['width_mm']*1e6)==nm else None


def exact(paths, nm):
    """Paths of the router with this width. 6 or 8 mil are no whole micrometres."""
    return [' '.join([net,f'{nm/1000:g}',*rest]) for net,_,*rest in map(str.split,paths)] if nm%1000 else paths


def targets(board, chosen):
    """{net: mm} for nets with a track narrower than its class. Widths the user chose for a net come first."""
    goal = {name:min(width,WIDEST) for name,width in {**wanted(board),**chosen}.items()}
    thin = {t.GetNetname() for t in board.GetTracks() if t.GetClass()=='PCB_TRACK' and not t.IsLocked()
            and t.GetWidth()<k.FromMM(goal.get(t.GetNetname(),0))-500}
    return {name:goal[name] for name in sorted(thin)}


def automatic(board, rules):
    """True if width_mm of the settings beside a routed board is what the router chose there, not what the user wants."""
    note = board.with_name(NOTE)
    if not class_widths(rules) or 'width_mm' not in rules or not note.is_file():
        return False
    chosen = json.loads(note.read_text(encoding='utf-8'))
    return chosen['source']!='settings' and chosen['width_mm']==rules['width_mm']


def typed(board, rules, own=False):
    """rules beside a routed board without what the router chose there: its width, clearance and use of real outlines.

    own: rules are a file of the user. They repeat that choice only if the whole file is the one of the result.
    """
    saved = board.with_name('grid2.json')
    own = own and not (saved.is_file() and json.loads(saved.read_text(encoding='utf-8'))==rules)
    rules = dict(rules)
    if automatic(board,rules):
        del rules['width_mm']
    note = board.with_name(NOTE)
    if note.is_file() and not own:
        for key,value in json.loads(note.read_text(encoding='utf-8')).get('chosen',{}).items():
            if key in rules and rules[key]==value:
                del rules[key]
    return rules


def widen(board, out, grid, profile, frozen, env=None, log=None):
    """Give a routed copy its class widths with optimize.py. Its audited report folder, None if nothing was changed.

    The routed board is good without this step, so it cannot fail the run.
    """
    run = subprocess.run([sys.executable,'-u','-B',Path(__file__).with_name('optimize.py'),board,out,'--class-widths',
                          '--grid2',grid,'--profile',profile,'--frozen',frozen],
                         env=env,stdout=log,stderr=subprocess.STDOUT if log else None)
    if run.returncode in (0,2) and (out/'report'/'metrics.json').is_file():
        return out/'report'
    if run.returncode:
        print(f'Grid 2 · tracks keep the width of the router, widening stopped ({run.returncode}), see {out}',flush=True)
    return None


def finish(board, out, grid, profile, frozen, env=None, log=None, most=None, routed=None):
    """widen(), then pour_ties.py, then power_vias.py with enough copper for the vias on wide tracks: what grid2.py does itself without --keep-width.

    most: vias allowed, default via_limit of the profile. routed: the board that grid2.py has left. Steps since then may have cut its copper areas.
    The result is in out/report, those before the ties and the vias in out/report-before-*. Returns the audited report folder, None if nothing was changed.
    """
    report,rules = widen(board,out,grid,profile,frozen,env,log),json.loads(Path(grid).read_text())
    if rules.get('contact_refs'):
        return report
    steps = [('vias','power_vias.py','vias on wide tracks keep their size',[])]
    if rules.get('pour_ties',True) and (report or routed):
        steps.insert(0,('ties','pour_ties.py','copper areas were not checked again for pieces that are cut off',['--source',routed or board]))
    for name,program,trouble,more in steps:
        run = subprocess.run([sys.executable,'-u','-B',Path(__file__).with_name(program),report/Path(board).name if report else board,out/name,
                              '--grid2',grid,'--profile',profile,'--frozen',frozen,'--base',board,*more,*([] if most is None else ['--via-limit',str(most)])],
                             env=env,stdout=log,stderr=subprocess.STDOUT if log else None)
        if run.returncode:
            print(f"Grid 2 · {trouble} ({run.returncode}), see {out/name}",flush=True)
        elif (out/name/'report'/'metrics.json').is_file():
            if report:
                report.rename(out/f'report-before-{name}')
            report = (out/name/'report').rename(out/'report')
    return report


def achieved(board, skip=()):
    """{class: target, nets, length, full, below in mm, minimum}: how much of each class has its width.

    Nets that the user has drawn wider stand in rows of their own, "class · mm". Nets in skip have a width from elsewhere.
    """
    goal,own = wanted(board),classes(board)
    names = {n.GetNetname():str(n.GetNetClassName()) for n in board.GetNetInfo().NetsByNetcode().values()}
    result,nets = {},{}
    for t in sorted(board.GetTracks(),key=lambda t:t.GetNetname()):  # the names of the rows must not depend on the order
        name = t.GetNetname()
        if t.GetClass()=='PCB_VIA' or name not in goal or name in skip:
            continue
        key,width,length = net_classes.main(names[name]),t.GetWidth()/1e6,t.GetLength()/1e6
        if goal[name]!=own.get(name):
            key = f'{key} · {goal[name]:g} mm'
        elif result.get(key,{}).get('target',goal[name])!=goal[name]:
            key = names[name]  # same first class, but the width comes from another one
        row = result.setdefault(key,dict(target=goal[name],nets=0,length=0,full=0,below=0,minimum=width))
        nets.setdefault(key,set()).add(name)
        row['length'] += length
        row['full' if width>=goal[name]-.0005 else 'below'] += length
        row['minimum'] = min(row['minimum'],width)
    for key,row in result.items():
        row['nets'] = len(nets[key])
        for field in ('length','full','below'):
            row[field] = round(row[field],3)
    return dict(sorted(result.items()))


def audit(board, folder):
    """For the report: achieved widths and the note of the router about its own width."""
    try:
        rows = achieved(board)
    except ValueError as error:  # a damaged file must not stop the check of a board
        print(error,flush=True)
        rows = {}
    result = dict(classes=rows) if rows else {}
    if (folder/NOTE).is_file() and len(board.GetTracks()):
        result['router'] = json.loads((folder/NOTE).read_text(encoding='utf-8'))
        if (left:=result['router'].get('one_side')) and not sides.crossed(board,left):
            del result['router']['one_side']  # The board has come back to its single side.
        if result['router'].get('pours'):
            from pour_ties import still
            result['router']['pours'] = still(board,result['router']['pours'])
    return result
