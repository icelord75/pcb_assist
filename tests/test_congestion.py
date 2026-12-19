from grid_tune import candidates, choose
from congestion import forecast


def test_phase():
    phases=candidates([.001,-.02],[(.019,2.019)])
    assert phases[0]['origin']==[.001,-.02]
    assert phases[1]['rms_um']<phases[0]['rms_um']
    a,b=phases[:2]
    a['blocked']=[]
    b['blocked']=['A']
    assert choose([a,b])==a
    b['blocked']=[]
    assert choose([a,b])==b
    assert choose([a,dict(a,origin=[1,1])])==a


def test_map():
    def part(x,side):
        return dict(box=[x,0,x+2,2],side=side,xy=[x+1,1],
                    pads=[['1','N',x+1,1,1,1,0,0]])
    board=dict(bounds=[0,0,8,4],contours=[[[0,0],[8,0],[8,4],[0,4]],[[2,2],[4,2],[4,4],[2,4]]],
               parts={'U1':part(0,'F'),'U2':part(6,'B'),'U3':part(10,'F')})
    d=forecast(board,2,{},2)
    cells={(p['x'],p['y']):p for p in d['cells']}
    assert d['outside']==['U3'] and (2,2) not in cells
    assert cells[0,0]['F']==1 and cells[0,0]['B']==0
    assert cells[6,0]['B']==1
    assert cells[2,0]['nets']==['N'] and cells[2,0]['load']>0
    assert forecast(board,4,{},2)['cells'][1]['load']<cells[2,0]['load']


def test_locked_copper_load():
    parts={str(x):dict(box=[x,1,x+1,2],side='F',xy=[x,1],
                       pads=[['1','N',x,1,1,1,0,0]]) for x in [1,5]}
    board=dict(bounds=[0,0,6,2],contours=[[[0,0],[6,0],[6,2],[0,2]]],
               parts=parts,traces=[['X','F.Cu',2,1,4,1,.6]])
    before=forecast(board,2,{},2)['cells'][1]
    after=forecast(dict(board,area_locks=[0]),2,{},2)['cells'][1]
    assert after['load']>before['load']
    assert before['F']==after['F']==0


def test_native_tuning(tmp_path):
    from pathlib import Path
    import shutil
    import pcbnew as k
    from grid_tune import tune
    path=tmp_path/'test.kicad_pcb'
    shutil.copyfile(Path(__file__).parents[1]/'examples/divider/divider.kicad_pcb',path)
    board=k.LoadBoard(str(path))
    cfg={'origin':[100.02,50.01]}
    result=tune(board,cfg,7)
    assert cfg=={'origin':[100.02,50.01]}
    assert not result['phases'][0]['blocked']
    assert result['changed'] and result['selected']==result['phases'][1]['origin']
    board.SetCopperLayerCount(4)
    zone=k.ZONE(board)
    zone.SetLayer(k.In1_Cu)
    net=k.NETINFO_ITEM(board,'GND')
    board.Add(net)
    zone.SetNet(net)
    zone.Outline().NewOutline()
    for x,y in [(100,50),(120,50),(120,64),(100,64)]:
        zone.Outline().Append(x*1000000,y*1000000)
    board.Add(zone)
    cfg.update({key:[] for key in 'power digital sensitive pair mounts partial connected start'.split()})
    result=tune(board,cfg,42)
    assert 'blocked' in result['phases'][0]
    via=k.PCB_VIA(board)
    via.SetNet(net)
    via.SetLocked(True)
    board.Add(via)
    cfg['partial']=['GND']
    result=tune(board,cfg,42)
    assert not result['changed'] and result['reason']=='fixed-via'
