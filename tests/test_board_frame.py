"""What the window shows when parts lie beside the board: all of it first, the board alone once the parts have their places."""
import os

import pytest
from board_frame import frame
from test_width_app import window

BOARD = [100, 50, 20, 14]


def part(l, t, r, b):
    return dict(box=[l, t, r, b])


def test_board_alone_is_enough():
    assert frame(BOARD, {}) is None
    assert frame(BOARD, dict(R1=part(105, 55, 107, 56))) is None
    # A connector hangs over the edge, it does not lie beside the board.
    assert frame(BOARD, dict(J1=part(97, 55, 103, 60))) is None


@pytest.mark.parametrize('box,shown', [
    ((124, 60, 126, 61), [100, 50, 26, 14]), ((90, 55, 92, 56), [90, 50, 30, 14]),
    ((105, 40, 107, 41), [100, 40, 20, 24]), ((105, 70, 107, 71), [100, 50, 20, 21])])
def test_parts_beside_the_board(box, shown):
    parts = dict(C1=part(*box), J1=part(105, 55, 107, 56))
    assert frame(BOARD, parts) == shown
    assert frame(BOARD, parts, alone=True) is None


def test_everything_that_reaches_out_is_shown_with_them():
    parts = dict(C1=part(124, 60, 126, 61), J1=part(97, 55, 103, 60))
    assert frame(BOARD, parts) == [97, 50, 29, 14]


@pytest.mark.parametrize('alone', [False, True])
def test_board_without_outline(alone):
    assert frame([0, 0, 0, 0], dict(C1=part(4, 6, 8, 9), C2=part(10, 1, 12, 2)), alone) == [4, 1, 8, 8]
    assert frame([0, 0, 0, 0], {}, alone) is None


def test_window_comes_closer_after_placement(tmp_path):
    pytest.importorskip('PyQt6')
    window(tmp_path, """
from PyQt6.QtCore import QPointF,QVariantAnimation
w=Window('examples/contours/divider.kicad_pcb')
w.resize(1300,850); w.show()
wait(lambda:w.proc is None and w.base)
c=w.canvas
def still(): return c.slide.state()!=QVariantAnimation.State.Running
def seen(box):
    c.transform()
    a,b=c.model(QPointF(0,0)),c.model(QPointF(c.width(),c.height()))
    return a.x()<=box[0] and a.y()<=box[1] and box[2]<=b.x() and box[3]<=b.y()
start=list(w.base['parts']['C1']['box'])
wide=c.around
assert wide and seen(start) and still()
c.transform(); far=c.scale
# A new look at the same thing leaves the zoom to the user.
c.zoom=2.; c.pan=QPointF(5,5)
w.show_board(False)
assert c.zoom==2.
c.fit()
shown=[]
old=w.show_board
w.show_board=lambda *a,**k:(old(*a,**k),shown.append((c.around,still())))
w.start()
assert c.around==wide  # while the parts are on their way
wait(lambda:w.proc is None)
assert w.phase=='done',w.log.toPlainText()
assert (None,False) in shown  # it glides
wait(still)
c.transform(); assert c.scale>far*1.2 and c.around is None and seen(w.active['parts']['C1']['box'])
w.show_board(True); assert c.around==wide and seen(start)
w.show_board(False); assert c.around is None
# Routing is shown on the board alone, even with a part left beside it. The next run begins with everything again.
w.active['parts']['C1']['box']=start
w.show_board(False); assert c.around==wide
w.start_routing(); assert w.routing and c.around is None
w.show_board(True); assert c.around==wide
w.show_board(False); assert c.around is None
w.launch=lambda *a:None
w.begin_run(w.root); assert not w.routing and c.around==wide and seen(start)
# Another board begins afresh.
w.load_board(Path('examples/divider/divider.kicad_pcb'))
assert c.around is None and still()
""")
