import ast
import base64
import hashlib
import re
from pathlib import Path

from circuits_report import LABELS
from crash_report import HINTS
from dfm import RULE_NAMES
from html_ui import SCRIPT, page, tr, words
from project_paths import ROOT, SRC
from solder_export import BUNDLED, catalog_root


def test_report_labels():
    labels = words()
    for ru, en in [*HINTS.values(), *LABELS.values()]:
        assert 'data-local=' in tr(ru, en)
    for value in RULE_NAMES.values():
        assert value.split(' / ')[1] in labels
    for path in [*SRC.glob('*.py'), ROOT/'video-guide/review_zh.py']:
        tree = ast.parse(path.read_text(encoding='utf8'))
        # tht_text has its own tr(lang, key) with separate translations
        if path.name == 'tht_text.py' or any(isinstance(n, ast.ImportFrom) and n.module == 'tht_text'
                                             for n in ast.walk(tree)):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or len(node.args) != 2:
                continue
            if getattr(node.func, 'id', '') not in ('tr','attribute'):
                continue
            if isinstance(node.args[1], ast.Constant):
                en = node.args[1].value
                assert len(labels[en]) == 2 and all(labels[en]), (path, en)


def test_restricted_report():
    html = page("""<meta content="default-src 'none';"><style></style>""" +
                tr('<script>', 'Vias'), 'DE', restricted=True)
    digest = base64.b64encode(hashlib.sha256(SCRIPT.encode()).digest()).decode()
    assert f"script-src 'sha256-{digest}'" in html
    assert re.findall(r'<script>(.*?)</script>', html, re.S) == [SCRIPT]
    assert 'data-initial="de"' in html and '&lt;script&gt;' in html


def test_existing_catalog(tmp_path):
    old = tmp_path/'solder-catalog'
    old.mkdir()
    (old/'solder.html').write_text('old')
    new = catalog_root(BUNDLED,tmp_path)
    assert new != old and new.parent == tmp_path
    assert (old/'solder.html').read_text() == 'old'
    assert catalog_root(old,tmp_path) == old
