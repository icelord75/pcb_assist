"""What a two-layer route has done differently from what the user could expect. It travels with the board in routed-width.json."""
import json
from pathlib import Path

NOTE = 'routed-width.json'
ONE_SIDE = 'one-side'  # the folder with the tries on the single side


def given_up(folder):
    """{side, reason} when the run in `folder` had already left the single side of the board, else None."""
    file = Path(folder)/NOTE if folder else None
    return json.loads(file.read_text(encoding='utf-8')).get('one_side') if file and file.is_file() else None


def one_side(data):
    """(side, vias) when one side was not enough for the tracks of metrics `data`, else None."""
    row = ((data.get('widths') or {}).get('router') or {}).get('one_side')
    return (row['side'], len(data['vias'])) if row else None
