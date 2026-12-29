"""The track width that a current asks for, by the formula of IPC-2221, and the current that a width carries.

    python3 src/track_current.py 2 [--rise 10] [--copper 35] [--board BOARD.kicad_pcb]
    python3 src/track_current.py --width 1

The formula is for one long straight track in still air. It knows nothing of copper areas, neighbours, short necks, vias and the
voltage that is lost on the way. The newer IPC-2152 asks for more copper where no plane lies near the track.
"""
import argparse
import math
from pathlib import Path
import re

FACTOR = {'outer': .048, 'inner': .024}      # I = k * dT^0.44 * A^0.725 with A in square mils
RISE, AREA = .44, .725
MIL = .0254                                  # mm
COPPER = 35                                  # um, 1 oz
MOST_AMPS, MOST_RISE, WIDEST = 35, 100, 10   # the curves of the standard end here, and power_widths takes no more than 10 mm
LEAST_RISE = 10
STEP, NEAR = .05, .02                        # mm of a width, and the share that may be missing: the formula is no better than that


def check(rise, um):
    if not (math.isfinite(rise) and LEAST_RISE <= rise <= MOST_RISE):
        raise ValueError(f'The temperature rise must be {LEAST_RISE} to {MOST_RISE} °C')
    if not (math.isfinite(um) and 5 <= um <= 500):
        raise ValueError('The copper must be 5 to 500 µm thick')


def width(amps, rise=10, um=COPPER, layer='outer'):
    """mm for a current, not rounded."""
    check(rise, um)
    if not (math.isfinite(amps) and 0 < amps <= MOST_AMPS):
        raise ValueError(f'The current must be above 0 and up to {MOST_AMPS} A')
    area = (amps/(FACTOR[layer]*rise**RISE))**(1/AREA)
    return area*MIL*MIL/(um/1000)


def current(mm, rise=10, um=COPPER, layer='outer'):
    """A for a width in mm."""
    check(rise, um)
    if not (math.isfinite(mm) and 0 < mm <= WIDEST):
        raise ValueError(f'The width must be above 0 and up to {WIDEST} mm')
    return FACTOR[layer]*rise**RISE*(mm*um/1000/MIL/MIL)**AREA


def target(amps, rise=10, copper=None):
    """The width in mm for power_widths. A track may change the layer, so the layer that needs most decides.

    copper: {'outer': um, 'inner': um or None}, see copper_of().
    """
    copper = copper or dict(outer=COPPER, inner=None)
    need = max(width(amps, rise, um, layer) for layer, um in copper.items() if layer in FACTOR and um is not None)
    mm = round(max(1, math.ceil(round(need*(1-NEAR)/STEP, 6)))*STEP, 3)
    if mm > WIDEST:
        raise ValueError(f'{amps:g} A need a track of {need:.1f} mm. Use a copper area')
    return mm


def block(text, name):
    """The text of the first "(name ...)" of a board, '' without one."""
    m = re.search(r'\('+name+r'(?=[\s(])', text)
    if not m:
        return ''
    depth, quoted = 0, False
    for i in range(m.start(), len(text)):
        c = text[i]
        if c == '"' and text[i-1] != '\\':
            quoted = not quoted
        elif not quoted and c in '()':
            depth += 1 if c == '(' else -1
            if not depth:
                return text[m.start():i+1]
    raise ValueError(f'The board is damaged at ({name}')


def copper_of(pcb):
    """dict(outer, inner, known) of a board file: the thinnest outer and inner copper in µm. known is False for the usual 35 µm."""
    text = Path(pcb).read_text(encoding='utf-8', errors='replace')
    # Users rename layers, so the type tells which are copper.
    layers = re.findall(r'\(\s*\d+\s+(?:"[^"]*"|[^\s()"]+)\s+"?(?:signal|power|mixed|jumper)\b', block(text, 'layers'))
    if not text.lstrip().startswith('(kicad_pcb') or not layers:
        raise ValueError(f'{Path(pcb).name} is no KiCad board')
    rows = re.split(r'\(layer\s', block(text, 'stackup'))[1:]
    sizes = [re.findall(r'\(thickness\s+([\d.]+)', row) for row in rows if re.search(r'\(type\s+"?copper"?\s*\)', row)]
    if len(sizes) != len(layers) or not all(sizes):
        return dict(outer=COPPER, inner=COPPER if len(layers) > 2 else None, known=False)
    um = [round(float(row[0])*1000, 3) for row in sizes]
    return dict(outer=min(um[0], um[-1]), inner=min(um[1:-1], default=None), known=True)


# MF-MSMF050, 0603L050, SMD1812P050TF, BSMD1812-300, miniSMDC050, RXEF050, 0ZCG0050: the last digits are hundredths of an ampere
SERIES = re.compile(r'(?:MF-?[A-Z]{1,5}|RXEF?|SMDC|0ZC[A-Z]|(?:0402|0603|0805|1206|1210|1812|2016|2018|2920)[LP]|SMD(?:0603|0805|1206|1210|1812|2920)-)(\d{3,4})(?!\d)')
AMPS = re.compile(r'(?<![\w./])[TF]?(\d+(?:\.\d+)?|\.\d+)\s*(M?)A(?:MPS?|[TFLH]{1,2})?(?![A-Z0-9])')
MARK = re.compile(r'(HOLD|RATED|NOM)|TRIP|MAX|BREAK')
LARGEST_FUSE = 100


def fuse_rating(value, footprint=''):
    """The rating of a fuse in A, from its value or the code of a usual series of resettable ones, None when neither tells for sure."""
    text = re.sub(r'(\d),(\d{3}\s*MA)', r'\1\2', value.upper().replace('_', ' '))
    text = re.sub(r'(?<![\w.])(\d) (\d{3}\s*MA)', r'\1\2', text).replace(',', '.')
    # The melting integral, "1.2A²s", and the voltage say nothing about the rating.
    text = re.sub(r'[\d.]+\s*A\s*(?:\^2|²|2)\s*S', ' ', text)
    text = re.sub(r'(?<![\d.])\d+(?:\.\d+)?\s*V(?:AC|DC)?', ' ', text)
    amps = None
    if m := SERIES.search(text):
        amps = int(m[1])/100
    elif m := re.search(r'(?<![\d.])(?:(\d+)[- ])?(\d{1,2})/(\d{1,2})\s*A(?:MPS?)?(?![A-Z0-9])', text):      # 1-1/2A
        amps = int(m[1] or 0)+int(m[2])/int(m[3]) if int(m[3]) else None
    elif found := list(AMPS.finditer(text)):
        marks, skip, wanted = list(MARK.finditer(text)), set(), set()
        for mark in marks:      # "0.5A hold 1A trip" or "Ihold 0.5A Itrip 1A"
            if marks[0].start() < found[0].start():
                near = next((m for m in found if m.start() >= mark.end()), None)
            else:
                near = next((m for m in reversed(found) if m.end() <= mark.start()), None)
            if near:
                (wanted if mark[1] else skip).add(near)
        numbers = {float(m[1])/(1000 if m[2] else 1) for m in (wanted or [m for m in found if m not in skip])}
        amps = numbers.pop() if len(numbers) == 1 else None
    elif m := re.search(r'(?<![\w.])[TF]?(\d+)A(\d{1,3})[TF]?(?![A-Z0-9])', text):       # 0A315, but 2A250 has its voltage behind
        amps = float(m[1]) if int(m[1]) and m[2] in ('32', '60', '63', '72', '125', '250') else float(f'{m[1]}.{m[2]}')
    elif m := SERIES.search(footprint.upper()):
        amps = int(m[1])/100
    return amps if amps and amps <= LARGEST_FUSE else None


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('amps', type=float, nargs='?')
    p.add_argument('--width', type=float, help='mm: print the current instead')
    p.add_argument('--rise', type=float, default=10, help='°C above the surroundings, 10 without it')
    p.add_argument('--copper', type=float, help='µm on all layers, 35 without it')
    p.add_argument('--board', type=Path, help='take the copper from the layer stack of this board')
    args = p.parse_args()
    if (args.amps is None) == (args.width is None):
        p.error('give a current or --width')
    if args.board and args.copper is not None:
        p.error('--copper and --board exclude each other')
    try:
        copper = copper_of(args.board) if args.board else dict(outer=COPPER if args.copper is None else args.copper, inner=COPPER if args.copper is None else args.copper)
        for layer in FACTOR:
            um = copper[layer]
            if um is None:
                continue
            if args.width is not None:
                print(f'{layer} layer, {um:g} µm: {args.width:g} mm carry {current(args.width, args.rise, um, layer):.2f} A')
            else:
                mm = width(args.amps, args.rise, um, layer)
                print(f'{layer} layer, {um:g} µm: {args.amps:g} A need {max(mm, .01):.2f} mm'+(', use a copper area' if mm > WIDEST else ''))
        if args.board and not copper['known']:
            print('The board has no layer stack that can be read, 35 µm is assumed.')
    except (OSError, ValueError) as error:
        p.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
