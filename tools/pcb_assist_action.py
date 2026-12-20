"""PCB Assist launcher for the KiCad 10 PCB Editor."""
from pathlib import Path
import subprocess
import os

import pcbnew
import wx


class PCBAssistAction(pcbnew.ActionPlugin):
    def defaults(self):
        self.name = 'PCB Assist'
        self.category = 'Routing'
        self.description = 'Open saved board in PCB Assist / Открыть сохранённую плату'

    def Run(self):
        board = pcbnew.GetBoard()
        path = Path(board.GetFileName() or '') if board else None
        if not path or path.suffix!='.kicad_pcb' or not path.is_file():
            wx.MessageBox('Сначала сохраните плату KiCad.\nSave the KiCad board first.',
                          self.name,wx.OK | wx.ICON_WARNING)
            return
        if wx.MessageBox('Открыть последнюю сохранённую версию? Правки в памяти не попадут в копию.\n'
                         'Open the last saved version? Unsaved edits will be omitted.\n\n'+str(path),
                         self.name,wx.YES_NO | wx.ICON_QUESTION)!=wx.YES:
            return
        try:
            if os.name=='nt':
                exe=Path(os.environ['LOCALAPPDATA'])/'Programs'/'PCB Assist'/'PCB Assist.exe'
                subprocess.Popen([str(exe),str(path.resolve())])
            else:
                subprocess.Popen([str(Path.home()/'.local/bin/pcb-assist'),str(path.resolve())],
                                 start_new_session=True)
        except OSError as exc:
            wx.MessageBox(str(exc),self.name,wx.OK | wx.ICON_ERROR)


PCBAssistAction().register()
