"""The desktop app says when one side was not enough for a single-sided board."""

import pytest

from test_sides import full, needs_kicad
pytest.importorskip('PyQt6')
from test_width_app import window


@needs_kicad
def test_the_window_routes_on_both_sides_and_says_why(tmp_path):
    window(tmp_path, """
w=Window(sys.argv[1])
wait(lambda:w.proc is None)
w.route.setChecked(True)
w.reroute.setChecked(True)
w.optimize.setChecked(False)
w.start()
wait(lambda:w.proc is None and w.result)
text=w.log.toPlainText()
data=json.loads((w.report/'metrics.json').read_text())['active']
vias=str(len(data['vias']))
first,second,last=(max(text.find(x) for x in pair) for pair in (
    ('Сначала ищу путь только на ней, до 10 мин','only that side is tried, for up to 10 min'),
    ('Развожу на двух','Now both sides are used'),
    ('разведено на двух. Переходных: '+vias,'the board is routed on both. Vias: '+vias)))
assert -1<first<second<last,text[-3000:]
assert w.side_line(data)==w.stage.text() and vias in w.stage.text(),w.stage.text()
assert data['drc']['opens']==0
w.close()
""", full(tmp_path/'src'))


def test_other_boards_get_no_such_line(tmp_path):
    window(tmp_path, """
w=Window('examples/divider/divider.kicad_pcb')
wait(lambda:w.proc is None)
found=dict(widths=dict(router=dict(one_side=dict(side='top',reason='x'))),vias=[1,2])
w.job=dict(route=True)
assert '2' in w.side_line(found) and w.side_line(dict(vias=[])) == '' == w.side_line(dict(widths={},vias=[]))
w.job=dict(route=False)
assert w.side_line(found)==''   # checking such a board is no new route
w.close()
""")
