from pathlib import Path
import pcbnew as k
import pytest
from board_outline import Outline
from outline_repair import inspect_edges, corrected_copy, edge_state


def polygon(pts, fp=None):
    board=k.BOARD()
    if fp is not None:
        board.Add(fp)
    for a,b in pts:
        e=k.PCB_SHAPE(fp if fp is not None else board)
        e.SetShape(k.SHAPE_T_SEGMENT)
        e.SetLayer(k.Edge_Cuts)
        e.SetStart(k.VECTOR2I(*a))
        e.SetEnd(k.VECTOR2I(*b))
        (fp if fp is not None else board).Add(e)
    return board


def rectangle(gap=0):
    a,b,c,d=(0,0),(12000000,0),(12000000,9000000),(0,9000000)
    return [(a,b),(b,c),(c,d),(d,(0,gap))]


def test_intact():
    assert inspect_edges(polygon(rectangle()))['status']=='ok'
    assert inspect_edges(k.BOARD())['status']=='manual'


def test_limit_and_resave(tmp_path):
    b=polygon(rectangle(50000))
    original=edge_state(b)
    scan=inspect_edges(b)
    assert scan['status']=='ready' and scan['fixes'][0]['gap_mm']==.05
    assert original==edge_state(b)
    target=tmp_path/'out.kicad_pcb'
    fixed=corrected_copy(b,scan,target)
    assert inspect_edges(fixed)['status']=='ok'
    assert len(Outline(fixed).rings)==1
    assert inspect_edges(polygon(rectangle(50001)))['status']=='manual'


def test_ambiguous_and_locked():
    assert inspect_edges(polygon(rectangle(30000)+[((20000,0),(20000,30000))]))['status']=='manual'
    b=polygon(rectangle(40000))
    for e in b.GetDrawings():
        e.SetLocked(True)
    assert inspect_edges(b)['status']=='manual'


def test_no_partial_fix():
    b=polygon(rectangle(30000)+[((1000000,1000000),(2000000,1000000))])
    orig=edge_state(b)
    assert inspect_edges(b)['status']=='manual'
    assert edge_state(b)==orig


def test_icesio(tmp_path):
    path=Path(__file__).resolve().parents[1]/'icesio/original/icesio_V2.kicad_pcb'
    if not path.exists():
        pytest.skip('optional iCESIO fixture')
    b=k.LoadBoard(str(path))
    original=path.read_bytes()
    scan=inspect_edges(b)
    assert scan['status']=='ready'
    assert sorted(round(f['gap_mm']*1000) for f in scan['fixes'])==[11,15]
    fixed=corrected_copy(b,scan,tmp_path/path.name)
    assert inspect_edges(fixed)['status']=='ok'
    assert path.read_bytes()==original


def test_small_gap_inside_kicad_tolerance():
    assert inspect_edges(polygon(rectangle(5000)))['status']=='ready'


def test_arc_and_cutout(tmp_path):
    path=Path(__file__).resolve().parents[1]/'examples/contours/divider.kicad_pcb'
    b=k.LoadBoard(str(path))
    line=next(e for e in b.GetDrawings() if e.GetLayer()==k.Edge_Cuts and
              e.GetShape()==k.SHAPE_T_SEGMENT and k.ToMM(e.GetEnd())==(117.,50.))
    line.SetEnd(k.VECTOR2I(116970000,50000000))
    orig=edge_state(b)
    scan=inspect_edges(b)
    assert scan['status']=='ready' and scan['fixes'][0]['uuid']==line.m_Uuid.AsString()
    assert orig==edge_state(b)
    fixed=corrected_copy(b,scan,tmp_path/path.name)
    assert len(Outline(fixed).rings)==2
    assert all(edge_state(fixed)[uid]==points for uid,points in orig.items() if len(points)==3)


@pytest.mark.parametrize('back',[True,False])
def test_rotated_fp(tmp_path,back):
    fp=k.FOOTPRINT(None)
    b=polygon(rectangle(30000),fp)
    if back:
        fp.Flip(fp.GetPosition(),k.FLIP_DIRECTION_LEFT_RIGHT)
    fp.SetOrientationDegrees(37)
    orig=edge_state(b)
    scan=inspect_edges(b)
    assert scan['status']=='ready'
    assert orig==edge_state(b)
    fixed=corrected_copy(b,scan,tmp_path/'out.kicad_pcb')
    assert len(Outline(fixed).rings)==1


def test_a_board_without_ids_can_be_repaired(tmp_path):
    """KiCad 5 stores no IDs, so KiCad gives the lines new ones on each loading. The repair was refused for that."""
    import re
    from outline_repair import places
    path=tmp_path/'old.kicad_pcb'
    k.SaveBoard(str(path),polygon(rectangle(30000)))
    path.write_text(re.sub(r'\(uuid "[^"]*"\)','',path.read_text()))
    first,second=(inspect_edges(k.LoadBoard(str(path))) for _ in range(2))
    assert first['status']==second['status']=='ready' and first['fixes']!=second['fixes']
    assert places(first['fixes'])==places(second['fixes'])
    moved=[dict(f,new_nm=[f['new_nm'][0]+1,f['new_nm'][1]]) for f in second['fixes']]
    assert places(first['fixes'])!=places(moved)
