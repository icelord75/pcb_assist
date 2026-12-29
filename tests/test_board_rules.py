from pathlib import Path
from types import SimpleNamespace as NS
import json
import subprocess

import pytest

from assist import sorted_pads
from board_rules import resolve, FOUR, parse_custom, custom_rules, keep_legacy_rules
from grid_rules import settings


def mock_board():
    rules = NS(m_TrackMinWidth=203200,m_MinClearance=100000,m_ViasMinSize=889000,
               m_MinThroughDrill=508000,m_ViasMinAnnularWidth=100000,m_CopperEdgeClearance=500000)
    classes = {'Default':NS(GetClearance=lambda:254000),'Power':NS(GetClearance=lambda:300000),
               'Unused':NS(GetClearance=lambda:800000)}
    pads = [NS(GetNetname=lambda:'A',GetNetClassName=lambda:'Default'),
            NS(GetNetname=lambda:'V',GetNetClassName=lambda:'Power')]
    return NS(GetDesignSettings=lambda:rules,GetAllNetClasses=lambda:classes,GetPads=lambda:pads)


def test_project_minimums(tmp_path):
    b=mock_board()
    cfg=settings({'edge_mm':.6})
    result=resolve(b,cfg,2,tmp_path)
    assert result==dict(width_mm=.204,gap_mm=.3,drill_mm=.508,via_mm=.889,edge_mm=.6)
    assert cfg['gap_mm']==.2
    assert json.loads((tmp_path/'routing-rules.json').read_text())['effective']==result
    b.GetDesignSettings().m_ViasMinAnnularWidth=250000
    assert resolve(b,dict(cfg,via_mm=.9,drill_mm=.8),2)['via_mm']==1.3
    b.GetDesignSettings().m_MinClearance=1000001
    with pytest.raises(ValueError):
        resolve(b,cfg,2)


def test_four_classes():
    b=mock_board()
    cfg=resolve(b,{'power':['V']},4)
    assert cfg['power_gap_mm']==.3 and cfg['gap_mm']==.254
    assert cfg['digital_gap_mm']==FOUR['digital_gap_mm']
    assert cfg['width_mm']==.204 and cfg['drill_mm']==.508


def test_order_and_multiplicity():
    pads=[['1','A',1],['1','A',2],['1','A',2]]
    shapes=[{'drill':[0,0]},{'drill':[1,0]},{'drill':[1,1]}]
    expected=sorted_pads(pads,shapes)
    assert expected==sorted_pads(pads[::-1],shapes[::-1])
    assert expected!=sorted_pads(pads,shapes[::-1])
    assert expected!=sorted_pads(pads[:-1],shapes[:-1])
    assert expected!=sorted_pads(pads,[shapes[0],shapes[1],shapes[1]])


def test_stricter_four_native(tmp_path):
    root=Path(__file__).resolve().parents[1]
    exe=tmp_path/'router'
    subprocess.run(['g++','-std=c++17',root/'native/grid.cpp','-o',exe],check=True)
    dest=tmp_path/'paths'
    data='0 12 0 8\n@rules .204 .254 .30 .11 .889 .508 .5\nn 1 0 A\np 40 40 0 A.1\np 150 40 0 A.2\n'
    subprocess.run([exe,dest,'42'],input=data,text=True,check=True)
    assert dest.read_text().split()[:2]==['A','204']


def test_guard_checks_location_and_multiplicity():
    from grid2 import diagnostics
    def check(x,uid):
        return dict(type='starved_thermal',severity='error',items=[
            dict(uuid=uid,description='pad',pos=dict(x=x,y=3))])
    original=diagnostics(dict(violations=[check(4,'old')]))
    assert not diagnostics(dict(violations=[check(4,'copy')]))-original
    assert diagnostics(dict(violations=[check(5,'copy')]))-original
    assert diagnostics(dict(violations=[check(4,'a'),check(4,'b')]))-original
    assert diagnostics(dict(unconnected_items=[check(4,'b')]))


def test_grid2_polish(tmp_path):
    native=Path(__file__).resolve().parents[1]/'native'
    demo=tmp_path/'case.cpp'
    demo.write_text(r'''
#define main router_main
#include "grid2.cpp"
#undef main
int main(){
    field::setup(0,10,0,10,16,112);
    grid.resize(M);
    auto pt=[](int x,int y){return at(x,y,0);};
    vector<int> tooth={pt(30,30),pt(31,30),pt(32,31),pt(33,30),pt(34,30)};
    vector<int> direct={pt(30,30),pt(31,30),pt(32,30),pt(33,30),pt(34,30)};
    auto path=tooth;
    polish::run(path,1);
    assert(path==direct);
    grid[pt(32,30)].used=1;
    path=tooth;
    polish::run(path,1);
    assert(path==tooth);
    grid[pt(32,30)].used=0;
    Net n;
    n.id=1;
    n.paths={tooth,{pt(32,31),pt(32,32)}};
    nets.push_back(n);
    polish::finish();
    assert(nets[0].paths==n.paths);
    nets[0].paths={tooth,{pt(32,31),at(32,31,3),at(32,31,2)}};
    polish::finish();
    assert(nets[0].paths[0]==tooth);
}
''')
    exe=tmp_path/'case'
    subprocess.run(['g++','-std=c++17','-I',native,demo,'-o',exe],check=True)
    subprocess.run([exe],cwd=tmp_path,check=True)


def rule(constraint, condition='', layer='', name='r', extra=''):
    return (f'(rule "{name}" {f"(layer {layer})" if layer else ""} '
            f'{f"""(condition "{condition}")""" if condition else ""} (constraint {constraint}) {extra})\n')


def test_custom_rules_single_objects():
    track="A.Type == 'track'"
    text=('(version 1)\n# (rule "off" (constraint track_width (min 9mm)))\n'
          +rule('track_width (min 5mil)',track,'outer')+rule('track_width (min 0.09mm)',track,'inner')
          +rule('hole_size (min 0.3mm) (max 6mm)',"A.Type == 'Via'")
          +rule('hole_size (min 0.5mm)','!A.isPlated()')
          +rule('annular_width (min 0.2mm)','A.isPlated()')
          +rule('annular_width (min 0.4mm)',"A.Type == 'Pad' && A.isPlated()")
          +rule('via_diameter (min 0.6mm)',extra='(severity warning)'))
    found,ignored=parse_custom(text)
    assert found==pytest.approx(dict(width_mm=.127,drill_mm=.3,ring_mm=.2)) and not ignored
    assert parse_custom(rule('track_width (min 0.3mm)')+rule('track_width (min 0.2mm)'))[0]=={'width_mm':.2}
    # Internal copper matters only when the board has it.
    inner=rule('track_width (min 0.3mm)',track,'inner')
    assert parse_custom(inner)[0]=={} and parse_custom(inner,4)[0]=={'width_mm':.3}


def test_custom_rules_pairs_and_unknown():
    text=(rule('hole_clearance (min 0.254mm)',"!A.isPlated() && B.Type == 'track' && A.Net != B.Net")
          +rule('hole_clearance (min 0.33mm)',"A.Pad_Type == 'Through-hole' && B.Type == 'track'")
          +rule('clearance (min 0.3mm)',"A.Type == 'pad' && B.Type == 'track'")
          +rule('clearance (min 0.1mm)',"A.Type == 'track' && B.Type == A.Type")
          +rule('clearance (min 2mm)',"A.Type == 'pad' && B.Type == 'zone'"))
    assert parse_custom(text)==({'hole_mm':.33,'gap_mm':.3},[])
    found,ignored=parse_custom(rule('track_width (min 2mm)',"A.NetClass == 'HV'",name='hv')
                              +rule('clearance (min 2mm)',"A.Type == 'track' || A.Type == 'zone'",name='or')
                              +rule('track_width (opt 1mm)',"A.NetClass == '50R'"))
    assert found=={} and ignored==['hv: track_width','or: clearance']
    assert parse_custom('')==({},[])
    with pytest.raises(ValueError):
        parse_custom('(rule "x" (constraint track_width (min 1mm))')


def test_custom_rules_reach_router(tmp_path):
    b=mock_board()
    b.GetFileName=lambda:str(tmp_path/'a.kicad_pcb')
    b.GetCopperLayerCount=lambda:2
    plain=resolve(b,settings({}),2)
    (tmp_path/'a.kicad_dru').write_text(rule('track_width (min 0.3001mm)')+rule('clearance (min 0.4mm)')
        +rule('edge_clearance (min 0.7mm)')+rule('hole_size (min 0.6mm)')+rule('annular_width (min 0.25mm)')
        +rule('clearance (min 1mm)',"A.NetClass == 'HV'",name='hv'))
    out=tmp_path/'out'
    out.mkdir()
    cfg=resolve(b,settings({}),2,out)
    assert cfg==dict(width_mm=.301,gap_mm=.4,edge_mm=.7,drill_mm=.6,via_mm=1.1)
    saved=json.loads((out/'routing-rules.json').read_text())
    assert saved['ignored_custom']==['hv: clearance'] and saved['custom']['edge_mm']==.7
    (tmp_path/'a.kicad_dru').write_text('(rule "broken"')
    assert resolve(b,settings({}),2,out)==plain
    assert 'a.kicad_dru' in json.loads((out/'routing-rules.json').read_text())['ignored_custom'][0]
    # Weaker custom minimums never relax the board setup.
    (tmp_path/'a.kicad_dru').write_text(rule('track_width (min 0.05mm)')+'\n\n')
    assert resolve(b,settings({}),2)==plain


LEGACY="""(kicad_pcb (version 20171130) (host pcbnew 5.1.0)
  (general (thickness 1.6)) (page A4)
  (layers (0 F.Cu signal) (31 B.Cu signal) (44 Edge.Cuts user))
  (setup (trace_min 0.15) (via_min_size 0.3) (via_min_drill 0.25) (via_size 0.8) (via_drill 0.4) (trace_clearance 0.15))
  (net 0 "") (net 1 A)
  (net_class Default "" (clearance 0.15) (trace_width 0.25) (via_dia 0.8) (via_drill 0.4) (uvia_dia 0.3) (uvia_drill 0.1) (add_net A))
  (gr_line (start 0 0) (end 20 0) (layer Edge.Cuts) (width 0.05)) (gr_line (start 20 0) (end 20 10) (layer Edge.Cuts) (width 0.05))
  (gr_line (start 20 10) (end 0 10) (layer Edge.Cuts) (width 0.05)) (gr_line (start 0 10) (end 0 0) (layer Edge.Cuts) (width 0.05))
  (segment (start 5 5) (end 15 5) (width 0.15) (layer F.Cu) (net 1))
)
"""


def test_legacy_rules_survive_copy(tmp_path):
    """KiCad 5 rules live in the board. A resaved copy must be judged by them, not by defaults."""
    from assist import snapshot
    import pcbnew as k
    src=tmp_path/'src'/'old.kicad_pcb'
    src.parent.mkdir()
    src.write_text(LEGACY)
    def width_errors(pcb):
        report=pcb.with_name('drc.json')
        subprocess.run(['kicad-cli','pcb','drc','--format','json','-o',report,pcb],check=True,capture_output=True)
        return sum(v['type']=='track_width' for v in json.loads(report.read_text())['violations'])
    bare=tmp_path/'bare.kicad_pcb'
    k.SaveBoard(str(bare),k.LoadBoard(str(src)),True)
    assert width_errors(bare)==1
    out=tmp_path/'out'
    out.mkdir()
    pcb=snapshot(src,out)
    rules=json.loads(pcb.with_suffix('.kicad_pro').read_text())['board']['design_settings']['rules']
    assert rules['min_track_width']==.15 and rules['min_through_hole_diameter']==.25
    k.SaveBoard(str(pcb),k.LoadBoard(str(pcb)),True)
    assert width_errors(pcb)==0
    assert src.read_text()==LEGACY and [f.name for f in src.parent.iterdir()]==['old.kicad_pcb']
    assert k.LoadBoard(str(pcb)).GetDesignSettings().m_TrackMinWidth==150000


def test_modern_or_existing_project_is_left_alone(tmp_path):
    modern=tmp_path/'new.kicad_pcb'
    modern.write_text('(kicad_pcb (version 20241229) (setup (pad_to_mask_clearance 0)))')
    assert not keep_legacy_rules(modern,tmp_path/'copy.kicad_pcb')
    old=tmp_path/'old.kicad_pcb'
    old.write_text(LEGACY)
    old.with_suffix('.kicad_pro').write_text('{}')
    assert not keep_legacy_rules(old,tmp_path/'copy.kicad_pcb')
    assert not (tmp_path/'copy.kicad_pro').exists()
