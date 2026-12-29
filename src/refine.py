"""Try rotations and exchanges within approved groups of equal footprint slots."""
from escape_check import checked
from board_outline import Outline, protected
import itertools
import math
from collections import defaultdict
from place import publish_pose, xy, position, box
from references import display_refs


def tree(points):
    """Prim's MST on projected pad centres. This is an estimate, never copper length."""
    if len(points) < 2:
        return 0.0
    pending = points[1:]
    last = points[0]
    best = [math.inf]*len(pending)
    total = 0
    while pending:
        for i, p in enumerate(pending):
            best[i] = min(best[i], math.dist(p, last))
        j = best.index(min(best))
        total += best.pop(j)
        last = pending.pop(j)
    return total


@checked
def refine(board, cfg, probe=None):
    fps = dict(display_refs(board))
    nets = defaultdict(list)
    outline = Outline(board)
    pinned = protected(board, cfg, outline) if outline.rings else set()
    groups = [[name for name in g if name not in pinned] for g in cfg.get('groups', [])]
    excluded = set(cfg.get('planes', []))
    by_ref = defaultdict(set)
    for name, fp in fps.items():
        for p in fp.Pads():
            net = p.GetNetname()
            if net and net not in excluded:
                nets[net].append(p)
                by_ref[name].add(net)
    def score(names):
        relevant = set.union(*(by_ref[r] for r in names))
        return sum(tree([xy(p) for p in nets[n]])*cfg.get('weights', {}).get(n, 1)
                   for n in sorted(relevant))
    def pose(fp):
        return (*xy(fp), fp.GetOrientationDegrees())
    def fit(fp, slot):
        # Swapping the same library id is insufficient for locally edited footprints.
        return all(abs(x-y) < 1e-5 for x,y in zip(box(fp),slot))
    seen = set(cfg.get('place', {})) | set(cfg.get('fixed', {}))
    for group in groups:
        for name in group:
            f = fps[name]
            if name in seen or f.IsLocked() or any(p.GetDrillSize().x for p in f.Pads()):
                raise ValueError(f'{name}: locked, drilled, or duplicate group')
            seen.add(name)
    moves = []
    for iteration in range(5):
        changed = False
        for group in groups:
            for names in itertools.chain(itertools.combinations(group, 1),
                                         itertools.combinations(group, 2)):
                parts = [fps[r] for r in names]
                if len({((str(f.GetFPID().GetLibNickname()), str(f.GetFPID().GetLibItemName())), f.IsFlipped()) for f in parts}) != 1:
                    continue
                old = [pose(f) for f in parts]
                slots = [box(f) for f in parts][::-1]
                initial = low = score(names)
                best = old
                for flips in itertools.product((0, 180), repeat=len(parts)):
                    for f, (x,y,a), delta in zip(parts, reversed(old), flips):
                        position(f, x, y, a+delta)
                    if not all(fit(f,b) and outline.fits(b, 0) for f,b in zip(parts,slots)):
                        continue
                    cost = score(names)
                    if cost < low-1e-4 and (not probe or not probe()):
                        low = cost
                        best = [pose(f) for f in parts]
                for f, new in zip(parts,best):
                    position(f,*new)
                if low < initial:
                    for f in parts:
                        publish_pose(board,f)
                    changed = True
                    moves.append(dict(parts=names, gain=round(initial-low,3)))
        if not changed:
            break
    return moves
