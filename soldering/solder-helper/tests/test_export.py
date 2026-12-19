"""Тесты разбора и порядка (pcbnew не нужен). Запуск: python3 -m pytest tests"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import export_board as e  # noqa: E402


@pytest.mark.parametrize("kind,raw,want", [
    ("C", "100n", "100 нФ"), ("C", "4.7u", "4,7 мкФ"), ("C", "2.2u 50V", "2,2 мкФ 50 В"), ("C", "4u7", "4,7 мкФ"),
    ("C", "27p", "27 пФ"), ("C", "0.1uF", "100 нФ"), ("C", "1000p", "1 нФ"), ("C", "10m", "10m"), ("C", "104", "104"), ("C", "0.1", "100 нФ"), ("C", "0,27", "270 нФ"), ("C", "1", "1"), ("C", "22µ35v", "22µ35v"),
    ("R", "10k 1%", "10 кОм 1 %"), ("R", "22.1k 1%", "22,1 кОм 1 %"), ("R", "27", "27 Ом"), ("R", "4k7", "4,7 кОм"),
    ("R", "4R7", "4,7 Ом"), ("R", "62K", "62 кОм"), ("R", "1M", "1 МОм"), ("R", "0", "0 Ом"), ("R", "0R1", "0,1 Ом"),
    ("R", "10k/0.1%", "10 кОм 0,1 %"), ("R", "330 Ohm", "330 Ом"),
    ("L", "3.3u", "3,3 мкГн"), ("L", "10uH", "10 мкГн"), ("U", "78L05", "78L05"), ("R", "NTC", "NTC"), ("R", "", ""),
])
def test_value(kind, raw, want):
    assert e.format_value(kind, raw) == want


@pytest.mark.parametrize("raw,pkg,want", [
    ("10k", "0603", "103 или 1002 или 01C"), ("22.1k 1%", "0603", "2212 или 34C"), ("27", "0603", "270 или 27R0"),
    ("4.7k", "0805", "472 или 4701"), ("10", "0805", "100 или 10R0"), ("4R7", "0805", "4R7 или 4R70"),
    ("0", "0603", "0 или 000"), ("33", "0402", "обычно без маркировки"), ("0.1", "1206", "R10 или R100"),
])
def test_marking(raw, pkg, want):
    assert e.resistor_marking(raw, pkg) == want


def test_expand():
    assert e.expand("U4 D2-D4, R10–12 U$2") == ["U4", "D2", "D3", "D4", "R10", "R11", "R12", "U$2"]


@pytest.mark.parametrize("ref,fp,value,want", [
    ("R1", "R_0603", "1k", "R"), ("D1", "LED_0603_1608Metric", "green", "LED"), ("IC2", "SOT223", "", "U"),
    ("C1", "CP_Elec_5x5.3", "47u", "CP"), ("C1", "C_0603_1608Metric", "1u", "C"), ("C2", "B_3528-21W", "10m", "CP"), ("C3", "SMC_E", "22u", "CP"),
    ("C4", "C_1206_3216Metric", "1u", "C"), ("XTAL1", "HC49", "8M", "Y"),
    ("HM1", "BME280", "BME280", "X"), ("U$1", "X", "", "U"), ("LED3", "0805", "", "LED"),
])
def test_kind(ref, fp, value, want):
    assert e.kind_of(ref, fp, value) == want


@pytest.mark.parametrize("fp,kind,want", [
    ("C_0603_1608Metric", "C", ("0603", "1,6 × 0,8 мм")), ("R0805", "R", ("0805", "2 × 1,25 мм")),
    ("SOIC-8_3.9x4.9mm_P1.27mm", "U", ("SOIC-8", "3,9 × 4,9 мм, шаг 1,27 мм")), ("D_SOD-123", "D", ("SOD-123", "около 2,7 × 1,6 мм")),
    ("QFN-80-1EP_10x10mm_P0.4mm_EP3.4x3.4mm_ThermalVias", "U", ("QFN-80", "10 × 10 мм, шаг 0,4 мм")),
])
def test_package(fp, kind, want):
    assert e.package(fp, kind, (1.6, 2.7)) == want


TWO = [("1", ""), ("2", "")]


@pytest.mark.parametrize("kind,fp,pads,kind_want,pads_want", [
    ("R", "R_0603_1608Metric", TWO, "none", []),
    ("D", "D_SOD-123", TWO, "cathode", ["1"]), ("LED", "LED_0603_1608Metric", TWO, "cathode", ["1"]),
    ("D", "SOD-123FL", TWO, "check", []),                      # не библиотека KiCad: вывод 1 может быть анодом
    ("D", "SMB", [("A", ""), ("C", "")], "cathode", ["C"]), ("LED", "X", [("1", "A"), ("2", "K")], "cathode", ["2"]),
    ("C", "C_0603_1608Metric", TWO, "none", []), ("C", "C0805", TWO, "none", []),
    ("C", "C_Disc_D5.0mm_W2.5mm_P5.00mm", TWO, "none", []),
    ("CP", "CP_Elec_5x5.3", TWO, "plus", ["1"]), ("CP", "B_3528-21W", [("+", ""), ("-", "")], "plus", ["+"]),
    ("CP", "B_3528-21W", TWO, "check", []), ("C", "E5-10,5", TWO, "check", []), ("C", "E5", [("+", ""), ("-", "")], "plus", ["+"]),
    ("U", "SO8", [(str(i), "") for i in range(1, 9)], "pin1", ["1"]), ("U", "X", [("A", ""), ("B", ""), ("C", "")], "check", []),
    ("Q", "SOT23", [("B", ""), ("C", ""), ("E", "")], "check", []), ("X", "X", TWO, "check", ["1"]), ("X", "1X01", [("1", "")], "none", []),
])
def test_polarity(kind, fp, pads, kind_want, pads_want):
    p = e.polarity(kind, pads, fp)
    assert (p["type"], p["pads"]) == (kind_want, pads_want)


def part(ref, value, kind="R", side="top", x=0, y=0, dnp=False, tht=False, pkg="0603"):
    return dict(ref=ref, raw=value, value=e.format_value(kind, value), kind=kind, pkg=pkg, side=side, x=x, y=y, dnp=dnp, tht=tht)


def refs(order):
    return [s["part"] for sec in order["sections"] for s in sec["steps"] if "part" in s]


def test_same_value_goes_in_a_row_and_nearest_first():
    ps = [part("R1", "10k", x=0), part("R2", "1k", x=1), part("R3", "10k", x=9), part("R4", "10k", x=2), part("R5", "1k", x=5)]
    assert [p["ref"] for p in e.sort_parts(ps)] == ["R2", "R5", "R1", "R4", "R3"]


def test_default_order_covers_everything_once():
    ps = [part("R1", "10k"), part("R2", "1k", side="bottom"), part("J1", "pins", "J", tht=True), part("R9", "1k", dnp=True)]
    assert refs(e.build_orders(ps, {})[0]) == ["R1", "R2", "J1"]


def test_forgotten_part_is_appended(capsys):
    ps = [part("R1", "10k"), part("R2", "1k")]
    o = e.build_orders(ps, {"orders": [{"name": "x", "sections": [{"title": "a", "parts": "R1"}]}]})[0]
    assert refs(o) == ["R1", "R2"] and o["sections"][-1]["title"] == "Остальное"
    assert "R2" in capsys.readouterr().err


@pytest.mark.parametrize("section", [
    {"parts": "R1 R7"}, {"parts": "R1 R1"}, {"parts": "R9"}, {"parts": "R1", "after_part": {"R2": []}},
    {"parts": "R1", "before": [{"type": "warn", "focus": ["R77.1"]}]}, {"parts": "R1", "after": [{"type": "oops"}]},
])
def test_bad_settings_are_refused(section):
    ps = [part("R1", "10k"), part("R2", "1k"), part("R9", "1k", dnp=True)]
    with pytest.raises(ValueError):
        e.build_orders(ps, {"orders": [{"name": "x", "sections": [{"title": "a", **section}]}]})


def test_dump_is_safe_inside_script():
    s = e.dump({"a": "</script><script>alert(1)</script>"})
    assert "</" not in s


def test_project_list_keeps_owner_lines(tmp_path):
    f = tmp_path / e.LIST
    e.add_to_list(str(tmp_path), "A/b c", "one", "Первая")
    f.write_text(f.read_text(encoding="utf-8").replace("Первая", "Моё имя"), encoding="utf-8")
    e.add_to_list(str(tmp_path), "A/b c", "one", "Первая")
    e.add_to_list(str(tmp_path), "Z", "two", "Вторая")
    head, items = e.read_call(str(f), "SOLDER_PROJECTS")
    assert head == e.LIST_HEAD
    assert [(i["title"], i["folder"], i["board"]) for i in items] == [("Моё имя", "A/b c", "one"), ("Вторая", "Z", "two")]


@pytest.mark.parametrize("focus,side,ok", [("R1.1", "top", True), ("R1.7", "top", False), ("R1.1", "bottom", False), ("J1.1", "bottom", True)])
def test_focus_must_exist_on_that_side(focus, side, ok):
    known = {"R1": dict(side="top", pads=[dict(n="1")]), "J1": dict(side="top", pads=[dict(n="1", h=1.0)])}
    n = dict(type="info", title="t", focus=[focus], side=side)
    if ok:
        e.make_note(n, "x", known)
    else:
        with pytest.raises(ValueError):
            e.make_note(n, "x", known)
