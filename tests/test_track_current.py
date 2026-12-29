"""Track widths for a current."""
from pathlib import Path
import subprocess
import sys

import pytest

import track_current as tc

ROOT = Path(tc.__file__).parent.parent
EXAMPLE = ROOT/'examples/divider/divider.kicad_pcb'


# Published for IPC-2221: 1 oz of copper (1.378 mil), 10 °C, in mil
@pytest.mark.parametrize('amps, outer, inner', [(1, 11.8, 30.8), (2, 30.8, 80), (3, 53.8, 140), (5, 108.9, 283.2), (10, 283.2, 736.8)])
def test_published_widths(amps, outer, inner):
    for layer, mil in (('outer', outer), ('inner', inner)):
        assert tc.width(amps, layer=layer)/tc.MIL == pytest.approx(mil, rel=.004)


def test_the_formula():
    assert tc.width(2, um=70) == pytest.approx(tc.width(2)/2)
    # 0.048 * 30**0.44 * 100**0.725 with 100 square mils
    assert tc.current(100*tc.MIL*tc.MIL/.035, rise=30) == pytest.approx(6.0412, rel=1e-3)
    for amps in (.01, .5, 7, 10):
        assert tc.current(tc.width(amps)) == pytest.approx(amps)
    assert tc.width(2, rise=30) < tc.width(2, rise=20) < tc.width(2)


@pytest.mark.parametrize('amps, mm', [(.01, .05), (.5, .15), (1, .3), (2, .8), (3, 1.35), (5, 2.75), (12, 9.1)])
def test_target_is_rounded(amps, mm):
    assert tc.target(amps) == mm
    assert tc.current(mm) >= .98*amps


def test_target_takes_the_layer_that_needs_most():
    assert tc.target(1, copper=dict(outer=35, inner=35, known=True)) == .8
    assert tc.target(1, copper=dict(outer=35, inner=None, known=False)) == .3
    assert tc.target(1, copper=dict(outer=18, inner=175)) == .6
    assert tc.target(3, 30) == .7 and tc.target(3) == 1.35
    with pytest.raises(ValueError, match='copper area'):
        tc.target(13)


@pytest.mark.parametrize('call', [
    lambda: tc.width(0), lambda: tc.width(-1), lambda: tc.width(35.1), lambda: tc.width(float('nan')), lambda: tc.width(float('inf')),
    lambda: tc.width(1, rise=9), lambda: tc.width(1, rise=101), lambda: tc.width(1, rise=float('nan')), lambda: tc.width(1, um=0), lambda: tc.width(1, um=4.9), lambda: tc.width(1, um=501),
    lambda: tc.current(0), lambda: tc.current(10.1), lambda: tc.current(float('nan'))])
def test_limits(call):
    with pytest.raises(ValueError):
        call()


@pytest.mark.parametrize('value, amps', [
    ('500mA', .5), ('2A', 2), ('0,1A', .1), ('1A T', 1), ('T5A', 5), ('F1.5A', 1.5), ('0A315F', .315), ('250V 3A', 3), ('HC:250mA', .25), ('PTC 2A 33V', 2), ('.5A', .5), ('2 A', 2), ('5AT', 5),
    ('MF-MSMF050-2', .5), ('MF-MSMF110/16-2', 1.1), ('MF-R050', .5), ('0603L050SLYR', .5), ('SMD1812P050TF/30', .5), ('MF-MSMF050-2 750mA', .5), ('RXEF050', .5),
    ('1/2A', .5), ('3/4 A', .75), ('1-1/2A', 1.5), ('3AG 1/2A', .5), ('MDL-1/4A', .25), ('1/0A', None),
    ('MF-MSMF110/16 1.95A trip', 1.1), ('0603L035YR 6V 40A', .35), ('Imax 100A 500mA', .5), ('1A trip 0.5A hold', .5), ('0.5A hold 1A trip', .5), ('Itrip 1A Ihold 0.5A', .5),
    ('Trip:1.6A Hold:800mA', .8), ('500mA 1A', None), ('0.5A hold 1A', .5), ('0603L03550', None), ('2A 2A', 2), ('F_500mA_16V', .5), ('Polyfuse_1.1A', 1.1), ('250V_2A', 2), ('2A²s 500mA', .5), ('1.2A^2s 3A', 3), ('0.5A2s 1A', 1),
    ('2A250', 2), ('5A32', 5), ('0A63', .63), ('1A25', 1.25), ('1,000mA', 1), ('1,5A', 1.5), ('2 500 mA', 2.5), ('1206 500mA', .5), ('1206 A', None),
    ('2 Amp', 2), ('T2AL250V', 2), ('T3.15AH250V', 3.15), ('250V3A', 3), ('1A250V', 1), ('0ZCG0050AF2C', .5), ('0ZCJ0016FF2E', .16), ('miniSMDC050F-2', .5), ('BSMD1812-300-16V', 3), ('MF-R1100', 11),
    ('Fuse', None), ('Polyfuse', None), ('600', None), ('0A', None), ('', None), ('178.6164.0000', None), ('2AG', None), ('1206', None)])
def test_fuses(value, amps):
    assert tc.fuse_rating(value) == amps


def test_the_footprint_of_a_fuse():
    assert tc.fuse_rating('Polyfuse', 'MF-MSMF050-2') == .5
    assert tc.fuse_rating('2A', 'MF-MSMF050-2') == 2
    assert tc.fuse_rating('Fuse', 'Fuse_1812_4532Metric') is None


def board(tmp_path, *um, names=None, change=lambda text: text):
    """A board file with this copper in its stack."""
    names = names or ['F.Cu', *(f'In{i}.Cu' for i in range(1, len(um)-1)), 'B.Cu']
    rows = ' '.join(f'(layer "{n}" (type "copper") (thickness {t/1000})) (layer "dielectric {i}" (type "core") (thickness 0.4) (material "FR4 (x)"))' for i, (n, t) in enumerate(zip(names, um)))
    table = ' '.join(f'({2*i} "{n}" signal)' for i, n in enumerate(names))
    file = tmp_path/'board.kicad_pcb'
    file.write_text(change(f'(kicad_pcb (version 20240108) (generator "pcbnew") (layers {table} (36 "B.SilkS" user) (44 "Edge.Cuts" user)) (setup (stackup {rows}) (pad_to_mask_clearance 0)))'))
    return file


def test_copper_of_a_board(tmp_path):
    assert tc.copper_of(EXAMPLE) == dict(outer=35, inner=None, known=False)
    assert tc.copper_of(board(tmp_path, 70, 35)) == dict(outer=35, inner=None, known=True)
    assert tc.copper_of(board(tmp_path, 18, 35)) == dict(outer=18, inner=None, known=True)
    assert tc.copper_of(board(tmp_path, 35, 30, 15.2, 70)) == dict(outer=35, inner=15.2, known=True)
    assert tc.copper_of(board(tmp_path, 35, 15.2, 30, 70, names=['Top', 'GND', 'Power (5V)', 'Bottom'])) == dict(outer=35, inner=15.2, known=True)
    assert tc.copper_of(board(tmp_path, *[35]*9, 18))['inner'] == 35
    # Other spellings of the format
    for change in (lambda t: t.replace('"pcbnew"', 'pcbnew'), lambda t: t.replace('(thickness 0.4)', '(thickness 0.4 locked)'), lambda t: t.replace(' (', '\r\n  (').replace('"copper"', 'copper')):
        assert tc.copper_of(board(tmp_path, 35, 15.2, 15.2, 35, change=change)) == dict(outer=35, inner=15.2, known=True)
    # A stack that does not fit the layers
    assert tc.copper_of(board(tmp_path, 18, 18, 18, 18, change=lambda t: t.replace('(type "copper")', '(type "x")', 1))) == dict(outer=35, inner=35, known=False)


def test_copper_of_an_old_board(tmp_path):
    old = tmp_path/'old.kicad_pcb'
    for inner, expected in (('', None), ('(1 GND signal) (2 PWR power hide)', 35), ('(1 In1.Cu signal)', 35)):
        old.write_text(f'(kicad_pcb (version 20171130)\n (layers\n (0 F.Cu signal) {inner}\n (31 B.Cu signal) (37 F.SilkS user)\n )\n)')
        assert tc.copper_of(old) == dict(outer=35, inner=expected, known=False)


@pytest.mark.parametrize('text', ['', 'hi', '(kicad_pcb (version 1))', '(kicad_sch (layers (0 F.Cu signal)))', '(kicad_pcb (layers (0 F.Cu signal)'])
def test_other_files(tmp_path, text):
    file = tmp_path/'x.kicad_pcb'
    file.write_text(text)
    with pytest.raises(ValueError):
        tc.copper_of(file)


def test_no_copper_is_an_error(tmp_path):
    for um in ((0, 35), (35, 0, 35, 35)):
        with pytest.raises(ValueError, match='5 to 500'):
            tc.target(1, copper=tc.copper_of(board(tmp_path, *um)))


def run(*args):
    return subprocess.run([sys.executable, ROOT/'src/track_current.py', *map(str, args)], capture_output=True, text=True)


def test_command(tmp_path):
    assert run(1).stdout.splitlines() == ['outer layer, 35 µm: 1 A need 0.30 mm', 'inner layer, 35 µm: 1 A need 0.78 mm']
    assert 'inner layer, 35 µm: 10 A need 18.72 mm, use a copper area' in run(10).stdout
    assert run('--width', 1).stdout.startswith('outer layer, 35 µm: 1 mm carry 2.39 A')
    assert run('--width', 1, '--rise', 20).stdout.startswith('outer layer, 35 µm: 1 mm carry 3.24 A')
    assert run(2, '--copper', 70, '--rise', 20).stdout.splitlines() == ['outer layer, 70 µm: 2 A need 0.26 mm', 'inner layer, 70 µm: 2 A need 0.67 mm']
    assert 'need 0.01 mm' in run(.01).stdout
    example = run(1, '--board', EXAMPLE).stdout
    assert 'inner' not in example and '35 µm is assumed' in example
    known = run(1, '--board', board(tmp_path, 18, 18)).stdout
    assert '18 µm: 1 A need 0.58 mm' in known and 'assumed' not in known
    for args in ((), (1, '--width', 1), (1, '--copper', 35, '--board', EXAMPLE), (0,), (1, '--copper', 0), (1, '--rise', 5), (1, '--board', tmp_path/'none.kicad_pcb')):
        bad = run(*args)
        assert bad.returncode and bad.stderr and 'Traceback' not in bad.stderr
