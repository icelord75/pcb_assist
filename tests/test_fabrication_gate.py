"""A board with a short or an open must not reach the fabricator, whatever the project hides."""
from pathlib import Path
import itertools
import json
import re
import shutil
import subprocess
import pytest
import dfm
import fabrication as fab

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT/'examples/divider/divider.kicad_pcb'
TRACKS = [('/MID','F.Cu',(114.175,54),(110.825,54)),('/RET','F.Cu',(111.65,57),(115.85,57)),
          ('/RET','F.Cu',(115.85,54),(115.85,59.05)),('/RET','F.Cu',(115.85,59.05),(116.8,60)),
          ('/RET','B.Cu',(102,56.55),(102.45,57)),('/RET','B.Cu',(102.45,57),(111.65,57)),
          ('/VIN','F.Cu',(115.2,60),(113.65,60)),('/VIN','F.Cu',(113.65,60),(109.75,56.1)),
          ('/VIN','F.Cu',(109.75,56.1),(109.75,54.6)),('/VIN','F.Cu',(109.75,54.6),(109.15,54)),
          ('/VIN','F.Cu',(102,54),(109.15,54))]
EXTRA = dict(good=[],short=[('/MID','F.Cu',(114.175,54),(115.825,54))],
             cross=[('/MID','F.Cu',(113,54),(113,58))],open=[],
             layer=[('/VIN','In1.Cu',(102,54),(104,54))],outline=[])
CHECKS = dict(short=['shorting_items','solder_mask_bridge','clearance'],
              cross=['tracks_crossing','shorting_items','clearance'],open=['unconnected_items'],
              layer=['item_on_disabled_layer'])
CODE = dict(short='shorting_items',cross='tracks_crossing',open='unconnected_items',
            layer='item_on_disabled_layer')
HIDDEN = ['short','cross','open']


@pytest.fixture(scope='module')
def boards(tmp_path_factory):
    import pcbnew as k
    root = tmp_path_factory.mktemp('boards')
    def point(xy):
        return k.VECTOR2I(*(k.FromMM(v) for v in xy))
    for name,extra in EXTRA.items():
        folder = root/name
        folder.mkdir()
        for suffix in ('.kicad_pcb','.kicad_pro','.kicad_sch'):
            shutil.copyfile(DEMO.with_suffix(suffix),folder/('divider'+suffix))
        path = folder/DEMO.name
        project = path.with_suffix('.kicad_pro').read_bytes()
        board = k.LoadBoard(str(path))
        nets = {p.GetNetname():p.GetNet() for p in board.GetPads()}
        board.FindFootprintByReference('C1').SetPosition(point((116,60)))  # TRACKS are drawn for this spot
        for net,layer,a,b in TRACKS+extra:
            if name=='open' and a==(113.65,60):
                continue
            track = k.PCB_TRACK(board)
            track.SetStart(point(a))
            track.SetEnd(point(b))
            track.SetWidth(k.FromMM(.2))
            track.SetLayer(board.GetLayerID(layer))
            track.SetNet(nets[net])
            board.Add(track)
        via = k.PCB_VIA(board)
        via.SetPosition(point((111.65,57)))
        via.SetWidth(k.FromMM(.6))
        via.SetDrill(k.FromMM(.3))
        via.SetNet(nets['/RET'])
        board.Add(via)
        if name=='outline':
            board.Remove(next(d for d in board.GetDrawings() if d.GetLayerName()=='Edge.Cuts'))
        added = [t.m_Uuid.AsString() for t in reversed(list(board.GetTracks()))]
        k.SaveBoard(str(path),board)
        # KiCad picks the marker position by UUID order. Random ones made the exclusions miss.
        text = path.read_text()
        for n,uuid in enumerate(added):
            text = text.replace(uuid,f'ffffffff-0000-4000-8000-{n:012d}')
        path.write_text(text)
        path.with_suffix('.kicad_pro').write_bytes(project)
    return root


def copy(boards,name,folder,change=None,rules=None):
    pcb = Path(shutil.copytree(boards/name,folder/'in'))/DEMO.name
    if change:
        project = pcb.with_suffix('.kicad_pro')
        data = json.loads(project.read_text())
        change(data['board']['design_settings'])
        project.write_text(json.dumps(data))
    if rules:
        pcb.with_suffix('.kicad_dru').write_text(rules)
    return pcb


def severities(level,names):
    return lambda s:s['rule_severities'].update(dict.fromkeys(names,level))


def found(report,rule):
    return [f for f in report['findings'] if f['rule']==rule]


def exclude_all(pcb):
    """Exclude every reported place, as a user does in the KiCad window."""
    path = pcb.parent/'found.json'
    subprocess.run(['kicad-cli','pcb','drc','--format','json','-o',path,pcb],check=True)
    data = json.loads(path.read_text())
    marks = []
    for item in data['violations']+data['unconnected_items']:
        ids = [o['uuid'] for o in item['items']]+['00000000-0000-0000-0000-000000000000']
        # KiCad matches the marker position, which the report does not contain. Try the likely ones.
        spots = {(round(o['pos']['x']*1e6),round(o['pos']['y']*1e6)) for o in item['items']}
        spots |= {(round(x*1e6),round(y*1e6)) for x,y in SPOTS}
        marks += [[f"{item['type']}|{x}|{y}|{a}|{b}",'agreed']
                  for (x,y),(a,b) in itertools.product(spots,(ids[:2],ids[1::-1]))]
    project = pcb.with_suffix('.kicad_pro')
    data = json.loads(project.read_text())
    data['board']['design_settings']['drc_exclusions'] = marks
    project.write_text(json.dumps(data))


SPOTS = [xy for t in TRACKS+EXTRA['short']+EXTRA['cross'] for xy in t[2:]]+[(113,57),(115,54)]


def test_good_board_still_exports(boards,tmp_path):
    r = fab.export(copy(boards,'good',tmp_path),tmp_path/'out','jlcpcb-2-1')
    assert not r['errors'] and (tmp_path/'out'/r['zip']).is_file()
    assert not found(r,'disabled_checks')


@pytest.mark.parametrize('level',['ignore','warning'])
@pytest.mark.parametrize('defect',list(CODE))
def test_project_cannot_hide_a_fault(boards,tmp_path,defect,level):
    pcb = copy(boards,defect,tmp_path,severities(level,CHECKS[defect]))
    before = {p.name:p.read_bytes() for p in pcb.parent.iterdir()}
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1')
    assert 'zip' not in r and not list(tmp_path.rglob('*.zip'))
    marks = found(r,CODE[defect])
    assert marks and all(f['level']=='errors' and f['points'] for f in marks)
    # One fault is listed once, although two checks see it.
    assert len(marks)==len({str(sorted(f['points'])) for f in marks})
    assert before=={p.name:p.read_bytes() for p in pcb.parent.iterdir()}


@pytest.mark.parametrize('rule',['(severity ignore) (constraint clearance (min 0.1mm))',
                                 '(severity exclusion) (constraint clearance (min 0.1mm))',
                                 '(constraint clearance (min -1mm))'])
@pytest.mark.parametrize('defect',['short','cross'])
def test_custom_rule_cannot_hide_a_fault(boards,tmp_path,defect,rule):
    pcb = copy(boards,defect,tmp_path,rules=f'(version 1)\n(rule "quiet one" {rule})\n')
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1')
    assert 'zip' not in r and any(f['level']=='errors' for f in found(r,CODE[defect]))
    named = [f for f in found(r,'disabled_checks') if 'quiet one' in f['detail']]
    assert bool(named)==('severity' in rule)


@pytest.mark.parametrize('ignored',[False,True])
@pytest.mark.parametrize('defect',HIDDEN)
def test_manual_exclusion_is_reported(boards,tmp_path,defect,ignored):
    pcb = copy(boards,defect,tmp_path)
    exclude_all(pcb)
    if ignored:
        project = pcb.with_suffix('.kicad_pro')
        data = json.loads(project.read_text())
        severities('ignore',CHECKS[defect])(data['board']['design_settings'])
        project.write_text(json.dumps(data))
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1')
    marks = found(r,CODE[defect])
    assert marks and len(marks)==len({str(sorted(f['points'])) for f in marks})
    for f in marks:
        assert f['level']=='warnings' and f['points']
        assert f['detail'].endswith('agreed · '+dfm.EXCLUDED)
    assert not r['errors'] and 'zip' in r
    page = (tmp_path/'out/dfm.html').read_text()
    assert 'agreed' in page


def test_disabled_checks_are_listed(boards,tmp_path):
    quiet = severities('ignore',['clearance','hole_clearance','silk_overlap','copper_edge_clearance','missing_courtyard',
                                 'pth_inside_courtyard',
                                 'shorting_items'])
    r = fab.export(copy(boards,'good',tmp_path,quiet),tmp_path/'out','jlcpcb-2-1',dfm_only=True)
    [mark] = found(r,'disabled_checks')
    assert mark['level']=='warnings'
    # The courtyard checks are off in KiCad's own templates. shorting_items runs in any case.
    assert mark['detail']=='clearance (только предел завода / factory limit only), ' \
                           'copper_edge_clearance, hole_clearance, silk_overlap'


def test_electrical_types_are_errors():
    r = dict(errors=[],warnings=[])
    items = [dict(type=t,severity='warning',description='x',items=[]) for t in (*dfm.ELECTRICAL,'silk_overlap')]
    dfm.drc_findings(r,dict(violations=items,unconnected_items=[],schematic_parity=[]))
    assert len(r['errors'])==len(dfm.ELECTRICAL) and len(r['warnings'])==1


def test_open_outline_is_blocked(boards,tmp_path):
    pcb = copy(boards,'outline',tmp_path,severities('ignore',['invalid_outline']))
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1')
    assert r['errors'] and 'zip' not in r


@pytest.mark.parametrize('kind',['hole','edge'])
@pytest.mark.parametrize('quiet',['project','rule'])
def test_cut_track_is_shown(boards,tmp_path,kind,quiet):
    """KiCad calls the net connected, but the finished track is cut in two."""
    name = dict(hole='hole_clearance',edge='copper_edge_clearance')[kind]
    word = dict(hole='hole_clearance',edge='edge_clearance')[kind]
    pcb = copy(boards,'good',tmp_path,severities('ignore',[name]) if quiet=='project' else None,
               f'(version 1)\n(rule off (constraint {word} (min -5mm)))\n' if quiet=='rule' else None)
    shape = ('(footprint "H" (layer "F.Cu") (uuid "eeeeeeee-0000-4000-8000-000000000001") (at 106 54)'
             ' (pad "" np_thru_hole circle (at 0 0) (size 1 1) (drill 1) (layers "*.Cu" "*.Mask")'
             ' (uuid "eeeeeeee-0000-4000-8000-000000000002")))' if kind=='hole' else
             '(gr_circle (center 106 54) (end 106.6 54) (stroke (width 0.05) (type solid)) (fill no)'
             ' (layer "Edge.Cuts") (uuid "eeeeeeee-0000-4000-8000-000000000003"))')
    text = pcb.read_text().rstrip()
    assert text.endswith(')')
    pcb.write_text(text[:-1]+shape+'\n)\n')
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1',dfm_only=True)
    assert r['complete'] and any(f['points'] for f in found(r,name)),r['findings']


def fake_drc(monkeypatch,data):
    def run(cmd,**kw):
        Path(cmd[cmd.index('-o')+1]).write_text(json.dumps(data))
    monkeypatch.setattr(dfm.subprocess,'run',run)


def crossing(n,excluded):
    return dict(type='tracks_crossing',severity='error',description='x',excluded=excluded,items=[
        dict(uuid=f'{n}{side}',description=side,pos=dict(x=n,y=0)) for side in 'ab'])


@pytest.mark.parametrize('excluded,errors',[(198,0),(199,1)])
def test_full_listing_is_not_trusted(boards,tmp_path,monkeypatch,excluded,errors):
    pcb = copy(boards,'good',tmp_path)
    data = dict(violations=[crossing(n,True) for n in range(excluded)],unconnected_items=[])
    fake_drc(monkeypatch,data)
    r = dict(errors=[],warnings=[],assumptions=[],profile=fab.profiles()[0])
    dfm.process_drc(pcb,tmp_path,r,data)
    assert len(r['errors'])==errors


def test_same_open_with_other_objects(boards,tmp_path,monkeypatch):
    def data(name):
        return dict(violations=[],schematic_parity=[],unconnected_items=[
            dict(type='unconnected_items',severity='error',description='x',items=[
                dict(uuid=name,description='x',pos=dict(x=1,y=1))])])
    fake_drc(monkeypatch,data('b'))
    r = dict(errors=[],warnings=[],assumptions=[],profile=fab.profiles()[0])
    dfm.process_drc(copy(boards,'good',tmp_path),tmp_path,r,data('a'))
    assert not r['errors']  # The first run has reported it already.
    import silkscreen
    assert not list(silkscreen.fresh(data('a'),data('b')))
    more = data('b')
    more['unconnected_items'] *= 2
    assert len(list(silkscreen.fresh(data('a'),more)))==1
    more['unconnected_items'][1] = dict(more['unconnected_items'][1],excluded=True)
    assert not list(silkscreen.fresh(data('a'),more))


def test_unreadable_rules_are_named(tmp_path):
    path = tmp_path/'a.kicad_dru'
    path.write_text('(version 1)\n(rule "hv" (constraint clearance (min 0.6mm))\n')
    assert dfm.quiet_rules(path)


V = '(version 1)\n'
GAP = '(constraint clearance (min 0.11mm))'
BROKEN = dict(typo=V+'(rule "hv" (constraint clearence (min 0.11mm)))',
              property=V+f'(rule "hv" (condition "A.Foo == 1") {GAP})',
              condition=V+f'(rule "hv" (condition "A.Type == ") {GAP})',
              version=f'(rule "hv" {GAP})',bracket=V+f'(rule "hv" {GAP}))',
              unclosed=V+f'(rule "hv" {GAP}',layer=V+f'(rule "hv" (layer "Nope") {GAP})')


@pytest.mark.parametrize('kind',list(BROKEN))
def test_dropped_rules_are_noticed(boards,tmp_path,kind):
    import pcbnew as k
    pcb = copy(boards,'good',tmp_path,rules=BROKEN[kind])
    assert dfm.custom_rules(k.LoadBoard(str(pcb)),pcb,tmp_path)=='dropped'


def test_dropped_rules_block_the_archive(boards,tmp_path):
    # KiCad ignores the quiet rule too, so the report must not list it.
    pcb = copy(boards,'good',tmp_path,rules=BROKEN['typo']+f'\n(rule "quiet" (severity ignore) {GAP})\n')
    before = {p.name:p.read_bytes() for p in pcb.parent.iterdir()}
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1')
    [mark] = found(r,'custom_rules')
    assert mark['level']=='errors' and mark['detail']==dfm.DROPPED
    assert 'zip' not in r and not list(tmp_path.rglob('*.zip'))
    assert not found(r,'disabled_checks')
    assert before=={p.name:p.read_bytes() for p in pcb.parent.iterdir()}


def test_working_rules_leave_no_trace(boards,tmp_path):
    rules = V+f'(rule "hv" (layer outer) (condition "A.NetClass == \'none\'") {GAP})\n# last line'
    # The project may turn assertions off. The probe must work anyway.
    pcb = copy(boards,'good',tmp_path,severities('ignore',['assertion_failure']),rules)
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1')
    assert not r['errors'] and 'zip' in r and r['custom_rules']=='applied'
    for path in (tmp_path/'out').rglob('*'):
        assert not path.is_file() or b'canary' not in path.read_bytes(),path


@pytest.mark.parametrize('text,runs',[(None,0),('',0),('(version 1)',0),('# note\n(version 1)\n',0),
                                      (V+f'(rule "hv" (layer "Top") {GAP})',1)])
def test_rules_are_probed_only_when_needed(boards,tmp_path,monkeypatch,text,runs):
    import pcbnew as k
    pcb = copy(boards,'good',tmp_path)
    if text is not None:
        pcb.with_suffix('.kicad_dru').write_text(text)
    board = k.LoadBoard(str(pcb))
    for fp in list(board.GetFootprints()):  # A board without footprints is probed too.
        board.Remove(fp)
    board.SetLayerName(k.F_Cu,'Top')
    calls = []
    real = subprocess.run
    monkeypatch.setattr(dfm.subprocess,'run',lambda cmd,**kw:calls.append(cmd) or real(cmd,**kw))
    assert dfm.custom_rules(board,pcb,tmp_path)==('applied' if runs else 'none')
    assert len(calls)==runs and sorted(p.name for p in tmp_path.iterdir())==['in']


def cut(text):
    return text[:len(text)//2]


@pytest.mark.parametrize('damage',[lambda t:'',cut,lambda t:t.replace('(symbol','<<<<<<< HEAD\n(symbol',1)],
                         ids=['empty','cut','merge'])
def test_damaged_schematic_blocks_the_archive(boards,tmp_path,damage):
    pcb = copy(boards,'good',tmp_path)
    sheet = pcb.with_suffix('.kicad_sch')
    sheet.write_text(damage(sheet.read_text()))
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1')
    [mark] = found(r,'schematic')
    assert mark['level']=='errors' and dfm.BAD_SHEET in mark['detail'] and 'zip' not in r and r['complete']


def test_missing_schematic_is_a_warning(boards,tmp_path):
    pcb = copy(boards,'good',tmp_path)
    pcb.with_suffix('.kicad_sch').unlink()
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1')
    assert [f['level'] for f in found(r,'schematic')]==['warnings'] and 'zip' in r


BLANK = '(kicad_sch (version 20250114) (generator "eeschema") (uuid "{}") (paper "A4") (lib_symbols))\n'


def with_sheet(pcb,ref,name='Sheetfile'):
    """Add a sub-sheet without footprints: KiCad says nothing when it cannot read one."""
    top = pcb.with_suffix('.kicad_sch')
    text = top.read_text().rstrip()
    at = '(at 200 50 0) (effects (font (size 1.27 1.27)))'
    top.write_text(text[:-1]+'(sheet (at 200 50) (size 20 20) (stroke (width 0.1) (type solid)) (fill (color 0 0 0 0))'
                   ' (uuid "dddddddd-0000-4000-8000-000000000001")'
                   f' (property "Sheetname" "io" {at}) (property "{name}" "{ref}" {at}))\n)\n')


GOOD_SHEET = BLANK.format('dddddddd-0000-4000-8000-000000000002')


@pytest.mark.parametrize('name,content,text',[
    ('Sheetfile',GOOD_SHEET,None),('Sheet file',GOOD_SHEET,None),('Sheetfile','',dfm.BAD_SHEET),
    ('Sheet file',cut(GOOD_SHEET),dfm.BAD_SHEET),('Sheetfile',None,dfm.LOST_SHEET)],
    ids=['good','good_v6','empty','cut_v6','lost'])
def test_damaged_sub_sheet_blocks_the_archive(boards,tmp_path,name,content,text):
    pcb = copy(boards,'good',tmp_path)
    with_sheet(pcb,'sub/io.kicad_sch',name)
    if content is not None:
        (pcb.parent/'sub').mkdir()
        (pcb.parent/'sub/io.kicad_sch').write_text(content)
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1')
    marks = found(r,'schematic')
    assert [(f['level'],f['detail']) for f in marks]==([('errors','sub/io.kicad_sch · '+text)] if text else [])
    assert ('zip' in r)==(text is None),r['errors']


def project(folder,stage):
    """The project itself or its copy: the silkscreen fix and the wizard export a copy."""
    from assist import snapshot
    (folder/'copy').mkdir()
    pcb = folder/'in'/DEMO.name
    return snapshot(pcb,folder/'copy') if stage=='copy' else pcb


@pytest.mark.parametrize('stage',['direct','copy'])
@pytest.mark.parametrize('content,level,text',[(GOOD_SHEET,'warnings',dfm.FAR_SHEET),('','errors',dfm.BAD_SHEET),
                                               (None,'errors',dfm.LOST_SHEET)],ids=['good','empty','lost'])
def test_sheet_outside_the_project(boards,tmp_path,content,level,text,stage):
    """A readable one is not blamed, but nobody may order with a lost or damaged one."""
    with_sheet(copy(boards,'good',tmp_path),'../io.kicad_sch')
    if content is not None:
        (tmp_path/'io.kicad_sch').write_text(content)
    pcb = project(tmp_path,stage)
    assert not (pcb.parent/'io.kicad_sch').exists()
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1')
    assert [(f['level'],f['detail']) for f in found(r,'schematic')]==[(level,'../io.kicad_sch · '+text)]
    assert ('zip' in r)==(level=='warnings'),r['errors']


def test_sheet_path_with_a_variable_is_lost(boards,tmp_path):
    """KiCad does not expand variables here, so the sheet is not loaded even when the file exists."""
    pcb = copy(boards,'good',tmp_path)
    with_sheet(pcb,'${KIPRJMOD}/io.kicad_sch')
    (pcb.parent/'io.kicad_sch').write_text(GOOD_SHEET)
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1',dfm_only=True)
    [mark] = found(r,'schematic')
    assert mark['level']=='errors' and dfm.LOST_SHEET in mark['detail']


@pytest.mark.parametrize('stage',['direct','copy'])
@pytest.mark.parametrize('inside',[True,False])
def test_linked_sheet(boards,tmp_path,stage,inside):
    pcb = copy(boards,'good',tmp_path)
    with_sheet(pcb,'link.kicad_sch')
    real = pcb.parent/'real/io.kicad_sch' if inside else tmp_path/'io.kicad_sch'
    real.parent.mkdir(exist_ok=True)
    real.write_text(GOOD_SHEET)
    (pcb.parent/'link.kicad_sch').symlink_to(real)
    r = fab.export(project(tmp_path,stage),tmp_path/'out','jlcpcb-2-1')
    marks = [(f['level'],f['detail']) for f in found(r,'schematic')]
    assert marks==([] if inside else [('warnings','link.kicad_sch · '+dfm.FAR_SHEET)]) and 'zip' in r,r['errors']
    copied = tmp_path/'out/snapshot/link.kicad_sch'
    assert copied.is_file()==inside and not copied.is_symlink()


@pytest.mark.parametrize('ref,content,text',[('io.sch',GOOD_SHEET,None),('io.sch','',dfm.BAD_SHEET),
    ('io.sch',None,dfm.LOST_SHEET),('',None,dfm.LOST_SHEET),('IO.KICAD_SCH',GOOD_SHEET,None),
    ('IO.KICAD_SCH',cut(GOOD_SHEET),dfm.BAD_SHEET)],
    ids=['short','short_empty','short_lost','nameless','upper','upper_cut'])
def test_unusual_sheet_names(boards,tmp_path,ref,content,text):
    """KiCad reads a sub-sheet with any extension."""
    pcb = copy(boards,'good',tmp_path)
    with_sheet(pcb,ref)
    if content is not None:
        (pcb.parent/ref).write_text(content)
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1',dfm_only=True)
    assert [(f['level'],f['detail']) for f in found(r,'schematic')]==(
        [('errors',(ref or '""')+' · '+text)] if text else []) and r['complete']


def test_part_field_is_not_a_sheet(tmp_path):
    from assist import sheet_refs
    path = tmp_path/'a.kicad_sch'
    path.write_text('(kicad_sch (sheet (at 1 1) (property "Sheetfile" "io \\"1\\".sch"))\n'
                    '(symbol (lib_id "R") (property "Sheetfile" "old.sch")))')
    assert sheet_refs(path)==['io "1".sch']


@pytest.mark.parametrize('content,text',[(GOOD_SHEET,None),('',dfm.BAD_SHEET),(None,dfm.LOST_SHEET)],
                         ids=['good','empty','lost'])
def test_second_top_sheet(boards,tmp_path,content,text):
    """KiCad 10 keeps several top sheets in the project. The net names then start with the sheet name."""
    pcb = copy(boards,'good',tmp_path)
    settings = json.loads(pcb.with_suffix('.kicad_pro').read_text())
    settings['schematic']['top_level_sheets'] = [
        dict(filename=name+'.kicad_sch',name=name,uuid=f'00000000-0000-4000-8000-00000000000{n}')
        for n,name in enumerate(['divider','second'],1)]
    pcb.with_suffix('.kicad_pro').write_text(json.dumps(settings))
    pcb.write_text(re.sub(r'\(net (\d+ )?"/(?=\w)',r'\g<0>divider/',pcb.read_text()))
    if content is not None:
        (pcb.parent/'second.kicad_sch').write_text(content)
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1')
    assert [(f['level'],f['detail']) for f in found(r,'schematic')]==(
        [('errors','second.kicad_sch · '+text)] if text else [])
    assert ('zip' in r)==(text is None),r['errors']


def test_single_top_sheet_in_the_project_is_ignored(tmp_path):
    """KiCad ignores it too: a renamed project keeps the old name there."""
    from assist import top_sheets
    path = tmp_path/'new.kicad_pcb'
    def names(*rows):
        path.with_suffix('.kicad_pro').write_text(json.dumps(dict(schematic=dict(top_level_sheets=rows))))
        return top_sheets(path)
    assert names(dict(filename='old.kicad_sch'))==names()==names('bad')==['new.kicad_sch']
    assert names(dict(filename='b.kicad_sch'),dict(filename='new.kicad_sch'))==['new.kicad_sch','b.kicad_sch']


def test_kicad_without_schematic_editor(boards,tmp_path,monkeypatch):
    """Such a kicad-cli fails on every schematic and stops DRC at --schematic-parity."""
    real = subprocess.run
    def run(cmd,**kw):
        if cmd[1]=='sch' or '--schematic-parity' in cmd:
            if kw.get('check'):
                raise subprocess.CalledProcessError(255,cmd)
            return subprocess.CompletedProcess(cmd,255)
        return real(cmd,**kw)
    monkeypatch.setattr(subprocess,'run',run)
    r = fab.export(copy(boards,'good',tmp_path),tmp_path/'out','jlcpcb-2-1')
    [mark] = found(r,'schematic')
    assert mark['level']=='warnings' and mark['detail']==dfm.NO_READER and not r['errors'] and 'zip' in r


def pad(body,number=1,kind='thru_hole',net='(net 1 "/N")',layers='"*.Cu" "*.Mask"',extra=''):
    return f'(pad "{number}" {kind} {body} (layers {layers}) {net} {extra})'


def custom(half):
    points = ' '.join(f'(xy {x} {y})' for x,y in [(-half,-half),(half,-half),(half,half),(-half,half)])
    return f'(options (clearance outline) (anchor circle)) (primitives (gr_poly (pts {points}) (width 0) (fill yes)))'


def stack(inner,back):
    return (f'(padstack (mode front_inner_back) (layer "Inner" (shape circle) (size {inner} {inner}))'
            f' (layer "B.Cu" (shape circle) (size {back} {back})))')


ROUND = 'circle (at 0 0) (size {0} {0}) (drill {1})'
def exposed(side):
    return pad('rect (at 0 0) (size 3 3)',kind='smd',layers=f'"{side}.Cu" "{side}.Mask"')
VIA = pad('circle (at 0.5 0) (size 0.3 0.3) (drill 0.3)')
BOTH = ['F.Cu','B.Cu']
PADS = dict(
    good=(pad(ROUND.format(1.6,1)),[]), equal=(pad(ROUND.format(1,1)),BOTH), larger=(pad(ROUND.format(1,1.2)),BOTH),
    sliver=(pad(ROUND.format(1.01,1)),BOTH), narrow=(pad(ROUND.format(1.1,1)),[]),
    corners=(pad('rect (at 0 0) (size 1 1) (drill 1)'),[]), square=(pad('rect (at 0 0) (size 1 1) (drill 1.5)'),BOTH),
    oval_round=(pad('oval (at 0 0 30) (size 2 1) (drill 1)'),[]),
    slot=(pad('oval (at 0 0 30) (size 2 1) (drill oval 2 1)'),BOTH),
    slot_ok=(pad('oval (at 0 0 30) (size 2.4 1.4) (drill oval 2 1)'),[]),
    slot_across=(pad('oval (at 0 0 30) (size 2 1) (drill oval 1 2)'),[]),
    offset=(pad('circle (at 0 0) (size 1.6 1.6) (drill 1 (offset 0.3 0))'),[]),
    offset_part=(pad('circle (at 0 0) (size 1 1) (drill 1 (offset 0.2 0))'),[]),
    offset_away=(pad('circle (at 0 0) (size 1 1) (drill 1 (offset 2 0))'),BOTH),
    custom=(pad('custom (at 0 0) (size 0.5 0.5) (drill 0.9)',extra=custom(1)),[]),
    custom_bare=(pad('custom (at 0 0) (size 0.5 0.5) (drill 0.9)',extra=custom(.2)),BOTH),
    back=(pad(ROUND.format(1.6,1),extra=stack(1.6,.8)),['B.Cu']),
    inner=(pad(ROUND.format(1.6,1),extra=stack(.8,1.6)),[]),
    via_in_pads=(exposed('F')+exposed('B')+VIA,[]), via_in_pad=(exposed('F')+VIA,['B.Cu']),
    separate=(pad('rect (at 5 0) (size 1 1)',kind='smd',layers='"F.Cu"')+pad(ROUND.format(.8,.8)),BOTH),
    other_net=(pad('rect (at 0 0) (size 3 3)',2,'smd','(net 2 "/M")','"F.Cu" "B.Cu"')+VIA,BOTH),
    netless=(pad(ROUND.format(3,3),'',net=''),[]), npth=(pad(ROUND.format(3,3),'','np_thru_hole',''),[]))


@pytest.mark.parametrize('angle',[0,17])
def test_pad_without_copper(tmp_path,angle):
    import pcbnew as k
    body = ''.join(f'(footprint "X:{name}" (layer "F.Cu") (at {10*n} 0 {angle}) (property "Reference" "{name}" (at 0 0)'
                   f' (layer "F.SilkS")) {pads})\n' for n,(name,(pads,_)) in enumerate(PADS.items()))
    path = tmp_path/'pads.kicad_pcb'
    path.write_text('(kicad_pcb (version 20240108) (generator "test") (general (thickness 1.6)) (paper "A4")'
                    ' (layers (0 "F.Cu" signal) (31 "B.Cu" signal) (37 "F.SilkS" user) (39 "F.Mask" user)'
                    ' (38 "B.Mask" user) (44 "Edge.Cuts" user)) (net 0 "") (net 1 "/N") (net 2 "/M")\n'+body+')\n')
    board = k.LoadBoard(str(path))
    r = dict(errors=[],warnings=[],assumptions=[],measurements=dict(thickness_mm=1.6),
             profile=dict(trace_mm=.1,gap_mm=.1))
    dfm.inspect(board,r,path)
    marks = found(r,'pad_copper')
    result = {f['detail'].split('.')[0]:f['detail'].split(' · ')[2].split(', ') for f in marks}
    assert result=={name:sides for name,(_,sides) in PADS.items() if sides}
    assert all(f['level']=='errors' and f['points'] for f in marks)


def test_bare_pad_blocks_the_archive(boards,tmp_path):
    pcb = copy(boards,'good',tmp_path,lambda s:s['rules'].update(min_via_annular_width=0))
    import pcbnew as k
    board = k.LoadBoard(str(pcb))
    pin = next(p for p in board.FindFootprintByReference('J1').Pads())
    hole = pin.GetDrillSize()
    pin.SetSize(k.PADSTACK.ALL_LAYERS,hole)
    pin.SetShape(k.PADSTACK.ALL_LAYERS,k.PAD_SHAPE_CIRCLE)
    project = pcb.with_suffix('.kicad_pro').read_bytes()
    k.SaveBoard(str(pcb),board)
    pcb.with_suffix('.kicad_pro').write_bytes(project)
    r = fab.export(pcb,tmp_path/'out','jlcpcb-2-1')
    [mark] = found(r,'pad_copper')
    assert mark['level']=='errors' and dfm.NO_RING in mark['detail'] and 'zip' not in r
    assert {f['rule'] for f in r['findings'] if f['level']=='errors'}=={'pad_copper'}
