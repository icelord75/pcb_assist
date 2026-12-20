import ast
import re

from project_paths import SRC
from ui_language import catalog, translate


def test_catalog():
    data = catalog()
    for en, pair in data.items():
        assert len(pair) == 2
        for value in pair:
            assert value.strip() and value.count('\n') == en.count('\n'), en
            assert sorted(re.findall(r'{[^}]+}', en)) == sorted(re.findall(r'{[^}]+}', value)), en
    for path in SRC.glob('*.py'):
        for call in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if not isinstance(call, ast.Call) or len(call.args) != 2:
                continue
            if getattr(call.func,'id',getattr(call.func,'attr','')) != 't':
                continue
            en = call.args[1]
            assert not isinstance(en, ast.JoinedStr), (path, call.lineno)
            if isinstance(en, ast.Constant) and en.value not in ('en', '.'):
                assert en.value in data, (path, en.value)


def test_wizard_language():
    assert [translate(lang,'Мастер','Wizard') for lang in ('RU','EN','DE','ZH')] == [
        'Мастер','Wizard','Assistent','向导']
    assert translate('DE','Новый текст','New text') == 'New text'


def test_table_headers():
    ru = ['Цепь', 'Класс', 'Мин.', 'Цель', 'Уже цели, мм']
    en = ['Net', 'Class', 'Min', 'Target', 'Below, mm']
    assert translate('RU', ru, en) == ru
    assert translate('EN', ru, en) == en
    assert translate('DE', ru, en) == ['Netz', 'Klasse', 'Min.', 'Ziel', 'Unter Ziel, mm']
    assert translate('ZH', ru, en) == ['网络', '类别', '最小值', '目标', '低于目标的长度，mm']
    assert translate('ZH', ['Цепь', 'Класс KiCad', 'Роль'], ['Net', 'KiCad class', 'Role'])[1] == 'KiCad 类别'
    assert translate('DE', ['мА', 'А/мм²'], ['mA', 'A/mm²']) == ['mA', 'A/mm²']
    assert translate('DE', ['Нагрузка', 'мА'], ['Electrical load', 'mA']) == ['Elektrische Last', 'mA']
    assert translate('ZH', ['Нагрузка', 'мА'], ['Electrical load', 'mA']) == ['电气负载', 'mA']
