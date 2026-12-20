"""Desktop appearance and a read-only, rate-limited GitHub check."""
import json
import re
import subprocess
import time
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtNetwork import QNetworkAccessManager,QNetworkRequest,QNetworkReply
from PyQt6.QtWidgets import (QApplication,QDialog,QVBoxLayout,QLabel,QCheckBox,
                             QPushButton,QDialogButtonBox,QMessageBox)
from project_paths import ROOT,ASSETS

VERSION=(ROOT/'VERSION').read_text(encoding='ascii').strip()
COMMITS='https://api.github.com/repos/icelord75/pcb_assist/commits?sha=main&per_page=100'
SITE='https://github.com/icelord75/pcb_assist/commits/main/'
MAX_BYTES=2_000_000
SHA=re.compile('[0-9a-f]{40}')
LIGHT={
    '#0c141e':'#e4edf2','#dce6ee':'#172938','#131f2c':'#ffffff','#263848':'#bbcdd7',
    '#93aabd':'#485f70','#73e4ca':'#006857','#173d40':'#d1f5eb','#8defdb':'#005c51',
    '#1d3041':'#eff5f8','#304658':'#acc3ce','#50bda8':'#088975','#233d4d':'#d6e8f1',
    '#75edd5':'#005548','#338a83':'#138575','#15413f':'#bdeee2','#ff9a8b':'#b52e30',
    '#617485':'#667887','#2b3a47':'#c6d4da','#456277':'#5d7c8d','#0c1823':'#f7fcff',
    '#0b151f':'#f6f9fb','#253747':'#bbcdd7','#adbfce':'#243f54',
}


def apply_theme(style,light):
    if light:
        style=re.sub(r'#[0-9a-f]{6}',lambda m:LIGHT.get(m[0],m[0]),style)
    app=QApplication.instance()
    app.setProperty('light',light)
    app.setStyleSheet(style.replace('CHECK',(ASSETS/'check.svg').as_posix()))
    for widget in app.topLevelWidgets():
        widget.update()


def revision():
    try:
        stamp=ROOT/'revision.txt'
        if stamp.is_file():
            value=stamp.read_text().strip()
        elif (ROOT/'.git').exists():
            value=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True,
                                          timeout=2,stderr=subprocess.DEVNULL).strip()
        else:
            return ''
        return value if SHA.fullmatch(value) else ''
    except (OSError,subprocess.SubprocessError):
        return ''


def compare(local,body):
    if len(body)>MAX_BYTES:
        raise ValueError('Response too large')
    rows=json.loads(body)
    if not isinstance(rows,list) or not 1<=len(rows)<=100:
        raise ValueError('Expected commit history')
    ids=[row.get('sha') if isinstance(row,dict) else None for row in rows]
    if not all(isinstance(v,str) and SHA.fullmatch(v) for v in ids):
        raise ValueError('Invalid GitHub response')
    status='current' if local==ids[0] else 'new' if local in ids else 'unknown'
    return status,ids[0]


class Updates(QObject):
    changed=pyqtSignal()

    def __init__(self,owner,style):
        super().__init__(owner)
        self.owner=owner
        self.style=style
        self.settings=owner.settings
        self.local=revision()
        self.network=QNetworkAccessManager(self)
        self.reply=None
        self.state='idle'
        self.remote=''
        if self.settings.value('updates/base')==self.local:
            self.state=self.settings.value('updates/status','idle')
            self.remote=self.settings.value('updates/main','')
        apply_theme(style,self.settings.value('appearance/light',False,type=bool))
        self.changed.connect(self.badge)
        self.badge()
        if QApplication.platformName() not in ('offscreen','minimal'):
            self.timer=QTimer(self)
            self.timer.timeout.connect(self.automatic)
            self.timer.start(3600000)
            QTimer.singleShot(8000,self.automatic)

    def automatic(self):
        last=self.settings.value('updates/last',0,type=int)
        if self.settings.value('updates/auto',True,type=bool) and not 0<=time.time()-last<86400:
            self.check()

    def badge(self):
        self.owner.options_btn.setText('⚙ ↑' if self.state=='new' else '⚙')
        self.owner.options_btn.setToolTip(self.owner.t('Оформление и обновления','Appearance and updates')+
            (' · '+self.owner.t('Доступно обновление','Update available') if self.state=='new' else ''))

    def check(self):
        if self.reply is not None:
            return
        request=QNetworkRequest(QUrl(COMMITS))
        request.setRawHeader(b'User-Agent',b'PCB-Assist')
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setTransferTimeout(12000)
        self.settings.setValue('updates/last',int(time.time()))
        self.settings.sync()
        self.reply=self.network.get(request)
        self.reply.setReadBufferSize(MAX_BYTES+1)
        self.reply.readyRead.connect(self.limit)
        self.reply.finished.connect(self.finish)
        self.changed.emit()

    def limit(self):
        if self.reply and self.reply.bytesAvailable()>MAX_BYTES:
            self.reply.abort()

    def finish(self):
        reply,self.reply=self.reply,None
        try:
            if reply.error()!=QNetworkReply.NetworkError.NoError or reply.attribute(
                    QNetworkRequest.Attribute.HttpStatusCodeAttribute)!=200:
                raise ValueError()
            self.state,self.remote=compare(self.local,bytes(reply.readAll()))
        except (ValueError,RecursionError):
            self.state,self.remote='error',''
        reply.deleteLater()
        for key,value in [('base',self.local),('status',self.state),('main',self.remote)]:
            self.settings.setValue('updates/'+key,value)
        self.changed.emit()

    def about(self):
        t=self.owner.t
        text=(f'<b>PCB Assist {VERSION}</b><br>KiCad 10 · Linux / Windows x64<br>'
              +t('Сборка','Build')+f' · {self.local[:8] or "—"}<br>'
              +t('Код','Code')+' · GPL-3.0-only<br>'
              +t('Документация и снимки экрана','Documentation and screenshots')
              +' · CC BY 4.0<br>© 2026 icelord75')
        QMessageBox.about(self.owner,t('О программе','About PCB Assist'),text)

    def dialog(self):
        t=self.owner.t
        dlg=QDialog(self.owner)
        dlg.setWindowTitle(t('Оформление и обновления','Appearance and updates'))
        layout=QVBoxLayout(dlg)
        theme=QCheckBox(t('Светлая тема','Light theme'))
        theme.setChecked(bool(QApplication.instance().property('light')))
        def toggle(light):
            self.settings.setValue('appearance/light',light)
            apply_theme(self.style,light)
            self.owner.enable()
        theme.toggled.connect(toggle)
        layout.addWidget(theme)
        auto=QCheckBox(t('Проверять GitHub раз в сутки','Check GitHub daily'))
        auto.setChecked(self.settings.value('updates/auto',True,type=bool))
        auto.toggled.connect(lambda on:self.settings.setValue('updates/auto',on))
        layout.addWidget(auto)
        layout.addWidget(QLabel(t('Только проверка main. Данные плат не отправляются.',
                                  'Checks main only. No board data is sent.')))
        status=QLabel()
        layout.addWidget(status)
        check=QPushButton(t('Проверить сейчас','Check now'))
        layout.addWidget(check)
        check.clicked.connect(self.check)
        history=QPushButton(t('Изменения на GitHub ↗','Changes on GitHub ↗'))
        history.clicked.connect(lambda:QDesktopServices.openUrl(QUrl(SITE)))
        layout.addWidget(history)
        about=QPushButton(t('О программе','About')+' · '+VERSION)
        about.clicked.connect(self.about)
        layout.addWidget(about)
        close=QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(dlg.reject)
        layout.addWidget(close)
        def refresh():
            check.setEnabled(self.reply is None)
            labels={'new':t('Доступно обновление','Update available'),
                    'current':t('Базовый коммит совпадает с main','Base commit matches main'),
                    'unknown':t('Нет совпадения в последних 100 коммитах','No match in the last 100 commits'),
                    'error':t('GitHub недоступен или ответ неверен','GitHub unavailable or invalid response'),
                    'idle':t('Проверка ещё не выполнялась','Not checked yet')}
            msg=t('Проверяю…','Checking…') if self.reply else labels.get(self.state,labels['idle'])
            status.setText('PCB Assist · '+(self.local[:8] or '—')+'    main · '+(self.remote[:8] or '—')+'\n'+msg)
        self.changed.connect(refresh)
        try:
            refresh()
            dlg.exec()
        finally:
            self.changed.disconnect(refresh)
            dlg.deleteLater()
