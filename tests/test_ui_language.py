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
