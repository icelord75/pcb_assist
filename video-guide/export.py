"""Export the planned chapter lists and opening captions with Python 3."""
import csv
from datetime import datetime
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
LANGS = ('ru', 'en', 'de', 'zh-Hans')


def load(name, columns):
    with (ROOT/name).open(encoding='utf-8', newline='') as stream:
        table = csv.DictReader(stream, delimiter='\t')
        if table.fieldnames != [*columns, *LANGS]:
            raise ValueError(f'{name}: unexpected columns')
        rows = list(table)
    for number, row in enumerate(rows, 2):
        if None in row or not all(value and value.strip() for value in row.values()):
            raise ValueError(f'{name}:{number}: missing or extra field')
    return rows


def seconds(value):
    if not re.fullmatch(r'[0-9]{2}:[0-5][0-9]', value):
        raise ValueError(f'Expected MM:SS, got {value!r}')
    return 60 * int(value[:2]) + int(value[3:])


def timestamp(value):
    hours, rest = divmod(seconds(value), 3600)
    return f'{hours:02}:{rest//60:02}:{rest%60:02},000'


def render(chapters, cues):
    starts = [seconds(row['start']) for row in chapters]
    if len(starts)<2 or starts[0]!=0 or any(a>=b for a,b in zip(starts,starts[1:])):
        raise ValueError('Chapters must start at zero and increase')
    previous = 0
    for row in cues:
        start, end = seconds(row['start']), seconds(row['end'])
        if not previous <= start < end <= starts[1]:
            raise ValueError(f"Overlapping cue or outside opening: {row['shot']}")
        previous = end
    if not cues:
        raise ValueError('Missing opening captions')
    files = {}
    for lang in LANGS:
        files[f'chapters.{lang}.txt'] = ''.join(
            f"{row['start']} {row[lang]}\n" for row in chapters)
        files[f'opening.{lang}.srt'] = '\n'.join(
            f"{i}\n{timestamp(row['start'])} --> {timestamp(row['end'])}\n{row[lang]}\n"
            for i,row in enumerate(cues,1))
    return files


if __name__ == '__main__':
    files = render(load('chapters.tsv',['start']), load('opening.tsv',['start','end','shot']))
    output = Path.home()/'tmp'/'pcb-assist-video'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    output.mkdir(parents=True)
    for name, text in files.items():
        (output/name).write_text(text,encoding='utf-8')
    print(output)
