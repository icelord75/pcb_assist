"""The list of nets that probably carry much current."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pcbnew as k
import pytest

import important_nets as nets

ROOT = Path(nets.__file__).parent.parent
EXAMPLE = ROOT/'examples/divider/divider.kicad_pcb'
needs_cli = pytest.mark.skipif(not shutil.which('kicad-cli'), reason='Needs KiCad CLI')


def part(ref, value, *pads, footprint='X'):
    """Pads as 'number net [type [function]]'."""
    return dict(ref=ref, value=value, footprint=footprint, pads=[tuple((p.split(' ')+['', ''])[:4]) for p in pads])


def rows(*parts):
    return [g['nets'] for g in nets.find(parts)]


def codes(net, *parts):
    return next(([r['code'] for r in g['reasons'][net]] for g in nets.find(parts) if net in g['nets']), [])


LOAD = part('U9', 'chip', '1 +5V', '2 +12V', '3 +3V3', '4 OUT', '5 A', '6 B', '7 SIG', '8 GND')


@pytest.mark.parametrize('name', ['+5V', '3V3', '+3.3V', '/power/+12V', 'VCC', 'VDD_IO', 'VBUS', 'VIN', '+BATT', '5V_IN', 'V+', 'USB_VBUS',
                                  'V_IN', 'PVIN', 'PVDD', '+12VDC', '24VDC', 'DC_IN', 'P3V3', 'PP3V3', 'USB_5V', 'VLED', 'VCC_3V3', 'VDD_A', '+VS', 'HV', '5V_USB', 'VBAT1',
                                  '+5.0V', '3.0V', '+12.0V', '+12VB', '+3.3V_LOGICA', '+24V_ACT', '+5VSRV', '+12', '+VBUS_USB1', 'VDDIOL', 'VDDCR', 'VDDQ', 'VCCINT', 'Vcc_BT', 'VPP_DIMM', 'V-', 'VMOTOR', '+12V_FUSED'])
def test_supply_names(name):
    assert nets.is_supply(name)


@pytest.mark.parametrize('name', ['GND', 'AGND', 'VSS', '0V', '/GND_ISO', 'VCC_EN', '5V_PG', 'VBAT_SENSE', 'VIN_ADC', 'SDA', 'RESET', 'VREF_FB', 'D5V',
                                  'VSYNC', 'VSENSE', 'VSEL', 'VSDA', 'VMON', 'VMID', 'VOUTL', 'VIN_BIAS', 'VSYS_DIV', 'VCCEN', 'VOUTFB', 'VBATSENS', 'VCC_EN_N', 'VDDFB',
                                  '+IN', '+DATA', '+REF', '+SENSE', '+5V_EN', 'VCC_SENSE', 'VDD_OK', 'ADC{slash}VIN', 'PA0{slash}VCC', 'PE', 'GROUND', 'CHASSIS'])
def test_other_names(name):
    assert not nets.is_supply(name)


def test_ground_is_never_listed():
    assert nets.is_ground('SHIELD{slash}GND') and nets.is_ground('/sheet/GND') and not nets.is_ground('/GND/OUT')
    parts = [part('F1', '1A', '1 +5V', '2 GND'), part('J1', 'Screw_Terminal', '1 GND', '2 PE', '3 PE'), LOAD,
             part('U1', 'reg', '1 RETURN power_in GND', '2 +5V power_in VCC'), part('U2', 'x', '1 RETURN power_in VSS_2')]
    assert rows(*parts) == [['+5V']]


@pytest.mark.parametrize('name', ['SCK_3V', 'LED_PWM_5V', 'FAN1_PWM', 'PUMP_G', 'MOTOR_EN', 'FAN_TACH'])
def test_signals_that_mention_a_supply(name):
    assert rows(part('U1', 'x', f'1 {name}'), part('U2', 'x', f'1 {name}')) == []


@pytest.mark.parametrize('name', ['12V_FAN', 'MOTOR1', 'HEATER', 'PUMP_OUT', 'PWR_IN', '+MOTOR1', '3.3V_RF'])
def test_named_loads(name):
    assert codes(name, part('U1', 'x', f'1 {name}'), part('U2', 'x', f'1 {name}')) == ['named']


def test_series_parts_share_a_row():
    parts = [part('J1', 'Barrel_Jack', '1 A', '2 GND'), part('F1', '2A', '1 A', '2 B'), part('Q1', 'AO3401', '1 G1 input G', '2 B input S', '3 +12V input D'), LOAD]
    assert rows(*parts) == [['+12V', 'A', 'B']]
    assert codes('A', *parts) == ['fuse', 'path', 'clamp']
    found, = nets.find(parts)
    assert found['confidence'] == nets.HIGH
    assert found['reasons']['B'][1] == dict(code='path', part='Q1', net='+12V')


@pytest.mark.parametrize('gate', ['G', 'G1', 'GATE', 'B', 'BASE'])
def test_a_gate_carries_nothing(gate):
    parts = [part('Q1', 'x', f'1 SIG input {gate}', '2 +5V input S', '3 OUT input D'), LOAD]
    assert rows(*parts) == [['+5V', 'OUT']]


@pytest.mark.parametrize('ref, value, footprint', [('T1', 'x', 'X'), ('VT1', 'x', 'X'), ('TR1', 'x', 'X')])
def test_transistors(ref, value, footprint):
    assert nets.kind(ref, value, footprint) == 'transistor'


@pytest.mark.parametrize('kind, ref, value, footprint', [
    ('fuse', 'F1', '1A', 'X'), ('fuse', 'U$1', 'Fuseholder', 'X'), ('fuse', 'R1', 'x', 'Polyfuse_1206'), ('chip', 'U1', 'TPS2595 eFuse', 'X'), ('jumper', 'JP1', 'DEFUSE', 'X'),
    ('jumper', 'JP1', 'x', 'SolderJumper-2'), ('battery', 'BT1', 'x', 'X'), ('battery', 'BAT1', 'x', 'X'), ('bead', 'L1', 'Ferrite', 'L_0805'), ('coil', 'L1', '10u', 'L_0805'),
    ('clamp', 'J1', 'Pump', 'TerminalBlock_Phoenix_2'), ('clamp', 'X1', 'Barrel_Jack', 'X'), ('clamp', 'P1', 'x', 'bornier2'), ('', 'RV1', '100k', 'Potentiometer_ScrewUp'), ('transistor', 'MOSFET1', 'x', 'X'), ('battery', 'Battery1', 'x', 'X'), ('chip', 'U1', 'x', 'MSTB'), ('', 'J1', 'USB', 'USB_C'), ('', 'J1', 'Relay 1', 'PinHeader_1x02'),
    ('relay', 'K1', 'x', 'Relay_SPDT_Finder_36.11'), ('relay', 'K1', 'G5LE-1', 'X'), ('relay', 'J8', 'x', 'Relay_THT_G5LE-14'), ('', 'K1', 'CONN_3', 'Pin_Header_Straight_1x03'), ('', 'K1', 'KRONA', 'KRONA'),
    ('', 'K2', 'MOTOR RELAY', 'Socket_Strip_1x06'), ('clamp', 'K9', 'Supply', 'TerminalBlock_bornier-3'), ('', 'RL1', '33', 'R_Axial'), ('', 'R10', 'R10', 'R_0805'), ('shunt', 'R1', '0', 'R_0805')])
def test_kinds(kind, ref, value, footprint):
    assert nets.kind(ref, value, footprint) == kind


def test_ratings_of_the_fuses():
    parts = [part('F10', '2A', '1 +5V', '2 A'), part('F2', '500mA', '1 +5V', '2 B'), part('F3', 'Polyfuse', '1 +12V', '2 OUT', footprint='MF-R1100'), part('L1', '3A', '1 +3V3', '2 SIG'), LOAD, part('U2', 'x', '1 +3V3')]
    found = {g['nets'][0]: g['fuses'] for g in nets.find(parts)}
    assert found == {'+5V': [dict(part='F2', amps=.5), dict(part='F10', amps=2)], '+12V': [dict(part='F3', amps=11)], '+3V3': []}
    assert '   fuse F2: 0.5 A\n   fuse F10: 2 A\n   +5V: ' in nets.describe(dict(pins='board', nets=nets.find(parts)))


def test_buck_has_one_question_for_input_and_one_for_output():
    parts = [part('U1', 'TPS', '1 +12V power_in VIN', '2 SW output SW', '3 FBK input FB'), part('L1', '10u', '1 SW', '2 +5V'),
             part('R1', '10k', '1 +5V', '2 FBK'), LOAD]
    assert sorted(rows(*parts)) == [['+12V'], ['+5V', 'SW']]


def test_a_supply_known_by_its_pin_joins_the_named_one():
    parts = [part('FB1', 'Ferrite bead', '1 +3V3', '2 A'), part('U1', 'x', '1 A power_in VDDA', '2 B power_in VCC'), LOAD]
    assert rows(*parts) == [['+3V3', 'A'], ['B']]
    assert codes('B', *parts) == ['pin']


def test_the_way_ends_after_two_parts():
    chain = [part(f'D{i}', '1N5819', f'1 N{i}', f'2 N{i+1}') for i in range(5)]
    parts = [part('F1', '1A', '1 +5V', '2 N0'), *chain, LOAD]
    assert rows(*parts) == [['+5V', 'N0', 'N1']]


def test_parts_that_carry_no_supply_onwards():
    parts = [part('R1', '10k', '1 +5V', '2 A'), part('D1', 'LED', '1 +5V', '2 B'), part('D2', 'SMAJ5.0', '1 +5V', '2 SIG'),
             part('D3', 'array', '1 +5V', '2 A', '3 B', '4 SIG'), part('SW1', 'button', '1 +5V', '2 OUT'), part('L1', 'choke', '1 +5V', '2 A', '3 B'), part('Q1', 'no names', '1 +5V', '2 A', '3 B'), LOAD]
    assert rows(*parts) == [['+5V']]


def test_shunt():
    assert rows(part('R1', '0R01', '1 +5V', '2 A'), LOAD) == [['+5V', 'A']]
    assert rows(part('R1', '0R22', '1 +5V', '2 A'), LOAD) == [['+5V']]


@pytest.mark.parametrize('value, size', [('0.1', .1), ('R010', .01), ('0R05', .05), ('4R7', 4.7), ('10mR', .01), ('5m', None), ('50m', .05), ('5mΩ', .005), ('7 mOhm', .007), ('10mΩ 3W', .01), ('0R1 1%', .1), ('R010 1%', .01),
                                         ('0.01 1%', .01), ('.01', .01), ('R1K', None), ('R10000', None), ('0.1uF', None), ('0.1 k', None), ('0,1 кОм', None), ('0-100k', None), ('0R-DNP', 0), ('100R', 100), ('10k', None), ('100', 100), ('1M', None), ('0,1 Ohm', .1), ('DNP', None), ('', None)])
def test_ohms(value, size):
    assert nets.ohms(value) == (size if size is None else pytest.approx(size))


def test_equal_loads_share_a_row():
    relays = [part(f'K{i}', 'G5LE-1', 'A1 +5V', f'A2 C{i}', f'11 L{i}', f'14 M{i}') for i in (1, 2)]
    more = [part(f'U{i}', 'x', f'{i} L{i}', f'{i+4} M{i}', f'{i+8} C{i}') for i in (1, 2)]
    assert rows(*relays, *more, LOAD) == [['+5V'], ['L1', 'L2', 'M1', 'M2']]
    assert rows(relays[0], dict(relays[1], value='G2RL-1'), *more, LOAD) == [['+5V'], ['L1', 'M1'], ['L2', 'M2']]
    assert rows(relays[0], dict(relays[1], footprint='other'), *more, LOAD) == [['+5V'], ['L1', 'M1'], ['L2', 'M2']]
    coils = [part(ref, 'x', *(f'{i} COIL{i}' for i in range(1, 9))) for ref in ('U1', 'U2')]
    assert rows(*coils) == [[f'COIL{i}' for i in range(1, 9)]]
    assert rows(*(part(ref, 'x', '1 5V_FAN', '2 12V_FAN') for ref in ('U1', 'U2'))) == [['5V_FAN'], ['12V_FAN']]


def test_each_terminal_has_a_row():
    parts = [part('J1', 'x', '1 L', '2 N', footprint='TerminalBlock_2'), part('J2', 'x', '1 NTC1', '2 NTC2', footprint='TerminalBlock_2'), part('U1', 'x', '1 L', '2 N', '3 NTC1', '4 NTC2')]
    assert rows(*parts) == [['L', 'N'], ['NTC1', 'NTC2']]


RELAY = part('K1', 'G5LE-1', '1 COM', '2 +5V', '3 NO', '4 NC', '5 DRV')
AROUND = part('U1', 'x', '1 COM', '2 +5V', '3 NO', '4 NC', '5 DRV', '6 +12V', '7 OUT', '8 L', '9 N')


def test_a_relay_does_not_join_its_coil_and_contacts():
    # The numbers alone tell nothing. A diode at the coil does.
    assert rows(RELAY, AROUND) == [['+5V'], ['COM', 'DRV', 'NC', 'NO']]
    assert rows(part('K1', 'G5LE-1', '1 +5V', '2 DRV', '3 NO'), AROUND) == [['+5V'], ['DRV', 'NO']]
    assert rows(RELAY, AROUND, part('D1', '1N4148', '1 +5V', '2 DRV')) == [['+5V'], ['COM', 'NC', 'NO']]
    # A diode at the load leaves two candidates, and one that clamps is no sign of a coil.
    two = [part('D1', '1N4148', '1 +5V', '2 DRV'), part('D2', '1N4007', '1 COM', '2 NO')]
    assert rows(RELAY, AROUND, *two) == [['+5V'], ['COM', 'DRV', 'NC', 'NO']]
    assert rows(RELAY, AROUND, part('D1', 'SMAJ5.0', '1 COM', '2 NO')) == rows(RELAY, AROUND)
    # The contact at the supply of the coil passes it on.
    common = part('K1', 'G5LE-1', '1 +5V', '2 +5V', '3 NO', '5 DRV')
    assert rows(common, AROUND, two[0]) == [['+5V', 'NO']]
    # The diode at a known coil leads to its driver only.
    assert rows(part('K1', 'G5LE-1', 'A1 +5V', 'A2 DRV', '11 +5V', '14 NO'), AROUND, two[0]) == [['+5V', 'NO']]
    assert rows(RELAY, AROUND, part('D1', '1N4148', '1 OUT', '2 DRV')) == rows(RELAY, AROUND)
    named = part('K1', 'no type', '1 COM x COM', '2 +5V x COIL', '3 NO x NO', '4 NC x NC', '5 DRV x COIL')
    assert rows(named, AROUND) == [['+5V'], ['COM', 'NC', 'NO']]


def test_the_poles_of_a_relay_stay_apart():
    relay = part('K1', 'G2RL-2', 'A1 +5V', 'A2 DRV', '11 +12V', '14 OUT', '21 L', '24 N')
    assert sorted(rows(relay, AROUND)) == [['+12V', 'OUT'], ['+5V'], ['L', 'N']]
    unknown = part('K1', 'G2RL-2', 'A1 +5V', 'A2 DRV', '1 +12V', '2 OUT', '3 L', '4 N')
    assert sorted(rows(unknown, AROUND)) == [['+12V'], ['+5V'], ['L', 'N', 'OUT']]
    single = part('K1', 'G5LE-1', 'A1 +5V', 'A2 DRV', 'COM +12V', 'NO OUT', 'NC L')
    assert sorted(rows(single, AROUND)) == [['+12V', 'L', 'OUT'], ['+5V']]


def test_one_wrong_pin_makes_no_ground():
    right = [part(f'U{i}', 'x', '1 RAIL power_in VDD') for i in (1, 2)]
    assert rows(*right, part('J1', 'x', 'A12 RAIL power_in GND')) == [['RAIL']]
    assert rows(right[0], part('J1', 'x', 'A12 RAIL power_in GND', 'B12 RAIL power_in GND')) == []


def test_two_transistors_in_one_part():
    dual = part('Q1', 'x', '1 GND x S1', '2 SIG x G1', '3 A x D1', '4 +12V x S2', '5 A x G2', '6 OUT x D2')
    assert rows(dual, LOAD) == [['+12V', 'OUT']]


def test_a_part_with_two_sources_is_no_single_way():
    assert rows(part('Q1', 'x', '1 +5V x S', '2 A x S', '3 B x D'), LOAD) == [['+5V']]


def test_a_transformer_passes_nothing():
    parts = [part('F1', '1A', '1 L', '2 A'), part('T1', 'x', '1 A x AA', '2 B x AB', '3 OUT x SA', '4 GND x SB'), part('D1', '1N5819', '1 OUT', '2 +12V'), LOAD, AROUND]
    assert sorted(rows(*parts)) == [['+12V', 'OUT'], ['+5V'], ['A', 'L']]


def test_input_and_output_of_a_boost_converter():
    parts = [part('L1', '10u', '1 +5V', '2 A'), part('D1', '1N5819', '1 A', '2 OUT'), LOAD]
    assert rows(*parts) == [['+5V', 'A'], ['OUT']]


def test_a_chain_of_lamps_with_chips():
    lamps = [part(f'D{i}', 'any', '1 +5V power_in VDD', f'2 {b} output DOUT', '3 GND power_in VSS', f'4 {a} input DIN') for i, (a, b) in enumerate((('SIG', 'A'), ('A', 'B')))]
    assert rows(*lamps, LOAD) == [['+5V']]
    assert nets.kind('D1', 'WS2812B', 'X') == nets.kind('D1', 'SK6812MINI-E', 'X') == ''


def test_a_battery_and_a_coil():
    ends = part('U1', 'x', '1 A', '2 B')
    assert codes('A', part('BT1', 'x', '1 A', '2 GND'), ends) == ['battery']
    assert codes('A', part('L1', '10u', '1 A', '2 B'), ends) == ['coil']
    # A choke in a pair of signals and a chip with a fuse inside.
    pair = part('U1', 'x', '1 A', '2 B', '3 C', '4 D')
    assert rows(part('L1', 'choke', '1 A', '2 B', '3 C', '4 D'), pair) == []
    assert rows(part('U2', 'TPS2595 eFuse', '1 A', '2 B', '3 C', '4 D'), pair) == []


@pytest.mark.parametrize('pin', ['VREF', 'AREF', 'VCAP', 'SENSEA', 'VMID', 'VCC_EN'])
def test_power_pins_that_feed_nothing(pin):
    assert rows(part('U1', 'x', f'1 A power_in {pin}'), part('U2', 'x', '1 A')) == []


def test_a_name_that_KiCad_made_from_a_reference():
    parts = [part(ref, 'x', '1 Net-(D_BATT_1-Pad1)') for ref in ('U1', 'U2')]
    assert rows(*parts) == []


def test_nets_with_a_weak_reason_come_last():
    parts = [part('D1', '1N5819', '1 +5V', '2 A'), part('L1', '10u', '1 +5V', '2 B'), part('D2', '1N5819', '1 +5V', '2 SIG'), LOAD]
    assert rows(*parts) == [['+5V', 'B', 'A', 'SIG']]
    # The largest row of one confidence comes first.
    assert rows(part('U1', 'x', '1 +3V3', '2 +5V', '3 +5V', '4 +5V'), part('U2', 'x', '1 +3V3')) == [['+5V'], ['+3V3']]


def test_all_nets_behind_a_pin_move_to_the_named_supply():
    # SIG is known by its pin only, so it is not the one that B belongs to.
    parts = [part('L1', '10u', '1 SIG', '2 B'), part('L2', '10u', '1 +3V3', '2 B'), part('D1', '1N5819', '1 B', '2 OUT'), part('U1', 'x', '1 B power_out VO'), part('U2', 'x', '1 SIG power_in VI'), LOAD]
    found, = [g for g in nets.find(parts) if '+3V3' in g['nets']]
    assert found['nets'] == ['+3V3', 'B', 'OUT']


def test_superscripts():
    assert rows(part('R1²', '0', '1 +5V²', '2 5²'), part('U1', 'x', '1 +5V²', '2 5²')) is not None


def test_a_net_with_one_pad_is_no_question():
    assert rows(part('U1', 'x', '1 +5V power_in VCC')) == []
    assert rows() == []


def test_order_of_the_parts_does_not_matter():
    parts = [part('F2', '1A', '1 +5V', '2 B'), part('F1', '1A', '1 +12V', '2 B'), part('J1', 'Screw_Terminal', '1 A', '2 B'), part('U1', 'x', '1 A power_in VCC'), LOAD]
    assert nets.find(parts) == nets.find(parts[::-1])


def strip_types(source, target):
    b = k.LoadBoard(str(source))
    for p in b.GetPads():
        p.SetPinType('')
        p.SetPinFunction('')
    k.SaveBoard(str(target), b)


def run(*args):
    return subprocess.run([sys.executable, '-W', 'ignore', ROOT/'src/important_nets.py', *args], capture_output=True, text=True)


def test_command(tmp_path):
    b = k.BOARD()
    for i, (ref, row) in enumerate({'J1': ('IN', 'GND'), 'F1': ('IN', '+5V'), 'U1': ('+5V', 'GND')}.items()):
        fp = k.FOOTPRINT(b)
        fp.SetReference(ref)
        b.Add(fp)
        for n, name in enumerate(row, 1):
            net = b.FindNet(name) or k.NETINFO_ITEM(b, name)
            b.Add(net)
            pad = k.PAD(fp)
            pad.SetNumber(str(n))
            pad.SetSize(k.VECTOR2I_MM(1, 1))
            pad.SetPosition(k.VECTOR2I_MM(5*i, 3*n))
            fp.Add(pad)
            pad.SetNet(net)
    file = tmp_path/'a b.kicad_pcb'
    k.SaveBoard(str(file), b)
    before = file.read_bytes()
    text = run(file)
    assert text.returncode == 0, text.stderr
    assert '1. probably\n   +5V: supply by its name, at the fuse F1\n   IN: at the fuse F1, behind F1 from +5V\n' in text.stdout
    assert 'No pin types' in text.stdout
    report = json.loads(run(file, '--json').stdout)
    assert report['pins'] is None and [g['nets'] for g in report['nets']] == [['+5V', 'IN']]
    assert file.read_bytes() == before
    assert 'does not exist' in run(tmp_path/'missing.kicad_pcb').stderr
    file.chmod(0)
    if not os.access(file, os.R_OK):
        assert (closed := run(file)).returncode and 'Traceback' not in closed.stderr
    broken = tmp_path/'broken.kicad_pcb'
    broken.write_text('(kicad_pcb (version 99990101) (generator "x") (unknown))')
    assert (bad := run(broken)).returncode and 'Traceback' not in bad.stderr


@needs_cli
def test_types_from_the_schematic(tmp_path, capfd):
    board, sheet = tmp_path/'divider.kicad_pcb', tmp_path/'divider.kicad_sch'
    strip_types(EXAMPLE, board)
    assert nets.scan(board)['pins'] is None and not capfd.readouterr().err
    board.with_suffix('.sch').write_text('EESchema Schematic File Version 4')
    assert nets.scan(board)['pins'] is None and 'KiCad 5' in capfd.readouterr().err
    shutil.copyfile(EXAMPLE.with_suffix('.kicad_sch'), sheet)
    before = {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in tmp_path.iterdir()}
    assert nets.scan(board)['pins'] == 'schematic'
    assert {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in tmp_path.iterdir()} == before


@needs_cli
def test_a_sheet_outside_the_project(tmp_path, capfd):
    folder = tmp_path/'project'
    folder.mkdir()
    strip_types(EXAMPLE, folder/'divider.kicad_pcb')
    shutil.copyfile(EXAMPLE.with_suffix('.kicad_sch'), tmp_path/'far.kicad_sch')
    (folder/'divider.kicad_sch').write_text('''(kicad_sch (version 20250114) (generator "eeschema") (uuid "11111111-1111-1111-1111-111111111111") (paper "A4") (lib_symbols)
        (sheet (at 50 50) (size 20 20) (uuid "22222222-2222-2222-2222-222222222222")
            (property "Sheetname" "far" (at 50 49 0)) (property "Sheetfile" "../far.kicad_sch" (at 50 71 0))))''')
    assert nets.scan(folder/'divider.kicad_pcb')['pins'] is None
    assert 'far.kicad_sch' in capfd.readouterr().err


@needs_cli
def test_damaged_schematic(tmp_path, capfd):
    board = tmp_path/'divider.kicad_pcb'
    strip_types(EXAMPLE, board)
    board.with_suffix('.kicad_sch').write_text('no schematic')
    assert nets.scan(board)['pins'] is None
    assert 'cannot be read' in capfd.readouterr().err


def test_types_need_the_same_net():
    parts = [part('U1', 'x', '1 A', '2 B', '3 Net{slash}C'), part('U2', 'x', '1 A', '2 B', '3 Net{slash}C')]
    pins = {('U1', '1'): ('A', 'power_in', 'VCC'), ('U1', '2'): ('other', 'power_in', 'VDD'), ('U1', '3'): ('Net/C', 'power_out', 'VO')}
    full = nets.complete(parts, pins)
    assert [p[2] for p in full[0]['pads']] == ['power_in', '', 'power_out'] and full[1] == parts[1]
    assert rows(*full) == [['A'], ['Net{slash}C']]
    known = nets.complete([part('U1', 'x', '1 A passive X')], pins)
    assert known[0]['pads'] == [('1', 'A', 'passive', 'X')]
