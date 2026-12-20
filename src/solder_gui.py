"""Desktop controls for offline assembly export."""
import json
from pathlib import Path
import sys

from PyQt6.QtCore import QProcess, QUrl, QUrlQuery, Qt
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout,
                             QLabel, QLineEdit, QPushButton, QVBoxLayout)
from solder_export import BUNDLED, catalog_root, instruction_for

HOME=Path(__file__).resolve().parent


class ExportDialog(QDialog):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner=owner
        self.browsers=[]
        t=self.t=owner.t
        self.setWindowTitle(t('Помощник по пайке','Soldering assistant'))
        self.setMinimumWidth(550)
        layout=QVBoxLayout(self)
        self.boards=QComboBox()
        if owner.result:
            self.boards.addItem(t('Результат','Result')+' · '+owner.result.name,str(owner.result))
        self.boards.addItem(t('Исходная плата','Source board')+' · '+owner.src.name,str(owner.src))
        layout.addWidget(self.boards)
        self.path=QLabel()
        self.path.setWordWrap(True)
        self.path.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.path)
        layout.addWidget(QLabel(t('Инструкция по сборке (необязательно)','Assembly instructions (optional)')))
        self.instructions=self.field(layout,False)
        self.instructions.setClearButtonEnabled(True)
        self.instructions.setPlaceholderText(t('Автоматический порядок по номиналам','Automatic order by value'))
        self.boards.currentIndexChanged.connect(self.board_changed)
        self.board_changed()
        layout.addWidget(QLabel(t('Доверенная папка с solder.html и solder-helper',
                                  'Trusted folder containing solder.html and solder-helper')))
        self.root=self.field(layout,True)
        saved=Path(owner.settings.value('solderRoot',str(BUNDLED)))
        if not (saved/'solder.html').is_file() or not (saved/'solder-helper/export_board.py').is_file():
            saved=BUNDLED
        self.root.setText(str(saved))
        bundled=QPushButton(t('Использовать встроенный помощник','Use bundled assistant'))
        bundled.clicked.connect(lambda:self.root.setText(str(BUNDLED)))
        layout.addWidget(bundled)
        self.browsers.append(bundled)
        self.catalog=QCheckBox(t('Добавить копию в общий каталог','Add a copy to the shared catalog'))
        self.catalog.toggled.connect(self.destination)
        layout.addWidget(self.catalog)
        self.target=QLabel()
        self.target.setTextFormat(Qt.TextFormat.PlainText)
        self.target.setWordWrap(True)
        layout.addWidget(self.target)
        self.root.textChanged.connect(self.destination)
        self.destination()
        self.status=QLabel(t('Экспортируется сохранённая плата. Проверьте DRC перед сборкой.',
                             'Exports the saved board. Check DRC before assembly.'))
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status)
        row=QHBoxLayout()
        layout.addLayout(row)
        self.run=QPushButton(t('Экспортировать','Export'))
        self.run.setObjectName('primary')
        self.run.clicked.connect(self.start)
        row.addWidget(self.run)
        self.folder=QPushButton(t('Папка','Folder'))
        self.folder.clicked.connect(lambda:self.owner.open_path(self.html.parent))
        self.open=QPushButton(t('Открыть в браузере','Open in browser'))
        self.open.clicked.connect(self.open_browser)
        for w in (self.folder,self.open):
            row.addWidget(w)
            w.hide()
        close=QPushButton(t('Закрыть','Close'))
        close.clicked.connect(self.reject)
        row.addWidget(close)
        self.proc=QProcess(self)
        self.proc.finished.connect(self.export_finished)
        self.proc.errorOccurred.connect(self.failed)

    def field(self,layout,folder):
        row=QHBoxLayout()
        layout.addLayout(row)
        edit=QLineEdit()
        row.addWidget(edit)
        browse=QPushButton('…')
        self.browsers.append(browse)
        browse.setMaximumWidth(45)
        row.addWidget(browse)
        def choose():
            name=(QFileDialog.getExistingDirectory(self,'',edit.text()) if folder else
                  QFileDialog.getOpenFileName(self,'',str(self.owner.src.parent),'JSON (*.json)')[0])
            if name:
                edit.setText(name)
        browse.clicked.connect(choose)
        return edit

    def board_changed(self):
        board=Path(self.boards.currentData())
        label=str(board)
        if board==self.owner.result:
            drc=(self.owner.active or {}).get('drc',{})
            if 'opens' in drc:
                label+=self.t('\nОшибки DRC · ','\nDRC errors · ')+str(drc['errors'])
                label+=self.t('   Обрывы · ','   Opens · ')+str(drc['opens'])
                label+=self.t('   По схеме · ','   Parity · ')+str(drc['parity'])
        self.path.setText(label)
        self.instructions.setText(str(instruction_for(board,self.owner.src) or ''))

    def destination(self):
        path=(catalog_root(Path(self.root.text()).expanduser(),self.owner.output)/'solder-exports' if self.catalog.isChecked()
              else self.owner.output)
        self.target.setText(self.t('Новая папка в ','New folder in ')+str(path))

    def start(self):
        self.helper=Path(self.root.text()).expanduser().resolve()
        if not self.root.text().strip() or not (self.helper/'solder-helper/export_board.py').is_file():
            self.status.setText(self.t('Выберите папку с solder-helper/export_board.py.',
                                       'Select a folder containing solder-helper/export_board.py.'))
            return
        if not (self.helper/'solder.html').is_file():
            self.status.setText(self.t('Не найден solder.html','Missing solder.html'))
            return
        self.setEnabled(False)
        self.status.setText(self.t('Сборка инструкции…','Building assembly guide…'))
        self.proc.start(sys.executable,['-I','-B',str(HOME/'solder_export.py'),str(self.helper),
                        self.boards.currentData(),str(self.owner.output),str(Path(self.instructions.text()).expanduser()) if self.instructions.text() else '',
                        str(int(self.catalog.isChecked()))])

    def failed(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            self.setEnabled(True)
            self.status.setText(self.proc.errorString())

    def export_finished(self,code,exit_status):
        self.setEnabled(True)
        errors=bytes(self.proc.readAllStandardError()).decode(errors='replace')
        output=bytes(self.proc.readAllStandardOutput()).decode(errors='replace')
        t=self.t
        try:
            if code or exit_status!=QProcess.ExitStatus.NormalExit:
                raise ValueError(errors.strip().splitlines()[-1] if errors.strip() else self.proc.errorString())
            info=json.loads(output.splitlines()[-1])
            self.html=Path(info['html'])
            if not self.html.is_file():
                raise ValueError(str(self.html))
        except (ValueError,KeyError,IndexError) as exc:
            self.status.setText(t('Ошибка экспорта · ','Export failed · ')+str(exc))
            self.owner.log.appendPlainText(errors or output)
            return
        if self.helper==BUNDLED:
            self.owner.settings.remove('solderRoot')
        else:
            self.owner.settings.setValue('solderRoot',str(self.helper))
        summary=t('Паять ','Fit ')+str(info['fit'])+' · DNP '+str(info['dnp'])
        if info['check']:
            summary+='\n'+t('Сверить полярность по схеме · ','Verify polarity against schematic · ')+', '.join(info['check'])
        self.status.setText(summary+'\n'+str(self.html))
        self.owner.log.appendPlainText(self.status.text())
        for widget in (self.boards,self.catalog,self.run,self.instructions,self.root):
            widget.setEnabled(False)
        for button in self.browsers:
            button.setEnabled(False)
        self.run.hide()
        self.folder.show()
        self.open.show()

    def open_browser(self):
        url=QUrl.fromLocalFile(str(self.html))
        if self.catalog.isChecked():
            catalog=catalog_root(self.helper,self.owner.output)
            url=QUrl.fromLocalFile(str(catalog/'solder.html'))
            query=QUrlQuery()
            query.addQueryItem('board',self.html.with_suffix('.js').relative_to(catalog).as_posix())
            url.setQuery(query)
        url.setFragment(self.owner.lang.lower())
        if not QDesktopServices.openUrl(url):
            self.status.setText(self.status.text()+self.t('\nНе удалось открыть браузер','\nCannot open browser'))

    def reject(self):
        if self.proc.state()==QProcess.ProcessState.NotRunning:
            super().reject()
