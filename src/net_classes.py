"""Net classes as KiCad applies them.

A project may leave fields of a class out. The net then takes them from its next class, and its class is
called 'Power,Default', a name that the project file does not contain.
"""
import json


def written(project):
    """{name: fields} as the project file has them."""
    if not project.exists():
        return {}
    settings = json.loads(project.read_text()).get('net_settings') or {}
    return {c['name']:{key:v for key,v in c.items() if v is not None} for c in settings.get('classes') or []}


def table(board, project):
    """{class name of a net: its fields in mm}, with clearance and track_width always given."""
    if not project.exists():
        return {}
    classes = written(project)
    for net in board.GetNetInfo().NetsByNetcode().values():
        row = classes.setdefault(str(net.GetNetClassName()),{})
        used = net.GetNetClassSlow()
        # KiCad answers -1 for a field that no class of the net has.
        row.setdefault('clearance',max(0,used.GetClearance())/1e6)
        row.setdefault('track_width',max(0,used.GetTrackWidth())/1e6)
    # A class without nets needs no fields of its own, but callers read every row.
    base = classes.get('Default',{})
    for row in classes.values():
        for field in ('clearance','track_width'):
            row.setdefault(field,base.get(field,0))
    return classes


def member(name, wanted):
    """Whether a net of the class name, simple or composite, belongs to one of the wanted classes."""
    return name in wanted or any(part in wanted for part in str(name).split(','))


def main(name):
    """The class to show for a net: the first of a composite name has the highest priority."""
    return str(name).partition(',')[0]
