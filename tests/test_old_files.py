"""Boards of KiCad 5 hold no IDs. The steps that look for the same copper again need a saved copy."""
import hashlib
import json
import shutil

import pcbnew as k
import pytest

import finish
import gui_worker
from assist import changed, view, with_ids

needs_kicad = pytest.mark.skipif(not shutil.which('kicad-cli'), reason='Needs KiCad CLI')


def module(ref, x, y, angle, nets):
    pads = ' '.join(f'(pad {i+1} thru_hole circle (at {3.3*i} 1.1 {angle}) (size 1.6 1.6) (drill 0.8) (layers *.Cu *.Mask) (net {n} {"-AB"[n]}))' for i, n in enumerate(nets))
    return (f'(module lib:R (layer F.Cu) (tedit 5B000000) (tstamp 5B0000{ref[1:]}0) (at {x} {y} {angle})\n'
            f'  (fp_text reference {ref} (at 0 -2) (layer F.SilkS) (effects (font (size 1 1) (thickness 0.15))))\n'
            f'  (fp_text value 1k (at 0 3) (layer F.Fab) (effects (font (size 1 1) (thickness 0.15))))\n  {pads})\n')


def old(folder):
    """Parts at 30 and 75 degrees, two tracks each with a needless corner."""
    folder.mkdir()
    lines = ' '.join(f'(gr_line (start {a} {b}) (end {c} {d}) (layer Edge.Cuts) (width 0.05))' for a, b, c, d in ((0, 0, 40, 0), (40, 0, 40, 25), (40, 25, 0, 25), (0, 25, 0, 0)))
    parts = module('R10', 8.123457, 8, 30, (1, 2)), module('R11', 30, 9.654321, 75, (1, 2))
    text = f'''(kicad_pcb (version 20171130) (host pcbnew 5.1.0)
  (general (thickness 1.6)) (page A4)
  (layers (0 F.Cu signal) (31 B.Cu signal) (37 F.SilkS user) (39 F.Mask user) (38 B.Mask user) (44 Edge.Cuts user) (49 F.Fab user))
  (setup (trace_min 0.15) (via_min_size 0.4) (via_min_drill 0.3) (via_size 0.8) (via_drill 0.4) (trace_clearance 0.2))
  (net 0 "") (net 1 A) (net 2 B)
  (net_class Default "" (clearance 0.2) (trace_width 0.4) (via_dia 0.8) (via_drill 0.4) (uvia_dia 0.3) (uvia_drill 0.1) (add_net A) (add_net B))
  {"".join(parts)} {lines} TRACKS
)
'''
    path = folder/'old.kicad_pcb'
    path.write_text(text.replace('TRACKS', ''))
    pads = {(f.GetReference(), p.GetNumber()): k.ToMM(p.GetPosition()) for f in k.LoadBoard(str(path)).GetFootprints() for p in f.Pads()}
    tracks = ''
    for number, net, layer, y in (('1', 1, 'F.Cu', 20), ('2', 2, 'B.Cu', 3)):
        a, b = pads['R10', number], pads['R11', number]
        way = (a, (a[0], y), (b[0], y), b)
        tracks += ' '.join(f'(segment (start {p[0]:.6f} {p[1]:.6f}) (end {q[0]:.6f} {q[1]:.6f}) (width 0.25) (layer {layer}) (net {net}))\n' for p, q in zip(way, way[1:]))
    path.write_text(text.replace('TRACKS', tracks))
    return path


def ids(path):
    return sorted(t.m_Uuid.AsString() for t in k.LoadBoard(str(path)).GetTracks())


def test_a_saved_copy_has_ids(tmp_path):
    src = old(tmp_path/'src')
    before = src.read_bytes()
    assert ids(src) != ids(src)  # why the copy is needed
    new = with_ids(src, tmp_path/'new')
    assert new.parent == tmp_path/'new' and ids(new) == ids(new) and src.read_bytes() == before
    same = [view(k.LoadBoard(str(p)), {}) for p in (src, new)]
    assert changed(*same, 'parts', 'pad_shapes', 'contours', 'traces', 'vias', 'via_sizes') == []
    assert with_ids(new, tmp_path/'again') == new and not (tmp_path/'again').exists()


@needs_kicad
def test_finishing_takes_an_old_board(tmp_path):
    src = old(tmp_path/'src')
    done = finish.Finish(src, tmp_path/'out', dict(sha256=hashlib.sha256(src.read_bytes()).hexdigest()))
    assert done.before['opens'] == 0
    project = json.loads(done.current.with_suffix('.kicad_pro').read_text())
    assert project['board']['design_settings']['rules']['min_track_width'] == .15  # the rules of the board, not of KiCad


@needs_kicad
@pytest.mark.parametrize('more', [dict(optimize=True), dict(optimize=True, power_mode='widen', power_widths={'A': .6}),
                                  dict(straighten={})])
def test_the_copper_of_an_old_board_can_be_changed(tmp_path, capfd, more):
    src = old(tmp_path/'src')
    before = src.read_bytes()
    root = tmp_path/'run'
    root.mkdir()
    spec = dict(board=str(src), profile='', grid='', settings=dict(profile={}, grid={}), sha256=hashlib.sha256(before).hexdigest(), layers=2, critical='', edits={}, seed=7,
                **{**{key: False for key in ('place', 'rotate', 'route', 'escape', 'reroute')}, **more})
    (root/'job.json').write_text(json.dumps(spec))
    gui_worker.execute(root)
    done = [json.loads(line[5:]) for line in capfd.readouterr().out.splitlines() if line.startswith('@pcb ') and '"done"' in line]
    result = root/done[-1]['pcb']
    tracks = [t for t in k.LoadBoard(str(result)).GetTracks()]
    assert tracks and src.read_bytes() == before
    if 'power_mode' in more:
        assert {k.ToMM(t.GetWidth()) for t in tracks if t.GetNetname() == 'A'} == {.6}
