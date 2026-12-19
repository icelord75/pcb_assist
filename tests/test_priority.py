import pytest
from grid_rules import priorities,settings,escape_rules


def test_order():
    raw=dict(first_nets=['CLK','D'],last_nets=['LED'])
    assert priorities(settings(raw))=={'CLK':-1,'D':-1,'LED':1}
    assert escape_rules(raw,4)=={}
    assert priorities({})=={}


@pytest.mark.parametrize('bad',['X',None,[''],['X','X'],['A B'],['LED'],[None]])
def test_invalid_order(bad):
    with pytest.raises(ValueError):
        settings(dict(first_nets=bad,last_nets=['LED']))


@pytest.mark.parametrize('layers',[2,4])
def test_gui_persistence(layers,tmp_path):
    import json
    from PyQt6.QtWidgets import QApplication
    from settings_editor import Settings,write_bundle
    from test_settings import board
    app=QApplication.instance() or QApplication([])
    dialog=Settings(None,board(layers),{},{},False,'RU')
    dialog.nets.values['first_nets']=['VCC']
    profile,grid,_=dialog.values()
    write_bundle(tmp_path/'saved',profile,grid,layers)
    saved=json.loads(next((tmp_path/'saved').glob('grid*.json')).read_text())
    reopened=Settings(None,board(layers),profile,saved,False,'EN')
    assert reopened.values()[1]['first_nets']==['VCC']
    reopened.nets.values['last_nets']=['VCC']
    with pytest.raises(ValueError):
        reopened.values()


from test_grid_field import engine,run


def test_engine_order(engine,tmp_path,monkeypatch):
    log=tmp_path/'order'
    monkeypatch.setenv('PCB_ASSIST_ORDER',str(log))
    data='0 10 0 10\n'
    for n,rank in [(1,1),(2,0),(3,-1)]:
        data+=f'n {n} 0 T{n}\n'
        if rank:
            data+=f'priority {rank}\n'
        data+=f'p 30 {40*n} 0 A\np 160 {40*n} 0 B\n'
    result=run(engine,tmp_path/'paths',data)
    assert result.returncode==0,result.stderr
    assert log.read_text().splitlines()[0]=='0 -1:T3 0:T2 1:T1'
