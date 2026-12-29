from optimize import alternatives, simplify, target_width


def test_line_and_dogleg():
    assert list(alternatives((0,0),(0,12)))==[[(0,0),(0,12)]]
    assert len(list(alternatives((1,2),(-7,6))))==2
    p=[(0,0),(1,1),(1,4),(0,5)]
    assert simplify(p,lambda a,b:True)==[p[0],p[-1]]
    assert simplify(p,lambda a,b:False)==p


def test_width():
    assert target_width(150000,400000,lambda w:w<=260000)==250000
    assert target_width(150000,400000,lambda w:False)==150000
    assert target_width(450000,400000,lambda w:True)==450000


def test_via_limit():
    from gui_worker import via_limit
    import pytest
    assert via_limit({},328,True)==328
    assert via_limit({},32,False) is None
    assert via_limit({'via_limit':328},307,True)==328
    with pytest.raises(ValueError):
        via_limit({'via_limit':-1},307,True)


def test_locked_and_signal_detour():
    import pcbnew as k
    from optimize import process
    from reroute4 import locked_signature
    b=k.BOARD()
    b.SetCopperLayerCount(4)
    net=k.NETINFO_ITEM(b,'SIG')
    b.Add(net)
    for x in (1,3):
        via=k.PCB_VIA(b)
        via.SetNet(net)
        via.SetPosition(k.VECTOR2I(x*1000000,0))
        b.Add(via)
    for x,y,l in [(0,1,k.F_Cu),(1,3,k.B_Cu),(3,4,k.F_Cu),(6,7,k.F_Cu)]:
        t=k.PCB_TRACK(b)
        t.SetNet(net)
        t.SetLayer(l)
        t.SetStart(k.VECTOR2I(x*1000000,0))
        t.SetEnd(k.VECTOR2I(y*1000000,0))
        t.SetLocked(x==6)
        b.Add(t)
    before=locked_signature(b)
    process(b,{},set(),{'Power'},'vias')
    assert before==locked_signature(b)
    assert all(t.GetClass()=='PCB_TRACK' for t in b.GetTracks())


def test_refine_jog():
    from optimize import refine_path,shorts
    p=[(0,0),(400000,0),(450000,50000),(450000,500000)]
    q=refine_path(p,lambda a,b:True)
    assert shorts(q)==0 and len(q)<=len(p)
    assert q[0]==p[0] and q[-1]==p[-1]
    assert refine_path(p,lambda a,b:False)==p


def test_local_width():
    from optimize import width_runs
    runs=width_runs((0,0),(3000000,0),150000,400000,
                    lambda a,b,w: w<=150000 or a[0]>=500000)
    assert runs==[((0,0),(500000,0),150000),((500000,0),(3000000,0),400000)]


def test_terminal():
    from optimize import terminal
    p=[(0,0),(50000,50000),(50000,850000)]
    assert terminal(p,100000,lambda a,b: True)==p[1:]
    assert terminal(p,40000,lambda a,b: True)==p
    assert terminal(p,100000,lambda a,b: False)==p


def test_junctions():
    from optimize import split_junctions
    run=((0,0),(1500000,0),400000)
    result=split_junctions([run],{(300000,0),(900000,0),(500000,1),(1400000,0)})
    assert [b[0] for a,b,w in result]==[300000,900000,1500000]


def test_probe_rejections():
    from optimize import rejected_widths
    rows=[{'type':'clearance','items':[{'uuid':'a','description':'track'},
                                         {'uuid':'b','description':'via'}]}]
    assert rejected_widths(rows,{'a'})=={'a':['via']}
    assert rejected_widths(rows,{'c'}) is None


def test_hidden_clearance_conflict(monkeypatch,tmp_path):
    import optimize as opt
    from collections import Counter
    k=opt.k
    b=k.BOARD()
    net=k.NETINFO_ITEM(b,'VCC')
    b.Add(net)
    tracks=[]
    for x in (0,1000000,2000000):
        t=k.PCB_TRACK(b)
        t.SetNet(net)
        t.SetStart(k.VECTOR2I(x,0))
        t.SetEnd(k.VECTOR2I(x,500000))
        t.SetWidth(150000)
        b.Add(t)
        tracks.append(t)
    cls=tracks[0].GetNetClassName()
    calls=[]
    def check(pcb):
        calls.append([t.GetWidth() for t in tracks])
        for t in tracks[:2]:
            if t.GetWidth()>150000:
                return [{'type':'clearance','items':[{'uuid':opt.uid(t)}]}]
        return []
    monkeypatch.setattr(k,'LoadBoard',lambda path:b)
    monkeypatch.setattr(k,'SaveBoard',lambda *args:True)
    monkeypatch.setattr(opt,'copy_project',lambda src,out:out)
    monkeypatch.setattr(opt,'drc',check)
    monkeypatch.setattr(opt,'violations',lambda r:r)
    widths,obstacles=opt.probe_widths(tmp_path,tmp_path,{cls:{'track_width':.25}},
                                     {cls},set(),lambda r:Counter(v['type'] for v in r),lambda row:row['type'])
    assert calls[2]==[150000,150000,200000]
    assert [widths[opt.uid(t)] for t in tracks]==[150000,150000,250000]
    assert len(obstacles)==2


def test_drc_crash_retry(monkeypatch,tmp_path):
    import optimize as opt
    import subprocess
    calls=[]
    def run(args,**kwargs):
        calls.append(args[-1])
        if len(calls)==1:
            raise subprocess.CalledProcessError(-11,args)
        args[args.index('-o')+1].write_text('{"violations":[]}')
    monkeypatch.setattr(opt.subprocess,'run',run)
    pcb=tmp_path/'input.kicad_pcb'
    pcb.write_text('untouched')
    assert opt.drc(pcb)=={'violations':[]}
    assert calls[0]!=calls[1] and calls[1].read_text()=='untouched'
