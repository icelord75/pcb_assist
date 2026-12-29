"""The windows for new places of the parts: which of them may move, and what came out of it. KiCad runs in other processes."""
import json
from pathlib import Path
import string
import sys
from tempfile import TemporaryDirectory

from PyQt6.QtCore import QProcess, QProcessEnvironment, QRectF, Qt, QTimer
from PyQt6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen, QTransform
from PyQt6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QGraphicsScene, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPushButton,
    QScrollArea, QSpinBox, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from pulse import Pulse
from replace_words import RU, TEXT
from ui_language import translate
from wizard_gui import BoardMap

SRC = Path(__file__).resolve().parent
RESULT = 'replace.json'                                 # replace_run.RESULT, whose module needs KiCad
MOVES, STAYS, NEVER = '#3fc6a8', '#d08a4e', '#5b6b7a'   # may move, stays, can never move
STAGES = {'start': ('Подготовка копии', 'Preparing the copy'), 'places': ('Поиск новых мест', 'Looking for new places'),
          'own': ('Проверка вашей платы в KiCad', 'Checking your board in KiCad'), 'route': ('Трассировка вариантов', 'Routing the variants'),
          'compare': ('Сравнение вариантов', 'Comparing the variants'), 'report': ('Отчёты по вариантам', 'Reports on the variants')}
ADVICE = {
    'recommended': ('Советуем вариант «Новые {number}». Дорожки не длиннее, чем на вашей плате, переходных и ошибок не больше.',
                    'Recommended: new {number}. Its tracks are not longer than on your board, and it has no more vias or errors.'),
    'alone': ('Советуем вариант «Новые {number}». Он не хуже прежних мест, разведённых этой же программой.',
              'Recommended: new {number}. It is not worse than the present places routed by this program.'),
    'lonely': ('Советуем вариант «Новые {number}». Прежние места развести не удалось, сравнить не с чем.',
               'Recommended: new {number}. The present places could not be routed, so there is nothing to compare it with.'),
    'worse': ('Лучше оставить вашу плату. Новые места хуже, а прежние развести заново не удалось.',
              'Better keep your board. The new places are worse, and the present ones could not be routed anew.'),
    'open': ('Пока лучше оставить вашу плату. Сравнить варианты не удалось.', 'Better keep your board for now. The variants could not be compared.'),
    'ours': ('Лучше оставить вашу плату. Новые места лучше прежних, только если разводить их этой же программой.',
             'Better keep your board. The new places are better only than the present ones routed by this program.'),
    'stays': ('Лучше оставить вашу плату. Новые места не дали выигрыша без ухудшений.', 'Better keep your board. No new places are better without making something worse.'),
    'refused': ('Переставить детали не получилось.', 'The parts could not get new places.')}

WATCHED = ('Программа следит только за тем, чтобы широкие зазоры между цепями не стали меньше.', 'The program only sees to it that wide gaps between nets do not get smaller.')
UNWATCHED = ('За широкими зазорами между цепями программа не следит: это выключено в настройках.', 'Wide gaps between nets are not watched: the settings turn this off.')


class Numbers(string.Formatter):
    """str.format() with the decimal comma where the language has one."""
    def __init__(self, lang):
        self.comma = lang in ('RU', 'DE')

    def format_field(self, value, spec):
        text = super().format_field(value, spec)
        return text.replace('.', ',') if self.comma and isinstance(value, float) else text


def words(lang, why):
    """The sentence for {code, ...figures} of replace_words.why() in the language of the window."""
    data = {key: words(lang, value) if isinstance(value, dict) and 'code' in value else value for key, value in why.items() if key != 'code'}
    if why['code'] == 'stuck':
        data['parts'] = ', '.join(f"{row['name']} ({words(lang, row['why'])})" for row in why.get('rows', ())) or why['parts']
    return Numbers(lang).format(translate(lang, RU[why['code']], TEXT[why['code']]), **data)


def label(layout, text='', style=''):
    obj = QLabel(text)
    obj.setTextFormat(Qt.TextFormat.PlainText)
    obj.setWordWrap(True)
    obj.setStyleSheet(style)
    layout.addWidget(obj)
    return obj


def button(layout, text, call):
    obj = QPushButton(text)
    obj.setAutoDefault(False)
    obj.clicked.connect(lambda: call())
    layout.addWidget(obj)
    return obj


class PartsMap(BoardMap):
    """The board with a box for every part. A click on one is an answer."""

    def __init__(self, base, clicked, hint):
        super().__init__()
        self.clicked, self.hint, self.shapes, self.names = clicked, hint, {}, []
        self.setScene(QGraphicsScene(self))
        self.setBackgroundBrush(QBrush(QColor('#091720')))
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumWidth(320)
        self.setMouseTracking(True)
        path = QPainterPath()
        for ring in base['contours']:
            path.moveTo(*ring[0])
            for point in ring[1:]:
                path.lineTo(*point)
            path.closeSubpath()
        self.scene().addPath(path, QPen(QColor('#4da499'), 0), QBrush(QColor('#112f36')))
        x, y, w, h = base['bounds']
        self.around = QRectF(x, y, w, h)

    def draw(self, rows, chosen=None):
        for item in (*self.shapes.values(), *self.names):
            self.scene().removeItem(item)
        self.shapes, self.names = {}, []
        area = QRectF(self.around)
        for name, row in rows.items():
            x, y, r, b = row['box']
            color = QColor(MOVES if row['moves'] else NEVER if row['certain'] else STAYS)
            fill = QColor(color)
            fill.setAlpha(150 if row['side'] == 'F' else 70)
            line = QPen(QColor('#ffffff') if name == chosen else color, 3 if name == chosen else 1.4, Qt.PenStyle.SolidLine if row['side'] == 'F' else Qt.PenStyle.DashLine)
            line.setCosmetic(True)
            item = self.shapes[name] = self.scene().addRect(QRectF(x, y, r-x, b-y), line, QBrush(fill))
            item.setZValue(1+1/(1+(r-x)*(b-y)))     # a small part over a large one can be clicked
            area = area.united(item.rect())
            if not row['moves'] and not row['certain'] or name == chosen:   # the connectors to look at
                text = self.scene().addSimpleText(name)
                text.setBrush(QBrush(QColor('white')))
                text.setFlag(text.GraphicsItemFlag.ItemIgnoresTransformations)
                text.setTransform(QTransform.fromTranslate(-text.boundingRect().width()/2, -text.boundingRect().height()/2))
                text.setPos(item.rect().center())
                text.setZValue(3)
                self.names.append(text)
        margin = .03*max(area.width(), area.height())
        self.setSceneRect(area.adjusted(-margin, -margin, margin, margin))
        self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def at(self, point):
        place = self.mapToScene(point)
        found = [(item.rect().width()*item.rect().height(), name) for name, item in self.shapes.items() if item.rect().contains(place)]
        return min(found)[1] if found else None

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and (name := self.at(event.position().toPoint())):
            self.clicked(name)

    def mouseMoveEvent(self, event):
        name = self.at(event.position().toPoint())
        self.setToolTip(self.hint(name) if name else '')
        self.setCursor(Qt.CursorShape.PointingHandCursor if name else Qt.CursorShape.ArrowCursor)


class Rearrange(QDialog):
    """Which parts may move. After accept(): values() for the run."""

    def __init__(self, window, job):
        super().__init__(window)
        self.window_, self.job, self.lang = window, job, window.lang
        t = self.t = window.t
        self.rows, self.fixed, self.move, self.items = {}, set(), set(), {}
        self.wanted = None                  # the part that the user has just released
        self.known = self.busy = False      # whether the rows on the screen follow from the answers
        self.folder = TemporaryDirectory(prefix='pcb-assist-parts-', ignore_cleanup_errors=True)
        self.setWindowTitle(t('Переставить детали', 'Rearrange parts')+' · '+window.src.name)
        self.resize(1180, 760)
        main = QVBoxLayout(self)
        self.note = label(main, t('Читаю детали платы…', 'Reading the parts of the board…'))
        self.pulse = Pulse()           # while the list is read
        main.addWidget(self.pulse)
        body = QHBoxLayout()
        main.addLayout(body, 1)
        left = QVBoxLayout()
        body.addLayout(left, 5)
        self.search = QLineEdit()
        self.search.setPlaceholderText(t('Найти деталь или причину', 'Find a part or a reason'))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        left.addWidget(self.search)
        self.tree = QTreeWidget()
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.setHeaderLabels(t(['Двигать', 'Деталь', 'Номинал', 'Почему'], ['Move', 'Part', 'Value', 'Why']))
        self.tree.setStyleSheet('QTreeWidget::indicator:unchecked{border:1px solid #6d8796;border-radius:2px}')
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, size in enumerate((74, 90, 120)):
            self.tree.setColumnWidth(column, size)
        self.tree.itemChanged.connect(self.toggled)
        self.tree.currentItemChanged.connect(self.selected)
        left.addWidget(self.tree, 1)
        right = QVBoxLayout()
        body.addLayout(right, 4)
        self.map = PartsMap(window.base, self.answer, self.hint)
        right.addWidget(self.map, 1)
        legend = QHBoxLayout()
        right.addLayout(legend)
        for color, text in ((MOVES, t('двигается', 'may move')), (STAYS, t('стоит', 'stays')), (NEVER, t('🔒 двигать нельзя', '🔒 can never move'))):
            label(legend, '■ '+text, f'color:{color}').setWordWrap(False)
        legend.addStretch()
        self.count = label(main)
        options = QHBoxLayout()
        main.addLayout(options)
        self.tries, self.minutes = QSpinBox(), QSpinBox()
        for spin, text, low, high, value in ((self.tries, t('Вариантов развести', 'Variants to route'), 1, 4, 2), (self.minutes, t('Предел времени, мин', 'Time limit, min'), 15, 2880, 180)):
            options.addWidget(QLabel(text))
            spin.setRange(low, high)
            spin.setValue(value)
            spin.valueChanged.connect(self.tell)
            options.addWidget(spin)
        self.time = QLabel()
        options.addWidget(self.time)
        options.addStretch()
        self.losses = label(main)
        self.safety = label(main)
        self.error = label(main, style='color:#ffbd85')
        self.checked = QCheckBox(t('Проверил: разъёмы, кнопки и дисплеи стоят на месте', 'I have checked: connectors, buttons and displays stay'))
        self.checked.toggled.connect(self.enable)
        main.addWidget(self.checked)
        bar = QHBoxLayout()
        main.addLayout(bar)
        self.again = button(bar, t('Вернуть исходный список', 'Restore the list'), self.reset)
        bar.addStretch()
        button(bar, t('Отмена', 'Cancel'), self.reject)
        self.go = button(bar, t('Запустить', 'Start'), self.accept)
        self.go.setObjectName('primary')
        self.finished.connect(self.leave)
        self.later = QTimer(self)
        self.later.setSingleShot(True)
        self.later.timeout.connect(self.ask)
        self.reader = None
        self.enable()
        self.ask()

    # The list comes from the same code as the run. Every answer asks it again, because a part takes its group and its neighbours along.

    def ask(self):
        if self.reader:
            self.stale = True
            return
        self.stale = False
        self.pulse.run(True)
        self.reader = QProcess(self)
        environment = QProcessEnvironment.systemEnvironment()
        for name in ('TMPDIR', 'TMP', 'TEMP'):
            environment.insert(name, self.folder.name)
        self.reader.setProcessEnvironment(environment)
        self.reader.finished.connect(self.found)
        self.reader.errorOccurred.connect(self.not_started)
        self.reader.start(sys.executable, ['-B', str(SRC/'replace_run.py'), self.folder.name])
        self.reader.write(json.dumps(dict(job=self.job, fixed=sorted(self.fixed), move=sorted(self.move))).encode())
        self.reader.closeWriteChannel()

    def not_started(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.pulse.run(False)
            self.error.setText(self.reader.errorString())
            self.note.clear()

    def found(self, code, *args):
        reader, self.reader = self.reader, None
        reader.deleteLater()
        self.pulse.run(False)
        if self.stale:
            self.ask()
            return
        try:
            if code:
                raise ValueError(bytes(reader.readAllStandardError()).decode(errors='replace').strip()[-450:])
            answer = json.loads(bytes(reader.readAllStandardOutput()).splitlines()[-1])
        except (ValueError, IndexError) as problem:
            self.note.setText(self.t('Список деталей не получен', 'The list of parts is not available'))
            self.error.setText(str(problem))
            return
        if 'refused' in answer:
            self.note.setText(self.t('Эту плату переставить нельзя', 'This board cannot be rearranged'))
            self.error.setText(words(self.lang, answer['refused']))
            return
        self.facts, self.rows = answer, {row['name']: row for row in answer['rows']}
        if below := self.held_below():
            self.move |= below
            self.ask()
            return
        self.known = True
        self.show_rows()

    def reason(self, row):
        text = words(self.lang, row['why'])
        return text+' · '+self.t('обычно', 'usually')+': '+words(self.lang, row['usual']['why']) if row['why']['code'] in ('held', 'released') else text

    def hint(self, name):
        row = self.rows[name]
        return f"{name} · {row['value']}\n{self.reason(row)}"

    def show_rows(self):
        t, chosen = self.t, self.current()
        self.busy = True
        if not self.items:
            # What moves comes first: that is where a forgotten connector would be.
            for name in sorted(self.rows, key=lambda name: not self.rows[name]['moves']):
                self.items[name] = QTreeWidgetItem(self.tree, ['', name, self.rows[name]['value'], ''])
        for name, item in self.items.items():
            row = self.rows[name]
            if row['certain']:
                item.setText(0, '🔒')
            else:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(0, Qt.CheckState.Checked if row['moves'] else Qt.CheckState.Unchecked)
            why = self.reason(row)
            item.setText(3, why)
            item.setToolTip(3, why)
            item.setToolTip(2, row['value'])
            changed = row['moves'] != row['usual']['moves']
            for column in range(1, 4):
                item.setForeground(column, QBrush(QColor('#ffd299' if changed else NEVER if row['certain'] else '#dce6ee' if row['moves'] else '#a9bccb')))
        self.busy = False
        self.filter()
        self.map.draw(self.rows, chosen)
        self.note.setText(t('Отмеченные детали получат новые места, остальные останутся. Чтобы изменить ответ, щёлкните по галочке в списке или по детали на карте: с ней изменится и её группа.',
                            'The checked parts get new places, the others stay. Click the box in the list or the part on the map to change the answer. Its group follows.'))
        moves, unknown = sum(row['moves'] for row in self.rows.values()), sum(row['why']['code'] == 'unknown' for row in self.rows.values())
        self.count.setText(t('Двигаются', 'May move')+f': {moves}   ·   '+t('стоят', 'stay')+f': {len(self.rows)-moves}'+
                           (f"   ·   {t('из них не распознаны', 'of them not recognised')}: {unknown}" if unknown else ''))
        self.error.setText('' if moves else words(self.lang, dict(code='none_moves')))
        self.safety.setText(t('Нагрев, помехи и изоляция высокого напряжения не оцениваются.', 'Heat, noise and the insulation of high voltage are not judged.')+' '+t(*(
            WATCHED if self.facts['gaps'] else UNWATCHED)))
        self.tell()
        self.enable()

    def tell(self):
        """The usual time and what a new route cannot bring back."""
        if not self.rows:
            return
        t, gone = self.t, self.facts['gone']
        low, high = self.facts['estimate']
        low, high = self.usual = max(1, round(low)), max(2, round(high+2))
        self.time.setText(t('Обычно от {low} до {high} мин', 'Usually {low} to {high} min').replace('{low}', str(low)).replace('{high}', str(high))+
                          ('' if high < self.minutes.value() else ' · '+t('может не уложиться в предел', 'may exceed the limit')))
        lost = [t('ручные дорожки', 'hand-drawn tracks'), t('выровненные длины и пары', 'matched lengths and pairs')] if gone['tracks'] else []
        if gone['teardrops']:
            lost.append(t('каплевидные переходы', 'teardrops')+f" ({gone['teardrops']})")
        if gone['zone_vias']:
            lost.append(t('переходные на цепях с заливкой', 'vias on nets with a copper area')+f" ({gone['zone_vias']})")
        self.losses.setText((t('Плата разводится заново на копии. Не сохранятся', 'The copy is routed anew. Not kept')+': '+', '.join(lost)+'. ' if lost else '')+
                            t('Ваш файл не меняется.', 'Your file is not changed.'))

    def current(self):
        item = self.tree.currentItem()
        return item.text(1) if item else None

    def selected(self, *args):
        if not self.busy and self.rows:
            self.map.draw(self.rows, self.current())

    def filter(self, *args):
        text = self.search.text().casefold()
        for item in self.items.values():
            item.setHidden(not any(text in item.text(column).casefold() for column in (1, 2, 3)))

    def toggled(self, item, column):
        if not self.busy and not column:
            self.answer(item.text(1))

    def answer(self, name):
        """Turn the answer for a part and its group round."""
        row = self.rows.get(name)
        if not row:
            return
        self.busy = True
        self.tree.setCurrentItem(self.items[name])
        self.busy = False
        if row['certain']:
            self.selected()
            return
        group = {other for other, one in self.rows.items() if one['group'] == row['group'] is not None} | {name}
        self.fixed -= group
        self.wanted = None if row['moves'] else name
        if row['moves']:
            self.move -= group
            if row['usual']['moves'] or row['usual']['why']['code'] in ('shared', 'group'):     # those move because another part was released
                self.fixed.add(name)        # its group follows by itself
        else:
            # A connector in the group keeps its place until somebody releases the connector itself.
            self.move |= {other for other in group if not (one := self.rows[other])['certain'] and not one['usual']['moves']
                          and (other == name or one['usual']['why']['code'] == 'group')}
        row['moves'] = not row['moves']     # at once, the rest follows with the list
        self.changed()

    def held_below(self):
        """Parts below one that stays, which keep the part that was just released, or its group, in place."""
        wanted, self.wanted = self.rows.get(self.wanted), None
        if not wanted or wanted['moves']:
            return set()
        return {name for name, row in self.rows.items() if row['why']['code'] == 'shared' and (row is wanted or row['group'] == wanted['group'] is not None)}

    def reset(self):
        self.wanted = None
        self.fixed, self.move = set(), set()
        self.changed()

    def changed(self):
        self.known, self.stale = False, True    # an answer on its way belongs to the list before
        self.checked.setChecked(False)      # it was said about another list
        self.show_answer()
        self.enable()
        self.later.start(120)

    def show_answer(self):
        self.busy = True
        for name, item in self.items.items():
            if not self.rows[name]['certain']:
                item.setCheckState(0, Qt.CheckState.Checked if self.rows[name]['moves'] else Qt.CheckState.Unchecked)
        self.busy = False
        self.map.draw(self.rows, self.current())

    def enable(self, *args):
        ready = self.known and any(row['moves'] for row in self.rows.values())
        self.checked.setEnabled(ready)
        self.go.setEnabled(ready and self.checked.isChecked())
        self.go.setToolTip('' if self.go.isEnabled() else self.t('Сначала проверьте список и поставьте галочку', 'Check the list and tick the box first'))
        self.again.setEnabled(bool(self.fixed or self.move))

    def values(self):
        return dict(fixed=sorted(self.fixed), move=sorted(self.move), tries=self.tries.value(), minutes=self.minutes.value())

    def leave(self, *args):
        self.later.stop()
        if self.reader:
            self.reader.finished.disconnect()
            self.reader.kill()
            self.reader.waitForFinished(3000)
        self.folder.cleanup()


def figures(row):
    """The lines of the table for one column: {key: number}. Fewer is better in all of them but `narrowest`."""
    errors = row['errors']
    return dict(length=row['length'], vias=row['vias'], added=row['vias']-row.get('routed_vias', row['vias']), opens=row['opens'],
                errors=sum(errors['copper'].values())+sum(len(gaps) for _, gaps in errors['fixed']), loose=row['loose'],
                narrowest=row['narrowest'], below=sum(one['below'] for one in row['classes'].values()), small=row.get('small_vias', 0))


class Outcome(QDialog):
    """What came out of a run: the boards side by side, the advice and the reason of every refusal.

    show(number) shows a variant in the main window, 0 for the present places and None for the board of the user. Without it, as for a run
    from the history, the boards can only be opened."""
    LINES = (('length', 'Длина, мм', 'Length, mm'), ('vias', 'Переходные', 'Vias'), ('added', 'из них для тока', 'of them for the current'),
             ('opens', 'Обрывы', 'Open connections'), ('errors', 'Ошибки KiCad', 'KiCad errors'), ('loose', 'Заливка без связи, мм²', 'Loose copper areas, mm²'),
             ('below', 'Уже нормы, мм', 'Below its width, mm'), ('narrowest', 'Самая узкая, мм', 'Narrowest, mm'), ('small', 'Слабые переходные', 'Weak vias'))

    def __init__(self, window, root, show=None):
        super().__init__(window)
        t = self.t = window.t
        self.window_, self.root, self.show_, self.lang = window, Path(root), show, window.lang
        self.data = data = json.loads((self.root/RESULT).read_text(encoding='utf-8'))
        self.boards = {0: data.get('present') or {}} | {row['number']: row['routed'] for row in data.get('tries', ()) if 'routed' in row}
        self.boards = {number: row for number, row in self.boards.items() if 'board' in row}
        self.chosen = data.get('chosen')
        self.lost = 'why' in (data.get('present') or {})                # the router could not do the present places
        self.compared = data.get('compared', bool(data.get('own')))     # a board without most of its tracks has no figures to compare with
        self.setWindowTitle(t('Переставить детали · итог', 'Rearrange parts · result')+' · '+Path(data['source']).name)
        self.resize(900, 620)
        main = QVBoxLayout(self)
        advice = label(main, t(*ADVICE[self.verdict()]).replace('{number}', str(self.chosen)), 'font-size:17px;font-weight:bold;color:'+('#73e4ca' if self.chosen else '#ffd299'))
        self.advice = advice
        self.notes = [label(main, '• '+text) for text in self.remarks()]
        self.pick = {}
        if self.boards:
            self.table(main)
        area = QScrollArea()
        area.setWidgetResizable(True)
        inner = QWidget()
        lines = QVBoxLayout(inner)
        self.reasons = [label(lines, text) for text in self.told()]
        lines.addStretch()
        area.setWidget(inner)
        main.addWidget(area, 1)
        bar = QHBoxLayout()
        main.addLayout(bar)
        self.kicad = button(bar, t('Открыть в KiCad', 'Open in KiCad'), lambda: window.open_pcb(self.board()))
        self.html = button(bar, t('HTML-отчёт', 'HTML report'), lambda: window.open_path(self.board().parent/'index.html'))
        button(bar, t('Папка результата', 'Output folder'), lambda: window.open_path(self.root))
        bar.addStretch()
        button(bar, t('Закрыть', 'Close'), self.accept)
        self.choose(self.chosen)

    def codes(self):
        """Why boards were not recommended, with the causes behind the reasons."""
        for row in (self.data.get('present') or {}, *self.data.get('tries', ())):
            why = row.get('why')
            while why:
                yield why['code']
                why = why.get('cause')

    def verdict(self):
        """The key in ADVICE. What was never compared gets no judgement."""
        outcome = self.data['outcome']
        if outcome == 'recommended' and not self.compared:
            return 'lonely' if self.lost else 'alone'
        if outcome == 'ours' and not self.data.get('own'):
            return 'open'
        if outcome == 'ours' and self.lost:
            return 'worse'
        if outcome == 'stays' and self.data.get('present') and not any(
                'board' in row.get('routed', ()) and row.get('why', {}).get('code') not in ('no_present', 'no_base', 'cut') for row in self.data.get('tries', ())):
            return 'open'
        return outcome

    def name(self, number):
        return self.t('Ваша плата', 'Your board') if number is None else self.t('Новые', 'New')+f' {number}' if number else self.t('Прежние места', 'Present places')

    def text(self, value):
        return ('—' if value is None else f'{value:.0f}' if isinstance(value, int) or value >= 100 else f'{value:.3g}').replace('.', ',' if self.lang in ('RU', 'DE') else '.')

    def table(self, main):
        columns = {None: self.data.get('own')} | self.boards
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        main.addLayout(grid)
        self.cells = {}
        own = figures(columns[None]) if self.compared else None
        for column, (number, row) in enumerate(columns.items(), 1):
            pick = self.pick[number] = QPushButton(self.name(number)+(' ★' if number and number == self.chosen else ''))
            pick.setCheckable(True)
            pick.setAutoDefault(False)
            pick.clicked.connect(lambda checked, number=number: self.choose(number))
            grid.addWidget(pick, 0, column)
            values = figures(row) if row else {}
            for line, (key, *_) in enumerate(self.LINES, 1):
                value = values.get(key)
                cell = self.cells[number, key] = QLabel(self.text(value))
                cell.setAlignment(Qt.AlignmentFlag.AlignRight)
                if number is not None and own and value is not None:
                    if key == 'vias':       # those for the current do not count
                        value, usual = value-values['added'], own[key]-own['added']
                    else:
                        usual = own[key]
                    better = value < usual if key != 'narrowest' else value > usual
                    if key != 'added' and value != usual:
                        cell.setStyleSheet('color:'+('#73e4ca' if better else '#ffb38a'))
                grid.addWidget(cell, line, column)
        for line, (_, *text) in enumerate(self.LINES, 1):
            grid.addWidget(QLabel(self.t(*text)), line, 0)
        grid.setColumnStretch(len(columns)+1, 1)
        if own:
            label(main, self.t('Зелёное лучше, чем на вашей плате, оранжевое хуже.', 'Green is better than on your board, orange is worse.'), 'color:#93aabd')

    def remarks(self):
        """What has to be known before anybody takes a new board."""
        t, data = self.t, self.data
        if data.get('changed'):
            yield t('Файл платы изменился во время расчёта. Варианты построены по прежней версии, ваших последних правок в них нет.',
                    'The board was changed during the run. The variants follow from the version before, without your last changes.')
        if data['outcome'] == 'refused':
            yield words(self.lang, data['why'])
            return
        if 'time' in self.codes():
            yield t('Трассировку остановил предел времени. Увеличьте его и запустите снова.', 'The time limit ended the routing. Give more time and start again.')
        if data.get('gaps_off'):
            yield t(*UNWATCHED)
        if data.get('gaps_why'):
            yield words(self.lang, data['gaps_why'])
        if not data.get('own'):
            yield t('KiCad не проверил вашу плату, поэтому сравнить с ней нельзя.', 'KiCad has not checked your board, so nothing can be compared with it.')
        elif not self.compared and not data['own']['length']:
            yield t('На вашей плате нет дорожек, поэтому сравнить с ней нельзя.', 'Your board has no tracks, so nothing can be compared with it.')
        elif not self.compared:
            yield (t('На вашей плате не хватает соединений: {count}. Поэтому сравнить с ней нельзя.',
                     'Your board has {count} open connections, so nothing can be compared with it.')
                   .replace('{count}', str(data['own']['opens'])))
        if self.boards and (data.get('removed') or {}).get('zone_vias'):
            yield (t('На цепях с заливкой у вас было {count} переходных. Если они сшивали заливку, добавьте их заново: меньшее число переходных здесь не выигрыш.',
                     'Your board had {count} vias on nets with a copper area. If they stitched it, add them again: fewer vias are no gain here.')
                   .replace('{count}', str(data['removed']['zone_vias'])))
        few = self.boards[self.chosen].get('small_vias', 0) if self.chosen else 0
        if few > ((data.get('own') if self.compared else data.get('present')) or {}).get('small_vias', few):
            yield t('Проверьте переходные на широких дорожках: слабых мест стало больше.', 'Look at the vias of wide tracks: there are more weak places.')
        if self.chosen:
            yield t('Посмотрите места деталей до заказа платы. Нагрев, помехи и изоляция не оценивались.',
                    'Look at the places before you order the board. Heat, noise and insulation were not judged.')

    def told(self):
        """One line for every variant that is not recommended, routed or not."""
        t, present = self.t, self.data.get('present') or {}
        if 'why' in present:
            yield self.name(0)+': '+words(self.lang, present['why'])
        for row in self.data.get('tries', ()):
            why = row.get('why') or row.get('beaten_why')
            if row['number'] == self.chosen:
                yield self.name(row['number'])+': '+t('советуем', 'recommended')
            elif why:
                yield self.name(row['number'])+': '+words(self.lang, why)
            elif 'routed' in row:
                yield self.name(row['number'])+': '+t('тоже подходит, но «Новые {number}» лучше', 'good as well, but new {number} is better').replace('{number}', str(self.chosen))
            elif self.boards:
                yield self.name(row['number'])+': '+t('не разводили, вы выбрали вариантов: {count}', 'not routed, you asked for {count}').replace('{count}', str(self.data['answers'].get('tries', 2)))

    def board(self):
        return self.root/self.boards[self.number]['board']

    def choose(self, number):
        self.number = number
        for other, pick in self.pick.items():
            pick.setChecked(other == number)
        ready = number is not None and self.board().is_file()
        for obj in (self.kicad, self.html):
            obj.setEnabled(ready)
        if self.show_ and self.pick and (number is None or ready):
            self.show_(number)
