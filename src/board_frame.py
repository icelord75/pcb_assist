"""What the main window shows of a board: the outline alone, or together with the parts that still lie beside it."""


def frame(bounds, parts, alone=False):
    """[x, y, width, height] around the board and all parts, None when the board itself is enough.

    A connector that only hangs over the edge is no part beside the board. alone: leave out the parts, unless there is no outline.
    """
    x, y, w, h = bounds
    drawn = w > 0 and h > 0
    boxes = [part['box'] for part in parts.values()]
    if drawn and (alone or not any(r < x or l > x+w or b < y or t > y+h for l, t, r, b in boxes)):
        return None
    if drawn:
        boxes.append([x, y, x+w, y+h])
    if not boxes:
        return None
    left, top, right, bottom = (pick(values) for pick, values in zip((min, min, max, max), zip(*boxes)))
    return [left, top, right-left, bottom-top]
