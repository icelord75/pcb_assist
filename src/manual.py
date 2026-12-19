"""Placement drafts. The GUI uses board coordinates in mm, even on the mirrored side."""
import copy


def pose(part):
    return dict(xy=list(part['xy']), turns=0, lock=False)


def render_part(data, ref, edit):
    """Transform a fresh copy of the original footprint, including drilled pads."""
    part = data['parts'][ref]
    ox, oy = part['xy']
    x, y = edit['xy']
    turns = edit['turns']

    def point(u, v):
        a, b = u-ox, v-oy
        for _ in range(turns):
            a, b = b, -a
        return [x+a, y+b]

    left, top, right, bottom = part['box']
    a, b = point(left, top)
    c, d = point(right, bottom)
    part.update(xy=[x,y], box=[min(a,c), min(b,d), max(a,c), max(b,d)],
                angle=(part['angle'] + 90*turns) % 360)
    for pad in part['pads']:
        pad[2:4] = point(*pad[2:4])
        pad[6] += 90*turns
    for shape in data['pad_shapes'][ref]:
        for rings in shape['layers'].values():
            for ring in rings:
                ring[:] = [point(*p) for p in ring]


def draft(base, edits):
    data = dict(base, parts=base['parts'].copy(), pad_shapes=base['pad_shapes'].copy())
    for ref, edit in edits.items():
        for key in ('parts', 'pad_shapes'):
            data[key][ref] = copy.deepcopy(base[key][ref])
        render_part(data, ref, edit)
    return data
