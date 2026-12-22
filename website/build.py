"""Build in a fresh directory. Never publish the checkout or a runs folder."""
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=False)
for name in ('index.html', 'site.css', 'app.js', 'board.js'):
    shutil.copyfile(HERE / name, out / name)
for name in ('assets/pcb-assist.svg', 'assets/social-preview.png',
             'soldering/solder.html', 'soldering/solder-projects.js',
             'soldering/demo/divider.solder.js',
             *('video-guide/trailers/' + lang + '.mp4' for lang in ('en', 'ru', 'de', 'zh-Hans'))):
    target = out / name
    target.parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(ROOT / name, target)

example = json.loads((HERE / 'divider.json').read_text())
assert example['title'] == 'divider' and example['base']['drc']['opens'] == 5
assert not any(example['active']['drc'].values())
template = (ROOT / 'assets/report.html').read_text()
assert template.count('/*BOARD*/') == 1
data = json.dumps(example, ensure_ascii=False).replace('<', r'\u003c')
(out / 'report.html').write_text(template.replace('/*BOARD*/', data))
