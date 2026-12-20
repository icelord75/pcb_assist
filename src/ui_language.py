"""Desktop language selection. Keep the existing RU/EN pairs as the source."""
from functools import lru_cache
import json
from project_paths import ASSETS

LANGUAGES = ('RU', 'EN', 'DE', 'ZH')


@lru_cache(maxsize=1)
def catalog():
    return json.loads((ASSETS / 'ui-locales.json').read_text(encoding='utf-8'))


def translate(lang, ru, en):
    if lang == 'RU':
        return ru
    if lang in ('DE', 'ZH'):
        if isinstance(en, list):
            return [translate(lang, r, e) for r, e in zip(ru, en, strict=True)]
        pair = catalog().get(en)
        if pair:
            return pair[int(lang == 'ZH')]
    return en
