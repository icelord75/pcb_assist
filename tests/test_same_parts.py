"""A new route must leave the parts alone. How KiCad measures their drawing does not count."""
import copy

import pytest

from assist import changed

VIEW = dict(parts={'J1': dict(xy=[54., 54.], side='F', value='HOLE', angle=0., box=[50.85, 50.85, 57.14, 57.15], pads=[['1', '', 54., 54., 3., 3., 0., 3.]],
                              fp='MountingHole')}, pad_shapes={'J1': [dict(drill=[3., 3.])]}, contours=[[0, 0], [1, 0]])


def test_the_box_of_a_drawing_is_no_part():
    """Lines without a width have another one after KiCad 10 has saved an old board, so a finished route was thrown away."""
    after = copy.deepcopy(VIEW)
    after['parts']['J1']['box'] = [50.9, 50.9, 57.09, 57.15]
    assert changed(VIEW, after, 'parts', 'pad_shapes', 'contours') == []


@pytest.mark.parametrize('field,value', [('xy', [54., 54.001]), ('side', 'B'), ('angle', 90.), ('value', 'X'), ('fp', 'Y'), ('pads', [])])
def test_everything_else_counts(field, value):
    after = copy.deepcopy(VIEW)
    after['parts']['J1'][field] = value
    assert changed(VIEW, after, 'parts', 'pad_shapes') == ['parts']


@pytest.mark.parametrize('away,wrong', [(1e-6, []), (2e-6, []), (4e-6, ['parts', 'pad_shapes']), (1e-3, ['parts', 'pad_shapes'])])
def test_the_rounding_of_kicad_is_no_move(away, wrong):
    """Pads of a part at 30 degrees lie 1 nm away after KiCad 10 has saved a board of KiCad 5."""
    after = copy.deepcopy(VIEW)
    after['parts']['J1']['pads'][0][2] += away
    after['pad_shapes']['J1'][0]['drill'][0] -= away
    assert changed(VIEW, after, 'parts', 'pad_shapes') == wrong


def test_parts_and_shapes_may_not_come_or_go():
    after = copy.deepcopy(VIEW)
    after['parts']['J2'] = after['parts']['J1']
    after['pad_shapes'] = {}
    assert changed(VIEW, after, 'parts', 'pad_shapes') == ['parts', 'pad_shapes'] and changed(VIEW, after, 'pad_shapes') == ['pad_shapes']


def test_the_order_of_tracks_and_vias_does_not_count():
    old = dict(traces=[['A', 'F.Cu', 0., 0., 1., 0., .2], ['B', 'B.Cu', 0., 0., 1., 0., .2]], vias=[['A', 1., 1.], ['B', 2., 2.]], via_sizes=[[.6, .3], [.8, .4]])
    new = {key: value[::-1] for key, value in old.items()}
    keys = 'traces', 'vias', 'via_sizes'
    assert changed(old, new, *keys) == []
    assert changed(old, dict(new, via_sizes=old['via_sizes']), *keys) == ['vias', 'via_sizes']   # the sizes have changed places
    assert changed(old, dict(new, traces=old['traces'][:1]), *keys) == ['traces']
