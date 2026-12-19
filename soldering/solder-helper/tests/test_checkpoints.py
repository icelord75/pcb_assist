from test_export import e, part
import pytest


def test_optional_variant():
    parts = [part('R1', '1k'), part('R2', '2k')]
    order = dict(name='base', omit='R2', sections=[dict(title='all', rest=True)])
    result = e.build_orders(parts, dict(orders=[order]))[0]
    assert result['sections'][0]['steps'] == [{'part': 'R1'}]
    for wrong in ['R3','R1 R2']:
        with pytest.raises(ValueError):
            e.build_orders(parts, dict(orders=[dict(order, omit=wrong)]))


def test_common_check_ids():
    def build(keys):
        note = dict(type='check', title='test', items=['a','b'], keys=keys)
        section = dict(title='all', rest=True, before=[note])
        return e.build_orders([part('R1','1k')], dict(orders=[dict(name='x', sections=[section])]))
    assert build(['a','b'])[0]['sections'][0]['steps'][0]['note']['keys'] == ['a','b']
    for bad in [['a'],['x','x'],['','b']]:
        with pytest.raises(ValueError):
            build(bad)
