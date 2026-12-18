from gui_worker import seed_order, exhausted


def test_retry(tmp_path):
    assert seed_order(61,4)==[61,42,7]
    assert seed_order(42,4)==[42,7,62]
    assert len(set(seed_order(7,2)))==3
    assert not exhausted(tmp_path,550)
    (tmp_path/'passes.log').write_text('549 10 2 /A8:5 /BUZZER_G:5\n')
    assert exhausted(tmp_path,550)
    assert not exhausted(tmp_path,551)
    (tmp_path/'paths').touch()
    assert not exhausted(tmp_path,550)


def test_zigzag():
    from optimize import smooth,teeth
    p=[(0,0),(500000,0),(800000,300000),(1100000,0),(1800000,0)]
    assert teeth(p)>0
    assert smooth(p,lambda a,b:True)==[p[0],p[-1]]
    assert smooth(p,lambda a,b:False)==p
