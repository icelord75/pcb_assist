#!/usr/bin/env python3
"""Route a two-layer KiCad board on a 0.05 mm grid in a new directory."""
import argparse
from collections import defaultdict
from datetime import date
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys

from board_outline import Outline
import contacts
from assist import snapshot
from place import k, box, xy

STEP = .05
LAYERS = {0: k.F_Cu, 2: k.B_Cu}
DEFAULTS = dict(width_mm=.10, gap_mm=.20, via_mm=.50, drill_mm=.20,
                edge_mm=.20, passes=350, offsets={}, contact_refs=[], contact_retry=False)


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def pair(value):
    return isinstance(value, list) and len(value) == 2 and all(map(number, value))


def settings(raw):
    if not isinstance(raw, dict):
        raise ValueError('Expected a grid2 JSON object')
    extra = raw.keys() - DEFAULTS.keys() - {'origin'}
    if extra:
        raise ValueError(f'Unknown grid2 options: {sorted(extra)}')
    cfg = {**DEFAULTS, **raw}
    for key, limit in [('width_mm', 2), ('gap_mm', 1), ('via_mm', 2),
                       ('drill_mm', 2), ('edge_mm', 2)]:
        value = cfg[key]
        if not number(value) or not 0 < value <= limit:
            raise ValueError(f'{key}: expected 0 < value <= {limit}')
    if cfg['drill_mm'] >= cfg['via_mm'] or cfg['edge_mm'] < STEP:
        raise ValueError('Require drill_mm < via_mm and edge_mm >= 0.05')
    if round(cfg['drill_mm']*1e6) == 0 or round(cfg['via_mm']*1e6) <= round(cfg['drill_mm']*1e6):
        raise ValueError('Unrepresentable drill or annular ring')
    if cfg['width_mm'] < .001 or not math.isclose(round(cfg['width_mm']*1000), cfg['width_mm']*1000, abs_tol=1e-8):
        raise ValueError('width_mm must be a multiple of 0.001 mm')
    if type(cfg['passes']) is not int or not 1 <= cfg['passes'] <= 10000:
        raise ValueError('passes must be an integer from 1 to 10000')
    if 'origin' in cfg and not pair(cfg['origin']):
        raise ValueError('Expected origin [x,y]')
    if not isinstance(cfg['offsets'], dict) or not all(map(pair, cfg['offsets'].values())):
        raise ValueError('Expected offsets {"REF.pin":[dx,dy]}')
    refs = cfg['contact_refs']
    if not isinstance(refs,list) or not all(isinstance(x,str) and x for x in refs) or len(set(refs))!=len(refs):
        raise ValueError('Expected contact_refs list of unique footprint references')
    if type(cfg['contact_retry']) is not bool or (cfg['contact_retry'] and not refs):
        raise ValueError('contact_retry requires a boolean and contact_refs when enabled')
    return cfg


def export(board, cfg, stream, *, pending=()):
    if board.GetCopperLayerCount() != 2:
        raise ValueError('grid2 requires exactly two copper layers')
    if len(board.GetTracks()):
        raise ValueError('Expected an unrouted board')
    zones = list(board.Zones())
    for fp in board.GetFootprints():
        zones.extend(fp.Zones())
    masks = contacts.windows(board,cfg.get('contact_refs',[]))
    if any(z.GetIsRuleArea() and (z.GetDoNotAllowVias() or z.GetDoNotAllowTracks())
           and not contacts.generated(z,masks)
           for z in zones):
        raise ValueError('Track/via keepouts are unsupported by grid2')
    outline = Outline(board).require()
    poly, bounds = outline.poly, outline.bounds
    origin = cfg.setdefault('origin', [math.floor(v*20)/20 for v in bounds[:2]])
    limits = [round(v-origin[i%2], 6) for i, v in enumerate(bounds)]

    def ticks(pt):
        return [(v-o)*20 for v, o in zip(pt, origin)]

    def emit(*fields):
        print(*fields, file=stream)

    emit(limits[0], limits[2], limits[1], limits[3])
    outline.emit(origin, emit)
    if cfg.get('contact_retry'):
        emit('contact_retry')
    contacts.emit_windows(board,cfg,emit,ticks)
    nets = defaultdict(list)
    used = set()
    for fp in board.GetFootprints():
        if fp.GetReference() in pending:
            continue
        for pad in fp.Pads():
            name = pad.GetNetname()
            ref = fp.GetReference()+'.'+pad.GetNumber()
            if any(c.isspace() for c in ref+name):
                raise ValueError(f'Whitespace in pad or net: {ref} {name}')
            if pad.GetAttribute() == k.PAD_ATTRIB_PTH:
                layer = 3
            elif pad.GetAttribute() == k.PAD_ATTRIB_NPTH:
                layer = 3
                if name:
                    raise ValueError(f'NPTH with a net: {ref}')
            elif pad.IsOnLayer(k.F_Cu) != pad.IsOnLayer(k.B_Cu):
                layer = 0 if pad.IsOnLayer(k.F_Cu) else 2
            else:
                raise ValueError(f'Unsupported pad layers: {ref}')
            rect = box(pad)
            emit('s', pad.GetNetCode() or -1, 0, layer, *ticks(rect[:2]),
                 *ticks(rect[2:]), 0, 1, 0)
            if not name:
                continue
            if ref in cfg['offsets']:
                if ref in used:
                    raise ValueError(f'Ambiguous pad offset: {ref}')
                used.add(ref)
            delta = cfg['offsets'].get(ref, (0, 0))
            i, j = map(round, ticks([v+d for v, d in zip(xy(pad), delta)]))
            pt = point(origin, i, j)
            if not (pad.HitTest(pt) and poly.Contains(pt)):
                raise ValueError(f'Anchor outside pad or board: {ref}. Check offsets and origin')
            nets[name].append((pad.GetNetCode(), i, j, layer, ref))
    unused = cfg['offsets'].keys() - used
    if unused and not pending:
        raise ValueError(f'Unknown pad offsets: {sorted(unused)}')
    for name, pads in sorted(nets.items()):
        if len(pads) > 1:
            emit('n', pads[0][0], 0, name)
            for _, x, y, z, ref in pads:
                emit('p', x, y, z, ref)


def point(origin, x, y):
    return k.VECTOR2I(round(origin[0]*1e6)+50000*x, round(origin[1]*1e6)+50000*y)


def apply(board, cfg, lines):
    for row in lines:
        net, width, *coords = row.split()
        if len(coords) % 3 or not board.FindNet(net):
            raise ValueError('Malformed grid2 path')
        prev = None
        for i in range(0, len(coords), 3):
            x, y, z = map(int, coords[i:i+3])
            pos = point(cfg['origin'], x, y)
            if z == 3:
                obj = k.PCB_VIA(board)
                obj.SetPosition(pos)
                obj.SetLayerPair(k.F_Cu, k.B_Cu)
                obj.SetWidth(k.FromMM(cfg['via_mm']))
                obj.SetDrill(k.FromMM(cfg['drill_mm']))
                prev = None
            else:
                layer = LAYERS[z]
                if prev is None:
                    prev = (layer, pos)
                    continue
                if layer != prev[0]:
                    raise ValueError('Layer change without via')
                obj = k.PCB_TRACK(board)
                obj.SetLayer(layer)
                obj.SetStart(prev[1])
                obj.SetEnd(pos)
                obj.SetWidth(int(width)*1000)
                prev = (layer, pos)
            obj.SetNet(board.FindNet(net))
            board.Add(obj)


def route(args):
    src = args.board.resolve()
    rules = args.config or src.with_name('grid2.json')
    cfg = settings(json.loads(rules.read_text()) if args.config or rules.exists() else {})
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    pcb = snapshot(src, out)
    for ext in ('*.kicad_sym', '*.kicad_wks'):
        for f in src.parent.glob(ext):
            if not (out/f.name).exists():
                shutil.copy2(f, out/f.name)
    board = k.LoadBoard(str(pcb))
    if board.GetCopperLayerCount() != 2:
        raise ValueError('grid2 requires exactly two copper layers')
    tracks = list(board.GetTracks())
    if tracks and not args.reroute:
        raise ValueError('Existing copper. Use --reroute for a full reroute on a copy')
    if any(t.IsLocked() for t in tracks):
        raise ValueError('Locked copper cannot be rerouted')
    for track in tracks:
        board.Delete(track)
    with (out/'input').open('x') as stream:
        export(board, cfg, stream)
    (out/'seed.txt').write_text(str(args.seed)+'\n')
    (out/'grid2.json').write_text(json.dumps(cfg, indent=2, ensure_ascii=False)+'\n')
    binary = out/'router'
    subprocess.run(['g++', '-O3', '-std=c++17', Path(__file__).with_suffix('.cpp'),
                    '-o', binary], check=True)
    command = [binary, out/'paths', str(args.seed), str(round(cfg['width_mm']*1000)),
               *[str(cfg[key]) for key in ('gap_mm','via_mm','drill_mm','edge_mm','passes')]]
    with (out/'input').open() as data, (out/'passes.log').open('x') as log:
        result = subprocess.run(command, stdin=data, stderr=log, timeout=7200)
    if result.returncode:
        with (out/'passes.log').open() as log:
            print(''.join(log.readlines()[:3]).strip(), file=sys.stderr)
        raise ValueError(f'Routing failed ({result.returncode}). See {out/"passes.log"}')
    with (out/'paths').open() as paths:
        apply(board, cfg, paths)
    tag = '.bak-'+date.today().strftime('%Y%m%d')
    shutil.copy2(pcb, str(pcb)+tag+'-grid2')
    pro = pcb.with_suffix('.kicad_pro')
    if pro.exists():
        shutil.copy2(pro, str(pro)+tag+'-grid2')
    contacts.protect_fills(board,cfg)
    k.SaveBoard(str(pcb), board)
    if src.with_suffix('.kicad_pro').exists():
        shutil.copy2(src.with_suffix('.kicad_pro'), pro)
    shutil.copy2(pcb, str(pcb)+tag+'-refill')
    subprocess.run(['kicad-cli','pcb','drc','--refill-zones','--save-board',
                    '--format','json','-o',out/'refill.json',pcb], check=True)
    if cfg['contact_refs']:
        contacts.audit(k.LoadBoard(str(pcb)),cfg,out/'contacts.json')
    profile = json.loads(args.profile.read_text()) if args.profile else {}
    profile['no_smd_drill'] = True
    (out/'profile.json').write_text(json.dumps(profile, indent=2, ensure_ascii=False)+'\n')
    check = subprocess.run([sys.executable,'-B',Path(__file__).with_name('assist.py'),
                            pcb,out/'report','--base',src,'--profile',out/'profile.json'])
    report = out/'report'/'metrics.json'
    if not report.exists():
        raise ValueError('Audit failed, no metrics')
    metrics = json.loads(report.read_text())
    active = metrics['active']
    if active['parts'] != metrics['base']['parts']:
        raise ValueError('Footprint or pad changed')
    print('grid2:',active['drc'], 'seed', args.seed, 'report', out/'report'/'index.html')
    return check.returncode


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('board', type=Path)
    p.add_argument('out', type=Path)
    p.add_argument('--config', type=Path, help='Default: grid2.json next to the board')
    p.add_argument('--profile', type=Path, help='Additional checks in the final audit')
    p.add_argument('--seed', type=int, default=7)
    p.add_argument('--reroute', action='store_true', help='Replace unlocked tracks and vias on the copy')
    args = p.parse_args()
    if not 0 <= args.seed <= 4294967295:
        p.error('seed must be an unsigned 32-bit integer')
    try:
        return route(args)
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        p.exit(1, f'grid2: {error}\n')


if __name__ == '__main__':
    sys.exit(main())
