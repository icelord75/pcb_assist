#!/usr/bin/env python3
"""Плата KiCad или EAGLE -> конфиг помощника по пайке (solder.html).

  python3 solder-helper/export_board.py "путь/к/плате.kicad_pcb"      одна плата
  python3 solder-helper/export_board.py --all                         все платы из списка проектов
  ... --single                                                        ещё и один HTML со вшитой платой

Рядом с платой лежат: <плата>.solder.json — настройки (пишутся вручную, не обязательны),
<плата>.solder.js — готовый конфиг (пишет этот скрипт). Сам файл платы только читается.
Список проектов — solder-projects.js рядом со страницей; новая плата добавляется в него сама.
Нужен Python-модуль pcbnew (ставится вместе с KiCad). Формат настроек — в README.md.
"""
import argparse
import collections
import json
import math
import os
import re
import sys

FORMAT = 1
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # папка со страницей и списком
LIST = "solder-projects.js"

# ============================================================ типы деталей
KINDS = {
    "R": "Резистор", "C": "Конденсатор", "CP": "Полярный конденсатор", "L": "Дроссель",
    "FB": "Ферритовая бусина", "D": "Диод", "LED": "Светодиод", "Q": "Транзистор", "U": "Микросхема",
    "Y": "Кварц", "SW": "Кнопка", "J": "Разъём", "F": "Предохранитель", "RN": "Резисторная сборка",
    "K": "Реле", "T": "Трансформатор", "X": "Деталь",
}
# Порядок по умолчанию: микросхемы, пока вокруг пусто; потом мелочь; высокое — в конце.
KIND_ORDER = ["U", "Q", "D", "LED", "R", "RN", "C", "L", "FB", "Y", "F", "X", "CP", "SW", "K", "T", "J"]
PREFIX = {"IC": "U", "U": "U", "VR": "U", "Q": "Q", "R": "R", "RN": "RN", "RR": "RN", "C": "C", "L": "L",
          "FB": "FB", "D": "D", "LED": "LED", "ZD": "D", "Y": "Y", "XTAL": "Y", "SW": "SW", "S": "SW",
          "J": "J", "P": "J", "CN": "J", "CON": "J", "JP": "J", "K": "K", "F": "F", "T": "T", "TR": "T"}
# не детали: площадки, отверстия, перемычки каплей, реперы, логотипы
NOT_PARTS = re.compile(r"SolderJumper|TestPoint|TestPad|MountingHole|Fiducial|LOGO|SOLDERJUMPER|MOUNT-HOLE", re.I)
CHIP_MM = {"0201": (0.6, 0.3), "0402": (1.0, 0.5), "0603": (1.6, 0.8), "0805": (2.0, 1.25), "1206": (3.2, 1.6),
           "1210": (3.2, 2.5), "1812": (4.5, 3.2), "2010": (5.0, 2.5), "2512": (6.3, 3.2)}


def num(x, digits=2):
    """Число по-русски: 4.70 -> 4,7."""
    return f"{x:.{digits}f}".rstrip("0").rstrip(".").replace(".", ",")


def kind_of(ref, fp, value):
    prefix = (re.match(r"[A-Za-z]+", ref) or [""])[0].upper()
    k = PREFIX.get(prefix, "X")
    text = f"{fp} {value}"
    if k in ("D", "X") and re.search(r"\bLED|LED[_-]", text, re.I):
        k = "LED"
    if k == "C" and re.search(r"(^|[:_-])CP_|Elec|Tantal|\bCPOL|CT_|PANASONIC_[A-G]\b|(?<!\d)(3216|3528|6032|7343|7361)(?!\d)(?!Metric)|^SMC_[A-E]\b", fp, re.I):
        k = "CP"
    return k


# ============================================================ номиналы
MULT = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "": 1, "r": 1, "k": 1e3, "K": 1e3,
        "M": 1e6}
UNITS = {"R": [(1e6, "МОм"), (1e3, "кОм"), (1, "Ом")],
         "C": [(1e-6, "мкФ"), (1e-9, "нФ"), (1e-12, "пФ")],
         "L": [(1e-3, "мГн"), (1e-6, "мкГн"), (1e-9, "нГн")]}


def parse_value(kind, text):
    """'22.1k 1%' -> (22100.0, '1%'). Если не число — None, тогда номинал показывается как есть."""
    base = {"CP": "C"}.get(kind, kind)
    if base not in UNITS:
        return None
    s = text.strip().replace(",", ".")
    if base == "C" and re.fullmatch(r"0?\.\d+", s):   # «0.1» без единицы — по обычаю микрофарады
        s += "u"
    if base == "R":
        m = re.match(r"(\d+)([RrkKM])(\d+)(?![\w.])|(\d+(?:\.\d+)?)\s*([RrkKM]?)(?:\s*(?:Ω|Ohms?|ohms?|Ом))?(?![\w.])", s)
    elif base == "C":
        m = re.match(r"(\d+)([pnuµμ])(\d+)[Ff]?(?![\w.])|(\d+(?:\.\d+)?)\s*([pnuµμ])[Ff]?(?![\w.])", s)
    else:
        m = re.match(r"(\d+)([nuµμ])(\d+)[Hh]?(?![\w.])|(\d+(?:\.\d+)?)\s*([nuµμm])[Hh]?(?![\w.])", s)
    if not m:
        return None
    if m[1] is not None:
        number, unit = float(f"{m[1]}.{m[3]}"), m[2]
    else:
        number, unit = float(m[4]), m[5]
    unit = unit.lower() if unit in "Rr" else unit
    return number * MULT[unit], s[m.end():].strip(" /,")


def format_value(kind, text):
    base = {"CP": "C"}.get(kind, kind)
    p = parse_value(kind, text)
    if p is None:
        return text
    v, rest = p
    for scale, unit in UNITS[base]:
        if v >= scale * 0.9999999 or unit == UNITS[base][-1][1]:
            out = f"{num(v / scale, 3)} {unit}"
            break
    rest = re.sub(r"(\d+(?:\.\d+)?)\s*%", lambda m: f"{num(float(m[1]))} %", rest)
    rest = re.sub(r"(\d+(?:\.\d+)?)\s*V\b", lambda m: f"{num(float(m[1]))} В", rest)
    return f"{out} {rest}".strip()


def resistor_marking(text, pkg):
    """Что может быть написано на резисторе: 103, 1002, 01C."""
    if pkg in ("0201", "0402"):
        return "обычно без маркировки"
    p = parse_value("R", text)
    if not p or pkg not in CHIP_MM:
        return ""
    v = p[0]
    if v == 0:
        return "0 или 000"
    out = []
    for digits in (2, 3):                         # три знака — ряд E24, четыре — 1 %
        exp = math.floor(math.log10(v) + 1e-9) - (digits - 1)
        mant = round(v / 10 ** exp)
        if abs(mant * 10.0 ** exp - v) > v * 1e-6:
            continue
        if exp >= 0:
            out.append(f"{mant}{exp}")
        else:
            body = f"{mant:0{digits}d}"
            out.append(f"{body[:exp]}R{body[exp:]}" if len(body) > -exp else f"R{body}")
    if pkg == "0603":                             # EIA-96: код номинала и буква множителя
        letters = {-2: "Y", -1: "X", 0: "A", 1: "B", 2: "C", 3: "D", 4: "E", 5: "F"}
        exp = math.floor(math.log10(v) + 1e-9) - 2
        mant = v / 10 ** exp
        for i in range(96):
            if abs(round(100 * 10 ** (i / 96)) - mant) < 1e-6 and exp in letters:
                out.append(f"{i + 1:02d}{letters[exp]}")
    return " или ".join(out)


# ============================================================ корпуса
def package(fp, kind, body):
    """Имя корпуса из библиотеки -> (коротко, размеры словами)."""
    name = fp.split(":")[-1]
    m = re.search(r"_(\d{4})_\d{4}Metric", name)
    chip = m[1] if m else None
    if not chip and kind in ("R", "C", "L", "FB", "LED", "D", "F"):
        m = re.search(r"(?<!\d)(0201|0402|0603|0805|1206|1210|1812|2010|2512)(?!\d)", name)
        chip = m[1] if m else None
    if chip in CHIP_MM:
        a, b = CHIP_MM[chip]
        return chip, f"{num(a)} × {num(b)} мм"
    size = re.search(r"(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)mm", name)
    if size:
        dims = f"{num(float(size[1]))} × {num(float(size[2]))} мм"
    elif body:
        a, b = sorted(body, reverse=True)
        dims = f"около {num(a, 1)} × {num(b, 1)} мм"
    else:
        dims = ""
    pitch = re.search(r"_P(\d+(?:\.\d+)?)mm", name)
    if pitch:
        dims += f", шаг {num(float(pitch[1]), 3)} мм"
    short = re.sub(r"^(D|R|C|L|CP|LED|Crystal)_(?=[A-Z])", "", name)
    short = re.split(r"_(?=\d+(?:\.\d+)?x\d|P\d|\d+-\d*EP|W\d)", short)[0]
    return re.sub(r"-1EP$", "", short).replace("_", " "), dims


# ============================================================ полярность
def polarity(kind, pads, fp):
    """pads: [(номер, имя вывода)]. Возвращает {type, pads, text}; type: none | cathode | plus | pin1 | check.

    Ошибка здесь стоит сгоревшей детали, поэтому «полярности нет», «катод» и «плюс» пишем, только когда
    это следует из имени вывода или из соглашения библиотек KiCad. Во всех остальных случаях — check.
    """
    numbers = [n for n, _ in pads if n]
    count = len(set(numbers))
    first = next((n for n in ("1", "A1", "P$1") if n in numbers), None)

    def result(t, p, text):
        return dict(type=t, pads=p, text=text)

    def named(names):
        return next((n for n, f in pads if n and (f or n).upper() in names), None)

    if len(pads) == 1:
        return result("none", [], "Один вывод, повернуть неправильно нельзя")
    if kind in ("R", "L", "FB", "F"):
        return result("none", [], "Полярности нет, ставить можно любой стороной")
    if kind == "SW":
        return result("none", [], "Полярности нет, важны только площадки")
    if kind in ("C", "CP"):
        plus = named(("+", "P", "PLUS", "POS")) or ("1" if "1" in numbers and re.match(r"CP_", fp) else None)
        if plus:
            return result("plus", [plus], "Плюс конденсатора")
        if kind == "C" and re.search(r"(?<!\d)(0201|0402|0603|0805|1206|1210|1812)(?!\d)|^C_(Disc|Rect)", fp):
            return result("none", [], "Полярности нет, ставить можно любой стороной")
        return result("check", [], "Может быть полярным (тантал, электролит): плюс найти по схеме")
    if kind in ("D", "LED") and count == 2:
        cathode = named(("K", "C", "CATHODE", "-")) or ("1" if set(numbers) == {"1", "2"} and re.match(r"(D|LED)_", fp) else None)
        if cathode:
            return result("cathode", [cathode], "Катод: " + ("полоска на корпусе" if kind == "D" else
                                                              "обычно метка на корпусе, проверить тестером"))
        return result("check", [], "Полярность важна, катод определить не удалось — проверить по схеме")
    if kind == "Y" and count == 2:
        return result("none", [], "Полярности нет, ставить можно любой стороной")
    if not first:
        return result("check", [], "Ориентация важна, вывод 1 не найден — проверить по схеме")
    if kind in ("Q", "D") and count == 3:
        return result("pin1", [first], "Вывод 1. Корпус с тремя выводами встаёт только одним способом")
    if kind == "J":
        return result("pin1", [first], "Вывод 1 разъёма")
    if kind == "X":
        return result("check", [first], "Отмечен вывод 1, ориентацию сверить по схеме")
    return result("pin1", [first], "Вывод 1: точка, скос или метка на корпусе")


# ============================================================ разбор списков и порядок
def natural(ref):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", ref)]


def expand(text):
    """'U4 D2-D5 R10' -> ['U4', 'D2', 'D3', 'D4', 'D5', 'R10']."""
    out = []
    for token in re.split(r"[\s,]+", text.strip()):
        m = re.fullmatch(r"([A-Za-z$_]+)(\d+)[-–](?:([A-Za-z$_]+))?(\d+)", token)
        if m and m[3] in (None, m[1]):
            out += [f"{m[1]}{i}" for i in range(int(m[2]), int(m[4]) + 1)]
        elif token:
            out.append(token)
    return out


def group_key(p):
    return (p["kind"], p["pkg"], p["value"])


def sort_parts(parts):
    """Одинаковые номиналы подряд; внутри номинала — от детали к ближайшей соседней."""
    groups = collections.defaultdict(list)
    for p in parts:
        groups[group_key(p)].append(p)

    def key(k):
        kind, pkg, value = k
        sample = groups[k][0]
        number = parse_value(kind, sample["raw"])
        pkg_rank = list(CHIP_MM).index(pkg) if pkg in CHIP_MM else 99
        return (sample["tht"], KIND_ORDER.index(kind), pkg_rank, pkg, number is None,
                number[0] if number else 0, natural(value), )

    out = []
    for k in sorted(groups, key=key):
        left = sorted(groups[k], key=lambda p: (round(p["y"]), p["x"], natural(p["ref"])))
        cur = left.pop(0)
        out.append(cur)
        while left:
            cur = min(left, key=lambda p: math.hypot(p["x"] - cur["x"], p["y"] - cur["y"]))
            left.remove(cur)
            out.append(cur)
    return out


NOTE_TYPES = ("warn", "check", "info")


def make_note(n, where, known):
    if n.get("type") not in NOTE_TYPES:
        raise ValueError(f"{where}: у шага type должен быть один из {NOTE_TYPES}")
    if n.get("side") not in (None, "top", "bottom"):
        raise ValueError(f"{where}: side — top или bottom")
    for f in n.get("focus", []):
        ref, _, pad = f.partition(".")
        if ref not in known:
            raise ValueError(f"{where}: focus «{f}» — нет такой детали")
        p = known[ref]
        pads = [q for q in p.get("pads", []) if not pad or q["n"] == pad]
        if pad and not pads:
            raise ValueError(f"{where}: focus «{f}» — нет такого вывода")
        if n.get("side", p["side"]) != p["side"] and not any(q.get("h") for q in pads):
            raise ValueError(f"{where}: focus «{f}» — деталь на другой стороне платы")
    if "keys" in n:
        keys = n["keys"]
        if (not isinstance(keys, list) or len(keys) != len(n.get("items", []))
                or not all(isinstance(k, str) and k.strip() for k in keys) or len(set(keys)) != len(keys)):
            raise ValueError(f"{where}: нужен отдельный ключ для каждого пункта проверки")
    return {k: n[k] for k in ("type", "title", "text", "items", "keys", "focus", "side") if k in n}


def build_orders(parts, settings):
    """Раскладывает детали по шагам. Каждая деталь (кроме DNP) попадает в каждый порядок ровно один раз."""
    by_ref = {p["ref"]: p for p in parts}
    solder = [p for p in parts if not p["dnp"] and not p.get("wire")]
    default = [{"name": "По номиналам", "sections": [
        {"title": "Верх", "rest": True, "side": "top", "tht": False},
        {"title": "Низ", "rest": True, "side": "bottom", "tht": False},
        {"title": "Выводные детали", "rest": True}]}]
    orders = []
    for o in settings.get("orders") or default:
        omitted = set(expand(o.get("omit", "")))
        available = {p["ref"] for p in solder}
        if omitted and not omitted < available:
            raise ValueError(f"{o['name']}: проверьте исключения omit")
        used, sections = omitted.copy(), []
        for s in o["sections"]:
            where = f"порядок «{o['name']}», раздел «{s.get('title', '?')}»"
            if "parts" in s:
                refs = expand(s["parts"])
                bad = [r for r in refs if r not in available]
                if bad:
                    raise ValueError(f"{where}: нет на плате или не паяется: {' '.join(bad)}")
                again = [r for r in refs if r in used] + [r for r, c in collections.Counter(refs).items() if c > 1]
                if again:
                    raise ValueError(f"{where}: деталь указана дважды: {' '.join(again)}")
                chosen = [by_ref[r] for r in refs]
            elif s.get("rest"):
                chosen = [p for p in solder if p["ref"] not in used
                          and s.get("side") in (None, p["side"]) and s.get("tht") in (None, p["tht"])]
            else:
                chosen = []
            used |= {p["ref"] for p in chosen}
            if s.get("sort", "value") == "value":    # стороны не перемешиваем: сначала верх, потом низ
                chosen = [p for side in ("top", "bottom") for p in sort_parts([q for q in chosen if q["side"] == side])]
            after = s.get("after_part", {})
            bad = [r for r in after if r not in {p["ref"] for p in chosen}]
            if bad:
                raise ValueError(f"{where}: after_part для детали не из раздела: {' '.join(bad)}")
            steps = [{"note": make_note(n, where, by_ref)} for n in s.get("before", [])]
            for p in chosen:
                steps.append({"part": p["ref"]})
                steps += [{"note": make_note(n, where, by_ref)} for n in after.get(p["ref"], [])]
            steps += [{"note": make_note(n, where, by_ref)} for n in s.get("after", [])]
            if steps:
                sections.append({"title": s.get("title", ""), "tool": s.get("tool", ""), "steps": steps})
        lost = [p for p in solder if p["ref"] not in used]
        if lost:
            print(f"внимание: порядок «{o['name']}»: не указаны {' '.join(p['ref'] for p in lost)} — "
                  "добавлены в конец", file=sys.stderr)
            sections.append({"title": "Остальное", "tool": "", "steps": [{"part": p["ref"]} for p in sort_parts(lost)]})
        orders.append({"name": o["name"], "sections": sections, **({"omit": sorted(omitted)} if omitted else {})})
    return orders


# ============================================================ чтение платы
def load_board(path):
    import pcbnew
    if path.endswith(".brd"):
        with open(path, "rb") as f:
            if b"<eagle" not in f.read(2000):
                raise ValueError(f"{path}: старый двоичный формат EAGLE (до версии 6) — пересохранить в новом EAGLE")
        return pcbnew.PCB_IO_MGR.Load(pcbnew.PCB_IO_MGR.EAGLE, path)
    return pcbnew.LoadBoard(path)


def outline(board):
    import pcbnew
    ps = pcbnew.SHAPE_POLY_SET()
    ok = board.GetBoardPolygonOutlines(ps, True)
    rings = []
    for i in range(ps.OutlineCount() if ok else 0):
        chains = [ps.Outline(i)] + [ps.Hole(i, h) for h in range(ps.HoleCount(i))]
        rings += [[(c.CPoint(k).x / 1e6, c.CPoint(k).y / 1e6) for k in range(c.PointCount())] for c in chains]
    if not rings:
        bb = board.GetBoardEdgesBoundingBox()
        if bb.GetWidth() == 0:
            bb = board.GetBoundingBox()
        x0, y0, x1, y1 = (v / 1e6 for v in (bb.GetX(), bb.GetY(), bb.GetRight(), bb.GetBottom()))
        rings = [[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]]
    return rings


def shape_points(s):
    """Точки линии рисунка: ('line'|'poly'|'circle', точки)."""
    import pcbnew
    mm = lambda v: (v.x / 1e6, v.y / 1e6)
    t = s.GetShape()
    if t == pcbnew.SHAPE_T_SEGMENT:
        return "line", [mm(s.GetStart()), mm(s.GetEnd())]
    if t == pcbnew.SHAPE_T_RECT:
        return "poly", [mm(c) for c in s.GetRectCorners()]
    if t == pcbnew.SHAPE_T_CIRCLE:
        (cx, cy), r = mm(s.GetCenter()), s.GetRadius() / 1e6
        return "poly", [(cx + r * math.cos(a * math.pi / 12), cy + r * math.sin(a * math.pi / 12)) for a in range(24)]
    if t == pcbnew.SHAPE_T_ARC:
        (cx, cy), (x, y), a = mm(s.GetCenter()), mm(s.GetStart()), s.GetArcAngle().AsRadians()
        n = max(2, int(abs(a) / 0.3))
        pts = []
        for i in range(n + 1):
            c, d = math.cos(a * i / n), math.sin(a * i / n)
            pts.append((cx + (x - cx) * c - (y - cy) * d, cy + (x - cx) * d + (y - cy) * c))
        return "line", pts
    if t == pcbnew.SHAPE_T_POLY:
        ps = s.GetPolyShape()
        if ps.OutlineCount():
            o = ps.Outline(0)
            return "poly", [(o.CPoint(i).x / 1e6, o.CPoint(i).y / 1e6) for i in range(o.PointCount())]
    return None, []


def read_parts(board, settings):
    import pcbnew
    overrides = {}
    for refs, o in settings.get("parts", {}).items():
        for r in expand(refs):
            overrides.setdefault(r, {}).update(o)
    skip = set(expand(settings.get("skip", "")))
    parts, context, seen = [], [], set()
    for f in board.GetFootprints():
        ref = f.GetReference() or "?"
        name = str(f.GetFPID().GetLibItemName())
        bottom = f.IsFlipped()
        cu, silk, fab = ((pcbnew.B_Cu, pcbnew.B_SilkS, pcbnew.B_Fab) if bottom
                         else (pcbnew.F_Cu, pcbnew.F_SilkS, pcbnew.F_Fab))
        pads, holes = [], 0
        for p in f.Pads():
            if not p.IsOnLayer(cu) or p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                continue
            poly = p.GetEffectivePolygon(cu, pcbnew.ERROR_INSIDE)
            if not poly.OutlineCount():
                continue
            o = poly.Outline(0)
            pts = [(o.CPoint(i).x / 1e6, o.CPoint(i).y / 1e6) for i in range(o.PointCount())]
            drill = p.GetDrillSize().x / 1e6 if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH else 0
            holes += bool(drill)
            pads.append(dict(n=p.GetNumber(), f=p.GetPinFunction(), pts=pts, hole=drill,
                             c=(p.GetPosition().x / 1e6, p.GetPosition().y / 1e6)))
        if not pads:
            continue
        if ref in seen:
            i = 2
            while f"{ref}_{i}" in seen:
                i += 1
            ref = f"{ref}_{i}"
        seen.add(ref)
        lines, fabpts = [], []
        for g in f.GraphicalItems():
            if g.GetClass() not in ("PCB_SHAPE", "FP_SHAPE") or g.GetLayer() not in (silk, fab):
                continue
            t, pts = shape_points(g)
            if t and g.GetLayer() == silk:
                lines.append((t, pts))
            elif t:
                fabpts += pts
        # корпус: рамка рисунка Fab в осях самой детали, иначе рамка площадок
        a = -f.GetOrientation().AsRadians()
        cx, cy = f.GetPosition().x / 1e6, f.GetPosition().y / 1e6
        rot = lambda p, s: ((p[0]) * math.cos(a * s) - p[1] * math.sin(a * s), p[0] * math.sin(a * s) + p[1] * math.cos(a * s))
        src = fabpts or [q for p in pads for q in p["pts"]]
        local = [rot((x - cx, y - cy), -1) for x, y in src]
        x0, x1 = min(p[0] for p in local), max(p[0] for p in local)
        y0, y1 = min(p[1] for p in local), max(p[1] for p in local)
        body = [(lambda q: (q[0] + cx, q[1] + cy))(rot(c, 1)) for c in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        o = overrides.get(ref, {})
        raw = o.get("raw", f.GetValue().strip())
        item = dict(ref=ref, side="bottom" if bottom else "top", pads=pads, silk=lines, body=body)
        if o.get("wire"):
            item["wire"] = True
        if ref in skip or NOT_PARTS.search(name) or re.match(r"(TP|FID|MH|LOGO|H)\d*$", ref):
            context.append(item)
            continue
        kind = o.get("kind") or kind_of(ref, name, raw)
        if kind not in KINDS:
            raise ValueError(f"{ref}: неизвестный kind «{kind}», есть {' '.join(KINDS)}")
        pkg, dims = package(name, kind, (x1 - x0, y1 - y0) if fabpts else None)
        allpts = [q for p in pads for q in p["pts"]]
        item.update(
            kind=kind, type=o.get("type", KINDS[kind]), raw=raw,
            value=o.get("value") or format_value(kind, raw) or "номинал не указан",
            pkg=o.get("pkg", pkg), dims=o.get("dims", dims),
            mark=o.get("mark", resistor_marking(raw, pkg) if kind == "R" else
                       "без маркировки — брать только из подписанной ленты" if kind == "C" and pkg in CHIP_MM else ""),
            note=o.get("note", ""), tht=o.get("tht", holes * 2 > len(pads)),
            dnp=bool(o.get("dnp", f.IsDNP() or re.search(r"\bDNP\b", raw))),
            polar=o.get("polar") or polarity(kind, [(p["n"], p["f"]) for p in pads], name),
            x=(min(q[0] for q in allpts) + max(q[0] for q in allpts)) / 2,
            y=(min(q[1] for q in allpts) + max(q[1] for q in allpts)) / 2)
        lost = [n for n in item["polar"].get("pads", []) if n not in {p["n"] for p in pads}]
        if lost:
            raise ValueError(f"{ref}: в polar указаны несуществующие выводы {lost}")
        parts.append(item)
    unknown = (set(overrides) | skip) - seen
    if unknown:
        raise ValueError(f"в настройках есть детали, которых нет на плате: {' '.join(sorted(unknown, key=natural))}")
    return parts, context


def export(board_path, settings, board_id=""):
    board = load_board(board_path)
    rings = outline(board)
    parts, context = read_parts(board, settings)
    if not parts:
        raise ValueError(f"{board_path}: на плате не нашлось деталей")
    ox, oy = min(x for r in rings for x, _ in r), min(y for r in rings for _, y in r)
    rd = lambda pts: [[round(x - ox, 3), round(y - oy, 3)] for x, y in pts]
    for it in parts + context:
        it["pads"] = [dict(n=p["n"], p=rd(p["pts"]), c=rd([p["c"]])[0], **({"h": round(p["hole"], 2)} if p["hole"] else {}))
                      for p in it["pads"]]
        it["silk"] = [[t, rd(pts)] for t, pts in it["silk"]]
        it["body"] = rd(it["body"])
        if "x" in it:
            it["x"], it["y"] = round(it["x"] - ox, 3), round(it["y"] - oy, 3)
    parts.sort(key=lambda p: natural(p["ref"]))
    stem = os.path.splitext(os.path.basename(board_path))[0]
    return dict(format=FORMAT, id=settings.get("id") or board_id or stem, title=settings.get("title") or stem,
                source=os.path.basename(board_path), outline=[rd(r) for r in rings], parts=parts, context=context,
                orders=build_orders(parts, settings))


# ============================================================ запись
def dump(data):
    # «</» и разделители строк JS опасны внутри <script>, поэтому экранируем
    return (json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            .replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def read_call(path, name):
    """Читает файл вида NAME({...}); — данные в обёртке, чтобы страница открывалась и с диска."""
    m = re.fullmatch(r"(.*?)^%s\((.*)\);?\s*" % name, open(path, encoding="utf-8").read(), re.S | re.M)
    if not m:
        raise ValueError(f"{path}: ожидался вызов {name}(...)")
    try:
        return m[1], json.loads(m[2])
    except json.JSONDecodeError as e:
        raise ValueError(f"{path}: ошибка в JSON: {e}")


LIST_HEAD = """// Проекты для помощника по пайке (solder.html).
// folder — папка проекта, где лежат плата и инструкция; board — имя файла платы без расширения.
// Рядом с платой: <board>.solder.json (настройки) и <board>.solder.js (конфиг, делает solder-helper/export_board.py).
"""


def add_to_list(root, folder, board, title):
    path = os.path.join(root, LIST)
    head, items = read_call(path, "SOLDER_PROJECTS") if os.path.exists(path) else (LIST_HEAD, [])
    old = next((i for i in items if (i["folder"], i["board"]) == (folder, board)), None)
    if old:
        return                                    # строки владельца не переписываем
    items.append(dict(title=title, folder=folder, board=board))
    rows = ",\n".join("  " + json.dumps(i, ensure_ascii=False) for i in items)
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"{head}SOLDER_PROJECTS([\n{rows}\n]);\n")


def find_board(root, item):
    base = os.path.join(root, item["folder"], item["board"])
    for ext in (".kicad_pcb", ".brd"):
        if os.path.isfile(base + ext):
            return base + ext
    raise ValueError(f"{LIST}: нет платы {base}.kicad_pcb или .brd")


def process(root, path, single):
    path = os.path.abspath(path)
    folder = os.path.relpath(os.path.dirname(path), root).replace(os.sep, "/")
    if folder.split("/")[0] == "..":
        raise ValueError(f"{path}: плата должна лежать внутри {root}")
    base, ext = os.path.splitext(path)
    if ext not in (".kicad_pcb", ".brd") or not os.path.isfile(path):
        raise ValueError(f"{path}: нужен существующий файл .kicad_pcb или .brd")
    settings = {}
    if os.path.exists(base + ".solder.json"):
        try:
            settings = json.load(open(base + ".solder.json", encoding="utf-8"))
        except json.JSONDecodeError as e:
            raise ValueError(f"{base}.solder.json: ошибка в JSON: {e}")
    stem = os.path.basename(base)
    data = export(path, settings, f"{folder}/{stem}")
    with open(base + ".solder.js", "w", encoding="utf-8") as f:
        f.write(f"SOLDER_BOARD({dump(data)});\n")
    add_to_list(root, folder, stem, data["title"])
    fit = [p for p in data["parts"] if not p["dnp"] and not p.get("wire")]
    print(f"{data['title']}: паять {len(fit)}, не паять {sum(p["dnp"] for p in data["parts"])}, номиналов "
          f"{len({group_key(p) for p in fit})}" + ("" if settings else ", без настроек") + f"\n  {base}.solder.js")
    doubt = [p["ref"] for p in fit if p["polar"]["type"] == "check"]
    if doubt:
        print("  проверить полярность по схеме:", " ".join(doubt))
    if single:
        html = open(os.path.join(root, "solder.html"), encoding="utf-8").read()
        mark = "<!--BOARD-->"
        if html.count(mark) != 1:
            raise ValueError(f"в solder.html должна быть ровно одна метка {mark}")
        with open(base + ".solder.html", "w", encoding="utf-8") as f:
            f.write(html.replace(mark, f'<script type="application/json" id="embedded">{dump(data)}</script>'))
        print(f"  {base}.solder.html")


def main():
    ap = argparse.ArgumentParser(description="Плата KiCad/EAGLE -> конфиг помощника по пайке")
    ap.add_argument("board", nargs="?", help="файл .kicad_pcb или .brd")
    ap.add_argument("--all", action="store_true", help=f"пересобрать все платы из {LIST}")
    ap.add_argument("--single", action="store_true", help="собрать ещё и один HTML со вшитой платой")
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args()
    if bool(a.board) == a.all:
        ap.error("укажите файл платы или --all")
    root = os.path.abspath(a.root)
    failed = False
    try:
        paths = [a.board] if a.board else read_call(os.path.join(root, LIST), "SOLDER_PROJECTS")[1]
    except (ValueError, OSError) as e:
        raise SystemExit(f"ошибка: {e}")
    for item in paths:
        if isinstance(item, dict) and item.get("static") is True:
            continue
        try:
            process(root, item if isinstance(item, str) else find_board(root, item), a.single)
        except ValueError as e:
            failed = True
            print(f"ошибка: {e}", file=sys.stderr)
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
