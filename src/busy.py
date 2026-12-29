"""Shows that the program is at work and nobody has to press anything."""
import time

from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

import replace_gui
from pulse import Pulse


class Banner(QFrame):
    """Above the board during a run: what is done now, for how long, and the way to stop it."""
    def __init__(self, window, parent):
        super().__init__()
        self.window_ = window
        self.setObjectName('busy')
        self.setStyleSheet('QFrame#busy{background:#143a3a;border:1px solid #2f6f69;border-radius:8px}QLabel{background:transparent}')
        box = QHBoxLayout(self)
        box.setContentsMargins(14, 9, 10, 9)
        lines = QVBoxLayout()
        lines.setSpacing(4)
        box.addLayout(lines, 1)
        self.head, self.note, self.pulse = QLabel(), QLabel(), Pulse()
        self.head.setStyleSheet('font-size:16px;font-weight:bold;color:#73e4ca')
        self.note.setStyleSheet('color:#b7cbd6')
        for line in (self.head, self.note):
            line.setWordWrap(True)
            lines.addWidget(line)
        lines.addWidget(self.pulse)
        self.stop = window.button(box, '■   Остановить', '■   Stop', window.stop, 'stop')
        parent.addWidget(self)
        self.hide()

    def refresh(self):
        w, t = self.window_, self.window_.t
        on = bool(w.proc and not w.previewing)
        self.setVisible(on)
        self.pulse.run(on)
        if not on:
            return
        self.stop.setEnabled(not w.stopping)
        if w.stopping or w.pausing:
            self.head.setText(t('Останавливаю…', 'Stopping…') if w.stopping else t('Сохраняю…', 'Saving…'))
            self.note.setText(t('Это займёт несколько секунд.', 'This takes a few seconds.'))
            return
        seconds = int(time.monotonic()-w.started) if w.started else 0
        note = [t('прошло', 'elapsed')+f' {seconds//60:02d}:{seconds%60:02d}']
        if w.job.get('replace') is None:
            what = w.status.text()
        else:
            what, total = t(*replace_gui.STAGES[w.replace_stage]), w.progress.maximum()
            if w.replace_stage == 'route' and total:
                what += ' · '+t('готово {done} из {total}', '{done} of {total} done').replace('{done}', str(w.progress.value())).replace('{total}', str(total))
            note.insert(0, t('Шаг {step} из {total}', 'Step {step} of {total}').replace('{step}', str([*replace_gui.STAGES].index(w.replace_stage)+1)).replace('{total}', str(len(replace_gui.STAGES))))
            if w.usual:
                note.append(t('обычно от {low} до {high} мин', 'usually {low} to {high} min').replace('{low}', str(w.usual[0])).replace('{high}', str(w.usual[1]))
                            if seconds <= 60*w.usual[1] else
                            t('дольше обычного, предел {limit} мин', 'longer than usual, the limit is {limit} min').replace('{limit}', str(w.job['replace'].get('minutes', 180))))
        self.head.setText(t('Идёт расчёт', 'Working')+' · '+what)
        self.note.setText(' · '.join(note)+'. '+t('Ничего нажимать не нужно.', 'Nothing has to be pressed.')+
                          (' '+t('В конце откроется таблица с итогом.', 'A table with the result opens at the end.') if w.job.get('replace') is not None else ''))
