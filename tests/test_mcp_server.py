"""Exercise the three PCB tools through an actual MCP stdio connection."""

import hashlib
import os
from pathlib import Path
import shutil
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_tool_annotations(tmp_path):
    anyio = pytest.importorskip('anyio')
    pytest.importorskip('mcp')
    from src.mcp_server import server

    tools = anyio.run(server(tmp_path, sys.executable).list_tools)
    assert {tool.name for tool in tools} == {'inspect_board', 'check_dfm', 'route_board'}
    for tool in tools:
        read_only = tool.name in {'inspect_board', 'check_dfm'}
        hints = tool.annotations
        assert hints is not None, tool.name
        assert hints.readOnlyHint is read_only, tool.name
        assert hints.destructiveHint is False, tool.name
        assert hints.idempotentHint is read_only, tool.name
        assert hints.openWorldHint is False, tool.name


def test_demo_over_stdio(tmp_path):
    anyio = pytest.importorskip('anyio')
    mcp = pytest.importorskip('mcp')
    pytest.importorskip('pcbnew')
    if not shutil.which('kicad-cli') or not shutil.which('g++'):
        pytest.skip('Integration test requires kicad-cli and g++')
    from mcp.client.stdio import stdio_client

    demo = ROOT / 'examples' / 'divider'
    source = demo / 'divider.kicad_pcb'

    def source_hashes():
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in demo.iterdir() if p.is_file()}

    original = source_hashes()
    installed = os.environ.get('PCB_ASSIST_TEST_EXECUTABLE')
    command = str(Path(installed).resolve()) if installed else sys.executable
    args = [] if installed else ['-B', str(ROOT / 'src' / 'mcp_server.py')]
    interpreter = os.environ.get('PCB_ASSIST_KICAD_PYTHON')
    config = mcp.StdioServerParameters(
        command=command,
        args=[*args, '--runs-dir', str(tmp_path)],
        cwd=str(tmp_path),
        env={'PCB_ASSIST_KICAD_PYTHON': interpreter} if interpreter else None,
    )

    async def exercise(log):
        async with stdio_client(config, errlog=log) as streams, mcp.ClientSession(*streams) as client:
            await client.initialize()
            tools = await client.list_tools()
            assert {tool.name for tool in tools.tools} == {'inspect_board', 'check_dfm', 'route_board'}
            bad = await client.call_tool('inspect_board', {'board': str(source.with_suffix('.txt'))})
            assert bad.isError
            bad = await client.call_tool('route_board', {'board': str(source), 'seed': -1})
            assert bad.isError

            async def call(name, **options):
                result = await client.call_tool(name, dict(board=str(source), **options))
                assert not result.isError, result.content
                return result.structuredContent

            analysis = await call('inspect_board')
            assert analysis['copper_layers'] == 2
            assert analysis['footprints'] > 0 and analysis['nets'] > 0
            assert Path(analysis['report']).is_file()

            dfm = await call('check_dfm', profile='rezonit-2-18-adv')
            assert dfm['complete']
            assert any(f['rule'] == 'unconnected_items' and f['points'] for f in dfm['findings'])
            assert Path(dfm['html_report']).is_file()

            route = await call('route_board')
            assert route['before_drc']['opens'] > route['drc']['opens'] == 0
            assert route['audit_passed'] and route['drc']['errors'] == 0
            assert Path(route['board']).is_file() and Path(route['board']) != source
            assert Path(route['html_report']).is_file()
            assert len({result['run_directory'] for result in (analysis, dfm, route)}) == 3

    async def bounded_exercise():
        with (tmp_path / 'server.log').open('w') as log, anyio.fail_after(90):
            await exercise(log)

    anyio.run(bounded_exercise)
    assert source_hashes() == original
