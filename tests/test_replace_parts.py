"""Which parts of a finished board may move, and which boards are refused."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

import movable
import replace_parts
import replace_words
from place import k

ROOT = Path(__file__).resolve().parents[1]


def part(board, ref, lib, name, x, y, value='', pads=2, size=(4, 2), about='', nets=True, angle=0, back=False, drill=0):
    """A footprint with a courtyard of `size` mm and its pads in a line."""
    fp = k.FOOTPRINT(board)
    fp.SetReference(ref)
    fp.SetValue(value)
    fp.SetFPID(k.LIB_ID(lib, name))
    fp.SetLibDescription(about)
    w, h = size
    box = k.PCB_SHAPE(fp, k.SHAPE_T_RECT)
    box.SetLayer(k.F_CrtYd)
    box.SetStart(k.VECTOR2I_MM(-w/2, -h/2))
    box.SetEnd(k.VECTOR2I_MM(w/2, h/2))
    fp.Add(box)
    for i in range(pads):
        p = k.PAD(fp)
        p.SetNumber(str(i+1))
        p.SetSize(k.VECTOR2I_MM(.6, .6))
        if drill:
            p.SetAttribute(k.PAD_ATTRIB_PTH)
            p.SetDrillSize(k.VECTOR2I_MM(drill, drill))
            p.SetLayerSet(k.PAD.PTHMask())
        else:
            p.SetAttribute(k.PAD_ATTRIB_SMD)
            p.SetLayerSet(k.PAD.SMDMask())
        p.SetPosition(k.VECTOR2I_MM((i+.5)*w/pads-w/2, 0))
        if nets:
            name_ = f'N{i%4}'
            net = board.FindNet(name_)
            if not net:
                net = k.NETINFO_ITEM(board, name_)
                board.Add(net)
            p.SetNet(net)
        fp.Add(p)
    board.Add(fp)
    fp.BuildCourtyardCaches()
    fp.SetOrientationDegrees(angle)
    fp.SetPosition(k.VECTOR2I_MM(x, y))
    if back:
        fp.Flip(fp.GetPosition(), k.FLIP_DIRECTION_LEFT_RIGHT)
    return fp


def sheet(layers=2, size=(100, 80)):
    board = k.BOARD()
    board.SetCopperLayerCount(layers)
    edge = k.PCB_SHAPE(board, k.SHAPE_T_RECT)
    edge.SetLayer(k.Edge_Cuts)
    edge.SetStart(k.VECTOR2I_MM(0, 0))
    edge.SetEnd(k.VECTOR2I_MM(*size))
    board.Add(edge)
    return board


def listed(tmp_path, board, **answers):
    path = tmp_path/'b.kicad_pcb'
    k.SaveBoard(str(path), board)
    return {row['name']: row for row in replace_parts.listing(path, **answers)[1]}


def zone(board, net, x, y, w, h, layer=k.F_Cu):
    z = k.ZONE(board)
    z.SetLayer(layer)
    points = k.VECTOR_VECTOR2I([k.VECTOR2I_MM(*p) for p in ((x, y), (x+w, y), (x+w, y+h), (x, y+h))])
    z.AddPolygon(points)
    if net:
        z.SetNet(board.FindNet(net))
    board.Add(z)
    return z


@pytest.mark.parametrize('ref,lib,name,value,pads', [
    ('R1', 'Resistor_SMD', 'R_0603_1608Metric', '10k', 2), ('C1', 'Capacitor_THT', 'C_Disc_D5.0mm_W2.5mm_P5.00mm', '100n', 2),
    ('U1', 'Package_DIP', 'DIP-14_W7.62mm', '74HC04', 14), ('U2', 'Package_DIP', 'DIP-28_W15.24mm_Socket', '27C256', 28),
    ('X1', 'Crystal', 'Crystal_HC49-4H_Vertical', '8 MHz', 2), ('JP1', 'Resistor_SMD', 'R_0805_2012Metric', '0', 2),
    ('R2', 'mylib', 'H-Rx', '150', 2), ('D1', '', 'D_DO-35', '1N4148', 2), ('U3', 'digikey', 'SOIC-8_W3.9mm', 'LM358', 8),
    ('RN1', 'mylib', 'R_Array_4x0603', '10k', 8), ('U4', 'Package_DIP', 'DIP-14_W7.62mm', 'IR2110', 14),
    ('D2', 'Diode_SMD', 'D_SMA', 'SMAJ10CA', 2), ('U5', 'Package_SO', 'SOIC-16_3.9x9.9mm_P1.27mm', '74HC4051', 16),
    ('U6', 'Package_DIP', 'DIP-14_W7.62mm', 'IR2110', 14), ('U7', 'Package_SO', 'SOIC-8', 'ICM7555', 8), ('D3', 'Diode_SMD', 'D_SMA', 'RELAY1', 2),
    ('D4', 'Diode_SMD', 'D_SOD-123', '12V', 2), ('R3', 'Resistor_THT', 'R_Axial_DIN0207', 'RLED', 2), ('L1', 'Inductor_SMD', 'L_Coilcraft_LPS4018', 'LPS4018', 2),
    ('X2', 'Oscillator', 'Oscillator_DIP-14', '8 MHz', 4), ('Y1', 'footprints', 'Crystal_SMD_FA238', '12M', 4), ('X3', 'mine', 'XTAL_ASFL1', '12 MHz', 4),
    ('U8', 'mine', 'ESOP-8_L4.9', 'IP2312', 9), ('U9', 'mine', 'DBV5', 'SN74AHC1G32', 5), ('T1', 'Package_TO_SOT_SMD', 'SOT-23', 'BC847', 3),
    ('D5', 'Diode_SMD', 'D_SOD-323', 'BAT54', 2), ('RN2', 'Resistor_THT', 'R_Array_SIP9', '10kx8', 9), ('U10', 'Package_TO_SOT_SMD', 'SOT-23-5', 'LM7301', 5),
    ('PS1', 'Package_TO_SOT_SMD', 'SOT-23-5', 'RT9013-33GB', 5), ('U11', 'mine', 'SOT23-6L', 'USBLC6-2SC6', 6), ('U12', 'Package_TO_SOT_SMD', 'SOT-23', 'STP16CPC26', 24)])
def test_ordinary_parts_move(ref, lib, name, value, pads):
    moves, reason = movable.kind(lib, name, value, '', ref, pads, 20)
    assert moves, reason


@pytest.mark.parametrize('ref,lib,name,value,about,pads', [
    ('J1', 'Connector_JST', 'JST_XH_B2B', 'Power', '', 2), ('U1', 'Package_DIP', 'DIP-40_W15.24mm', 'PC817', '', 4),
    ('K1', 'switches', 'Hotswap_MX_1.00u', 'A', '', 2), ('REF1', 'keys', 'MXOnly-1U', '', '', 4),
    ('FADER1', 'Igor', 'RS6011_P', 'RS6011SP6003', '', 8), ('N1', 'Custom', 'IN12', '~', '', 13),
    ('U2', 'parts', 'OLED_SPI', '', '', 10), ('U3', 'parts', 'SSD1306', 'OLED 0.96', '', 4),
    ('U4', 'mine', 'uSD_slot', '', '', 9), ('RESET1', 'PCM_x', 'PBS-105', 'SW_SPST', '', 2),
    ('U5', 'x', 'F12', '', 'Piezo speaker, 12 mm', 2), ('U6', 'x', 'ITR1201', '', '', 4), ('U7', 'Package_TO_SOT_THT', 'TO-92_Inline', 'DS18B20', '', 3),
    ('D1', 'LED_THT', 'LED_D3.0mm', 'red', '', 2), ('D2', 'SAO', 'SunLED_3.2x2.8mm_PLCC2', 'GRN', '', 2), ('D3', 'Resistor_SMD', 'R_1210', 'LED', '', 2),
    ('D4', 'Capacitor_SMD', 'C_0603_1608Metric', 'Activity', '', 2), ('SW1', 'Package_DIP', 'DIP-8_W7.62mm', 'x', '', 8), ('SW2', 'Resistor_SMD', 'R_1206', 'RESET', '', 2),
    ('U8', 'RF_Module', 'ESP32-WROOM-32', '', '', 38), ('AE1', 'x', 'Antenna_2G4', '', '', 2), ('K2', 'Relay_THT', 'Relay_SPDT_Omron', '', '', 5),
    ('F1', 'Fuse', 'Fuseholder_Cylinder-5x20mm', '1A', '', 2), ('U9', 'x', 'Arduino_Nano', '', '', 30), ('RV1', 'x', 'TC33X', '50k', '', 3),
    ('U10', 'Converter_DCDC', 'Converter_DCDC_TRACO', 'TSR 1-2450', '', 3), ('U11', 'x', 'thing', '', '', 9),
    # Found by people who read the lists of 60 unknown boards.
    ('T1', 'Package_SO', 'SOIC-16W-12_7.5x10.3mm', '13F-39MNL', '', 12), ('NE1', 'Capacitors_ThroughHole', 'C_Disc_D9.0mm', 'Lamp_Neon', '', 2),
    ('U12', 'Package_DIP', 'DIP-8_W8.89mm', 'SSCDRNN015PASA5', '', 8), ('D5', 'Diode_THT', 'D_A-405_P2.54mm_Vertical_AnodeUp', 'RELAY1', '', 2),
    ('D6', 'Diode_THT', 'D_A-405_P2.54mm_Vertical_AnodeUp', '12V', '', 2), ('U13', 'Package_DIP', 'DIP-24_W15.24mm', 'UM245R', '', 24),
    ('U14', 'Package_SO', 'MSOP-8_3x3mm', 'MCP9808_MSOP', '', 8), ('U15', 'Package_SO', 'SOP-4_3.8x4.1mm', 'CPC1017N', '', 4),
    ('U16', 'Package_SO', 'SOIC-8', 'AS5600', '', 8), ('TEMP1', 'Package_TO_SOT_THT', 'TO-92_Inline', 'LMT85', '', 3),
    ('U17', 'Package_LGA', 'Bosch_LGA-8', 'SPL06-007', '', 8), ('U18', 'Package_DIP', 'DIP-4_W7.62mm', 'SFH617A-1', '', 4),
    ('OP1', 'Package_DIP', 'DIP-4_W7.62mm', 'x', '', 4), ('U19', 'SquantorOpto', 'OP_SOIC_4', 'x', '', 4), ('U20', 'Package_DIP', 'DIP-30_W15.24mm', 'Arduino Nano', '', 30),
    ('U21', 'Package_DIP', 'DIP-16_W7.62mm', 'DIP Switch 8', '', 16), ('U22', 'Package_DIP', 'DIP-10_W7.62mm', 'HDSP-5501', '', 10),
    ('U23', 'Package_DIP', 'DIP-14_W7.62mm', 'Reed Relay', '', 14), ('U24', 'Package_TO_SOT_THT', 'TO-92_Inline', 'IR receiver', '', 3),
    ('X1', 'C_Connectors', 'PinHeader_1x02', '', '', 2), ('U25', 'C_lib', 'USB_C_Receptacle', '', '', 16), ('U26', 'R_Custom', 'Battery_18650', '', '', 2),
    ('D7', 'C_lib', 'LED_0603', '', '', 2), ('D8', 'Diode_LED', 'LED_5mm', '', '', 2), ('LED_PWR1', 'Resistor_SMD', 'R_0603', 'x', '', 2),
    ('SW_RESET1', 'Resistor_SMD', 'R_1206', 'x', '', 2), ('J_PWR1', 'Package_DIP', 'DIP-8', 'x', '', 8), ('J1', 'Resistor_SMD', 'R_2512', '5V in', '', 2),
    ('BZ1', 'Capacitor_THT', 'CP_Radial_D10.0mm', 'x', '', 2), ('U27', 'Kingbright', 'SC39-11SRWA', '', '', 10), ('IC1', 'mine', 'ZIF_DIP40', '', '', 40),
    ('U28', 'mine', 'Adapter_to_8pin', '', '', 8), ('U29', 'easyeda', 'C2988369', 'TS-1187A', '', 2), ('D9', 'parts', 'RedLed_0603', '', '', 2),
    ('D10', 'Diode_SMD', 'D_0805', 'PWRLED', '', 2), ('D11', 'Diode_SMD', 'D_0805', 'Red', '', 2), ('D12', 'Diode_SMD', 'D_0805', 'Светодиод', '', 2),
    ('U30', 'Package_SO', 'SOIC-8_3.9x4.9mm', 'Π122M30', '', 8), ('U31', 'Package_SO', 'SOP-4_3.8x4.1mm', 'VOM1271T', '', 4), ('U32', 'Package_SO', 'MFSOP6-5_4.4x3.6mm', '~', '', 5),
    ('U33', 'Package_SO', 'SOIC-16W', 'ISO6721BD', '', 16), ('U34', 'Package_SO', 'SOIC-16W', 'ADM2587E', '', 16), ('U35', 'Package_SO', 'SOIC-8_3.9x4.9mm', 'MT6701-CT', '', 8),
    ('DCDC1', 'Package_DIP', 'DIP-14_W7.62mm_Socket', 'A2415D-1WR3', '', 14), ('U36', 'mylib', 'DIP-30_W15.24mm', 'NodeMCU', '', 30), ('U37', 'mylib', 'DIP-30_W22.86mm', 'x', '', 30),
    ('R9', 'mylib', 'R_0805', 'Thermistor 10k', '', 2), ('U38', 'Package_DIP', 'DIP-18_W15.24mm', 'BluePill', '', 40), ('U39', 'Package_DIP', 'DIP-14_W7.62mm', 'TIL311', '', 14),
    ('VD1', 'Diode_SMD', 'D_0805', 'Green', '', 2), ('D13', 'Diode_SMD', 'D_0805', 'PWR_ON', '', 2), ('R10', 'Resistor_SMD', 'R_0603', 'PT1000', '', 2)])
def test_what_people_touch_or_nobody_knows_stays(ref, lib, name, value, about, pads):
    moves, reason = movable.kind(lib, name, value, about, ref, pads, 60)
    assert not moves and reason


def test_the_symbol_tells_what_a_chip_is():
    for said, reason in (('Dual channel digital isolator', 'isolation'), ('Hall effect switch', 'sensor'), ('3-axis accelerometer', 'sensor'), ('Triac output optocoupler', 'isolation')):
        moves, found = movable.kind('Package_SO', 'SOIC-8', 'XX1234', '', 'U1', 8, 30, said)
        assert not moves and reason in found
    assert movable.kind('Package_SO', 'SOIC-8', 'XX1234', '', 'U1', 8, 30, 'Dual operational amplifier')[0]


def test_certain_reasons_cannot_be_overruled(tmp_path):
    board = sheet()
    part(board, 'R1', 'Resistor_SMD', 'R_0603', 20, 20).SetLocked(True)
    part(board, 'R2', 'Resistor_SMD', 'R_0603', 20, 30, angle=45)
    part(board, 'H1', 'MountingHole', 'MountingHole_3mm', 20, 40, nets=False)
    part(board, 'R3', 'Resistor_SMD', 'R_0603', 20, 50)
    rows = listed(tmp_path, board)
    assert {name: row['reason'] for name, row in rows.items() if row['certain']} == {
        'R1': 'locked in KiCad', 'R2': 'turned by 45 degrees', 'H1': 'no circuit'}
    assert rows['R3']['moves']
    for name in ('R1', 'R2', 'H1'):
        with pytest.raises(ValueError, match=f'Cannot be released: {name}') as caught:
            listed(tmp_path, board, move=[name])
        code = dict(R1=dict(code='locked'), R2=dict(code='angle', degrees=45), H1=dict(code='no_circuit'))[name]
        assert replace_words.why(caught.value)['rows'] == [dict(name=name, why=code)]


def test_answers_of_the_user(tmp_path):
    board = sheet()
    part(board, 'J1', 'Connector_JST', 'JST_XH', 20, 20)
    part(board, 'R1', 'Resistor_SMD', 'R_0603', 40, 20)
    rows = listed(tmp_path, board, fixed=['R1'], move=['J1'])
    assert rows['J1']['moves'] and rows['R1']['reason'] == 'held by the user' and not rows['R1']['moves']
    with pytest.raises(ValueError, match='No such part: R9'):
        listed(tmp_path, board, fixed=['R9'])
    with pytest.raises(ValueError, match='Both held and released: R1'):
        listed(tmp_path, board, fixed=['R1'], move=['R1'])


def test_place_and_neighbours_hold_a_part(tmp_path):
    board = sheet()
    part(board, 'R1', 'Resistor_SMD', 'R_0603', 1, 20)                                  # over the edge
    part(board, 'J1', 'Connector_JST', 'JST', 40, 20, size=(20, 10), pads=4, drill=1)
    part(board, 'R2', 'Resistor_SMD', 'R_0603', 40, 20)                                 # below the connector
    part(board, 'R3', 'Resistor_SMD', 'R_0603', 40, 24, back=True)                      # below its drilled pins, on the other side
    part(board, 'R4', 'Resistor_SMD', 'R_0603', 51.5, 20)                               # only touches it
    part(board, 'Q1', 'Package_TO_SOT_THT', 'TO-220-3_Vertical', 70, 4, pads=3, drill=1)
    part(board, 'Q2', 'Package_TO_SOT_THT', 'TO-220-3_Vertical', 70, 40, pads=3, drill=1)
    part(board, 'R5', 'Resistor_SMD', 'R_0603', 20, 60)
    part(board, 'R6', 'Resistor_SMD', 'R_0603', 60, 60)
    zone(board, 'N0', 16, 56, 6, 8)                                                     # a pad of copper for R5
    zone(board, 'N3', 56, 56, 8, 8)                                                     # another net below R6
    rows = listed(tmp_path, board)
    assert {name: row['reason'] for name, row in rows.items() if not row['moves']} == {
        'R1': 'reaches over the board edge', 'J1': rows['J1']['reason'], 'R2': 'shares its place with J1', 'R3': 'shares its place with J1',
        'Q1': 'power package at the board edge', 'R5': 'stands on its own copper area'}
    assert {name for name, row in rows.items() if row['moves']} == {'R4', 'Q2', 'R6'}
    assert listed(tmp_path, board, move=['R2'])['R2']['moves']


def test_a_poured_board_and_teardrops_are_no_islands(tmp_path):
    board = sheet()
    part(board, 'R1', 'Resistor_SMD', 'R_0603', 20, 20)
    zone(board, 'N0', 1, 1, 98, 78)
    zone(board, 'N0', 16, 16, 8, 8, k.B_Cu)
    zone(board, 'N1', 18, 18, 4, 4)
    path = tmp_path/'b.kicad_pcb'
    k.SaveBoard(str(path), board)
    assert replace_parts.listing(path)[1][0]['reason'] == 'stands on its own copper area'
    # Python cannot make a teardrop, the file can.
    head, *zones = path.read_text().split('(zone')
    zones = [z.replace('(connect_pads', '(attr (teardrop (type padvia)))(connect_pads', 1) if '"N1"' in z else z for z in zones]
    path.write_text('(zone'.join([head, *zones]))
    assert replace_parts.listing(path)[1][0]['moves']


def test_a_group_with_a_held_part_stays(tmp_path):
    board = sheet()
    group = k.PCB_GROUP(board)
    board.Add(group)
    for item in (part(board, 'J1', 'Connector_JST', 'JST', 20, 20), part(board, 'R1', 'Resistor_SMD', 'R_0603', 40, 20)):
        group.AddItem(item)
    part(board, 'R2', 'Resistor_SMD', 'R_0603', 60, 20)
    rows = listed(tmp_path, board)
    assert rows['R1']['reason'] == 'grouped with J1' and rows['R2']['moves']


def test_repeated_references_have_their_own_names(tmp_path):
    board = sheet()
    part(board, 'R1', 'Resistor_SMD', 'R_0603', 20, 20)
    part(board, 'R1', 'Resistor_SMD', 'R_0603', 40, 20)
    rows = listed(tmp_path, board, fixed=['R1#2'])
    assert rows['R1#1']['moves'] and not rows['R1#2']['moves']
    assert not any(row['moves'] for row in listed(tmp_path, board, fixed=['R1']).values())


def test_groups_and_shared_places_hold_in_a_chain(tmp_path):
    board = sheet()
    outer, inner, other = k.PCB_GROUP(board), k.PCB_GROUP(board), k.PCB_GROUP(board)
    for group in (outer, inner, other):
        board.Add(group)
    outer.AddItem(part(board, 'J1', 'Connector_JST', 'JST', 20, 20))
    inner.AddItem(part(board, 'R1', 'Resistor_SMD', 'R_0603', 40, 20))                  # in a group inside the group of J1
    outer.AddItem(inner)
    other.AddItem(part(board, 'R2', 'Resistor_SMD', 'R_0603', 40.5, 20))                # lies on R1
    other.AddItem(part(board, 'R3', 'Resistor_SMD', 'R_0603', 60, 20))                  # grouped with R2
    part(board, 'R4', 'Resistor_SMD', 'R_0603', 60, 40)
    part(board, 'R5', 'Resistor_SMD', 'R_0603', 70, 40)
    (tmp_path/'profile.json').write_text(json.dumps(dict(groups=[['R4', 'J1']], fixed=['R5'], access=dict(ports=None))))
    rows = listed(tmp_path, board)
    assert {name: row['reason'] for name, row in rows.items() if not row['moves'] and name != 'J1'} == {
        'R1': 'grouped with J1', 'R2': 'shares its place with R1', 'R3': 'grouped with R2', 'R4': 'grouped with J1', 'R5': 'fixed in the project profile'}


def test_a_copper_drawing_holds_its_part(tmp_path):
    board = sheet()
    part(board, 'R1', 'Resistor_SMD', 'R_0603', 20, 20)
    part(board, 'R2', 'Resistor_SMD', 'R_0603', 40, 20)
    shape = k.PCB_SHAPE(board, k.SHAPE_T_RECT)
    shape.SetLayer(k.F_Cu)
    shape.SetStart(k.VECTOR2I_MM(17, 18))
    shape.SetEnd(k.VECTOR2I_MM(20, 22))
    shape.SetFilled(True)
    shape.SetNet(board.FindNet('N0'))
    board.Add(shape)
    rows = listed(tmp_path, board)
    assert rows['R1']['reason'] == 'stands on its own copper area' and rows['R2']['moves']


def refusal(tmp_path, board, **files):
    for name, data in files.items():
        (tmp_path/f'{name}.json').write_text(json.dumps(data))
    with pytest.raises(ValueError) as error:
        listed(tmp_path, board)
    assert replace_words.why(error.value)['code'] != 'other'                              # the window can translate it
    return str(error.value)


def test_refusals_name_the_reason(tmp_path):
    def simple(**kw):
        board = sheet(**kw)
        part(board, 'R1', 'Resistor_SMD', 'R_0603', 20, 20)
        return board
    assert '4 copper layers' in refusal(tmp_path, simple(layers=4))
    board = simple()
    part(board, 'R2', 'Resistor_SMD', 'R_0603', 140, 20)
    assert '1 parts lie beside the board: R2' in refusal(tmp_path, board)
    board = simple()
    track = k.PCB_TRACK(board)
    track.SetStart(k.VECTOR2I_MM(5, 5))
    track.SetEnd(k.VECTOR2I_MM(9, 5))
    track.SetLayer(k.F_Cu)
    track.SetLocked(True)
    board.Add(track)
    assert 'locked tracks' in refusal(tmp_path, board)
    board = simple()
    area = zone(board, '', 50, 50, 5, 5)
    area.SetIsRuleArea(True)
    area.SetDoNotAllowTracks(True)
    assert 'forbid tracks' in refusal(tmp_path, board)
    board = k.BOARD()
    board.SetCopperLayerCount(2)
    part(board, 'R1', 'Resistor_SMD', 'R_0603', 20, 20)
    assert 'outline' in refusal(tmp_path, board)
    assert 'binds contacts' in refusal(tmp_path, simple(), grid2={'offsets': {'R1.1': [.1, 0]}})
    (tmp_path/'grid2.json').unlink()
    assert 'profile binds contacts' in refusal(tmp_path, simple(), profile={'escape': {'contact_refs': ['R1']}})
    assert 'profile.json: wrong form of access' in refusal(tmp_path, simple(), profile={'access': []})
    assert 'profile.json: wrong form of access.ports' in refusal(tmp_path, simple(), profile={'access': {'ports': 5}})
    for wrong in (dict(fixed=['R99']), dict(groups=[['R1', 'R99']])):
        assert 'profile.json: no such part: R99' in refusal(tmp_path, simple(), profile=wrong)
    assert 'the answer for A cannot be used' in refusal(tmp_path, simple(), profile={'important_nets': {'nets': {'A': 3}}})
    assert 'profile.json: expected' in refusal(tmp_path, simple(), profile=[])
    (tmp_path/'profile.json').write_text('{bad')
    assert 'profile.json cannot be read' in refusal(tmp_path, simple())
    (tmp_path/'profile.json').unlink()
    board = simple()                                                                     # an antenna module brings its own forbidden area
    fp = part(board, 'U1', 'RF_Module', 'ESP32', 60, 40)
    area = k.ZONE(fp)
    area.SetLayer(k.F_Cu)
    area.AddPolygon(k.VECTOR_VECTOR2I([k.VECTOR2I_MM(*at) for at in ((58, 38), (62, 38), (62, 42))]))
    area.SetIsRuleArea(True)
    area.SetDoNotAllowVias(True)
    fp.Add(area)
    assert 'forbid tracks' in refusal(tmp_path, board)


def test_files_that_kicad_cannot_open(tmp_path):
    with pytest.raises(ValueError, match='No such file'):
        replace_parts.listing(tmp_path/'none.kicad_pcb')
    for number, text in enumerate(('', 'garbage')):
        path = tmp_path/f'{number}.kicad_pcb'
        path.write_text(text)
        with pytest.raises(ValueError, match='KiCad cannot open'):
            replace_parts.listing(path)


def test_the_command_only_reads(tmp_path):
    board = sheet()
    part(board, 'J1', 'Connector_JST', 'JST', 20, 20)
    part(board, 'R1', 'Resistor_SMD', 'R_0603', 40, 20)
    path = tmp_path/'b.kicad_pcb'
    k.SaveBoard(str(path), board)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}

    def run(*args):
        return subprocess.run([sys.executable, '-B', ROOT/'src/replace_parts.py', path, '--list', *args], capture_output=True, text=True)
    done = run()
    assert done.returncode == 0, done.stderr
    assert '1 parts stay, 1 may move.' in done.stdout and done.stdout.startswith('stays  J1')
    rows = json.loads(run('--json').stdout.splitlines()[-1])
    assert [(row['name'], row['moves'], row['certain']) for row in rows] == [('J1', False, False), ('R1', True, False)]
    assert rows[1]['why'] == dict(code='library', library='Resistor_SMD') and rows[0]['why']['code'] in replace_words.TEXT
    nothing = run('--fixed', 'R1')
    assert nothing.returncode == 1 and 'No part may move' in nothing.stderr
    wrong = run('--move', 'R7')
    assert wrong.returncode == 1 and 'No such part: R7' in wrong.stderr and 'Traceback' not in wrong.stderr
    assert before == {p.name: p.read_bytes() for p in tmp_path.iterdir()}
