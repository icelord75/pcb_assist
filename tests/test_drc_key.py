"""KiCad names a random object for an ID that is empty or repeated. It must not look like a new finding."""
from collections import Counter
import copy
import json
import re
import subprocess

import pcbnew as k
import pytest

import drc_key
from grid2 import diagnostics
from local_placement import markers
from optimize import check_key

NIL = drc_key.EMPTY


def item(name, uid='11111111-1111-1111-1111-111111111111', x=1):
    return dict(uuid=uid,description=name,pos=dict(x=x,y=2))


def row(*items, type='text_height', severity='warning'):
    return dict(type=type,severity=severity,description='text',items=list(items))


def compare(tmp_path, a, b):
    """Whether every comparison takes the two findings for the same."""
    files = []
    for n,v in enumerate((a,b)):
        files.append(tmp_path/f'{n}.json')
        files[-1].write_text(json.dumps(dict(violations=[v],unconnected_items=[])))
    found = {drc_key.key(a)==drc_key.key(b),diagnostics(dict(violations=[a]))==diagnostics(dict(violations=[b])),
             markers(files[0])==markers(files[1]),check_key(a)==check_key(b)}
    assert len(found)==1
    return found.pop()


def test_random_footprint_is_no_new_finding(tmp_path):
    assert compare(tmp_path,row(item('D2'),item('hole',NIL,5)),row(item('D2'),item('hole',NIL,9)))
    assert compare(tmp_path,row(item('D2'),item('hole',NIL,5)),row(item('D2')))
    # The first object is looked up in the same way.
    assert compare(tmp_path,row(item('hole',NIL,5),item('hole',NIL,5)),row(item('D8',NIL,9),item('D8',NIL,9)))
    assert compare(tmp_path,row(item('zone',NIL,5),item('D2')),row(item('hole',NIL,9),item('D2')))


def test_display_keeps_the_first_object():
    v = row(item('edge',NIL,5),item('hole',NIL,9),item('D2'))
    assert [i.get('description') for i in drc_key.items(v)]==['edge','D2']
    assert drc_key.known(v)==[{},item('D2')]


def test_real_differences_remain(tmp_path):
    other = '22222222-2222-2222-2222-222222222222'
    assert not compare(tmp_path,row(item('D2'),item('hole',NIL)),row(item('D3',x=3),item('hole',NIL)))
    assert not compare(tmp_path,row(item('D2'),item('U1',other,5)),row(item('D2'),item('U1',other,9)))
    assert not compare(tmp_path,row(item('hole',NIL),item('D2')),row(item('hole',NIL),item('D3')))
    one = row(item('D2'),item('hole',NIL))
    assert diagnostics(dict(violations=[one,one]))-diagnostics(dict(violations=[one]))


def test_key_of_old_reports_is_unchanged():
    a,b = row(item('D2'),item('hole',NIL,5)),row(item('D2'),item('hole',NIL,9))
    assert drc_key.key(a,layered=False)!=drc_key.key(b,layered=False)


def reports(folder, same=NIL):
    """DRC of three footprints without an ID or with the same one, two of them overlapping, in both orders of the same file."""
    b = k.BOARD()
    for name,x in (('A1',10),('A2',12),('A3',40)):
        fp = k.FOOTPRINT(b)
        fp.SetReference(name)
        fp.SetPosition(k.VECTOR2I_MM(x,10))
        box = k.PCB_SHAPE(fp,k.SHAPE_T_RECT)
        box.SetLayer(k.F_CrtYd)
        box.SetStart(k.VECTOR2I_MM(x-2,8))
        box.SetEnd(k.VECTOR2I_MM(x+2,12))
        fp.Add(box)
        b.Add(fp)
    text = k.PCB_TEXT(b)
    text.SetText('small')
    text.SetLayer(k.F_SilkS)
    text.SetPosition(k.VECTOR2I_MM(20,20))
    text.SetTextSize(k.VECTOR2I_MM(.2,.2))
    b.Add(text)
    edge = k.PCB_SHAPE(b,k.SHAPE_T_RECT)
    edge.SetLayer(k.Edge_Cuts)
    edge.SetStart(k.VECTOR2I_MM(0,0))
    edge.SetEnd(k.VECTOR2I_MM(60,40))
    b.Add(edge)  # without an outline KiCad reports the board itself, with a new ID at each load
    pcb = folder/'a.kicad_pcb'
    k.SaveBoard(str(pcb),b)
    data = pcb.read_text()
    for f in b.GetFootprints():
        data = data.replace(f.m_Uuid.AsString(),same)
    parts = re.findall(r'\n\t\(footprint .*?\n\t\)(?=\n)',data,re.S)
    assert len(parts)==3 and data.count(same)==3 and ''.join(parts) in data
    for name,rows in (('a',parts),('b',parts[::-1])):
        file = folder/f'{name}.kicad_pcb'
        file.write_text(data.replace(''.join(parts),''.join(rows)))
        subprocess.run(['kicad-cli','pcb','drc','--severity-all','--format','json','-o',folder/f'{name}.json',file],
                       check=True,capture_output=True)
    return [folder/'a.json',folder/'b.json']


@pytest.mark.parametrize('same',[NIL,'00000000-0000-0000-0000-0000613917e7'])
def test_kicad_with_another_file_order(tmp_path, same):
    """The same board saved in another order: KiCad names other footprints, no key may see a difference."""
    files = reports(tmp_path,same)
    a,b = map(drc_key.load,files)
    if same==NIL:
        small = next(v for v in a['violations'] if v['type']=='text_height')
        assert [i['uuid']==NIL for i in small['items']]==[False,True] and len(drc_key.items(small))==1
    raw = lambda d:sorted(json.dumps(v,sort_keys=True) for v in d['violations'])
    assert raw(a)!=raw(b),'KiCad named the same footprints, the test shows nothing'
    for count in (diagnostics,lambda d:Counter(map(drc_key.key,d['violations'])),
                  lambda d:Counter(map(check_key,d['violations']))):
        assert count(a)==count(b)
    assert markers(files[0])==markers(files[1])


def test_repeated_id(tmp_path):
    """KiCad 5 writes the ID of a footprint as 8 digits, and a copied footprint keeps it."""
    twice,once = '00000000-0000-0000-0000-0000613917e7','11111111-1111-1111-1111-111111111111'
    (tmp_path/'a.kicad_pcb').write_text(f'(module A (tstamp 613917E7))(module B (tstamp 613917E7))(segment (tstamp {once}))')
    def load(*items):
        file = tmp_path/'r.json'
        file.write_text(json.dumps(dict(source='a.kicad_pcb',violations=[row(*items)],unconnected_items=[])))
        return drc_key.load(file)['violations'][0]
    a,b = load(item('A',twice,1)),load(item('B',twice,9))
    assert drc_key.items(a)[0]['description']=='A' and drc_key.known(a)==[{}]
    assert drc_key.key(a)==drc_key.key(b) and check_key(a)==check_key(b)
    # Findings on tracks are still told apart, by the track and by their number.
    assert drc_key.key(load(item('A',twice),item('track',once,1)))!=drc_key.key(load(item('A',twice),item('track',once,2)))
    assert Counter([check_key(a),check_key(copy.deepcopy(b))])-Counter([check_key(a)])
