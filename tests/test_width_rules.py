"""Finishing and area routing must hand on the settings of the user, not the width that the net classes gave."""
import json

import pcbnew as k
import pytest

import class_widths
from grid_rules import class_widths as enabled
from test_class_widths import CROSS, POWER, board
from test_fabrication_gate import BLANK
from test_width_app import RAW, exits, routed

import grid2


def same_tries(path, before, after):
    """The next run starts with the same widths. An origin alone changes none."""
    b = k.LoadBoard(str(path))
    rules = json.loads(after.read_text())
    first,second = (class_widths.plans(b,{},'width_mm' in raw,raw.get('width_mm',.1)) for raw in (before,rules))
    assert first==second and enabled(before)==enabled(rules)
    assert len(first)>1 or 'width_mm' in before
    return {key:value for key,value in rules.items() if key!='origin'}==before


@pytest.mark.parametrize('rules',[RAW,dict(RAW,width_mm=.2)])
def test_finishing(routed, tmp_path, rules):
    """The audit of the contact window needs more than the user wrote."""
    from finish import Finish
    b = k.LoadBoard(str(routed))
    b.Delete(b.FindFootprintByReference('J2'))
    k.SaveBoard(str(routed),b,True)
    Finish(routed,tmp_path/'out',dict(grid=rules,steps=[])).run(lambda cuts:[])
    for name in ('contacts-before.json','contacts-after.json'):
        assert exits(tmp_path/'out'/name)==[['SIG','VCC']]
    assert same_tries(routed,rules,tmp_path/'out/result/grid2.json')


@pytest.mark.parametrize('rules',[{},dict(width_mm=.2,class_widths=True)])
def test_area(tmp_path, rules):
    import area
    src = board(tmp_path/'a',[POWER],[('Power','VCC')])
    src.with_suffix('.kicad_sch').write_text(BLANK.format('11111111-1111-1111-1111-111111111111'))
    b = k.LoadBoard(str(src))
    for f in b.GetFootprints():
        f.SetBoardOnly(True)
    grid2.apply(b,dict(origin=[0,0]),['SIG 200 80 200 0 100 200 0 120 180 0 200 180 0 220 200 0 320 200 0',CROSS[1]])
    k.SaveBoard(str(src),b,True)
    report,_ = area.run(src,tmp_path/'out',[4.5,8,15.5,12],rules,{},{},7,lambda *a,**kw:None)
    assert same_tries(src,rules,report/'grid2.json')
