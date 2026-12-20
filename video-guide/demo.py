"""Rehearse, capture or replay a real PCB Assist wizard session on the divider."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from datetime import datetime

GUIDE = Path(__file__).resolve().parent
ROOT = GUIDE.parent
sys.path.insert(0, str(ROOT/'src'))
SAMPLE = ROOT/'examples/contours'
CLICKS = {'board.wizard', 'wizard.run', 'result.back', 'board.before', 'board.after', 'board.report'}
CHECKS = {'wizard.begin', 'wizard.colors', 'wizard.auto_grid'}
CHOICES = {'wizard.goal': ('fast','balanced','vias'), 'wizard.action': ('place','finish')}


def load(path):
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data,dict) or data.get('format')!=1 or data.get('example')!='contours':
        raise ValueError('Invalid demo format')
    steps = data.get('steps')
    if not isinstance(steps,list) or not 1 <= len(steps) <= 150:
        raise ValueError('Invalid step count')
    for step in steps:
        if isinstance(step,list) and step and isinstance(step[0],str):
            name = step[0]
            if len(step)==1 and name in CLICKS:
                continue
            if len(step)==2 and ((name in CHECKS and type(step[1]) is bool) or
                    (name in CHOICES and step[1] in CHOICES[name]) or
                    (name=='wizard.preset' and type(step[1]) is int and 0<=step[1]<6)):
                continue
        raise ValueError(f'Invalid step {step!r}')
    if steps[-1]!=['board.report'] or steps.count(['board.report'])!=1:
        raise ValueError('Expected one final board.report')
    return steps


def hashes():
    return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in SAMPLE.iterdir()
            if p.is_file() and '.bak-' not in p.name}


def save(path, obj):
    with path.open('x',encoding='utf-8') as stream:
        json.dump(obj,stream,ensure_ascii=False,indent=2)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--record',action='store_true',help='Operate the wizard yourself')
    group.add_argument('--replay',type=Path,default=GUIDE/'wizard.json')
    parser.add_argument('--out',type=Path)
    parser.add_argument('--lang',choices=['RU','EN','DE','ZH'],default='RU')
    parser.add_argument('--headless',action='store_true')
    parser.add_argument('--capture',action='store_true',help='Save PNGs and a widget map')
    parser.add_argument('--delay',type=float,default=2.0,help='Presentation delay after readiness')
    parser.add_argument('--timeout',type=int,default=180,help='Maximum seconds per automatic step')
    opt=parser.parse_args()
    if opt.record and opt.headless:
        parser.error('Manual recording requires a visible window')
    if not 0<=opt.delay<opt.timeout:
        parser.error('Expected 0 <= delay < timeout')
    try:
        steps=[] if opt.record else load(opt.replay)
    except (ValueError,OSError) as error:
        parser.error(str(error))
    out=(opt.out or Path.home()/'tmp/pcb-assist-video'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')).resolve()
    if out.is_relative_to(SAMPLE):
        parser.error('Choose an output folder outside the source example')
    out.mkdir(parents=True)
    print(out,flush=True)
    if opt.headless:
        os.environ['QT_QPA_PLATFORM']='offscreen'
    from PyQt6.QtCore import QTimer, QObject, QEvent, QProcess, QSettings, QPoint
    from PyQt6.QtWidgets import QApplication, QComboBox, QCheckBox, QMessageBox
    import gui, demos
    from wizard_gui import Wizard, Result
    original=hashes()
    demos.BASE=out/'source-copy'
    board=demos.copy_project(SAMPLE/'divider.kicad_pcb')
    app=QApplication([sys.argv[0]])
    app.setStyle('Fusion')
    app.setStyleSheet(gui.STYLE.replace('CHECK',(gui.ASSETS/'check.svg').as_posix()))
    QSettings.setPath(QSettings.Format.NativeFormat,QSettings.Scope.UserScope,str(out/'settings'))
    settings=QSettings('PCB Assist','Desktop')
    settings.setValue('lang',opt.lang)
    settings.setValue('updates/auto',False)
    window=gui.Window(board,scroll_panels=not opt.capture)
    window.resize(1600,1000)
    window.output=out/'runs'

    class Session(QObject):
        def __init__(self):
            super().__init__()
            self.widgets={}
            self.actions=[]
            self.index=0
            self.ready=None
            self.started=time.monotonic()
            self.complete=False
            self.error=None
            self.frames=[]
            self.dialog=None
            self.last_phase=None
            self.bind('board',dict(demos=window.demo_btn,wizard=window.wizard_btn,before=window.before,
                                   after=window.after,report=window.html))
            app.installEventFilter(self)
            self.timer=QTimer(self)
            self.timer.timeout.connect(self.tick)
            self.timer.start(60)

        def bind(self,scope,widgets):
            for key,obj in widgets.items():
                name=scope+'.'+key
                self.widgets[name]=obj
                if isinstance(obj,QComboBox):
                    obj.currentIndexChanged.connect(lambda i,k=name,o=obj:
                        self.note(k,i if k=='wizard.preset' else o.currentData()))
                elif isinstance(obj,QCheckBox):
                    obj.clicked.connect(lambda value,k=name:self.note(k,value))
                else:
                    obj.pressed.connect(lambda k=name:self.note(k))

        def eventFilter(self,obj,event):
            if event.type()==QEvent.Type.Show and isinstance(obj,(Wizard,Result)) and obj is not self.dialog:
                self.dialog=obj
                if isinstance(obj,Wizard):
                    self.bind('wizard',dict(begin=obj.begin,colors=obj.colors,auto_grid=obj.auto_grid,
                                            action=obj.action,goal=obj.goal,preset=obj.preset,run=obj.go))
                else:
                    self.bind('result',dict(back=obj.bar.itemAt(0).widget()))
            return False

        def note(self,key,*args):
            if not self.complete:
                self.actions.append([key,*args])

        def capture(self,key,screen):
            if not opt.capture:
                return
            name=f'{len(self.frames):02}-{key}.png'
            bounds={}
            for k,v in self.widgets.items():
                if k.startswith(key.split('.')[0]+'.') and v.isVisible() and v.window() is screen:
                    pos=v.mapTo(screen,QPoint(0,0))
                    bounds[k]=[pos.x(),pos.y(),v.width(),v.height()]
            if not screen.grab().save(str(out/name)):
                raise OSError(name)
            self.frames.append(dict(file=name,widgets=bounds,phase=window.phase))

        def prepared(self,key):
            modal=app.activeModalWidget()
            if isinstance(modal,QMessageBox):
                raise RuntimeError(modal.text())
            if window.phase in ('error','no_winner','paused','stopped'):
                raise RuntimeError(window.phase+' '+window.log.toPlainText()[-500:])
            if key.startswith('board.'):
                if modal or window.proc or window.phase not in ('ready','review','done'):
                    return
                screen=window
            elif key.startswith('wizard.'):
                if not isinstance(modal,Wizard):
                    return
                if modal.reported:
                    raise RuntimeError(modal.analysis.text())
                if modal.baseline is None:
                    return
                screen=modal
            else:
                if not isinstance(modal,Result) or window.proc:
                    return
                if not modal.process or modal.reported:
                    raise RuntimeError(modal.title.text())
                if modal.process.state()!=QProcess.ProcessState.NotRunning:
                    return
                if not (window.root/'wizard-review.json').is_file() or window.root!=window.destination:
                    raise RuntimeError('Review or publication incomplete')
                screen=modal
            button=self.widgets[key]
            if button.isEnabled() and button.isVisible():
                return screen

        def tick(self):
            if self.complete:
                return
            try:
                self.advance()
            except Exception as exc:
                self.fail(str(exc))

        def advance(self):
            if window.proc and window.phase in ('place','route','optimize','detour','audit') and self.last_phase!=window.phase:
                self.capture('board.'+window.phase,window)
                self.last_phase=window.phase
            if opt.record:
                return
            if self.index==len(steps):
                raise RuntimeError('No report opened')
            step=steps[self.index]
            key=step[0]
            now=time.monotonic()
            if now-self.started>opt.timeout:
                raise TimeoutError(f'{key} ({window.phase})')
            screen=self.prepared(key)
            if screen is None:
                self.ready=None
                return
            if self.ready is None:
                self.ready=now
                return
            if now-self.ready<opt.delay:
                return
            self.capture(key,screen)
            self.index+=1
            self.started=now
            self.ready=None
            button=self.widgets[key]
            print('>',step,flush=True)
            if key in CLICKS:
                # Schedule outside the timer so Wizard.exec() can run a nested event loop.
                QTimer.singleShot(0,button.click)
            elif key in CHECKS:
                if button.isChecked()!=step[1]:
                    button.click()
            else:
                idx=step[1] if key=='wizard.preset' else button.findData(step[1])
                if idx<0:
                    raise ValueError(f'Unavailable choice {step}')
                button.setCurrentIndex(idx)

        def fail(self,message):
            self.timer.stop()
            self.error=message
            self.complete=False
            print(message,file=sys.stderr,flush=True)
            if window.proc:
                window.stop()
            if app.activeModalWidget():
                app.activeModalWidget().reject()
            QTimer.singleShot(0,window.close)

        def report(self,path):
            try:
                if not window.result or path!=window.report/'index.html' or not path.is_file():
                    raise ValueError('Expected the current run HTML report')
                if not path.is_relative_to(out) or hashes()!=original:
                    raise RuntimeError('Source changed or unexpected report location')
                if not (window.root/'wizard-review.json').is_file():
                    raise RuntimeError('Missing wizard review')
                context=json.loads((window.root/'wizard.json').read_text())
                save(out/'actions.json',dict(format=1,example='contours',steps=self.actions))
                save(out/'summary.json',dict(unchanged=True,source=original,report=str(path.relative_to(out)),
                    result=str(window.result.relative_to(out)),task=context['task'],drc=window.active['drc'],
                    length=window.active['length'],vias=len(window.active['vias']),frames=self.frames))
                self.complete=True
                self.timer.stop()
                print(path,window.active['drc'],flush=True)
                if opt.headless:
                    QTimer.singleShot(0,window.close)
                else:
                    gui.Window.open_path(window,path)
            except Exception as exc:
                self.fail(str(exc))

    session=Session()
    window.open_path=session.report
    window.show()
    code=app.exec()
    app.removeEventFilter(session)
    session.timer.stop()
    window.open_path = gui.Window.open_path.__get__(window)
    session.widgets.clear()
    session.dialog=None
    # Destroy Qt objects while QApplication is still alive.
    from PyQt6 import sip
    sip.delete(session)
    sip.delete(window)
    if code or not session.complete or session.error or hashes()!=original:
        raise SystemExit(session.error or 'Incomplete session')


if __name__=='__main__':
    main()
