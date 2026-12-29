"""Local stdio tools for PCB Assist."""

import argparse
from importlib.util import find_spec
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Annotated, Any


def inspect(source, run):
    from assist import k, view

    board = k.LoadBoard(str(source))
    data = view(board, {})
    nets = {pad[1] for part in data['parts'].values() for pad in part['pads'] if pad[1]}
    nets.update(name for name in data['nets'] if name)
    report = run / 'analysis.json'
    report.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    return dict(
        board=str(source), copper_layers=board.GetCopperLayerCount(),
        bounds_mm=data['bounds'], footprints=len(data['parts']), nets=len(nets),
        track_segments=len(data['traces']), vias=len(data['vias']),
        track_length_mm=data['length'], issues=data['issues'][:50], repeated_references=data.get('repeats',[]), lost_gaps=data.get('gaps',[]),
        issue_count=len(data['issues']), report=str(report),
    )


def check(source, run, profile):
    from fabrication import export, profiles

    available = [item['id'] for item in profiles()]
    if profile not in available:
        raise ValueError(f'Unknown DFM profile {profile!r}. Available: {", ".join(available)}')
    data = export(source, run / 'dfm', profile, dfm_only=True)
    report = run / 'dfm' / 'report.json'
    return dict(
        board=str(source), profile=profile, complete=data['complete'],
        errors=len(data['errors']), warnings=len(data['warnings']),
        findings=data['findings'][:50], finding_count=len(data['findings']),
        missing_limits=data.get('missing', []), assumptions=data.get('assumptions', []),
        report=str(report), html_report=str(report.with_name('dfm.html')),
    )


def route(source, run, seed, reroute, smooth):
    from grid2 import route as grid_route

    # GUI checkpoint variables apply to a specific run and must not leak here.
    for name in ('PCB_PAUSE', 'PCB_PREVIOUS'):
        os.environ.pop(name, None)
    output = run / 'grid2'
    status = grid_route(argparse.Namespace(
        board=source, out=output, seed=seed, reroute=reroute, smooth=smooth,
        config=None, profile=None,
    ))
    metrics_path = output / 'report' / 'metrics.json'
    html_report = metrics_path.with_name('index.html')
    if status not in (0, 2) or not html_report.is_file():
        raise RuntimeError(f'Grid 2 audit did not complete (exit {status})')
    metrics = json.loads(metrics_path.read_text(encoding='utf-8'))
    active = metrics['active']
    return dict(
        source=str(source), board=str(output / source.name), seed=seed,
        audit_passed=status == 0, before_drc=metrics['base']['drc'], drc=active['drc'],
        track_widths=active.get('widths',{}), track_length_mm=active['length'], vias=len(active['vias']),
        issue_count=len(active['issues']), issues=active['issues'][:50],
        repeated_references=active.get('repeats',[]), lost_gaps=active.get('gaps',[]),
        report=str(metrics_path), html_report=str(html_report),
    )


def worker(operation):
    handlers = {'inspect': inspect, 'check': check, 'route': route}
    request = json.load(sys.stdin)
    run = Path.cwd()
    try:
        response = {'result': handlers[operation](Path(request.pop('board')), run, **request)}
    except ImportError as error:
        response = {'error': f'{error} in KiCad Python ({sys.executable}). '
                             'Choose the interpreter with pcbnew using --kicad-python.'}
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as error:
        response = {'error': str(error)}
    (run / 'result.json').write_text(json.dumps(response, ensure_ascii=False), encoding='utf-8')


def server(runs, kicad_python):
    import anyio
    from mcp.server.fastmcp import FastMCP
    from mcp.server.fastmcp.exceptions import ToolError
    from mcp.types import ToolAnnotations
    from pydantic import Field

    mcp = FastMCP('PCB Assist', instructions='Inspect saved KiCad boards and route two-layer copies.')

    async def run(operation, board, **options):
        source = Path(board).expanduser().resolve()
        if source.suffix != '.kicad_pcb' or not source.is_file():
            raise ToolError(f'Expected an existing .kicad_pcb file: {source}')
        runs.mkdir(parents=True, exist_ok=True)
        output = Path(tempfile.mkdtemp(prefix=f'{operation}-', dir=runs))
        log_path = output / 'worker.log'
        request = json.dumps(dict(board=str(source), **options)).encode('ascii')
        try:
            with log_path.open('wb') as log:
                process = await anyio.run_process(
                    [kicad_python, '-B', str(Path(__file__).resolve()), '--worker', operation],
                    input=request, cwd=output, stdout=log, stderr=subprocess.STDOUT, check=False,
                )
        except OSError as error:
            raise ToolError(f'Cannot start KiCad Python ({kicad_python}): {error}') from error
        response = output / 'result.json'
        if process.returncode or not response.is_file():
            raise ToolError(f'PCB Assist worker exited with code {process.returncode}. Log: {log_path}')
        data = json.loads(response.read_text(encoding='utf-8'))
        if 'error' in data:
            raise ToolError(f'{data["error"]}. Log: {log_path}')
        return dict(data['result'], run_directory=str(output))

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False,
    ))
    async def inspect_board(board: str) -> dict[str, Any]:
        """Summarize a saved .kicad_pcb. Paths are absolute or relative to the server's working directory."""
        return await run('inspect', board)

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False,
    ))
    async def check_dfm(board: str, profile: str) -> dict[str, Any]:
        """Run DRC and DFM on a snapshot using a fabrication profile ID, e.g. rezonit-2-18-adv."""
        return await run('check', board, profile=profile)

    @mcp.tool(annotations=ToolAnnotations(
        readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False,
    ))
    async def route_board(
        board: str,
        seed: Annotated[int, Field(ge=0, le=4294967295)] = 7,
        reroute: bool = False,
        smooth: bool = False,
    ) -> dict[str, Any]:
        """Run Grid 2 on a two-layer board copy. Set reroute to replace unlocked existing copper on the copy."""
        return await run('route', board, seed=seed, reroute=reroute, smooth=smooth)

    return mcp


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    state = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local' / 'state')
    parser.add_argument('--runs-dir', type=Path, default=state / 'pcb-assist' / 'runs')
    parser.add_argument('--kicad-python', default=os.environ.get('PCB_ASSIST_KICAD_PYTHON'),
                        help='Python interpreter with the KiCad pcbnew module')
    parser.add_argument('--worker', choices=('inspect', 'check', 'route'), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker(args.worker)
    else:
        kicad_python = args.kicad_python
        if kicad_python:
            kicad_python = str(Path(kicad_python).expanduser().resolve())
        else:
            kicad_python = sys.executable
            if sys.platform.startswith('linux') and not find_spec('pcbnew'):
                kicad_python = '/usr/bin/python3'
        server(args.runs_dir.expanduser().resolve(), kicad_python).run(transport='stdio')


if __name__ == '__main__':
    main()
