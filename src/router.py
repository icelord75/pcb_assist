"""Freerouting backend. Only runs on a disposable copy made by assist.py."""
import collections
import os
from pathlib import Path
import subprocess
import pcbnew as k
from board_outline import Outline
from freeze import capture, verify


def trim(board, limit):
    # One pass. Removing a track can invalidate previously obtained SWIG objects.
    pads = [p for f in board.GetFootprints() for p in f.Pads()]
    tracks = list(board.GetTracks())
    vias = [t for t in tracks if t.GetClass() == 'PCB_VIA']
    lines = [t for t in tracks if t.GetClass() != 'PCB_VIA']
    ends = collections.Counter((t.GetNetCode(), t.GetLayer(), p.x, p.y)
                               for t in lines for p in (t.GetStart(), t.GetEnd()))
    remove = []
    for t in lines:
        if t.IsLocked() or t.GetLength() > k.FromMM(limit):
            continue
        for p in (t.GetStart(), t.GetEnd()):
            net = t.GetNetCode()
            if ends[net, t.GetLayer(), p.x, p.y] > 1:
                continue
            if any(a.GetNetCode() == net and a.IsOnLayer(t.GetLayer()) and a.HitTest(p)
                   for a in pads + vias):
                continue
            remove.append(t)
            break
    for t in remove:
        board.Remove(t)


def pour(board, spec):
    layer = board.GetLayerID(spec['layer'])
    net = board.FindNet(spec['net'])
    if not net or layer not in board.GetEnabledLayers().CuStack():
        raise ValueError('Unknown net or copper layer for pour')
    if any(z.GetLayer() == layer and z.GetNetname() == spec['net'] for z in board.Zones()):
        raise ValueError('Pour already exists. Start with the unfilled placement.')
    z = k.ZONE(board)
    z.SetLayer(layer)
    z.SetNet(net)
    z.SetLocalClearance(k.FromMM(spec['gap']))
    z.SetMinThickness(k.FromMM(spec['min_width']))
    z.SetPadConnection(k.ZONE_CONNECTION_THERMAL)
    material = Outline(board).inset(spec['margin'])
    outline = z.Outline()
    for i in range(material.OutlineCount()):
        outline.AddOutline(material.COutline(i))
        for j in range(material.HoleCount(i)):
            outline.AddHole(material.CHole(i,j), i)
    board.Add(z)


def locked(board):
    def point(p):
        return p.x, p.y
    return {(t.GetNetname(), t.GetLayer(), tuple(sorted([point(t.GetStart()), point(t.GetEnd())])))
            for t in board.GetTracks() if t.IsLocked()}


def protect_smd(board):
    """Block vias over every SMD copper pad in the disposable DSN export only."""
    for f in board.GetFootprints():
        for p in f.Pads():
            if p.GetAttribute() != k.PAD_ATTRIB_SMD:
                continue
            rect = p.GetBoundingBox()
            z = k.ZONE(board)
            z.SetIsRuleArea(True)
            z.SetLayerSet(k.LSET.AllCuMask(board.GetCopperLayerCount()))
            z.SetDoNotAllowVias(True)
            z.SetDoNotAllowTracks(False)
            z.SetDoNotAllowPads(False)
            z.SetDoNotAllowZoneFills(False)
            z.SetDoNotAllowFootprints(False)
            poly = z.Outline()
            poly.NewOutline()
            for x, y in ((rect.GetX(), rect.GetY()), (rect.GetRight(), rect.GetY()),
                         (rect.GetRight(), rect.GetBottom()), (rect.GetX(), rect.GetBottom())):
                poly.Append(x,y)
            board.Add(z)


def route(pcb, cfg, jar, strategy=None):
    folder = pcb.parent / 'route'
    folder.mkdir()
    dsn, ses = folder/'board.dsn', folder/'board.ses'
    board = k.LoadBoard(str(pcb))
    before = locked(board)
    names = cfg.get('frozen_nets', [])
    frozen = capture(board, names, require_locks=True) if names else None
    export_board = board
    if cfg.get("no_smd_drill"):
        export_board = k.LoadBoard(str(pcb))
        protect_smd(export_board)
    if not k.ExportSpecctraDSN(export_board, str(dsn)):
        raise RuntimeError('DSN export failed')
    command = ['java', '-Xmx5g', '-Djava.awt.headless=true',
               '-jar', str(jar), '-de', str(dsn), '-do', str(ses), '-l', 'en',
               '--router.autorouter.max_passes='+str(int(cfg.get('passes', 100))),
               '--router.optimizer.enabled=false', '--router.optimizer.max_threads=1']
    for key, value in [('autorouter.fallback_strategies', strategy or cfg.get('strategies')),
                       ('neck_width_um', cfg.get('neck_um')),
                       ('autorouter.priority_net_classes', cfg.get('priority'))]:
        if value:
            command.append(f'--router.{key}={value}')
    env = dict(os.environ, FREEROUTING__USAGE_AND_DIAGNOSTIC_DATA__DISABLE_ANALYTICS='true')
    with (folder/'freerouting.log').open('x') as log:
        subprocess.run(command, env=env, stdout=log, stderr=subprocess.STDOUT,
                       check=True, timeout=14400, cwd=folder)
    if not ses.is_file() or not k.ImportSpecctraSES(board, str(ses)):
        raise RuntimeError('SES import failed')
    if frozen:
        verify(board, frozen)
    if cfg.get('drop_stubs_mm'):
        trim(board, cfg['drop_stubs_mm'])
    if 'via' in cfg:
        rule = cfg['via']
        for t in board.GetTracks():
            if (t.GetClass() == 'PCB_VIA' and not t.IsLocked()
                    and t.GetDrillValue() > k.FromMM(rule['over_drill_mm'])
                    and t.GetWidth(k.F_Cu) < k.FromMM(rule['below_mm'])):
                t.SetDrill(k.FromMM(rule['new_drill_mm']))
    if 'pour' in cfg:
        pour(board, cfg['pour'])
    k.ZONE_FILLER(board).Fill(board.Zones())
    if before - locked(board):
        raise RuntimeError('Locked tracks changed')
    if frozen:
        verify(board, frozen)
    k.SaveBoard(str(pcb), board)
    if frozen:
        verify(k.LoadBoard(str(pcb)), frozen)
