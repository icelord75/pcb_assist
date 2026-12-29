"""No via between the contacts of an edge connector: they slide into a slot."""
from io import StringIO
import subprocess

import pcbnew as k
import pytest

import contacts
import desktop_runtime
import grid2
import ground
from grid_rules import settings
from project_paths import NATIVE


def fingers(count=5, paste=False, both=True, shift=0., angle=0, attribute=k.PAD_ATTRIB_CONN, cut=False):
    """A board of 40 x 30 mm. Contacts of 1.5 x 6 mm, 2.54 mm apart, end 1 mm above its lower edge."""
    b = k.BOARD()
    ends = [(0, 0), (40, 0), (40, 30), (30, 30), (30, 32), (10, 32), (10, 30), (0, 30)] if cut else [(0, 0), (40, 0), (40, 30), (0, 30)]
    for a, z in zip(ends, ends[1:]+ends[:1]):
        line = k.PCB_SHAPE(b, k.SHAPE_T_SEGMENT)
        line.SetLayer(k.Edge_Cuts)
        line.SetStart(k.VECTOR2I_MM(*a))
        line.SetEnd(k.VECTOR2I_MM(*z))
        b.Add(line)
    fp = k.FOOTPRINT(b)
    fp.SetReference('J1')
    fp.SetPosition(k.VECTOR2I_MM(20, 26-shift))
    b.Add(fp)
    for side, copper, mask, solder in ((0, k.F_Cu, k.F_Mask, k.F_Paste), (1, k.B_Cu, k.B_Mask, k.B_Paste)):
        for i in range(count if both or not side else 0):
            p = k.PAD(fp)
            p.SetNumber(f'{"AB"[side]}{i+1}')
            p.SetAttribute(attribute)
            p.SetShape(k.PAD_SHAPE_RECTANGLE)
            p.SetSize(k.VECTOR2I_MM(1.5, 6))
            layers = k.LSET()
            for layer in (copper, mask, *((solder,) if paste else ())):
                layers.AddLayer(layer)
            p.SetLayerSet(layers)
            p.SetPosition(k.VECTOR2I_MM(20+2.54*(i-(count-1)/2), 26-shift))
            name = f'N{i}' if side else f'N{(i+1)%count}'
            if not b.FindNet(name):
                b.Add(k.NETINFO_ITEM(b, name))
            p.SetNet(b.FindNet(name))
            fp.Add(p)
    if angle:
        fp.SetOrientationDegrees(angle)
    return b


def test_where_no_via_may_stand():
    box, = contacts.edge_boxes(fingers())
    assert [round(v/1e6, 2) for v in box] == [14.17, 23, 25.83, 31]  # down to the edge and past it, but not above the contacts
    assert contacts.in_edge([box], (20*10**6, 30*10**6)) and contacts.in_edge([box], (20*10**6, 22900000), 250000)
    assert not contacts.in_edge([box], (20*10**6, 22900000)) and not contacts.in_edge([box], (20*10**6, 22700000), 250000)
    assert not contacts.in_edge([], (0, 0), 10**6)
    tongue, = contacts.edge_boxes(fingers(cut=True, shift=-2))
    assert [round(v/1e6, 2) for v in tongue] == [14.17, 25, 25.83, 33]


@pytest.mark.parametrize('other', [dict(count=4), dict(paste=True), dict(both=False), dict(shift=8), dict(angle=45)])
def test_what_is_no_edge_connector(other):
    assert contacts.edge_boxes(fingers(**other)) == []


def test_the_router_puts_no_via_there(tmp_path):
    """Every net joins a contact with one beside it on the other side, so a via between them would be the shortest way."""
    b = fingers()
    cfg = settings(dict(gap_mm=.15, width_mm=.2))
    text = StringIO()
    grid2.export(b, cfg, text)
    lines = text.getvalue().splitlines()
    assert sum(line.startswith('novia ') for line in lines) == 1
    router = desktop_runtime.program(NATIVE/'grid2.cpp', tmp_path/'router')
    counts = []
    for name, rows in (('free', [line for line in lines if not line.startswith('novia ')]), ('kept', lines)):
        run = subprocess.run([router, tmp_path/name, '7', '200', '.15', '.5', '.2', '.2', '50'], input='\n'.join(rows)+'\n',
                             text=True, capture_output=True, cwd=tmp_path)
        assert run.returncode == 0, run.stderr
        routed = fingers()
        with (tmp_path/name).open() as paths:
            grid2.apply(routed, cfg, paths)
        boxes = contacts.edge_boxes(routed)
        counts.append(sum(contacts.in_edge(boxes, tuple(t.GetPosition()), t.GetWidth(k.F_Cu)//2) for t in routed.GetTracks() if t.GetClass() == 'PCB_VIA'))
    assert counts[0] and not counts[1]


def test_ground_stitching_stays_out(monkeypatch):
    b = fingers()
    b.Add(k.NETINFO_ITEM(b, 'GND'))
    for layer in (k.F_Cu, k.B_Cu):
        z = k.ZONE(b)
        z.SetLayer(layer)
        z.SetNet(b.FindNet('GND'))
        z.AddPolygon(k.VECTOR_VECTOR2I([k.VECTOR2I_MM(*p) for p in ((1, 1), (39, 1), (39, 29), (1, 29))]))
        z.SetLocalClearance(k.FromMM(.2))
        b.Add(z)
    k.ZONE_FILLER(b).Fill(b.Zones())
    boxes = contacts.edge_boxes(b)
    cfg = ground.options(dict(via_mm=.3, drill_mm=.1, pitch_mm=.7, limit=250))

    def inside():
        found = ground.candidates(b, 'GND', cfg, dict(ground_vias=[], returns=[dict(state='far', xy=[20, 26])]), {}, {}, 250)
        assert len(found) > 20
        return sum(contacts.in_edge(boxes, [k.FromMM(v) for v in at], 150000) for at in found)
    assert not inside()
    monkeypatch.setattr(contacts, 'edge_boxes', lambda *_: [])
    assert inside()


def test_a_damaged_box_is_refused(tmp_path):
    text = StringIO()
    grid2.export(fingers(), settings({}), text)
    broken = text.getvalue().replace('novia ', 'novia 9999 ', 1)
    router = desktop_runtime.program(NATIVE/'grid2.cpp', tmp_path/'router')
    run = subprocess.run([router, tmp_path/'paths', '7', '100', '.2', '.5', '.2', '.2', '5'], input=broken, text=True, capture_output=True, cwd=tmp_path)
    assert run.returncode == 3
