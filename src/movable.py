"""Which parts of a placed board may get a new place. A part moves only when it is recognised as an ordinary one."""
import re
import pcbnew as k
from board_outline import owns_edges
import netless
from place import envelope, through
from references import display_refs
from replace_words import say, why

# Names are written in many styles, so a short word counts only when no letter or digit touches it.
def words(*names, digits=True):
    return re.compile(('' if digits else r'(?<!\d)')+r'(?<![A-Za-z])(?:'+'|'.join(names)+r')(?![A-Za-z0-9])', re.I)


# KiCad libraries of ordinary parts, old and new names. Everything else needs a known package or passive name.
ORDINARY = re.compile(r'(?:(?:Resistor|Capacitor|Diode|Inductor|Crystal|Oscillator|Filter|Fuse|Transistor|Ferrite)s?(?:[_ ](?!.*(?:conn|LED|holder))\w*)?|'
                      r'Package_(?!.*Socket)\w+|(?:Power_)?Housings?_\w+|TO_SOT_Packages\w*|SMD_Packages|Fuse_Holders_and_Fuses)$', re.I)
# What a person plugs in, presses, turns, sees or hears, and what radiates or carries another board.
TOUCHED = re.compile(
    r'conn(?!ect(?:ed|ion))|header|jack|plug|receptacle|terminal.?block|screw|button|switch(?!ing)|tactile|hot.?swap|kailh|cherry|'
    r'display|7.?seg|nixie|potentio|trimm|encoder|fader|slider|slide.?pot|joystick|batter|mounting|standoff|antenna|module(?! CMS)|breakout|'
    r'arduino|sensor(?!less)|gyro|acceler|magnetom|infrared|photo|opto.?device|buzzer|speaker|micropho|holder|test.?p(?:oint|ad)|'
    r'solder.?p(?:ad|oint)|wire.?pad|fiducial|logo|mouse.?bite|heat.?sink|castell|card.?edge|jumper|neopixel|thumb.?wheel|key.?(?:pad|board|cap)|'
    r'servo|motor|relay|bluetooth|magjack|barrel|shield|(?<![A-Za-z])ZIF|adapter|светодиод|кнопка|разъ[её]м|датчик', re.I)
NAMED = words(r'USB(?!LC|\d)\w*', r'(?:micro|mini)?[-_ ]?SD', r'SW\d*', r'LEDS?\d*', 'OLED', 'E?LCD', 'TFT', r'MX(?!M)\w*', 'CHOC', r'PG1350', r'U\.?FL', 'IPEX',
              r'SMA[-_ ]?(?:J|F|M|EDGE\w*)', 'BNC', 'RCA', 'XLR', r'RJ.?\d+\w*', r'D[BE]?.?(?:9|15|25|37)[FM]?', r'DSUB.?\d*', r'DIN.?[5-8]', 'IDC', 'JST',
              'FFC', 'FPC', 'HDMI', 'VGA', 'SIM', 'PIR', 'LDR', 'IR', r'ESP.?(?:01|07|12|32|8266)\w*', 'WROOM', 'WROVER', r'NRF24\w*', r'RFM\d+\w*',
              r'HC[- ]?0[56]', 'PICO', 'NANO', r'R?POT', r'TRIM\w*', 'KEY', 'COAX', r'SIP[- ]?\d+', r'TRRS\w*', r'(?:MJ|PJ)[- ]?\w*\d\w*', 'BUS')
SHOWN = re.compile(r'(?<![a-z])LED|LED(?![a-z])|(?i:(?:red|green|blue|white|yellow|rgb|pwr|power|status|sun|smd)[-_ ]?led)(?![a-z])')  # not "filled"
# A footprint of an ordinary library tells little about the part on it, so its value is read for the things that are put on such footprints.
MARKED = re.compile(r'conn(?:ector)?(?![a-z])|header|jack|plug|receptacle|(?<![A-Za-z])(?:USB|JST)|batter|button|switch|display|sensor|relay|module', re.I)
VALUE = re.compile(r'(?<![A-Za-z])(?:LED|NTC|LDR|BATTERY|ANTENNA|IR|LAMP|NEON|NE.?2|SW.?DIP\w*|DIP.?SW\w*)(?![A-Za-z0-9])|jumper|speaker|buzzer|micropho|electret|display|button|photo.?cell|'
                   r'photo(?:diode|transistor|resistor)|sensor(?!less)|thermistor|infrared|светодиод|кнопка|разъ[её]м|датчик', re.I)
BOARDS = re.compile(r'arduino|(?<![A-Za-z])(?:nano|pico|OLED|E?LCD|HDSP)(?![A-Za-z])|(?<![A-Za-z])(?:UM2\d\d|MM232)[A-Z]?(?![A-Za-z])|(?<![A-Za-z])ESP[- ]?(?:32|8266|\d\d)(?!\d)|node.?mcu|dev.?kit|teensy|blue.?pill|pro.?(?:micro|mini)|wemos|d1.?mini|xiao|feather|step.?stick|pololu|'
                    r'module(?! CMS)|7.?seg|switch(?!ing)|relay|encoder|joystick|TIL31\d|HPDL|DL.?[12]414|(?<!\d)[35]6\d1[AB]', re.I)
# A diode with one of these for a value is a light. A real diode has a part number or a voltage.
LAMP = re.compile(r'(?:red|gre?e?n|blue?|whi?te?|yel(?:low)?|amber|orange|rgb|charge|chg|link|(?:pwr|power).?on|pwr|power|status|stat|act|activity|rx|tx|on|ok|err|error|fault|run|heartbeat)\W*\d*$', re.I)
# Isolated converters: a module between two circuits.
CONVERTER = re.compile(r'(?<![A-Za-z0-9])[A-HR]\d{4}[ST]?-\d?W|dc.?dc|recom(?![a-z])|traco', re.I)
# Packages that KiCad uses for optocouplers and solid-state relays only, and rows of pins that belong to modules only.
COUPLED = re.compile(r'(?:SM)?DIP-(?:4|6|5-6)(?!\d)|(?:SOP|SO|SSOP|SOIC)-4(?!\d)|SO-5-6|SO-6L|SSO-[678](?!\d)|MFSOP6|SOIC-8_7.5x5.85')
WIDE = re.compile(r'DIP.*_W(?:12.7|17.78|22.86|25.4)')
# What the symbol says about a chip. KiCad 8 and later keep it in the board.
SAID = (re.compile(r'isolat|opto|photo|solid.?state relay', re.I), 'isolation'), (
    re.compile(r'hall|magnet|acceler|gyro|inertial|temperature sens|thermomet|humidity|light sens|spectr|air quality|pressure', re.I), 'sensor')
RAIL = re.compile(r'\+?\d+(?:\.\d+)?V\d*$|relay', re.I)
# Sensors and lights hide in ordinary packages, so their part numbers are read as well.
SENSOR = words(r'DS18[BS]20\w*', r'LM3[45][A-Z]*', r'LM[123]35\w*', r'LM75\w*', r'LMT\d+\w*', r'STDS75\w*', r'TMP\d\d\w*', r'MCP9[78]\d\d\w*', r'MAX318[35]\d\w*',
               r'MAX6675\w*', r'SI70\d\d\w*', r'HTU\d+\w*', r'AHT[123]\d', r'HDC\d{4}\w*', r'DHT\d+', r'SHT\d+\w*', r'NTC\w*', r'TSOP\d{4}\w*', r'VS18\d+\w*',
               r'IRM.?\d+\w*', r'BPW\d+\w*', r'TSL\d+\w*', r'BH1750\w*', r'VEML\d+\w*', r'TCRT\d+\w*', r'ITR\d+\w*', r'APDS.?\d+\w*', r'TCS34\d+\w*', r'VL53\w+',
               r'MAX3010\d\w*', 'HALL', r'A3144\w*', r'DRV5\d+\w*', r'AS5\d{3}\w*', r'SS4(?:9E|\d\d)\w*', r'US1881\w*', r'AH\d{4}\w*', r'TLE49\d+\w*',
               r'MLX9\d+\w*', r'HMC5\d+\w*', r'QMC\d+\w*', r'BM[EPIAX]\d{3}\w*', r'BNO\d+\w*', r'MPU.?\d+\w*', r'ICM.?[24]\d{4}\w*', r'MMA8\d+\w*', r'LIS\d\w*', r'LSM\d\w*',
               r'MT6[78]\d\d\w*', r'MA7\d\d\w*', r'TLV493\w*', r'TMAG\d+\w*', r'TLE50\d+\w*', r'A1[123]\d\d\w*', r'SM35\d\w*', r'SI7210\w*', r'ISM330\w*',
               r'IIS\d\w*', r'IIM\d\w*', r'L3GD\w*', r'KX(?:TJ|TF|CJ|CN|O)\w*\d\w*', r'SC7A20\w*', r'AS7[23]\d+\w*', r'DS1[68]2[1-5]\w*', r'MAX3182\d\w*', r'TC1047\w*',
               r'LM73(?!\d)\w*', r'LM94\d+\w*', r'PCT2075\w*', r'TSIC\d+\w*', r'ENS\d{3}\w*', r'CCS811\w*', r'GXHTC\w*', r'PT1000?', r'KTY\d+\w*', r'GL55\d\d\w*',
               r'SFH2\d\d\w*', r'ADXL\d+\w*', r'SPL0\d\w*', r'[SH]SC[A-Z]{4}\w*', r'MS56\d+\w*', r'LPS[23]\d\w+', r'MPL\d+\w*', r'WS28\d\d\w*', r'SK68\d\d\w*', r'APA10\d\w*')
ISOLATOR = words(r'[πΠ]1\d\d\w*', r'VO[MAS]\d+\w*', r'EL3\d\d\w*', r'K1010\w*', r'TCMT\d+\w*', r'TIL11\d\w*', r'MOCD\d+\w*', r'FODM\d+\w*', r'ISO[36]\d{3}\w*',
                 r'ISOW\d+\w*', r'ADM2[4-6]8\d\w*', r'ADM305\d\w*', r'UCC2[12]5\d\d\w*', r'AMC[13]\d{3}\w*', r'MAX14850\w*', r'NSI8\d+\w*', r'SI82\d\d\w*',
                 r'STGAP\d\w*', r'HCN[WR]\d+\w*', r'AQH\d+\w*', r'ASSR\w*', r'L(?:CC|AA|BB)1\d\d\w*', r'TJA1052\w*',
                 r'opto(?:coupler|isolator|triac)?s?', r'(?:digital )?isolators?', r'PC[1-9]\d\d\w*', r'LTV.?\d+\w*', r'EL.?81\d\w*', r'MOC\d{4}\w*', r'6N13\d\w*',
                 r'4N[23]\d\w*', r'TLP\d+\w*', r'CNY17\w*', r'ADUM\d+\w*', r'SI8[46]\d+\w*', r'ISO[17]\d{3}\w*', r'H11[A-Z]\w*', r'HCPL\w*', r'ACPL\w*', r'ILQ?\d{3}\w*',
                 r'SFH6\d+\w*', r'AQ[VWY]\d+\w*', r'G3V\w*', r'CPC\d+\w*', r'(?:CA.?)?IS\d{4}\w*', r'SN650\d\w*', r'PS[2789]\d{3}\w*', r'FOD\d+\w*', r'VO\d{3,4}\w*',
                 r'OR.?3H\w*', r'ACS7\d\d\w*', digits=False)
PASSIVE = re.compile(r'(?<![A-Za-z])(?:R|C|CP|L|D|FB|EC|RES|CAP|IND|RESC|CAPC|INDC|RESISTOR|CAPACITOR|INDUCTOR|DIODE|FERRITE|FUSE|DIOM|SODFL)'
                     r'[-_ ]?(?:AXIAL|RADIAL|RECT|DISC|SMD|CHIP|MINI|MELF|TOROID|HORIZONTAL|VERTICAL|THT|DO|SOD|SMA|SMB|SMC|\d{3,4}(?!\d))|'
                     r'(?<!\d)(?:0[2468]0[1235]|1206|1210|1812|2010|2512)(?!\d)|(?<![A-Za-z])(?:SOD|MELF|MINIMELF|DO)[-_ ]?\d', re.I)
ARRAY = re.compile(r'(?<![A-Za-z])(?:R|C|RES|CAP|RESISTOR|CAPACITOR)[-_ ]?(?:ARRAY|NETWORK|NET|PACK)', re.I)
PACKAGE = re.compile(r'(?<![A-Za-z])(?:(?:[SPC]{0,2}DI[PL]|S?SO(?:IC|P|J|N|L|W)?|T?S?SOP|[EHMVQU]S?SOP|TSOT|SOT|[A-Z]{0,3}QF[PN]|[A-Z]{0,3}DFN|[A-Z]{0,2}SON|'
                     r'[A-Z]{0,2}LGA|[A-Z]{0,3}BGA|WLCSP|P?LCC|D2?PAK|MLF)[-_ ]?\d|TO[-_ ]?\d{1,3}(?!\d|\s*pin)|SC[-_ ]?(?:59|62|63|70|74|75|82|88|89|90)(?!\d)|'
                     r'(?:DBV|DCK|DGK|DDC)(?![A-Za-z]))', re.I)
QUARTZ = re.compile(r'crystal|xtal|quartz|oscillator|HC.?49', re.I)
POWER = re.compile(r'(?<![A-Za-z])(?:TO.?(?:2\d{2}|3P?|126)|SOT.?(?:32|93|227)|HEXAWATT|MULTIWATT|PENTAWATT)(?!\d)', re.I)
PORTS = {'J', 'JP', 'P', 'CN', 'CON', 'CONN', 'SW', 'S', 'BTN', 'KEY', 'LED', 'DS', 'DISP', 'BT', 'BAT', 'ANT', 'USB', 'MK', 'MIC', 'LS', 'SPK', 'BZ',
         'TP', 'H', 'MH', 'M', 'RV', 'POT', 'ENC', 'JTAG', 'SWD', 'X', 'XS', 'XP', 'XT', 'XJ', 'K', 'RL', 'RLY', 'NE', 'HL', 'TH', 'RT', 'TEMP', 'HALL'}
CHIPS = {'X', 'JP'}  # an ordinary two-pin part may carry these: crystal X1, link JP1
COUPLERS = {'OP', 'OK', 'OC'}
SMALL = .3  # a copper area up to this share of the board belongs to the parts that stand on it
EDGE = 3    # mm: a power package this near to the edge may carry a heatsink or a case screw
SHARED = .25  # a part with this share of its body over one that stays was put there on purpose


def prefix(ref):
    """The kind of part a reference names: LED for LED_PWR1."""
    return re.match(r'[A-Za-z]*', ref).group().upper()


def kind(lib, name, value, about, ref, pins, area, symbol=''):
    """(may move, reason) from what the board file calls the part. `pins` counts the numbers with a net, `symbol` describes the symbol."""
    label, text = f"{lib.replace('Fuse_Holders_and_Fuses', 'Fuse')} {name}".replace('_', ' '), value.replace('_', ' ')
    ordinary = bool(ORDINARY.match(lib)) and not re.search('holder|trimm|window|lens|socket.?strip', name, re.I)
    named = prefix(ref)
    diode, plain = named in ('D', 'VD', 'DL', 'CR', 'ZD'), named in ('R', 'C', 'L', 'D', 'VD', 'FB')
    marks = VALUE.search(text) or named != 'R' and SHOWN.search(text) or not diode and BOARDS.search(text)
    if ordinary:
        found = [('name_says', MARKED.search(name) or SHOWN.search(name)),
                 ('value_says', marks)]
    else:
        found = [('name_says', TOUCHED.search(label) or NAMED.search(label) or SHOWN.search(label)),
                 ('value_says', TOUCHED.search(text) or NAMED.search(text) or SHOWN.search(text) or marks),
                 ('about_says', named not in ('R', 'C', 'L', 'D') and TOUCHED.search(about) or SHOWN.search(about))]
    for source, word in found:
        if word:
            return False, say(source, word=word.group().strip())
    if SENSOR.search(text) or SENSOR.search(label):
        return False, say('sensor')
    if not plain:
        for pattern, reason in SAID:
            if pattern.search(symbol):
                return False, say(reason)
    if COUPLED.match(name) and not plain or named in ('DCDC', 'PS') and pins > 3 and not re.search('SOT|TO-', name) or CONVERTER.search(text):
        return False, say('isolation')
    if WIDE.match(name):
        return False, say('module')
    if named in COUPLERS or ISOLATOR.search(text) or ISOLATOR.search(label) or re.search('opto', lib, re.I):
        return False, say('isolation')
    if named == 'T' and pins > 3 and not re.search(r'(?<![A-Za-z])(?:TO|T?SOT|D2?PAK)', name, re.I):
        return False, say('transformer')
    if diode and (LAMP.match(value.strip()) or RAIL.match(value.strip()) and re.search('P2.54mm_Vertical_AnodeUp', name)):
        return False, say('lamp', value=value.strip())
    if diode and re.match('Resistor|Capacitor', lib):
        return False, say('lamp_body')
    quartz = pins <= 4 and area < 250 and QUARTZ.search(label)
    if named in PORTS and not (ordinary and pins == 2 and named in CHIPS or quartz and named == 'X'):
        return False, say('reference', ref=ref)
    if ordinary:
        return True, say('library', library=lib)
    if quartz:
        return True, say('crystal')
    if pins == 2 and area < 250 and (PASSIVE.search(name) or named in ('R', 'C', 'L', 'FB')):
        return True, say('two_pins')
    if PACKAGE.search(name) or ARRAY.search(name):
        return True, say('package')
    return False, say('unknown')


def quartz(fp):
    """Whether this is a crystal or an oscillator: its nets are short on purpose."""
    text = f'{fp.GetFPID().GetLibNickname()} {fp.GetFPID().GetLibItemName()} {fp.GetValue()}'
    return prefix(fp.GetReference()) not in ('J', 'P', 'CN') and len(list(fp.Pads())) <= 6 and (
        bool(QUARTZ.search(text)) or prefix(fp.GetReference()) in ('Y', 'XTAL'))


def side(fp):
    """Bit 1 front, bit 2 back. A drilled part or one with pads on both sides takes both."""
    both = through(fp) or all(any(p.IsOnLayer(layer) for p in fp.Pads()) for layer in (k.F_Cu, k.B_Cu))
    return 3 if both else 2 if fp.IsFlipped() else 1


def certain(fp, outline):
    """A reason that no answer of the user can overrule, or ''."""
    if fp.IsLocked():
        return say('locked')
    if owns_edges(fp):
        return say('outline_part')
    if not any(p.GetNetname() for p in fp.Pads()):
        return say('no_circuit')
    if list(fp.Zones()):
        return say('own_zones')
    if fp.GetOrientationDegrees() % 90:
        return say('angle', degrees=fp.GetOrientationDegrees())
    return ''


def extent(fp, share):
    """Courtyard, pads and the drawn body where that is clearly larger, as for a module above its header. `share` is the area of the board:
    a drawing as large as half of it is the board itself, on the footprint of a shield."""
    area = envelope(fp)
    if boxes := [item.GetBoundingBox() for item in fp.GraphicalItems() if item.GetClass() == 'PCB_SHAPE' and item.GetLayer() in (k.F_Fab, k.B_Fab)]:
        drawn = [f(v)/1e6 for f, v in zip((min, min, max, max), zip(*((b.GetX(), b.GetY(), b.GetRight(), b.GetBottom()) for b in boxes)))]
        whole = [f(a, b) for f, a, b in zip((min, min, max, max), area, drawn)]
        size, before = ((b[2]-b[0])*(b[3]-b[1]) for b in (whole, area))
        if before*1.3 < size < share/2:
            return whole
    return area


def covered(body, other):
    """The share of `body` that lies over `other`."""
    wide, high = (min(body[i+2], other[i+2])-max(body[i], other[i]) for i in (0, 1))
    return max(0, wide)*max(0, high)/((body[2]-body[0])*(body[3]-body[1]) or 1)


def islands(board, area):
    """Small copper areas by net. They are drawn for the parts on them and do not travel."""
    poured, small = set(), []
    for zone in board.Zones():
        if zone.GetIsRuleArea() or zone.IsTeardropArea() or not zone.GetNetname():
            continue
        if abs(zone.Outline().Area())/1e12 > SMALL*area:
            poured.add(zone.GetNetname())
        else:
            small.append(zone)
    return [(zone.GetNetname(), zone.Outline(), list(zone.GetLayerSet().Seq())) for zone in small if zone.GetNetname() not in poured]+[
            row for row in drawn(board, area) if row[0] not in poured]


def on_island(fp, zones):
    return any(net == p.GetNetname() and shape.Contains(p.GetPosition()) and any(map(p.IsOnLayer, layers)) for net, shape, layers in zones for p in fp.Pads())


def drawn(board, area):
    """Copper drawings with a net, in the form of islands(). KiCad fills them like tracks."""
    for item in board.GetDrawings():
        if item.IsOnCopperLayer() and item.GetClass() == 'PCB_SHAPE' and item.GetNetname():
            shape = k.SHAPE_POLY_SET()
            item.TransformShapeToPolygon(shape, item.GetLayer(), 0, 5000, k.ERROR_INSIDE)
            if abs(shape.Area())/1e12 <= SMALL*area:
                yield item.GetNetname(), shape, [item.GetLayer()]


def clusters(board, parts, cfg):
    """{footprint ID: key} of the parts that travel together: the outermost KiCad group and the groups of the project profile."""
    above = {group.m_Uuid.AsString(): group.GetParentGroupId().AsString() for group in board.Groups() if group.GetParentGroup()}
    found = {}
    for fp in board.GetFootprints():
        if fp.GetParentGroup():
            key = fp.GetParentGroupId().AsString()
            while key in above:
                key = above[key]
            found[fp.m_Uuid.AsString()] = key
    for number, refs in enumerate(cfg.get('groups') or []):
        named = answers(parts, refs, 'no_profile_part')
        same = [fp.m_Uuid.AsString() for name, fp in parts if name in named]
        old = {found[i] for i in same if i in found}
        found.update({i: number for i in same} | {i: number for i, key in found.items() if key in old})
    return found


def answers(parts, names, wrong='no_part'):
    """The names of footprints meant by the user. A reference used twice means all of its parts."""
    known = {}
    for name, fp in parts:
        known.setdefault(name, set()).add(name)
        known.setdefault(fp.GetReference(), set()).add(name)
    if unknown := sorted(set(names)-known.keys()):
        raise ValueError(say(wrong, parts=', '.join(unknown)))
    return set().union(*(known[name] for name in names))


def classify(board, outline, cfg=None, fixed=(), move=()):
    """[dict(name, fp, box, side, moves, certain, reason)] in board order. `fixed` and `move` are answers of the user."""
    cfg = cfg or {}
    parts = display_refs(board)
    fixed, move = answers(parts, fixed), answers(parts, move)
    bound = answers(parts, {*(cfg.get('fixed') or ()), *((cfg.get('access') or {}).get('ports') or ())}, 'no_profile_part')
    if both := sorted(fixed & move):
        raise ValueError(say('both', parts=', '.join(both)))
    outline.require()
    joined = {name for row in netless.joints(board) for name, _ in row['pins']}
    zones = islands(board, abs(outline.poly.Area())/1e12)
    rows = []
    for name, fp in parts:
        body = envelope(fp)
        row = dict(name=name, fp=fp, box=extent(fp, abs(outline.poly.Area())/1e12), side=side(fp), certain=True, moves=False, reason=certain(fp, outline) or (
            say('joined') if name in joined else say('fixed') if name in bound else ''))
        rows.append(row)
        if row['reason']:
            continue
        row['certain'] = False
        lib = str(fp.GetFPID().GetLibNickname())
        item = str(fp.GetFPID().GetLibItemName())
        count = len({p.GetNumber() for p in fp.Pads() if p.GetNetname()})
        row['moves'], row['reason'] = kind(lib, item, fp.GetValue(), f'{fp.GetLibDescription()} {fp.GetKeywords()}', fp.GetReference(),
                                           count, (body[2]-body[0])*(body[3]-body[1]), fp.GetFieldText('Description') if fp.HasField('Description') else '')
        if not row['moves']:
            pass
        elif count < 2:
            row.update(moves=False, reason=say('single'))
        elif not outline.fits(body, 0):
            row.update(moves=False, reason=say('over_edge'))
        elif POWER.search(item) and through(fp) and not outline.fits(body, EDGE):
            row.update(moves=False, reason=say('power_edge'))
        elif on_island(fp, zones):
            row.update(moves=False, reason=say('island'))
        if name in move:
            row.update(moves=True, reason=say('released'))
        elif name in fixed:
            row.update(moves=False, reason=say('held'))
    if stuck := [row for row in rows if row['certain'] and row['name'] in move]:
        raise ValueError(say('stuck', parts=', '.join(f"{row['name']} ({row['reason']})" for row in stuck), rows=[dict(name=row['name'], why=why(row['reason'])) for row in stuck]))
    # What stays keeps the parts below it and in its group, and those keep theirs.
    travel, groups = clusters(board, parts, cfg), {}
    for row in rows:
        row['group'] = travel.get(row['fp'].m_Uuid.AsString())
    news = [row for row in rows if not row['moves']]
    free = [row for row in rows if row['moves'] and row['name'] not in move]
    while news:
        for row in news:
            groups.setdefault(row['group'], row['name'])
        groups.pop(None, None)
        solid = [row for row in news if list(row['fp'].Pads())]
        news = []
        for row in free:
            if row['group'] in groups:
                row.update(moves=False, reason=say('group', part=groups[row['group']]))
            elif keeper := next((other for other in solid if other['side'] & row['side'] and covered(row['box'], other['box']) >= SHARED), None):
                row.update(moves=False, reason=say('shared', part=keeper['name']))
            else:
                continue
            news.append(row)
        free = [row for row in free if row['moves']]
    return rows
