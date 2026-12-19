"""Review functional blocks separately from footprint swap groups."""
from copy import deepcopy

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush,QColor,QPen,QPainter
from PyQt6.QtWidgets import (QComboBox,QDialog,QDialogButtonBox,QDoubleSpinBox,QFormLayout,
    QGraphicsScene,QHBoxLayout,QHeaderView,QLabel,QLineEdit,QPlainTextEdit,QTableWidget,
    QTableWidgetItem,QVBoxLayout)
from roles import NAMES, REASONS, LEVELS, assigned


class Blocks(QDialog):
    def __init__(self,parent):
        super().__init__(parent)
        self.owner=parent
        self.t=t=parent.t
        self.report=deepcopy(parent.roles)
        self.approved=deepcopy(parent.approved)
        self.options=parent.options_for_links()
        self.setWindowTitle(t('Узлы и привязки','Blocks and placement links'))
        self.resize(1100,720)
        layout=QVBoxLayout(self)
        top=QHBoxLayout()
        layout.addLayout(top)
        self.search=QLineEdit()
        self.search.setPlaceholderText(t('Деталь, роль, цепь, вывод…','Part, role, net, pin…'))
        self.search.setClearButtonEnabled(True)
        top.addWidget(self.search,1)
        self.filter=QComboBox()
        top.addWidget(self.filter)
        self.count=QLabel()
        top.addWidget(self.count)
        body=QHBoxLayout()
        layout.addLayout(body,1)
        self.table=QTableWidget(0,5)
        self.table.setHorizontalHeaderLabels(['Ref',t('Номинал','Value'),t('Роль','Role'),
                                             t('Узел','Block'),t('Уверенность','Confidence')])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch)
        body.addWidget(self.table,3)
        right=QVBoxLayout()
        body.addLayout(right,2)
        self.map=type(parent.map)()
        self.scene=QGraphicsScene(self)
        self.map.setScene(self.scene)
        self.map.setBackgroundBrush(QBrush(QColor('#091720')))
        self.map.setRenderHint(QPainter.RenderHint.Antialiasing)
        right.addWidget(self.map,1)
        self.evidence=QPlainTextEdit()
        self.evidence.setReadOnly(True)
        self.evidence.setMaximumHeight(148)
        right.addWidget(self.evidence)
        form=QFormLayout()
        right.addLayout(form)
        self.role=QComboBox()
        for key,value in NAMES.items():
            self.role.addItem(t(*value),key)
        self.group=QComboBox()
        self.group.setEditable(True)
        self.group.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.pin=QComboBox()
        self.radius=QDoubleSpinBox()
        self.radius.setRange(.1,50)
        self.radius.setSuffix(' mm')
        self.radius.setValue(parent.radius)
        form.addRow(t('Роль','Role'),self.role)
        form.addRow(t('Узел','Block'),self.group)
        form.addRow(t('Привязка','Binding'),self.pin)
        form.addRow(t('Общий радиус','Shared radius'),self.radius)
        self.note=QLabel(t('Бирюзовый — узел, жёлтый — выбранная деталь. Для новой привязки выберите вывод и нажмите «Применить». Меняется только профиль запуска.',
                           'Teal marks the block, gold the selected part. Pick a pin and click Apply to bind a loose part for this run only.'))
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(t('Применить','Apply'))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(t('Отмена','Cancel'))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.ref=None
        self.search.textChanged.connect(self.populate)
        self.filter.currentIndexChanged.connect(self.populate)
        self.table.currentCellChanged.connect(self.select)
        self.role.activated.connect(self.change_role)
        self.group.lineEdit().editingFinished.connect(self.change_block)
        self.group.activated.connect(self.change_block)
        self.pin.activated.connect(self.change_pair)
        self.populate()

    def populate(self,*args):
        p=self.owner
        t=self.t
        self.rows=assigned(self.report,p.cfg,p.w.decoupling,self.approved)
        blocks=sorted({r['block'] for r in self.rows.values() if r['block']})
        active=self.filter.currentData()
        self.filter.blockSignals(True)
        self.filter.clear()
        self.filter.addItem(t('Все узлы','All blocks'),'*')
        self.filter.addItem(t('Без узла','Unassigned'),'')
        self.filter.addItem(t('Можно привязать','Available links'),'@')
        for name in blocks:
            self.filter.addItem(name,name)
        self.filter.setCurrentIndex(max(0,self.filter.findData(active)))
        self.filter.blockSignals(False)
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        query=self.search.text().casefold()
        selected=0
        for ref,row in self.rows.items():
            key=self.filter.currentData()
            if key=='@' and not self.options.get(ref) and ref not in self.approved:
                continue
            if key not in ('*','@',row['block']):
                continue
            values=[ref,row['value'],t(*NAMES[row['role']]),row['block'] or '—',
                    t(*REASONS[row['status']]) if row['status'] else t(*LEVELS[row['level']])]
            if query not in (' '.join(values)+str(row)).casefold():
                continue
            i=self.table.rowCount()
            self.table.insertRow(i)
            for j,value in enumerate(values):
                item=QTableWidgetItem(value)
                item.setToolTip(value)
                if ref in self.approved:
                    item.setForeground(QColor('#68e2c7'))
                self.table.setItem(i,j,item)
            if self.ref==ref:
                selected=i
        self.table.blockSignals(False)
        self.count.setText(f"{self.table.rowCount()} / {len(self.rows)} · "+t('Новых пар','New pairs')+f' {len(self.approved)}')
        self.group.clear()
        self.group.addItems(['']+blocks)
        self.table.setCurrentCell(selected,0)
        self.select(selected)

    def select(self,i,*args):
        self.ref=self.table.item(i,0).text() if 0<=i<self.table.rowCount() else None
        self.scene.clear()
        self.evidence.clear()
        self.pin.clear()
        for widget in (self.role,self.group,self.pin):
            widget.setEnabled(False)
        if not self.ref:
            return
        p=self.owner
        t=self.t
        row=self.rows[self.ref]
        self.role.setCurrentIndex(self.role.findData(row['role']))
        self.role.setEnabled(not row['status'])
        self.group.setCurrentText(row['block'])
        self.group.setEnabled(not row['status'] and 'binding' not in row)
        self.pin.addItem(t('Без новой пары','No new link'))
        binding=row.get('binding')
        if binding and self.ref not in self.approved:
            self.pin.setItemText(0,f'{binding[0]} → {binding[1]}.{binding[2]} · '+t('профиль','profile'))
        for pair in self.options.get(self.ref,[]):
            a,b,c=pair
            net=row['pins'][a][0]
            self.pin.addItem(f'{a} → {b}.{c} · {net}',pair)
            if self.approved.get(self.ref)==pair:
                self.pin.setCurrentIndex(self.pin.count()-1)
        if self.ref in self.approved and self.pin.currentIndex()==0:
            self.pin.addItem(t('Недоступна · снимите привязку','Unavailable · clear binding'),self.approved[self.ref])
            self.pin.setCurrentIndex(self.pin.count()-1)
        self.pin.setEnabled(self.pin.count()>1)
        lines=[self.ref+' · '+row['symbol'],t(*REASONS[row['reason']])]
        if row['errors']:
            lines.append('⚠ '+', '.join(row['errors']))
        if self.ref in p.outside:
            lines.append(t('Вне контура','Outside board'))
        lines.extend(row['links'])
        lines.extend(f'{num}  {fn} · {net}' for num,(net,fn) in row['pins'].items())
        self.evidence.setPlainText('\n'.join(lines))
        self.scene.setSceneRect(p.scene.sceneRect())
        for obj in p.scene.items():
            if hasattr(obj,'polygon'):
                self.scene.addPolygon(obj.polygon(),obj.pen())
            elif hasattr(obj,'rect'):
                ref=obj.toolTip().split(' · ')[0]
                if not ref:
                    self.scene.addRect(obj.rect(),obj.pen(),obj.brush())
                    continue
                same=row['block'] and self.rows.get(ref,{}).get('block')==row['block']
                color='#ffca72' if ref==self.ref else '#57dabe' if same else '#304b59'
                box=self.scene.addRect(obj.rect(),QPen(QColor('#102533'),.05),QBrush(QColor(color)))
                box.setZValue(2 if ref==self.ref else 1 if same else 0)
                box.setToolTip(ref)
        self.map.fitInView(self.scene.sceneRect(),Qt.AspectRatioMode.KeepAspectRatio)

    def change_role(self,*args):
        if self.ref:
            self.report['parts'][self.ref].update(role=self.role.currentData(),level='manual')
            self.populate()

    def change_block(self,*args):
        if self.ref and self.group.isEnabled():
            name=self.group.currentText().strip()
            if name!=self.rows[self.ref]['block']:
                self.report['parts'][self.ref].update(block=name,reason='manual',level='manual')
                self.populate()

    def change_pair(self,*args):
        if self.ref:
            pair=self.pin.currentData()
            if pair:
                self.approved[self.ref]=pair
            else:
                self.approved.pop(self.ref,None)
            self.populate()
