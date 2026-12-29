"""Pins that the author joined by tracks without a net: a new route keeps them or refuses, it never loses them."""
import argparse
from io import StringIO
import json
import shutil

import pcbnew as k
import pytest

import desktop_runtime
import grid2
import movable
import netless
import new_places
import replace_parts
from board_outline import Outline
from freeze import capture
from grid_rules import settings
from reroute4 import prepare
from test_class_widths import binary, board, pad  # noqa: F401
from test_replace_parts import part, sheet


def track(b, points, layer=k.F_Cu, net=None, width=.3):
    for a, z in zip(points, points[1:]):
        t = k.PCB_TRACK(b)
        t.SetStart(k.VECTOR2I_MM(*a))
        t.SetEnd(k.VECTOR2I_MM(*z))
        t.SetWidth(k.FromMM(width))
        t.SetLayer(layer)
        if net:
            t.SetNet(b.FindNet(net))
        b.Add(t)


def via(b, x, y):
    v = k.PCB_VIA(b)
    v.SetPosition(k.VECTOR2I_MM(x, y))
    v.SetWidth(k.FromMM(.6))
    v.SetDrill(k.FromMM(.3))
    b.Add(v)


def spot(b, ref, number):
    return next(p for p in b.FindFootprintByReference(ref).Pads() if p.GetNumber() == str(number))


def at(b, ref, number):
    return k.ToMM(spot(b, ref, number).GetPosition())


def joined():
    """The two supply pins of U1 have no net. One goes straight to J1, the other through a via."""
    b = sheet(size=(60, 40))
    part(b, 'U1', 'Package_SO', 'SOIC-8', 30, 20, size=(8, 6), pads=4)
    part(b, 'J1', 'Connector_JST', 'JST', 10, 20, size=(8, 6), pads=4, drill=.3)
    for i in range(3):
        part(b, f'R{i+1}', 'Resistor_SMD', 'R_0603', 45, 10+5*i)
    for ref in ('U1', 'J1'):
        for number in (1, 2):
            spot(b, ref, number).SetNetCode(0)
    (x, y), (u, v) = at(b, 'J1', 1), at(b, 'U1', 1)
    track(b, [(x, y), (x, 30), (u, 30), (u, v)])
    (x, y), (u, v) = at(b, 'J1', 2), at(b, 'U1', 2)
    track(b, [(x, y), (x, 10), (u, 10)], k.B_Cu)
    via(b, u, 10)
    track(b, [(u, 10), (u, v)])
    return b


def test_pins_that_only_tracks_join():
    b = joined()
    assert netless.describe(netless.joints(b)) == 'J1.1 - U1.1; J1.2 - U1.2'
    assert sorted(len(row['tracks']) for row in netless.joints(b)) == [3, 4]


def test_loose_ends_are_no_connection():
    b = joined()
    for t in list(b.GetTracks()):
        b.Delete(t)
    track(b, [(2, 2), (6, 2)])              # touches nothing
    x, y = at(b, 'U1', 1)
    track(b, [(x, y), (x, y+5)])            # a stub at one pin
    x, y = at(b, 'R1', 1)
    track(b, [(x, y), (x, y-1)], k.B_Cu)    # below a pad, on the other side
    assert netless.joints(b) == []
    assert len(grid2.bare(b, True).GetTracks()) == 0


def test_two_pads_with_one_number_are_one_pin():
    b = sheet()
    fp = part(b, 'U1', 'Package_SO', 'SOIC-8', 30, 20, size=(8, 6), pads=2, nets=False)
    pads = list(fp.Pads())
    track(b, [k.ToMM(p.GetPosition()) for p in pads])
    assert len(netless.joints(b)) == 1
    pads[1].SetNumber(pads[0].GetNumber())
    assert netless.joints(b) == []


def test_same_references_are_different_parts():
    b = sheet()
    ends = [k.ToMM(part(b, 'REF**', 'Lib', 'One', x, 20, pads=1, nets=False).Pads()[0].GetPosition()) for x in (20, 40)]
    track(b, ends)
    assert netless.describe(netless.joints(b)) == 'REF**#1.1 - REF**#2.1'


@pytest.mark.parametrize('by_track', [False, True])
def test_a_pin_joined_to_a_net_is_refused(tmp_path, by_track):
    b = joined()
    x, y = at(b, 'U1', 1)
    if by_track:
        track(b, [(x-1, y+1), (x+1, y+1)], net='N2')
    else:
        track(b, [(x, y), at(b, 'U1', 3)])
    count = len(b.GetTracks())
    with pytest.raises(ValueError, match='U1.1.* - net N2'):
        grid2.bare(b, True)
    assert len(b.GetTracks()) == count
    k.SaveBoard(str(tmp_path/'b.kicad_pcb'), b)
    with pytest.raises(ValueError, match='U1.1.* - net N2'):  # now all these tracks have the net
        replace_parts.listing(tmp_path/'b.kicad_pcb')


def test_a_net_beside_a_pin_is_no_connection():
    b = joined()
    fp = b.FindFootprintByReference('U1')
    x, y = at(b, 'U1', 1)
    track(b, [(x-3, y+.2), (x+3, y+.2)], net='N2')         # runs across the pad, ends elsewhere: a short circuit, no connection
    track(b, [(x, y), (x, y-3)], k.B_Cu, net='N2')         # ends below the pad
    assert not netless.reached(b)
    track(b, [(x, y), (x, y-3)], net='N2')
    assert [row['pins'] for row in netless.reached(b)] == [{('U1', '1')}]
    next(p for p in fp.Pads() if p.GetNumber() == '1').SetNumber('')
    assert not netless.reached(b)


def test_what_stays_is_fixed_copper_for_the_router():
    b = joined()
    track(b, [(50, 35), (55, 35)], net='N2')
    track(b, [(50, 37), (55, 37)])
    with pytest.raises(ValueError, match='unrouted'):
        grid2.export(b, settings({}), StringIO())
    assert len(grid2.bare(b, True).GetTracks()) == 7
    text = StringIO()
    grid2.export(b, settings({}), text)
    rows = text.getvalue().splitlines()
    assert sum(row.startswith('s -1 0 0 ') and row.endswith(' 0.15 0 0') for row in rows) == 4
    assert sum(row.startswith('s -1 0 2 ') and row.endswith(' 0.15 0 0') for row in rows) == 2
    assert sum(row.startswith('s -1 0 3 ') and row.endswith(' 0.3 0 0') for row in rows) == 1
    assert sum(row.startswith('hole -1 ') for row in rows) == 3  # two pins of J1 and the via


def test_more_layers_are_refused():
    b = joined()
    b.SetCopperLayerCount(4)
    frozen = capture(b, [])
    with pytest.raises(ValueError, match=r'J1\.1 - U1\.1.*lose'):
        prepare(b, dict(partial=[]), frozen, True)
    assert len(b.GetTracks()) == 7
    for t in b.GetTracks():
        t.SetLocked(True)
    assert len(prepare(b, dict(partial=['']), frozen, True)) == 7   # locked tracks stay, nothing is lost


def test_the_parts_stay_where_they_are():
    b = joined()
    rows = {row['name']: row for row in movable.classify(b, Outline(b).require())}
    assert rows['U1']['reason'] == 'joined by tracks without a net' and rows['U1']['certain'] and not rows['U1']['moves']
    assert rows['R1']['moves']
    with pytest.raises(ValueError, match='U1'):
        movable.classify(b, Outline(b).require(), move=['U1'])


def test_new_places_keep_the_tracks_and_stay_off_them(tmp_path, monkeypatch):
    monkeypatch.setattr(new_places, 'MOVES', 100_000)
    monkeypatch.setattr(new_places, 'PER_PART', 1000)
    b = joined()
    track(b, [(50, 35), (55, 35)], net='N2')
    for ref in ('R1', 'R3'):  # something to gain by a move
        spot(b, ref, 1).SetNet(b.FindNet('N3'))
    b.FindFootprintByReference('R1').SetPosition(k.VECTOR2I_MM(55, 5))
    src = tmp_path/'b.kicad_pcb'
    k.SaveBoard(str(src), b)
    result = replace_parts.place(src, tmp_path/'out')
    assert result['removed'] == dict(tracks=1, vias=0, zone_vias=0, teardrops=0)
    assert {'U1', 'J1'} <= set(result['stays'])
    placed = [row for row in result['tries'] if 'refused' not in row]
    assert placed and all(row['refused'].startswith('the same places') for row in result['tries'] if row not in placed)
    for row in placed:
        assert netless.pins(netless.joints(k.LoadBoard(str(tmp_path/'out'/row['board'])))) == netless.pins(netless.joints(b))
    # The map has a wall along the tracks.
    kept = k.LoadBoard(str(tmp_path/'out/start/b.kicad_pcb'))
    parts = new_places.ordered(kept)
    rows = list(new_places.forbidden(kept, Outline(kept).require(), parts))[1:]
    assert rows[60][40:50] == '1'*10 and rows[56][40:50] == '0'*10


def test_a_new_route_goes_around_them(tmp_path, monkeypatch, binary, capfd):  # noqa: F811
    monkeypatch.setattr(desktop_runtime, 'program', lambda source, output: shutil.copy2(binary, output))
    path = board(tmp_path/'a')
    b = k.LoadBoard(str(path.with_name('draft.kicad_pcb')))
    pad(b, 'X1', None, 10, 3, 1, 1)
    pad(b, 'X2', None, 10, 17, 1, 1)
    track(b, [(10, 3), (10, 17)], width=.5)     # SIG has to change the layer or go around
    track(b, [(4, 10), (4, 12)], net='SIG')
    track(b, [(17, 17), (18, 17)])
    k.SaveBoard(str(path), b, True)
    args = argparse.Namespace(board=path, out=tmp_path/'out', config=None, profile=None, seed=7, reroute=True, smooth=True, keep_width=False)
    assert grid2.route(args) in (0, 2)
    routed = k.LoadBoard(str(tmp_path/'out'/path.name))
    own = netless.loose(routed)
    assert len(own) == 1 and own[0].GetWidth() == k.FromMM(.5)
    assert k.ToMM(own[0].GetStart()) == (10, 3) and k.ToMM(own[0].GetEnd()) == (10, 17)
    drc = json.loads((tmp_path/'out/report/drc.json').read_text())
    assert not drc['unconnected_items'] and not [v for v in drc['violations'] if v['severity'] == 'error' and v['type'] != 'solder_mask_bridge']  # KiCad says so of the drawn board as well
    assert '1 connections of pins without a net keep their tracks: X1.1 - X2.1' in capfd.readouterr().out
