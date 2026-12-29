"""Which nets of a board probably carry much current, and why. Works on a board without tracks.

    python3 src/important_nets.py BOARD.kicad_pcb [--json]

Names of nets, types and names of pins, and the parts that the current of a supply runs through tell where the current is.
They do not tell how much it is, so this is a list of questions for the user and sets no width.
Pin types come from the board. A board without them takes them from the schematic of the same name beside it.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

from decouple import ground, supply
from track_current import fuse_rating

STEPS = 2       # parts in a row that the current of a supply is followed through. The third one adds as much noise as nets
HIGH, MEDIUM = 'high', 'medium'
# Reasons, the most telling first. On 487 finished boards the authors drew so many of these nets 1.5 times wider than usual or more:
# supply 51 %, pin 48 %, fuse 65 %, path 33 %, coil 54 %, contact 52 %, clamp 36 %, battery 21 %, named 58 %.
REASONS = {
    'supply': (HIGH, 'supply by its name'), 'pin': (HIGH, 'supply pin {part}'), 'fuse': (HIGH, 'at the fuse {part}'),
    'path': (MEDIUM, 'behind {part} from {net}'), 'coil': (MEDIUM, 'at the coil {part}'), 'contact': (MEDIUM, 'switched by the relay {part}'),
    'clamp': (MEDIUM, 'at the terminal {part}'), 'battery': (MEDIUM, 'at the battery {part}'), 'named': (MEDIUM, 'named like a load or a supply')}
CARRY = {'fuse', 'coil', 'bead', 'shunt', 'diode', 'jumper', 'transistor', 'relay'}   # not a switch: it mostly gives a signal

VOLTS = re.compile(r'[+-]?(?:PP?)?\d+(?:[.,]\d+)?V(?:DC)?\d*(?:[._]?(?:A|D|IO|IN|OUT|SYS|USB|REG|EXT|BAT|RAW|MCU|AUX|STBY))?|[+-]?(?:PP?)?\d+V\d+\w?|(?:USB|SYS|EXT|BAT|IN|OUT)[._]?\d+V\d*')
BEHIND = r'(?:[._]?(?:\d{1,2}[A-D]?|\d+V\d*|A|B|D|F|IO|IN|OUT|SYS|USB|REG|EXT|BAT|RAW|MCU|AUX|STBY|RTC|CORE|ANA|DIG|RF|PLL|SW|BUS|MOT|LED|PROT|FUSED|ISO))?'
RAIL = re.compile(r'\+?(?:V(?:BATT?|BUS|IN|OUT|SYS|MOT(?:OR)?|AA|PWR|RAW|DC|LED|BOOST)|V_(?:IN|OUT)|PVIN|(?:PWR|USB|RAW|EXT)[._]?V(?:CC|DD|IN|BUS))' + BEHIND
                  + r'|\+?[ADP]?V(?:CC|DD|EE|PP)(?![._]?(?:EN|FB|SE?NS|DET|MON|MEAS|ADC|REF|OK|PG|DIV|BIAS|SEL))(?:[._]?\w{1,6})?'
                  + r'|V[SM]\d?|V-|DC_?IN|\+\d[\w.,]*|\+(?:BATT?|PWR|HV|VS|VM|VBUS|VIN|V)(?:_?\w{1,4})?|HV')
# "12V_FAN" is a supply, but "SCK_3V" a signal of that level.
NAMED = re.compile(r'^[+-]?\d+(?:[.,]\d+)?V\d*(?=$|[_.\-+ ])|(?:^|[_.\- +])(?:V(?:IN|OUT|CC|DD|BAT|BUS|MOT|SYS|USB)|PWR|POWER|BATT?|MOTOR|COIL|HEATER|FAN|LOAD|SOLENOID|PUMP)(?=$|[_.\-+ \d])')
GROUND = re.compile(r'(?:^|[_.\- /])(?:[A-Z]{0,4}GND[A-Z]{0,4}\d*|VSS[A-Z]?|EARTH|GROUND|CHASSIS)(?:$|[_.\- ])|(?:^|[_\- /])0V(?:$|[_.\- ])|^PE$')
# Words that make a signal of a supply: "VCC_EN" is not VCC. The other list tells a signal that names its load, "FAN1_PWM".
NOTED = re.compile(r'(?:^|_)(?:EN|ENABLE|PG|PGOOD|GOOD|SENSE?|SNS|DET|DETECT|MON|MEAS|ADC|FB|REF|CTRL|CTL|ON|OFF|LED|INT|FLT|FAULT|STAT|OK|DIV|BIAS)\d*(?:_?N|_?B|#)?$')
SIGNAL = re.compile(r'(?:^|[_.\- ])(?:PWM|TACHO?|GATE|G|OD|DIR|STEP|SDA|SCL|SCK|TX|RX|ALERT|IN\d|KEY|BTN|BUTTON|SW\d)\d*(?=$|[_.\- ])')
LEVEL = re.compile(r'REF|CAP|SENS|SNS|MID|COMP')  # power pins with these names set a voltage and feed nothing
CHANNEL = re.compile(r'(?:D(?:RAIN)?|S(?:OURCE)?|C(?:OLLECTOR)?|E(?:MITTER)?)(\d*)')   # of a transistor. T may be a transformer as well

LAMP = re.compile(r'LED|WS28|SK68|APA10|(?<![A-Z])(?:RED|GREEN|BLUE|WHITE|YELLOW)(?![A-Z])')
CLAMPING = re.compile(r'TVS|ZENER|BZX|BZV|BZT|SMAJ|SMBJ|P6KE|ESD|PRTR|USBLC|1N47|1N52|MM[13]Z')
TERMINAL = re.compile(r'TERMINAL.?BLOCK|SCREW(?!UP|FRONT)|BORNIER|KF301|MKDS|BARREL|DC.?JACK|PHOENIX|MSTB|XT[369]0|FASTON|POWERPOLE|KLEMME|КЛЕММ')
SWITCHING = re.compile(r'RELAY|FINDER|SANYOU|SONGLE|HONGFA|SCHRACK|(?<![A-Z0-9])(?:SRD|JQC|HF\d|G[2-6][A-Z]{1,3}\d?-)')
HOLDER = re.compile(r'HEADER|PIN.?ARRAY|SOCKET|CONN|JST|TERMINAL|PHOENIX|(?<![A-Z0-9])R_|(?<![A-Z0-9])SW_')
KINDS = {'F': 'fuse', 'FU': 'fuse', 'FUSE': 'fuse', 'PTC': 'fuse', 'K': 'relay', 'RL': 'relay', 'RLY': 'relay', 'REL': 'relay', 'RELAY': 'relay',
         'L': 'coil', 'IND': 'coil', 'FB': 'bead', 'Q': 'transistor', 'T': 'transistor', 'VT': 'transistor', 'TR': 'transistor', 'MOSFET': 'transistor',
         'D': 'diode', 'CR': 'diode', 'VD': 'diode', 'BT': 'battery', 'BAT': 'battery', 'BATT': 'battery', 'BATTERY': 'battery', 'JP': 'jumper', 'R': 'resistor',
         'U': 'chip', 'IC': 'chip', 'VR': 'chip'}


def leaf(net):
    """The name without its sheets. A slash inside the name itself is "{slash}"."""
    return (net.split('/')[-1] or net).replace('{slash}', '/').upper()


def is_ground(net):
    return ground(net) or bool(GROUND.search(leaf(net)))


def is_supply(net):
    name = leaf(net)
    return not is_ground(net) and not NOTED.search(name) and (supply(name) or bool(VOLTS.fullmatch(name) or RAIL.fullmatch(name)))


def ohms(value):
    """The resistance that a value names, None when it is no plain number."""
    end = r'(?=$|[\s/_\-,;(])'
    if m := re.match(r'\s*(\d*)[Rr](\d{1,4})'+end, value):
        return float(f'{m[1] or 0}.{m[2]}')
    if m := re.match(r'\s*(\d+(?:[.,]\d+)?|[.,]\d+)\s*(m(?:[ΩΩRr]|[Oo][Hh][Mm][Ss]?)|[ΩΩRr]|[Oo][Hh][Mm][Ss]?|m|)'+end, value):
        number = float(m[1].replace(',', '.'))
        if not m[2] and re.match(r'\s+[kKMGкКМ]|-\d', value[m.end():]):
            return None   # "0.1 k" and the range "0-100k"
        # "50m" is a shunt, but "1m" may as well be a megohm.
        return None if m[2] == 'm' and number < 10 else number/(1000 if m[2].startswith('m') else 1)
    return None


def kind(ref, value, footprint, pads=()):
    prefix, text = re.split(r'[^A-Z]', ref.upper())[0], f'{value} {footprint}'.upper()
    found = '' if ref.startswith('U$') else KINDS.get(prefix, '')   # EAGLE calls any part without a prefix U$1
    if re.search(r'(?<!DE)FUSE', text) and found != 'chip':
        return 'fuse'
    if found in ('', 'relay') and not HOLDER.search(footprint.upper()):
        # K is a connector on many boards.
        if SWITCHING.search(footprint.upper()) or found == 'relay' and (SWITCHING.search(text) or any(coil_pin(p) for p in pads)):
            return 'relay'
    if found == 'relay':
        found = ''
    if TERMINAL.search(text) and found in ('', 'jumper'):
        return 'clamp'
    if found == 'diode' and (LAMP.search(text) or CLAMPING.search(text) or any(p[2].startswith('power') for p in pads)):
        return ''
    if found == 'coil' and re.search('FERRITE|BEAD', text):
        return 'bead'
    if found == 'resistor':
        size = None if value == ref else ohms(value)
        return 'shunt' if size is not None and size <= .1 else ''
    return found


def coil(pads, across):
    """The pads of the coil of a relay, [] when nothing tells which they are.

    across: pairs of nets with a diode between them. The one at the coil shows it where the pins have only numbers.
    """
    if named := [p for p in pads if coil_pin(p)]:
        return named
    pairs = [pair for pair in across if pair <= {p[1] for p in pads}]
    # A second diode belongs to the load. A net of the coil may be at a contact as well, so take one pad of each.
    return [next(p for p in pads if p[1] == net) for net in sorted(pairs[0])] if len(pairs) == 1 else []


def poles(pads):
    """The contacts of a relay, one list of pads for each pole. `pads` are without the coil."""
    # The pins of a pole are 11, 12 and 14, of the next one 21, 22 and 24.
    if all(re.fullmatch(r'[1-9]\d[A-Z]?', p[0].upper()) for p in pads):
        rows = defaultdict(list)
        for p in pads:
            rows[p[0][0]].append(p)
        return list(rows.values())
    return [pads] if len({p[1] for p in pads}) <= 3 else [[p] for p in pads]


def carrying(kind, pads):
    """The nets that the part puts in series, one set for each way. `pads`: [(number, net, type, function)] without ground."""
    if kind not in CARRY:
        return []
    if kind == 'transistor':
        ways = defaultdict(set)
        for p in pads:
            if m := CHANNEL.fullmatch(p[3]):
                ways[m[1]].add(p[1])
        return [nets for nets in ways.values() if len(nets) == 2]
    nets = {p[1] for p in pads}
    # An array of diodes or a choke with more nets joins signals.
    return [nets] if 1 < len(nets) <= (2 if kind in ('fuse', 'coil', 'bead', 'shunt') else 3) else []


def coil_pin(pad):
    return bool(re.fullmatch(r'A[12]|\+|-|COIL.*', pad[0].upper()) or re.search(r'COIL|^A[12]$', pad[3].upper()))


def order_text(name):
    return [(x.isdecimal(), int(x) if x.isdecimal() else 0, x) for x in re.split(r'(\d+)', name)]


def find(parts):
    """[dict(nets, confidence, reasons={net: [dict(code, part, net)]}, fuses=[dict(part, amps)])], the most certain first.

    Nets of one row share a current. `fuses` are those in the row whose rating is known. A supply before a fuse may feed others as well,
    so the rating is a hint and no limit for the whole row.

    parts: [dict(ref, value, footprint, pads=[(number, net, type, function)])].
    """
    parts = sorted((dict(p, kind=kind(p['ref'], p['value'], p['footprint'], p['pads']),
                         pads=[(num, net, typ, re.sub(r'_\d+$', '', fn.upper())) for num, net, typ, fn in p['pads'] if net]) for p in parts),
                   key=lambda p: order_text(p['ref']))
    pins, grounds, votes = defaultdict(set), set(), defaultdict(int)
    for p in parts:
        for num, net, typ, fn in p['pads']:
            pins[net].add((p['ref'], num))
            if is_ground(net):
                grounds.add(net)
            if typ.startswith('power') and fn:
                votes[net] += 1 if re.search(r'GND|VSS', fn) else -1
    # One wrong pin GND does not make a ground of a supply.
    grounds |= {net for net, sum_ in votes.items() if sum_ > 0 and not is_supply(net)}
    real = {net for net, ends in pins.items() if len(ends) > 1 and net not in grounds}
    reasons = defaultdict(dict)
    def tell(net, code, part='', source=''):
        if net in real:
            reasons[net].setdefault(code, dict(code=code, part=part, net=source))
    for net in sorted(real):
        if is_supply(net):
            tell(net, 'supply')
        elif not net.startswith('Net-(') and NAMED.search(leaf(net)) and not NOTED.search(leaf(net)) and not SIGNAL.search(leaf(net)):
            tell(net, 'named')
    links = defaultdict(list)
    across = sorted({frozenset(nets) for p in parts if p['kind'] == 'diode' and len(nets := {q[1] for q in p['pads']}) == 2}, key=sorted)
    coils = {p['ref']: coil(p['pads'], across) for p in parts if p['kind'] == 'relay'}
    # A diode between two nets of a relay takes the kick of the coil or the load and passes no supply on.
    relays = [{q[1] for q in p['pads']} for p in parts if p['kind'] == 'relay']
    flyback = [pair for pair in across if any(pair <= nets for nets in relays)]
    for p in parts:
        pads = [q for q in p['pads'] if q[1] in real]
        for q in pads:
            if q[2].startswith('power') and not NOTED.search(q[3]) and not LEVEL.search(q[3]):
                tell(q[1], 'pin', f"{p['ref']}.{q[0]}")
            # A chip that calls itself a fuse, or a choke in two signals, tells nothing about its nets.
            if p['kind'] in ('clamp', 'battery') or p['kind'] in ('fuse', 'coil') and len({x[1] for x in pads}) <= 2:
                tell(q[1], p['kind'], p['ref'])
        joined = carrying(p['kind'], pads)
        if p['kind'] == 'diode':
            joined = [nets for nets in joined if nets not in flyback]
        if p['kind'] == 'relay':
            rest = [q for q in p['pads'] if q not in coils[p['ref']]]
            for q in rest:
                tell(q[1], 'contact', p['ref'])
            joined = [{q[1] for q in pole} & real for pole in poles(rest)] if coils[p['ref']] else []
        for nets in joined:
            for a in sorted(nets):
                links[a] += [(p['ref'], p['kind'], b) for b in sorted(nets) if b != a]
    # Follow the current of the supplies. A net belongs to the row of the first supply that reaches it.
    row = {net: net for net in sorted(real) if reasons[net].keys() & {'supply', 'pin'}}
    edge, how_reached = sorted(row), {}
    for _ in range(STEPS):
        reached = []
        for net in edge:
            for part, how, other in links[net]:
                if other not in row:
                    # The diode behind the coil of a boost converter leads to another voltage.
                    row[other] = other if how == 'diode' and how_reached.get(net) == 'coil' else row[net]
                    how_reached[other] = how
                    tell(other, 'path', part, net)
                    reached.append(other)
        edge = reached
    # A supply that is known only by a pin belongs to the named one before the fuse or behind the coil.
    for net in sorted(real):
        if row.get(net) == net and 'supply' not in reasons[net]:
            if near := [other for _, how, other in links[net] if how in ('fuse', 'coil', 'bead', 'shunt') and row.get(other) == other]:
                named = [other for other in near if 'supply' in reasons[other]]
                target = (named or near)[0]
                for other in [n for n, head in row.items() if head == net]:
                    row[other] = target
    # Loads of the same kind get one question: eight equal relays have the same current, and so have COIL1 to COIL8.
    # Equal terminals say nothing about that, one may be for a pump and the next for a sensor.
    alike = {p['ref']: (p['ref'],) if p['kind'] == 'clamp' else (p['kind'], p['value'], p['footprint']) for p in parts}
    for net in sorted(reasons):
        if net not in row and reasons[net]:
            why = next(iter(sorted(reasons[net].values(), key=lambda r: list(REASONS).index(r['code']))))
            row[net] = ('load', why['code'], *(alike[why['part']] if why['part'] else (leaf(net) if re.search(r'\dV', leaf(net)) else re.sub(r'\d+', '#', leaf(net)),)))
    groups = defaultdict(list)
    for net, head in row.items():
        groups[head].append(net)
    ratings = {p['ref']: amps for p in parts if p['kind'] == 'fuse' and (amps := fuse_rating(p['value'], p['footprint']))}
    result = []
    for nets in groups.values():
        why = {net: sorted(reasons[net].values(), key=lambda r: list(REASONS).index(r['code'])) for net in nets}
        nets = sorted(nets, key=lambda n: ([r['code'] for r in why[n]] == ['path'], list(REASONS).index(why[n][0]['code']), order_text(n)))
        best = HIGH if any(REASONS[r['code']][0] == HIGH for rows in why.values() for r in rows) else MEDIUM
        result.append(dict(nets=nets, confidence=best, reasons={n: why[n] for n in nets},
                           fuses=[dict(part=ref, amps=ratings[ref]) for ref in sorted({r['part'] for rows in why.values() for r in rows} & ratings.keys(), key=order_text)]))
    return sorted(result, key=lambda g: (g['confidence'] != HIGH, list(REASONS).index(g['reasons'][g['nets'][0]][0]['code']), -sum(len(pins[n]) for n in g['nets']), order_text(g['nets'][0])))


def read(board):
    """The parts for find()."""
    from references import display_refs
    return [dict(ref=ref, value=fp.GetValue(), footprint=str(fp.GetFPID().GetLibItemName()),
                 pads=[(p.GetNumber(), p.GetNetname(), p.GetPinType(), p.GetPinFunction()) for p in fp.Pads()])
            for ref, fp in display_refs(board)]


def typed(parts):
    return any(pad[2] for p in parts for pad in p['pads'])


def schematic(path):
    """{(ref, pin): (net, type, function)} of a schematic. KiCad writes files beside it, so give a copy."""
    out = path.with_name('netlist.xml')
    subprocess.run(['kicad-cli', 'sch', 'export', 'netlist', '--format', 'kicadxml', '-o', out, path],
                   capture_output=True, check=True, timeout=90)
    return {(node.get('ref'), node.get('pin')): (net.get('name'), node.get('pintype', ''), node.get('pinfunction', ''))
            for net in ET.parse(out).findall('./nets/net') for node in net.findall('node')}


def complete(parts, pins):
    """The parts with types and names of pins from the schematic, where it has the same net at that pin."""
    from roles import same_net
    def pad(ref, num, net, typ, fn):
        other, new, name = pins.get((ref, num), ('', '', ''))
        return (num, net, typ or new, fn or name) if same_net(net, other) else (num, net, typ, fn)
    return [dict(p, pads=[pad(p['ref'], *q) for q in p['pads']]) for p in parts]


def scan(pcb, more=lambda board: {}):
    """dict(pins='board', 'schematic' or None, nets=find(), and what more(board) adds) of a board file."""
    from assist import k, skipped_sheets, snapshot
    with tempfile.TemporaryDirectory() as folder:
        file = snapshot(Path(pcb), Path(folder))
        board = k.LoadBoard(str(file))
        if board is None:
            raise ValueError(f'{file.name} cannot be read. Is it from a newer KiCad?')
        parts, sheet, extra = read(board), file.with_suffix('.kicad_sch'), more(board)
        source = 'board' if typed(parts) else None
        if not source and sheet.is_file():
            if lost := skipped_sheets(file.parent):
                print(f"Sheets outside the project folder are not read: {', '.join(sorted(lost))}", file=sys.stderr)
            try:
                parts = complete(parts, schematic(sheet))
                source = 'schematic' if typed(parts) else None
            except (OSError, subprocess.SubprocessError, ET.ParseError) as error:
                print(f'The schematic {sheet.name} cannot be read, its pin types are missing: {error}', file=sys.stderr)
        elif not source and Path(pcb).with_suffix('.sch').is_file():
            print('The schematic is from KiCad 5. Open and save it with a newer KiCad to have its pin types used.', file=sys.stderr)
    return dict(extra, pins=source, nets=find(parts))


def describe(report):
    lines = []
    for i, group in enumerate(report['nets'], 1):
        lines.append(f"{i}. {'probably' if group['confidence'] == HIGH else 'maybe'}")
        for fuse in group['fuses']:
            lines.append(f"   fuse {fuse['part']}: {fuse['amps']:g} A")
        for net in group['nets']:
            lines.append(f'   {net}: '+', '.join(REASONS[r['code']][1].format(**r) for r in group['reasons'][net]))
    if not lines:
        lines.append('No net looks like a supply or a load.')
    if not report['pins']:
        lines.append('No pin types on the board or in a matching schematic beside it: only names and parts were used.')
    return '\n'.join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('board', type=Path)
    p.add_argument('--json', action='store_true')
    args = p.parse_args()
    if not args.board.is_file():
        p.error(f'{args.board} does not exist')
    try:
        report = scan(args.board)
    except (OSError, ValueError) as error:
        p.exit(1, f'{error}\n')
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else describe(report))


if __name__ == '__main__':
    main()
