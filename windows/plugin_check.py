"""Test the installed plugin with a KiCad board and no interactive prompts."""
from pathlib import Path
import os
import runpy
import sys
from unittest.mock import patch
import pcbnew
import wx

installed=Path(os.environ['LOCALAPPDATA'])/'Programs'/'PCB Assist'
board=pcbnew.LoadBoard(str(installed/'examples/divider/divider.kicad_pcb'))
with patch.object(pcbnew.ActionPlugin,'register',autospec=True) as register:
    runpy.run_path(sys.argv[1])
    plugin=register.call_args.args[0]
plugin.defaults()
with patch.object(pcbnew,'GetBoard',return_value=board), patch('subprocess.Popen') as launch:
    with patch.object(wx,'MessageBox',return_value=wx.NO):
        plugin.Run()
        launch.assert_not_called()
    with patch.object(wx,'MessageBox',return_value=wx.YES):
        plugin.Run()
        launch.assert_called_once_with([str(installed/'PCB Assist.exe'),str(Path(board.GetFileName()).resolve())])
print('Plugin registration and launch arguments OK')
