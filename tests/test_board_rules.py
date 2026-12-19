from pathlib import Path
from types import SimpleNamespace as NS
import json
import subprocess

import pytest

from assist import sorted_pads
from board_rules import resolve, FOUR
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
