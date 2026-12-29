"""Local diagnostics and a separately constructed, opt-in public issue draft."""
from datetime import datetime
from html import escape
from html_ui import page, pair, tr
import json
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import traceback
from urllib.parse import urlencode
from project_paths import ROOT

STAGES={'preview','start','place','route','race','area','audit','optimize','detour','replace','wizard-check',
        'wizard-review','interface','unknown'}
OPTIONS=('place','rotate','escape','adaptive','route','reroute','repair','auto_grid','optimize','detour')
HINTS={
    'anchor':('Проверьте выход с площадки, offsets и начало сетки.',
              'Check the pad anchor, offsets and grid origin.'),
    'detour-preconditions':('Сверьте обрывы, профиль и соответствие схеме до автообхода.',
                            'Check opens, profile constraints and schematic parity before detouring.'),
    'outline':('Проверьте контур Edge.Cuts и вырезы.','Inspect Edge.Cuts and cutouts.'),
    'passes':('Достигнут предел проходов.','Routing pass limit reached.'),
    'launch':('Не удалось запустить процесс.','Process failed to start.'),
    'exception':('Исключение Python. Подробности в локальном журнале.','Python exception. See local log.'),
    'process':('Этап не завершился. Подробности в журнале.','Stage did not complete. See local log.')}


def classify(text):
    for phrase,key in [('Anchor outside pad or board','anchor'),('Detour requires connectivity','detour-preconditions'),
                       ('Pass limit reached','passes'),('FailedToStart','launch'),('Edge.Cuts','outline'),
                       ('Traceback (most recent call last)','exception')]:
        if phrase in text:
            return key
    return 'process'


def versions():
    from PyQt6.QtCore import PYQT_VERSION_STR,QT_VERSION_STR
    result=dict(python=platform.python_version(),qt=QT_VERSION_STR,pyqt=PYQT_VERSION_STR)
    for key,args in [('kicad',['kicad-cli','version']),('commit',['git','rev-parse','--short','HEAD'])]:
        try:
            text=subprocess.check_output(args,cwd=ROOT,timeout=2,stderr=subprocess.DEVNULL,text=True)
            result[key]=text.strip()[:64]
        except (OSError,subprocess.SubprocessError,UnicodeError):
            result[key]='?'
    return result


def draft(report):
    # No filenames, arbitrary strings, log lines, user-defined settings or board identifiers.
    stage=report.get('stage')
    if stage not in STAGES:
        stage='unknown'
    kind=report.get('category')
    if kind not in HINTS:
        kind='process'
    title=f'PCB Assist · {stage} · {kind}'
    lines=['PCB Assist diagnostic',f'stage: {stage}',f'category: {kind}']
    for key in ('commit','python','qt','pyqt','kicad'):
        raw=report['versions'].get(key,'')
        pattern=r'[0-9a-f]{7,12}' if key=='commit' else r'\d{1,3}(?:\.\d{1,4}){1,3}'
        if re.fullmatch(pattern,raw):
            lines.append(f'{key}: {raw}')
    for key in ('exit','layers','seed'):
        n=report.get(key)
        if type(n) is int and -2**31<=n<=2**31-1:
            lines.append(f'{key}: {n}')
    lines.append('options: '+', '.join(k for k in OPTIONS if report['options'].get(k) is True))
    body='\n'.join(lines)
    url='https://github.com/icelord75/pcb_assist/issues/new?'+urlencode(dict(title=title,body=body))
    return title,body,url


def save(root,stage,log,job,code=None):
    now=datetime.now().astimezone()
    name='crash-'+now.strftime('%Y%m%d-%H%M%S-%f')
    try:
        if not root:
            raise OSError()
        folder=Path(root)/name
        folder.mkdir(mode=0o700,parents=True)
    except OSError:
        folder=Path(tempfile.mkdtemp(prefix='pcb-assist-crash-'))
    artifacts=[]
    if root and folder.parent==Path(root):
        for pattern in ['job.json','run.log','outline.json','forecast-*/tuning.json',
                        'route/passes.log','placement/metrics.json','*/report/metrics.json',
                        '*/report/*.kicad_pcb','placement/*.kicad_pcb','corrected/*.kicad_pcb']:
            artifacts.extend(str(p.relative_to(root)) for p in Path(root).glob(pattern) if p.is_file())
    category=classify(log)
    record=dict(time=now.isoformat(),stage=stage,category=category,exit=code,versions=versions(),
                seed=job.get('seed'),layers=job.get('layers'),artifacts=artifacts,
                options={k:job[k] for k in OPTIONS if type(job.get(k)) is bool},log=log[-32000:])
    (folder/'report.json').write_text(json.dumps(record,ensure_ascii=False,indent=2))
    title,body,_=draft(record)
    html=['''<!doctype html><html lang="ru"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<title>PCB Assist · Crash report</title><style>
body{background:#0c141e;color:#deedf5;max-width:980px;margin:4% auto;padding:0 3%;font:16px/1.5 system-ui}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#142535;padding:16px;border-radius:8px}
h2{color:#68e2c7}strong{color:#ffca72}</style><b>PCB ASSIST　/　''',tr('Отчёт о сбое','Crash report'),'''</b><h1>''',
          escape(title),'</h1>',escape(record['time']),'<p>',tr(*HINTS[category]),
          '</p><h2>'+pair('Сводка для GitHub / GitHub summary')+'</h2><pre>',escape(body),
          '</pre><strong>'+pair('Ниже локальные данные. Не публикуйте без проверки. / Local data below. Review before sharing.')+'</strong>',
          '<h2>'+pair('Промежуточные файлы / Intermediate files')+'</h2><pre>',escape('\n'.join(artifacts) or '—'),
          '</pre><h2>'+pair('Журнал / Log')+'</h2><pre>',escape(record['log']),'</pre></html>']
    (folder/'index.html').write_text(page(''.join(html),restricted=True),encoding='utf-8')
    return dict(record,folder=folder)


def capture(window,stage,message='',code=None,run=True):
    """Failure in diagnostic collection must not mask the original exception."""
    try:
        root=window.root if run else None
        job=(getattr(window,'job',None) or {}) if root else {}
        log=window.log.toPlainText() if root else ''
        if not root and stage=='preview':
            log=window.log.toPlainText()
        report=save(root or getattr(window,'output',None),stage,log+'\n'+message,job,code)
        window.crash=report
        window.crash_btn.show()
        window.log.appendPlainText('Crash report · '+str(report['folder']/'index.html'))
        return report
    except Exception:
        traceback.print_exc()
        return None


def hook(get_window):
    original=sys.excepthook
    def report(exc,value,tb):
        if issubclass(exc,Exception):
            try:
                detail=''.join(traceback.format_exception(exc,value,tb))
                w=get_window()
                if w is None or not capture(w,'interface',detail,run=False):
                    path=save(None,'interface',detail,{})['folder']
                    print('Crash report ·',path,file=sys.stderr)
            except Exception:
                traceback.print_exc()
        original(exc,value,tb)
    sys.excepthook=report


def show(w):
    from PyQt6.QtCore import QUrl
    from PyQt6.QtGui import QDesktopServices
    from PyQt6.QtWidgets import (QDialog,QVBoxLayout,QLabel,QPushButton,QPlainTextEdit,
                                 QApplication,QMessageBox)
    if not w.crash:
        return
    t=w.t
    report=w.crash
    title,body,url=draft(report)
    dialog=QDialog(w)
    dialog.resize(660,495)
    dialog.setWindowTitle(t('Отчёт о сбое','Crash report'))
    box=QVBoxLayout(dialog)
    box.addWidget(QLabel(t(*HINTS[report['category']])))
    local=QPushButton(t('Открыть полный локальный отчёт','Open full local report'))
    local.clicked.connect(lambda:w.open_path(report['folder']/'index.html'))
    box.addWidget(local)
    note=QLabel(t('При открытии формы GitHub получит только заголовок и текст ниже. Публикация вручную. Журнал и файлы остаются на компьютере.',
                  'Opening the form sends only the title and text below to GitHub. Publish manually. Logs and files stay local.'))
    note.setWordWrap(True)
    box.addWidget(note)
    preview=QPlainTextEdit(title+'\n\n'+body)
    preview.setReadOnly(True)
    box.addWidget(preview)
    copy=QPushButton(t('Копировать сводку','Copy summary'))
    copy.clicked.connect(lambda:QApplication.clipboard().setText(preview.toPlainText()))
    box.addWidget(copy)
    github=QPushButton(t('Открыть черновик GitHub Issue','Open GitHub issue draft'))
    def open_form():
        if not QDesktopServices.openUrl(QUrl.fromEncoded(url.encode('ascii'))):
            QMessageBox.warning(dialog,'PCB Assist',t('Браузер не открылся','Could not open browser'))
    github.clicked.connect(open_form)
    box.addWidget(github)
    close=QPushButton(t('Закрыть','Close'))
    close.clicked.connect(dialog.reject)
    box.addWidget(close)
    for b in (local,copy,github,close):
        b.setAutoDefault(False)
    dialog.exec()
    dialog.deleteLater()
