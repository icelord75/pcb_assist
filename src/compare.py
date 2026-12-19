"""Compare completed assist.py runs. Fail closed on different footprints and nets."""
import argparse
from collections import Counter
import json
from pathlib import Path


def identity(board):
    return {r:(f['fp'],f['value'],Counter((p[0],p[1]) for p in f['pads']))
            for r,f in board['parts'].items() if f['pads']}


def rank(data):
    board=data['active']
    checks=board['drc']
    missing=sum(n not in board['nets'] for n in data['watch'])
    invalid=(len(board['issues'])+checks['errors']+checks['opens']+
             (checks['parity'] or 0)+missing)
    lengths=sum(board['nets'].get(n,[0])[0] for n in data['watch'])
    distances=sum(p['mm'] for p in board['pairs'].values())
    return (invalid, checks['parity'] is None, round(distances,3), round(lengths,3),
            len(board['vias']),board['length'])


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('runs',nargs='+',type=Path)
    data={run:json.loads((run/'metrics.json').read_text()) for run in p.parse_args().runs}
    first=next(iter(data.values()))
    for name,run in data.items():
        if (identity(run['active'])!=identity(first['active']) or run['watch']!=first['watch']
                or run['fixed']!=first['fixed'] or
                {r:(v['pair'],v['limit']) for r,v in run['active']['pairs'].items()}!=
                {r:(v['pair'],v['limit']) for r,v in first['active']['pairs'].items()}):
            p.error(f'{name} — другие детали, цепи или ограничения')
    print('Вариант | нарушения и недостающие цепи | нет схемы | расстояния | контрольные цепи | переходы | медь')
    for name in sorted(data,key=lambda r:rank(data[r])):
        print(name,*rank(data[name]),sep=' | ')
    return int(all(rank(run)[0] for run in data.values()))


if __name__=='__main__':
    raise SystemExit(main())
