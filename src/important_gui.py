"""The window that asks how much current the important nets carry and shows the track width that follows."""
from collections import Counter
import json
import sys

from PyQt6.QtCore import QEvent, QPointF, QProcess, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (QAbstractSpinBox, QCheckBox, QComboBox, QCompleter, QDialog, QGraphicsScene, QHBoxLayout, QHeaderView,
    QLabel, QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

import grid_rules
import net_answers
from net_answers import UNKNOWN, USUAL
from power_dialog import Number
from track_current import COPPER, LEAST_RISE, MOST_AMPS, MOST_RISE, WIDEST, width as exact
from wizard_gui import BoardMap

USUAL_AMPS = (.5, 1, 3)
AMPS, WIDTH = 'amps', 'width'       # an own number
ROOM = 2                            # mm, class_widths.LIMIT: the router keeps no room for more


class Row:
    """One question: nets that share an answer."""

    def __init__(self, dialog, data):
        self.dialog, self.data, self.busy = dialog, data, True
        self.given = data['answer']     # as it was, until the user changes something: the fields round
        t = dialog.t
        self.item = QTreeWidgetItem(dialog.tree)
        self.items = {}
        for net in data['nets']:
            item = self.items[net] = self.item if len(data['nets']) == 1 else QTreeWidgetItem(self.item)
            item.setText(0, dialog.short(net))
            item.setToolTip(0, net)
            why = ', '.join(dialog.why(r) for r in data['reasons'][net]) or t('добавлена вами', 'added by you')
            item.setText(1, why)
            item.setToolTip(1, why)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(0, Qt.CheckState.Checked if net in data['checked'] else Qt.CheckState.Unchecked)
        if len(data['nets']) > 1:
            self.item.setFlags(self.item.flags() | Qt.ItemFlag.ItemIsAutoTristate | Qt.ItemFlag.ItemIsUserCheckable)
            self.item.setText(0, dialog.short(data['nets'][0])+f" + {len(data['nets'])-1}")
            self.item.setToolTip(0, '\n'.join(data['nets']))
            self.item.setText(1, dialog.why(data['reasons'][data['nets'][0]][0]))
            self.item.setExpanded(0 < len(data['checked']) < len(data['nets']))     # so that the unchecked ones are in sight
        cell = QWidget()
        line = QHBoxLayout(cell)
        line.setContentsMargins(2, 1, 2, 1)
        self.answer = QComboBox()
        self.answer.addItem(t('не знаю', 'not sure'), UNKNOWN)
        for amps in USUAL_AMPS:
            self.answer.addItem(t('до', 'up to')+f' {dialog.text(amps)} '+t('А', 'A'), amps)
        for fuse in data['fuses']:
            if fuse['amps'] <= MOST_AMPS and fuse['amps'] not in [self.answer.itemData(i) for i in range(self.answer.count())]:
                self.answer.addItem(t('до', 'up to')+f" {dialog.text(fuse['amps'])} "+t('А', 'A')+f" · {fuse['part']}", float(fuse['amps']))
        self.answer.addItem(t('свой ток…', 'own current…'), AMPS)
        self.answer.addItem(t('знаю ширину', 'I know the width'), WIDTH)
        self.answer.addItem(t('обычная дорожка', 'usual track'), USUAL)
        self.amps = Number()
        self.amps.setRange(.01, MOST_AMPS)
        self.amps.setDecimals(2)
        self.amps.setSingleStep(.5)
        self.amps.setSuffix(' '+t('А', 'A'))
        self.amps.setValue(1)
        self.width = Number()
        self.width.setRange(0, WIDEST)
        self.width.setDecimals(3)
        self.width.setSingleStep(.05)
        self.width.setSpecialValueText(t('по классу', 'by class'))
        for spin in (self.amps, self.width):
            spin.setKeyboardTracking(False)
            spin.replaced.connect(dialog.replaced)
            spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        for widget in (self.answer, self.amps, self.width):
            # The wheel scrolls the list. It must not change an answer on the way.
            widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            widget.installEventFilter(dialog)
        line.addWidget(self.answer, 1)
        line.addWidget(self.amps)
        dialog.tree.setItemWidget(self.item, 2, cell)
        dialog.tree.setItemWidget(self.item, 3, self.width)
        self.show(data['answer'])
        self.busy = False
        self.answer.currentIndexChanged.connect(self.chosen)
        self.amps.valueChanged.connect(self.chosen)
        self.width.valueChanged.connect(self.typed)

    def show(self, answer):
        if isinstance(answer, str):
            self.answer.setCurrentIndex(self.answer.findData(answer))
        elif 'width_mm' in answer:
            self.answer.setCurrentIndex(self.answer.findData(WIDTH))
            self.width.setValue(answer['width_mm'])
        else:
            found = next((i for i in range(self.answer.count()) if self.answer.itemData(i) == answer['amps']), None)
            self.answer.setCurrentIndex(self.answer.findData(AMPS) if found is None else found)
            self.amps.setValue(answer['amps'])

    def value(self):
        if self.given is not None:
            return self.given
        kind = self.answer.currentData()
        if kind == WIDTH:
            return dict(width_mm=round(self.width.value(), 3)) if self.width.value() else USUAL
        if kind == AMPS:
            return dict(amps=round(self.amps.value(), 2))
        return kind if isinstance(kind, str) else dict(amps=kind)

    def checked(self):
        return [net for net, item in self.items.items() if item.checkState(0) == Qt.CheckState.Checked]

    def changed(self):
        self.given = None
        if not self.checked() and self.value() != UNKNOWN:      # an answer is meant to count
            self.dialog.busy = True
            for item in self.items.values():
                item.setCheckState(0, Qt.CheckState.Checked)
            self.dialog.busy = False
        self.dialog.update_rows()

    def chosen(self, *args):
        if not self.busy:
            self.changed()
            if self.answer.currentData() == WIDTH and not self.width.hasFocus():
                self.width.setFocus()
                self.width.selectAll()

    def typed(self):
        """A width that the user writes over the computed one is an answer of its own."""
        if not self.busy:
            self.busy = True
            self.answer.setCurrentIndex(self.answer.findData(WIDTH if self.width.value() else USUAL))
            self.busy = False
            self.changed()

    def outside(self, answers):
        """mm for the outer layers alone, None when no track can carry the current."""
        try:
            return net_answers.need(self.value(), dict(answers, copper=dict(answers['copper'], inner=None)))
        except ValueError:
            return None

    def update(self, answers, usual):
        """Show the width for the answer and what there is to know about it."""
        t, answer, notes = self.dialog.t, self.value(), []
        self.amps.setVisible(self.answer.currentData() == AMPS)
        nets = self.checked()
        self.busy = True
        try:
            mm = net_answers.need(answer, answers)
            if isinstance(answer, dict) and 'amps' in answer:
                least = min((usual.get(net, 0) for net in nets), default=0)
                outer = self.outside(answers)
                if mm > outer+1e-6 and mm > least+1e-6:
                    notes.append(t('снаружи хватит {mm}', 'outside {mm} is enough').replace('{mm}', self.dialog.text(outer)))
                self.width.setValue(max(mm, least))
                if nets and mm <= least+1e-6:
                    notes.append(t('хватает обычной ширины', 'the usual width is enough'))
            elif mm is None:
                self.width.setValue(0)
            if mm and mm > ROOM and self.dialog.layers == 2:
                notes.append(t('место держится до 2 мм', 'room is kept up to 2 mm'))
        except ValueError:
            self.width.setValue(0)
            if outer := self.outside(answers):
                notes.append(t('снаружи {mm}, внутри заливка', 'outside {mm}, inside copper area').replace('{mm}', self.dialog.text(outer)))
            else:
                around = max(exact(answer['amps'], answers['rise'], um, layer) for layer, um in answers['copper'].items() if um)
                notes.append(f'{around:.0f} '+t('мм: нужна заливка', 'mm: needs a copper area'))
        finally:
            self.busy = False
        note = ' · '.join(notes)
        self.item.setText(4, note)
        self.item.setToolTip(4, note)


class Questions(QDialog):
    """After accept(): answers, widths = the power_widths that follow, widen = switch the widths of the net classes on."""

    def __init__(self, parent, window, base, answers, chosen, grid):
        super().__init__(parent)
        self.window_, self.base, self.saved, self.chosen, self.grid = window, base, answers, chosen, grid
        self.layers, self.rows, self.facts, self.widen, self.busy = base['layers'], [], None, False, True
        t = self.t = window.t
        self.setWindowTitle(t('Важные цепи · ток и ширина', 'Important nets · current and width'))
        self.resize(1180, 700)
        self.setStyleSheet('QTreeWidget::indicator:unchecked{border:1px solid #6d8796;border-radius:2px}')
        main = QVBoxLayout(self)
        self.note = self.label(main, t('Ищу цепи, по которым, скорее всего, идёт заметный ток…', 'Looking for nets that probably carry much current…'))
        body = QHBoxLayout()
        main.addLayout(body, 1)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(t(['Цепь', 'Почему в списке', 'Какой ток', 'Ширина, мм', 'Что учесть'], ['Net', 'Why it is here', 'Current', 'Width, mm', 'Note']))
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for column, size in enumerate((185, 165, 200, 100)):
            self.tree.setColumnWidth(column, size)
        self.tree.currentItemChanged.connect(self.draw)
        self.tree.itemChanged.connect(self.toggled)
        body.addWidget(self.tree, 7)
        self.map = BoardMap()
        self.scene = QGraphicsScene(self)
        self.map.setScene(self.scene)
        self.map.setBackgroundBrush(QBrush(QColor('#091720')))
        self.map.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.map.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.map.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.map.setMinimumWidth(240)
        body.addWidget(self.map, 2)
        tools = QHBoxLayout()
        main.addLayout(tools)
        self.names = QComboBox()
        self.names.setEditable(True)
        self.names.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.names.setMinimumWidth(230)
        self.names.lineEdit().setPlaceholderText(t('Имя цепи', 'Net name'))
        self.names.completer().setFilterMode(Qt.MatchFlag.MatchContains)
        self.names.completer().setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        tools.addWidget(self.names)
        self.add = self.button(tools, t('Добавить цепь', 'Add net'), self.add_net)
        self.split = self.button(tools, t('Спросить отдельно', 'Ask separately'), self.split_net)
        self.split.setToolTip(t('Выделенная цепь получит свою строку и свой ток.', 'The selected net gets a row and a current of its own.'))
        tools.addStretch()
        tools.addWidget(QLabel(t('Медь, мкм', 'Copper, µm')))
        self.copper, self.inner = Number(), Number()
        for spin in (self.copper, self.inner):
            spin.setRange(5, 500)
            spin.setDecimals(1)
            spin.setValue(COPPER)
        tools.addWidget(self.copper)
        if self.layers > 2:
            tools.addWidget(QLabel(t('внутри', 'inner')))
            tools.addWidget(self.inner)
        tools.addWidget(QLabel(t('Нагрев, °C', 'Rise, °C')))
        self.rise = Number()
        self.rise.setRange(LEAST_RISE, MOST_RISE)
        self.rise.setDecimals(0)
        self.rise.setValue(net_answers.RISE)
        tools.addWidget(self.rise)
        for spin in (self.copper, self.inner, self.rise):
            spin.setKeyboardTracking(False)
            spin.replaced.connect(self.replaced)
            spin.valueChanged.connect(self.update_rows)
        self.source = self.label(main)
        self.label(main, t('Формула IPC-2221 описывает одну дорожку в спокойном воздухе. Заливку, соседние дорожки, узкие места и падение напряжения она не учитывает. '
                           'Земля остаётся за заливкой. Чувствительные и цифровые цепи задаются в мастере, в окне «Роли цепей…» (его нет в сценариях «DIY» и «Силовая электроника»).',
                           'The IPC-2221 formula is for a single track in still air. It ignores copper areas, neighbours, necks and the voltage drop. '
                           'Ground is left to the pour. Sensitive and digital nets are set in “Net roles…” of the wizard, which the DIY and Power electronics presets do not show.'))
        self.classes = QCheckBox(t('Включить ширину из классов цепей: без неё эти ответы только проверяются. Остальные цепи тоже получат ширину своих классов.',
                                   'Switch on the widths of the net classes: without them these answers are only checked. The other nets get the widths of their classes too.'))
        self.classes.setChecked(not (isinstance(answers, dict) and net_answers.said(answers)))   # who has answered without it did not want it
        self.classes.setVisible(self.layers == 2 and not grid_rules.class_widths(grid))
        self.classes.toggled.connect(self.update_rows)
        main.addWidget(self.classes)
        if self.layers != 2:
            self.label(main, t('На этой плате при разводке место под ширину не держится. После неё откройте полученную плату: ответы лежат рядом с ней. Затем расширьте дорожки в окне «Питание…».',
                               'On this board the router keeps no room for the widths. Open the routed board afterwards, the answers are beside it, and widen the tracks in “Power…”.'))
        self.error = self.label(main)
        self.error.setStyleSheet('color:#ffbd85')
        bar = QHBoxLayout()
        main.addLayout(bar)
        self.sum = QLabel()
        bar.addWidget(self.sum)
        bar.addStretch()
        self.button(bar, t('Отмена', 'Cancel'), self.reject)
        self.go = self.button(bar, t('Применить', 'Apply'), self.apply)
        self.go.setObjectName('primary')
        self.go.setFocusPolicy(Qt.FocusPolicy.TabFocus)     # A click leaves the field with a wrong number as it is, so that apply() sees it.
        for widget in (self.go, self.add, self.split):
            widget.setEnabled(False)
        self.draw()
        self.search = QProcess(self)
        self.search.finished.connect(self.found)
        self.search.errorOccurred.connect(self.not_started)
        self.search.start(sys.executable, ['-B', net_answers.__file__, str(window.src), '--stdin'])
        self.search.write(json.dumps(grid).encode())
        self.search.closeWriteChannel()

    @staticmethod
    def label(layout, words=''):
        obj = QLabel(words)
        obj.setTextFormat(Qt.TextFormat.PlainText)
        obj.setWordWrap(True)
        layout.addWidget(obj)
        return obj

    @staticmethod
    def button(layout, words, call):
        obj = QPushButton(words)
        obj.setAutoDefault(False)
        obj.clicked.connect(lambda: call())
        layout.addWidget(obj)
        return obj

    def text(self, number):
        return f'{number:g}'.replace('.', ',' if self.window_.lang in ('RU', 'DE') else '.')

    def short(self, net):
        """The name without its sheets where that is enough. The whole one is in the tooltip."""
        leaf = net.split('/')[-1]
        return leaf if leaf and self.leaves[leaf] == 1 else net

    def why(self, reason):
        t = self.t
        words = dict(supply=t('питание по имени', 'supply by its name'), pin=t('вывод питания {part}', 'supply pin {part}'),
                     fuse=t('у предохранителя {part}', 'at the fuse {part}'), path=t('за {part} от {net}', 'behind {part} from {net}'),
                     coil=t('у катушки {part}', 'at the coil {part}'), contact=t('коммутирует реле {part}', 'switched by the relay {part}'),
                     clamp=t('у клеммы {part}', 'at the terminal {part}'), battery=t('у батареи {part}', 'at the battery {part}'),
                     named=t('имя нагрузки или питания', 'named like a load or a supply'))
        return words[reason['code']].replace('{part}', reason['part']).replace('{net}', reason['net'])

    def eventFilter(self, widget, event):
        if event.type() == QEvent.Type.Wheel and not widget.hasFocus():
            event.ignore()
            return True
        return super().eventFilter(widget, event)

    def not_started(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.note.clear()
            self.error.setText(self.search.errorString())

    def found(self, code, *args):
        t = self.t
        try:
            if code:
                raise ValueError(bytes(self.search.readAllStandardError()).decode(errors='replace').strip()[-450:])
            self.start(json.loads(bytes(self.search.readAllStandardOutput())))
        except (ValueError, KeyError, TypeError, AttributeError) as problem:
            self.note.setText(t('Список цепей не получен', 'The list of nets is not available'))
            self.error.setText(str(problem))

    def start(self, facts):
        t = self.t
        self.facts = facts
        self.leaves = Counter(net.split('/')[-1] for net in facts['all'])
        board = facts['copper']
        saved = dict(rise=net_answers.RISE, copper=dict(outer=board['outer'], inner=board['inner']), nets={})
        try:
            saved.update(net_answers.validate(self.saved) if self.saved else {})
        except ValueError as problem:
            self.error.setText(str(problem))
        self.copper.setValue(net_answers.copper(saved)['outer'])
        self.inner.setValue(net_answers.copper(saved)['inner'] or COPPER)
        self.rise.setValue(saved['rise'])
        self.given = {key: saved[key] for key in ('rise', 'copper')}
        # Nobody is asked about the ground, but a width that it has already stays.
        self.apart = {net: mm for net, mm in self.chosen.items() if net in facts['others']}
        # Widths that the user has changed by hand since come first.
        nets = net_answers.reconcile(saved, {net: mm for net, mm in self.chosen.items() if net not in self.apart})['nets']
        for data in net_answers.rows(facts, nets, not saved['nets']):
            self.rows.append(Row(self, data))
        if lost := sorted(nets.keys()-set(facts['all'])-set(facts['others'])-{net for row in self.rows for net in row.items}):
            self.error.setText(t('Этих цепей на плате нет, ответы о них не сохранятся', 'The board has no such nets, their answers are dropped')+' · '+', '.join(lost))
        self.names.addItems(facts['all'])
        self.names.setCurrentIndex(-1)
        self.note.setText((t('Выберите ток для цепей, про которые знаете. «Не знаю» ничего не меняет. Цепи без отметки не учитываются. Щелчок по строке показывает цепь на плате.',
                             'Choose the current of the nets you know about. “Not sure” changes nothing. Nets without a check mark are ignored. Click a row to see the net on the board.')
                           if self.rows else t('Цепей питания и нагрузки не видно. Добавьте их по имени.', 'No supply or load found. Add nets by name.')) +
                          ('' if facts['pins'] else ' '+t('Типов выводов нет ни в плате, ни в схеме рядом, поэтому список неполный.',
                                                            'Neither the board nor a schematic beside it has pin types, so the list is incomplete.')))
        self.add.setEnabled(True)
        self.busy = False
        self.update_rows()
        if self.rows:
            self.tree.setCurrentItem(self.rows[0].item)

    def usual(self):
        """{net: mm} without any answer, for the grid rules that the next run will have."""
        classes = grid_rules.class_widths(self.grid) or self.classes.isChecked()
        return net_answers.usual(self.facts, self.layers, classes, classes and self.facts['follows'])

    def answers(self):
        """The answers on the screen. The fields round, so what was there stays until it is changed."""
        old = net_answers.copper(self.given)
        def um(spin, before):
            return before if before and abs(spin.value()-before) < .06 else round(spin.value(), 1)
        return dict(rise=self.given['rise'] if abs(self.rise.value()-self.given['rise']) < .6 else self.rise.value(),
                    copper=dict(outer=um(self.copper, old['outer']), inner=um(self.inner, old['inner']) if self.layers > 2 else None),
                    nets={net: row.value() for row in self.rows for net in row.checked()})

    def toggled(self, item, column):
        if not self.busy and not column:
            self.update_rows()

    def update_rows(self, *args):
        if self.busy:
            return
        self.busy = True
        answers, usual = self.answers(), self.usual()
        try:
            for row in self.rows:
                row.update(answers, usual)
        finally:
            self.busy = False
        board = self.facts['copper']
        same = all(abs(answers['copper'][layer]-board[layer]) < .06 for layer in ('outer', 'inner') if answers['copper'][layer] and board[layer])
        self.source.setText(self.t('Толщина меди введена вручную.', 'The copper thickness was entered by hand.') if not same else
                            self.t('Толщина меди взята из стека платы.', 'The copper thickness is from the layer stack of the board.') if board['known'] else
                            self.t('В плате толщина меди не указана, обычно это 35 мкм. Уточните у изготовителя.',
                                   'The board does not tell the copper thickness, 35 µm is usual. Ask the manufacturer.'))
        known = Counter(answer if isinstance(answer, str) else 'known' for answer in answers['nets'].values())
        self.sum.setText(self.t('Цепей с заданной шириной', 'Nets with a width')+f': {len(net_answers.widths(answers, usual))}   ·   ' +
                         self.t('без ответа', 'not answered')+f': {known[UNKNOWN]}')
        self.go.setEnabled(True)

    def selected(self):
        """(row, nets) of the current line."""
        item = self.tree.currentItem()
        for row in self.rows:
            if item is row.item:
                return row, list(row.items)
            for net, child in row.items.items():
                if item is child:
                    return row, [net]
        return None, []

    def place(self, data):
        self.busy = True
        row = Row(self, data)
        self.rows.append(row)
        self.busy = False
        return row

    def add_net(self):
        net = self.names.currentText().strip()
        for row in self.rows:
            if net in row.items:
                row.items[net].setCheckState(0, Qt.CheckState.Checked)
                self.tree.setCurrentItem(row.items[net])
                return
        if net not in self.facts['all']:
            self.error.setText(self.t('Такой цепи нет, или у неё один вывод, или это земля', 'No such net, or it has a single pin, or it is a ground')+' · '+net)
            return
        self.error.clear()
        row = self.place(dict(nets=[net], checked=[net], answer=UNKNOWN, reasons={net: []}, fuses=[]))
        self.names.setCurrentIndex(-1)
        self.tree.setCurrentItem(row.item)
        self.tree.scrollToItem(row.item)
        self.update_rows()

    def split_net(self):
        row, nets = self.selected()
        if not row or len(nets) != 1 or len(row.items) == 1:
            return
        net, value, checked = nets[0], row.value(), row.checked()
        rest = [n for n in row.items if n != net]
        data, at = row.data, self.rows.index(row)
        self.busy = True
        self.tree.takeTopLevelItem(self.tree.indexOfTopLevelItem(row.item))
        self.rows.remove(row)
        made = [Row(self, dict(data, nets=part, checked=[n for n in part if n in checked or n == net], answer=value)) for part in (rest, [net])]
        self.rows[at:at] = made
        self.busy = False
        self.tree.setCurrentItem(made[1].item)
        self.update_rows()

    def draw(self, *args):
        """The board with the pads and tracks of the current line."""
        row, nets = self.selected()
        self.split.setEnabled(bool(row and len(nets) == 1 and len(row.items) > 1))
        self.scene.clear()
        for ring in self.base['contours']:
            self.scene.addPolygon(QPolygonF([QPointF(*p) for p in ring]), QPen(QColor('#50c8ae'), .08))
        for ref, part in self.base['parts'].items():
            x, y, u, v = part['box']
            mine = sorted({pad[1] for pad in part['pads']} & set(nets))
            self.scene.addRect(x, y, u-x, v-y, QPen(QColor('#112737'), .06), QBrush(QColor('#4d7688' if mine else '#233f4c'))).setToolTip(ref+' · '+part['value'])
        for net, _, x, y, u, v, mm in self.base['traces']:
            if net in nets:
                pen = QPen(QColor('#e8a24a'), mm)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                self.scene.addLine(x, y, u, v, pen)
        for ref, part in self.base['parts'].items():
            for pad in part['pads']:
                if pad[1] in nets:
                    r = max(.5, min(pad[4:6])/2)
                    self.scene.addEllipse(pad[2]-r, pad[3]-r, 2*r, 2*r, QPen(Qt.PenStyle.NoPen), QBrush(QColor('#ffca72'))).setToolTip(f'{ref}.{pad[0]} · {pad[1]}')
        x, y, w, h = self.base['bounds']
        self.scene.setSceneRect(QRectF(x, y, w, h).adjusted(-1, -1, 1, 1))
        self.map.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def replaced(self):
        self.error.setText(self.t('Число вне допустимых границ заменено, проверьте его. Ток до {amps} А, ширина до {mm} мм: для большего нужна заливка.',
                                  'A number out of range has been replaced, check it. Up to {amps} A and {mm} mm: more needs a copper area.')
                           .replace('{amps}', self.text(MOST_AMPS)).replace('{mm}', self.text(WIDEST)))

    def apply(self):
        if not self.go.isEnabled():
            return
        for spin in [*(spin for row in self.rows for spin in (row.amps, row.width)), self.copper, self.inner, self.rise]:
            good = spin.hasAcceptableInput()
            spin.interpretText()        # a number that is still being typed
            if not good:
                self.replaced()
                spin.setFocus()
                return
        self.result_answers = net_answers.validate(self.answers())
        self.result_widths = {**self.apart, **net_answers.widths(self.result_answers, self.usual())}
        self.widen = net_answers.said(self.result_answers) and self.classes.isChecked() and self.layers == 2 and not grid_rules.class_widths(self.grid)
        self.accept()

    def done(self, code):
        if self.search.state() != QProcess.ProcessState.NotRunning:
            self.search.finished.disconnect(self.found)
            self.search.kill()
            self.search.waitForFinished(2000)
        super().done(code)
