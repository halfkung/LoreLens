import sqlite3
from datetime import date
from html import escape
from urllib.parse import unquote, urlsplit

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from .appearance import card, page_header
from .core import LocalClient
from .research import fetch_source, find_game_sources, source_url
from .task import BackgroundTask


MANUAL_NOTE = 'เขียนเอง'


def source_label(url):
    """Short name for a note's source: a Wikipedia article title, otherwise the site name."""
    if not url:
        return MANUAL_NOTE
    parts = urlsplit(url)
    if parts.hostname and parts.hostname.endswith('wikipedia.org') and parts.path.startswith('/wiki/'):
        return unquote(parts.path[6:]).replace('_', ' ')
    return parts.hostname or url


def research_sources(sources, model, game, hints=()):
    """Read each public source and draft notes. Runs in a worker thread; failures are reported per source."""
    client = LocalClient()
    drafted, failed = [], []
    for url in sources:
        try:
            origin, text = fetch_source(url)
            drafted.append((origin, client.draft_source_notes(model, game, text, hints=hints)))
        except (ValueError, RuntimeError) as error:
            failed.append((url, str(error)))
    return drafted, failed


def discover_and_research(name, model, game, hints=()):
    """Find the game's Wikipedia article and draft notes from it. Runs in a worker thread."""
    found = find_game_sources(name)
    client = LocalClient()
    drafted, failed = [], []
    for url, text in found:
        try:
            drafted.append((url, client.draft_source_notes(model, game, text, hints=hints)))
        except (ValueError, RuntimeError) as error:
            failed.append((url, str(error)))
    return [url for url, _ in found], drafted, failed


class TermDialog(QDialog):
    def __init__(self, terms, parent):
        super().__init__(parent)
        self.setWindowTitle('คำศัพท์ที่พบในโน้ต')
        self.resize(420, 380)
        layout = QVBoxLayout(self)
        message = QLabel('ติ๊กคำที่ต้องการเพิ่มเข้าคำศัพท์เกม คำที่เพิ่มจะคงตัวสะกดเดิมในคำแปล แก้ภายหลังได้ในหน้าคำศัพท์เกม')
        message.setWordWrap(True)
        layout.addWidget(message)
        self.terms = QListWidget()
        for term in terms:
            item = QListWidgetItem(term)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.terms.addItem(item)
        layout.addWidget(self.terms)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText('เพิ่มคำที่เลือก')
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('ยกเลิก')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def selected(self):
        return [self.terms.item(row).text() for row in range(self.terms.count())
                if self.terms.item(row).checkState() == Qt.CheckState.Checked]


class LibraryPanel(QWidget):
    busy = Signal(bool)
    glossary_requested = Signal()  # the game's glossary is edited in the main window's dialog

    def __init__(self, journal, model, parent):
        super().__init__(parent)
        self.journal = journal
        self.store = journal.library if journal is not None else None
        self.model = model
        self.game = None
        self.game_name = ''
        self.profile = {}
        self.worker = None
        self.origin = ''
        self.source_date = ''
        self.draft_origin = ''
        self.draft_date = ''

        self.setObjectName('page')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 18)
        layout.setSpacing(14)
        self.glossary_button = QPushButton('คำศัพท์เกม')
        self.glossary_button.setObjectName('ghost')
        self.glossary_button.setToolTip('แก้ชื่อเฉพาะและคำแปลที่ใช้ทุกครั้งที่แปลเกมนี้')
        self.glossary_button.clicked.connect(self.glossary_requested)
        layout.addWidget(page_header('คลังข้อมูลเกม', 'ให้โมเดลอ่านแหล่งข้อมูลสาธารณะ แล้วเลือกเก็บเฉพาะโน้ตที่ตรวจแล้ว '
                                     'โน้ตที่อนุมัติใช้เป็นบริบทตอนแปลของเกมนี้เท่านั้น', (self.glossary_button,)))
        self.columns = columns = QHBoxLayout()
        columns.setSpacing(14)
        layout.addLayout(columns, 1)
        left = QVBoxLayout()
        left.setSpacing(14)
        columns.addLayout(left, 4)

        read_card, read = card('1 · อ่านแหล่งข้อมูล', 'ติ๊กแหล่งที่ต้องการ ยืนยันสิทธิ์ แล้วกดอ่านและสรุป '
                               'โมเดลสรุปเฉพาะข้อมูลพื้นฐานของโลกเกมเป็นโน้ตร่าง')
        self.sources = QListWidget()
        self.sources.setMinimumHeight(96)
        self.sources.setMaximumHeight(150)
        self.sources.setAccessibleName('แหล่งข้อมูลแนะนำ')
        self.sources.setWordWrap(True)
        self.sources.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.sources.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        read.addWidget(self.sources)
        self.remove_source = QPushButton('เอาแหล่งที่เพิ่มเองออก')
        self.remove_source.setObjectName('link')
        self.remove_source.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_source.clicked.connect(self.remove_selected_source)
        read.addWidget(self.remove_source, 0, Qt.AlignmentFlag.AlignLeft)
        self.url = QLineEdit()
        self.url.setPlaceholderText('วาง URL หน้าเว็บสาธารณะเกี่ยวกับเกม')
        self.url.setAccessibleName('URL หน้าเว็บสาธารณะ')
        self.keep_source = QPushButton('เพิ่มเข้ารายการ')
        self.keep_source.setToolTip('เก็บ URL นี้ไว้ในรายการแหล่งข้อมูลของเกมนี้')
        self.keep_source.clicked.connect(self.add_source)
        self.fetch = QPushButton('อ่านหน้านี้')
        self.fetch.setObjectName('ghost')
        self.fetch.setToolTip('อ่านหน้านี้หน้าเดียว แล้วดูเนื้อหาก่อนให้โมเดลสรุป')
        self.fetch.clicked.connect(self.read_source)
        read.addWidget(self.url)
        row = QHBoxLayout()
        row.addWidget(self.keep_source)
        row.addWidget(self.fetch)
        row.addStretch(1)
        read.addLayout(row)
        self.permission = QCheckBox('ฉันมีสิทธิ์ใช้ข้อมูลสาธารณะจากแหล่งที่เลือก')
        read.addWidget(self.permission)
        self.research = QPushButton('อ่านและสรุปที่เลือก')
        self.research.setObjectName('primary')
        self.research.clicked.connect(self.research_selected)
        self.discover = QPushButton('ค้นหาข้อมูลเกมให้')
        self.discover.setToolTip('หาหน้า Wikipedia ของเกมนี้จากชื่อเกม เพิ่มเข้ารายการ แล้วสรุปเป็นโน้ตร่าง')
        self.discover.clicked.connect(self.discover_sources)
        row = QHBoxLayout()
        row.addWidget(self.research, 1)
        row.addWidget(self.discover)
        read.addLayout(row)
        left.addWidget(read_card)

        manual_card, manual = card()
        self.manual_toggle = QPushButton('▸  เขียนโน้ตเอง / ดูเนื้อหาหน้าที่อ่าน')
        self.manual_toggle.setObjectName('link')
        self.manual_toggle.setCheckable(True)
        self.manual_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.manual_toggle.toggled.connect(self.show_manual)
        manual.addWidget(self.manual_toggle)
        self.manual = QWidget()
        box = QVBoxLayout(self.manual)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)
        self.excerpt = QPlainTextEdit()
        self.excerpt.setReadOnly(True)
        self.excerpt.setPlaceholderText('เนื้อหาจากหน้าที่กด "อ่านหน้านี้" จะแสดงที่นี่')
        self.excerpt.setMaximumHeight(92)
        box.addWidget(self.excerpt)
        self.draft = QPushButton('ให้โมเดลสรุปเป็นโน้ต')
        self.draft.clicked.connect(self.draft_notes)
        box.addWidget(self.draft, alignment=Qt.AlignmentFlag.AlignLeft)
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText('เขียนหรือแก้โน้ตสั้นๆ บรรทัดละหนึ่งเรื่อง เช่น ชื่อสถานที่ ฝ่าย หรือคำเฉพาะ')
        self.note.setMaximumHeight(90)
        box.addWidget(self.note)
        save = QPushButton('บันทึกเป็นร่าง')
        save.clicked.connect(self.stage_notes)
        box.addWidget(save, alignment=Qt.AlignmentFlag.AlignLeft)
        self.manual.setVisible(False)
        manual.addWidget(self.manual)
        left.addWidget(manual_card)
        left.addStretch(1)

        notes_card, notes = card('2 · ตรวจและอนุมัติโน้ต', 'ติ๊กโน้ตที่ถูกต้องและไม่สปอยล์ แล้วกดอนุมัติ '
                                 'เฉพาะโน้ตที่อนุมัติแล้วถูกใช้ตอนแปล')
        pick = QHBoxLayout()
        pick.setSpacing(12)
        self.select_all = QCheckBox('เลือกทั้งหมด')
        self.select_all.setTristate(False)
        self.select_all.clicked.connect(self.check_all)
        pick.addWidget(self.select_all)
        self.select_drafts = QPushButton('เลือกเฉพาะร่าง')
        self.select_drafts.setObjectName('link')
        self.select_drafts.setCursor(Qt.CursorShape.PointingHandCursor)
        self.select_drafts.clicked.connect(self.check_drafts)
        pick.addWidget(self.select_drafts)
        pick.addStretch(1)
        self.picked = QLabel()
        self.picked.setObjectName('hint')
        pick.addWidget(self.picked)
        self.show_filter = QComboBox()
        self.show_filter.addItems(['แสดงทั้งหมด', 'เฉพาะร่าง', 'เฉพาะที่อนุมัติแล้ว'])
        self.show_filter.setAccessibleName('กรองโน้ต')
        self.show_filter.currentIndexChanged.connect(self.apply_filter)
        pick.addWidget(self.show_filter)
        notes.addLayout(pick)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(['โน้ต', 'ที่มา', 'สถานะ'])
        self.table.setAccessibleName('โน้ตของเกม')
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 130)
        self.table.setColumnWidth(2, 96)
        self.table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.table.verticalHeader().setVisible(False)
        header.sectionResized.connect(lambda *_: self.table.resizeRowsToContents())
        self.table.itemChanged.connect(self.update_picked)
        self.table.itemSelectionChanged.connect(self.update_picked)
        self.table.setWordWrap(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setMinimumHeight(240)
        notes.addWidget(self.table, 1)
        actions = QHBoxLayout()
        approve = QPushButton('อนุมัติที่เลือก')
        approve.setObjectName('primary')
        approve.clicked.connect(self.approve_selected)
        edit = QPushButton('คัดลอกไปแก้')
        edit.clicked.connect(self.copy_selected)
        remove = QPushButton('ลบที่เลือก')
        remove.setObjectName('danger')
        remove.clicked.connect(self.delete_selected)
        self.suggest = QPushButton('เสนอคำศัพท์จากโน้ต')
        self.suggest.setToolTip('ให้โมเดลหาชื่อเฉพาะในโน้ต แล้วเลือกเพิ่มเข้าคำศัพท์เกม')
        self.suggest.clicked.connect(self.suggest_terms)
        for button in (approve, edit, self.suggest):
            actions.addWidget(button)
        actions.addStretch(1)
        actions.addWidget(remove)
        notes.addLayout(actions)
        self.note_actions = actions
        # On a narrow window the suggestion button moves to its own line so the page never scrolls sideways.
        self.extra_actions = QHBoxLayout()
        notes.addLayout(self.extra_actions)
        self.compact = False
        columns.addWidget(notes_card, 7)

        self.status = QLabel()
        self.status.setObjectName('feedback')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.url.textChanged.connect(self.source_changed)
        self.note.textChanged.connect(self.note_changed)
        self.draft.setEnabled(False)
        self.setEnabled(self.store is not None)

    def set_compact(self, compact):
        """Narrow window: smaller page margins and the table buttons on two lines."""
        margin = 14 if compact else 28
        self.layout().setContentsMargins(margin, 22, margin, 18)
        if compact == self.compact:
            return
        self.compact = compact
        if compact:
            self.note_actions.removeWidget(self.suggest)
            self.extra_actions.addWidget(self.suggest)
            self.extra_actions.addStretch(1)
        else:
            self.extra_actions.removeWidget(self.suggest)
            while self.extra_actions.count():
                self.extra_actions.takeAt(0)
            self.note_actions.insertWidget(2, self.suggest)

    def show_manual(self, shown):
        self.manual.setVisible(shown)
        self.manual_toggle.setText(('▾' if shown else '▸') + '  เขียนโน้ตเอง / ดูเนื้อหาหน้าที่อ่าน')

    def set_game(self, game, name, profile=None):
        self.game, self.game_name = game, name
        self.profile = profile or {}
        self.url.clear()
        self.note.clear()
        self.excerpt.clear()
        self.permission.setChecked(False)
        self.setEnabled(self.store is not None and game is not None)
        self.status.setText('เริ่มจากขั้นที่ 1 ด้านซ้าย โน้ตร่างจะขึ้นในตารางด้านขวาให้ตรวจก่อนอนุมัติ')
        self.source_changed()
        self.load_sources()
        self.refresh()
        if game is not None and self.store is not None and self.sources.count() == 0 and self.table.rowCount() == 0:
            self.status.setText(f'ยังไม่มีข้อมูลของ {name} กด “ค้นหาข้อมูลเกมให้” เพื่อหาหน้า Wikipedia '
                                'แล้วให้โมเดลในเครื่องสรุปเป็นโน้ตร่าง ไม่มีค่าใช้จ่าย และอ่านเฉพาะเมื่อกด')

    def load_sources(self):
        self.sources.clear()
        if self.store is None or self.game is None:
            return
        try:
            saved = self.journal.game_sources(self.game)
        except sqlite3.Error as error:
            saved = []
            self.status.setText(str(error))
        for source in self.profile.get('sources', []):
            if source.get('readable', True):
                self.add_source_item(source['url'], source.get('scope', ''), built_in=True)
        for url in saved:
            self.add_source_item(url, 'เพิ่มเอง', built_in=False)

    def add_source_item(self, url, scope, built_in):
        item = QListWidgetItem(f'{url}  ·  {scope}' if scope else url)
        item.setToolTip(url)
        item.setData(Qt.ItemDataRole.UserRole, url)
        item.setData(Qt.ItemDataRole.UserRole + 1, built_in)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Checked)
        self.sources.addItem(item)

    def checked_sources(self):
        return [self.sources.item(row).data(Qt.ItemDataRole.UserRole) for row in range(self.sources.count())
                if self.sources.item(row).checkState() == Qt.CheckState.Checked]

    def add_source(self):
        try:
            url = source_url(self.url.text())
            urls = self.journal.game_sources(self.game)
            if url in urls or url in {source['url'] for source in self.profile.get('sources', [])}:
                self.status.setText('URL นี้อยู่ในรายการแล้ว')
                return
            self.journal.set_game_sources(self.game, [*urls, url])
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(str(error))
            return
        self.load_sources()
        self.status.setText('เพิ่มเข้ารายการแหล่งข้อมูลของเกมนี้แล้ว')

    def remove_selected_source(self):
        item = self.sources.currentItem()
        if item is None or item.data(Qt.ItemDataRole.UserRole + 1):
            self.status.setText('เลือกแหล่งที่เพิ่มเองก่อน แหล่งที่มากับโปรไฟล์เกมเอาออกไม่ได้')
            return
        try:
            urls = [url for url in self.journal.game_sources(self.game) if url != item.data(Qt.ItemDataRole.UserRole)]
            self.journal.set_game_sources(self.game, urls)
        except sqlite3.Error as error:
            self.status.setText(str(error))
            return
        self.load_sources()

    def research_selected(self):
        if self.worker is not None:
            return
        sources = self.checked_sources()
        if not sources:
            self.status.setText('ติ๊กเลือกแหล่งข้อมูลอย่างน้อยหนึ่งแหล่ง')
            return
        if not self.permission.isChecked():
            self.status.setText('ติ๊กยืนยันสิทธิ์ใช้แหล่งข้อมูลก่อนอ่าน')
            return
        model, game, hints = self.model(), self.game_name, self.research_hints()
        if not model:
            self.status.setText('ตรวจ Ollama และโมเดลในหน้าตั้งค่าก่อนสรุป')
            return
        self.start_task(lambda: research_sources(sources, model, game, hints), self.store_research,
                        f'กำลังอ่านและสรุป {len(sources)} แหล่ง…')

    def research_hints(self):
        try:
            return tuple(self.journal.glossary(self.game, self.profile.get('glossary', {})))
        except (ValueError, sqlite3.Error):
            return tuple(self.profile.get('glossary', {}))

    def discover_sources(self):
        """Look the game up on Wikipedia by name, keep the page as a source and draft notes from it."""
        if self.worker is not None or self.store is None:
            return
        if not self.permission.isChecked():
            self.status.setText('ติ๊กยืนยันสิทธิ์ใช้แหล่งข้อมูลก่อนค้นหา')
            return
        name, model, hints = self.game_name, self.model(), self.research_hints()
        if not model:
            self.status.setText('ตรวจ Ollama และโมเดลในหน้าตั้งค่าก่อนค้นหาและสรุป')
            return
        self.start_task(lambda: discover_and_research(name, model, name, hints), self.store_discovery,
                        f'กำลังหาหน้า Wikipedia ของ {name} แล้วสรุป…')

    def store_discovery(self, result):
        found, drafted, failed = result
        if not found:
            self.status.setText(f'ไม่พบหน้า Wikipedia ภาษาอังกฤษของ {self.game_name} '
                                'ลองวาง URL วิกิหรือหน้าข้อมูลของเกมเองในช่องด้านบน')
            return
        try:
            known = set(self.journal.game_sources(self.game)) | {
                source['url'] for source in self.profile.get('sources', [])}
            new = [url for url in found if url not in known]
            if new:
                self.journal.set_game_sources(self.game, [*self.journal.game_sources(self.game), *new])
        except sqlite3.Error as error:
            self.status.setText(str(error))
            return
        self.load_sources()
        self.store_research((drafted, failed))

    def store_research(self, result):
        drafted, failed = result
        today = date.today().isoformat()
        count = 0
        try:
            for url, notes in drafted:
                if notes:
                    self.store.add_notes(self.game, notes, url, today)
                    count += len(notes)
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(str(error))
            return
        self.refresh()
        message = [f'ได้โน้ตร่าง {count} ข้อจาก {len(drafted)} แหล่ง ตรวจแล้วกดอนุมัติที่เลือก']
        for url, error in failed:
            message.append(f'อ่านไม่ได้ {url} · {error}')
        self.status.setText('\n'.join(message))

    def source_changed(self):
        self.origin = ''
        self.source_date = ''
        self.excerpt.clear()
        self.draft.setEnabled(False)

    def note_changed(self):
        if not self.note.toPlainText().strip():
            self.draft_origin = ''
            self.draft_date = ''

    def read_source(self):
        if self.worker is not None:
            return
        if not self.permission.isChecked():
            self.status.setText('ติ๊กยืนยันสิทธิ์ใช้แหล่งข้อมูลก่อนอ่าน')
            return
        url = self.url.text()
        self.source_changed()
        self.start_task(lambda: fetch_source(url), self.show_source)

    def show_source(self, result):
        self.origin, text = result
        self.source_date = date.today().isoformat()
        self.excerpt.setPlainText(text)
        self.manual_toggle.setChecked(True)
        self.status.setText('ตรวจเนื้อหาด้านบน หรือกดให้โมเดลสรุปเป็นโน้ต')

    def draft_notes(self):
        if self.worker is not None or not self.origin:
            return
        if self.note.toPlainText().strip():
            self.status.setText('บันทึกหรือล้างโน้ตที่ค้างอยู่ก่อนให้โมเดลสรุปใหม่')
            return
        text = self.excerpt.toPlainText()
        model, game, hints = self.model(), self.game_name, tuple(self.profile.get('glossary', {}))
        if not model:
            self.status.setText('ตรวจ Ollama และโมเดลในหน้าตั้งค่าก่อนสรุป')
            return
        self.start_task(lambda: LocalClient().draft_source_notes(model, game, text, hints=hints), self.show_drafts)

    def show_drafts(self, drafts):
        if drafts:
            self.draft_origin = self.origin
            self.draft_date = self.source_date
            self.note.setPlainText('\n'.join(drafts))
        self.status.setText('ตรวจโน้ตที่ได้ก่อนบันทึก' if drafts else 'โมเดลไม่พบข้อมูลพื้นฐานที่เหมาะจะเก็บ')

    def suggest_terms(self):
        if self.worker is not None:
            return
        try:
            notes = [note for _, note, _, _, _ in self.store.notes(self.game)]
        except sqlite3.Error as error:
            self.status.setText(str(error))
            return
        if not notes:
            self.status.setText('ยังไม่มีโน้ต อ่านแหล่งข้อมูลหรือเขียนโน้ตก่อน')
            return
        model, game = self.model(), self.game_name
        if not model:
            self.status.setText('ตรวจ Ollama และโมเดลในหน้าตั้งค่าก่อนเสนอคำศัพท์')
            return
        self.start_task(lambda: LocalClient().suggest_terms(model, game, notes), self.choose_terms,
                        'กำลังหาชื่อเฉพาะในโน้ต…')

    def choose_terms(self, terms):
        try:
            glossary = self.journal.glossary(self.game, self.profile.get('glossary', {}))
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(f'อ่านคำศัพท์เกมไม่ได้ · {error}')
            return
        known = {term.casefold() for term in glossary}
        terms = [term for term in terms if term.casefold() not in known]
        if not terms:
            self.status.setText('ไม่พบชื่อเฉพาะใหม่ที่ยังไม่อยู่ในคำศัพท์เกม')
            return
        dialog = TermDialog(terms, self)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        chosen = dialog.selected()
        dialog.deleteLater()
        if not accepted or not chosen:
            self.status.setText('ยังไม่ได้เพิ่มคำศัพท์')
            return
        try:
            self.journal.set_glossary(self.game, {**glossary, **{term: term for term in chosen}})
        except sqlite3.Error as error:
            self.status.setText(f'บันทึกคำศัพท์ไม่สำเร็จ · {error}')
            return
        self.status.setText(f'เพิ่ม {len(chosen)} คำเข้าคำศัพท์เกมแล้ว: {", ".join(chosen)}')

    def start_task(self, operation, callback, message='กำลังทำงาน…'):
        self.status.setText(message)
        self.setEnabled(False)
        self.worker = BackgroundTask(operation, self)
        self.busy.emit(True)
        self.worker.ready.connect(callback)
        self.worker.failed.connect(self.status.setText)
        self.worker.finished.connect(self.finish_task)
        self.worker.start()

    def finish_task(self):
        self.worker.deleteLater()
        self.worker = None
        self.setEnabled(True)
        self.draft.setEnabled(bool(self.origin))
        self.busy.emit(False)

    def stage_notes(self):
        notes = [line for line in self.note.toPlainText().splitlines() if line.strip()]
        try:
            url = self.draft_origin or self.origin or (source_url(self.url.text()) if self.url.text().strip() else '')
            retrieved = self.draft_date or self.source_date or date.today().isoformat()
            self.store.add_notes(self.game, notes, url, retrieved)
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(str(error))
            return
        self.note.clear()
        self.refresh()
        self.status.setText('บันทึกร่างแล้ว กดอนุมัติโน้ตที่ต้องการให้ใช้ตอนแปล')

    def refresh(self):
        self.table.blockSignals(True)
        self.table.setRowCount(0)
        try:
            notes = self.store.notes(self.game) if self.store is not None and self.game is not None else []
        except sqlite3.Error as error:
            self.status.setText(str(error))
            notes = []
        for note_id, note, url, retrieved, approved in notes:
            row = self.table.rowCount()
            self.table.insertRow(row)
            item = QTableWidgetItem(note)
            item.setToolTip(f'<qt>{escape(note)}</qt>')
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            item.setData(Qt.ItemDataRole.UserRole, note_id)
            item.setData(Qt.ItemDataRole.UserRole + 1, bool(approved))
            self.table.setItem(row, 0, item)
            source = QTableWidgetItem(source_label(url))
            source.setData(Qt.ItemDataRole.UserRole, url)
            source.setData(Qt.ItemDataRole.UserRole + 1, retrieved)
            source.setToolTip(f'<qt>{escape(url or MANUAL_NOTE)}<br>อ่านเมื่อ {escape(retrieved)}</qt>')
            self.table.setItem(row, 1, source)
            status = QTableWidgetItem('อนุมัติแล้ว' if approved else 'ร่าง')
            status.setForeground(QColor('#8fe0bf' if approved else '#e6bd62'))
            self.table.setItem(row, 2, status)
        self.table.blockSignals(False)
        self.apply_filter()

    def visible_rows(self):
        return [row for row in range(self.table.rowCount()) if not self.table.isRowHidden(row)]

    def checked_rows(self):
        return [row for row in self.visible_rows()
                if self.table.item(row, 0).checkState() == Qt.CheckState.Checked]

    def set_checked(self, rows):
        self.table.blockSignals(True)
        for row in range(self.table.rowCount()):
            self.table.item(row, 0).setCheckState(Qt.CheckState.Checked if row in rows else Qt.CheckState.Unchecked)
        self.table.blockSignals(False)
        self.update_picked()

    def check_all(self, checked):
        self.set_checked(set(self.visible_rows()) if checked else set())

    def check_drafts(self):
        self.set_checked({row for row in self.visible_rows()
                          if not self.table.item(row, 0).data(Qt.ItemDataRole.UserRole + 1)})

    def apply_filter(self):
        wanted = self.show_filter.currentIndex()
        for row in range(self.table.rowCount()):
            approved = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole + 1)
            self.table.setRowHidden(row, wanted == 1 and approved or wanted == 2 and not approved)
        # Rows that are hidden are never acted on.
        self.set_checked(set(self.checked_rows()))
        self.table.resizeRowsToContents()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Wrapped notes need new row heights once the note column has its final width.
        self.table.resizeRowsToContents()

    def update_picked(self, *_):
        visible, checked = len(self.visible_rows()), len(self.checked_rows())
        selected = len(self.selected_rows())
        self.picked.setText(f'เลือก {selected} จาก {visible}' if visible else 'ยังไม่มีโน้ต')
        self.select_all.setChecked(bool(visible) and checked == visible)

    def selected_rows(self):
        """Ticked rows; without ticks, the highlighted rows (Ctrl/Shift selection)."""
        return self.checked_rows() or sorted(
            {index.row() for index in self.table.selectionModel().selectedRows() if not self.table.isRowHidden(index.row())})

    def approve_selected(self):
        self.update_notes(self.store.approve)

    def copy_selected(self):
        rows = self.selected_rows()
        if len(rows) != 1:
            self.status.setText('เลือกโน้ตหนึ่งรายการเพื่อคัดลอก')
            return
        row = rows[0]
        item = self.table.item(row, 0)
        if item is None:
            return
        if self.note.toPlainText().strip():
            self.status.setText('บันทึกหรือล้างโน้ตที่ค้างอยู่ก่อนคัดลอกโน้ตอื่น')
            return
        source = self.table.item(row, 1).data(Qt.ItemDataRole.UserRole) or ''
        self.url.setText(source)
        self.draft_origin = source
        self.draft_date = self.table.item(row, 1).data(Qt.ItemDataRole.UserRole + 1)
        self.note.setPlainText(item.text())
        self.manual_toggle.setChecked(True)

    def delete_selected(self):
        rows = self.selected_rows()
        if rows and QMessageBox.question(self, 'ลบโน้ต', f'ลบโน้ตที่เลือก {len(rows)} รายการใช่ไหม?') == QMessageBox.StandardButton.Yes:
            self.update_notes(self.store.delete, rows)

    def update_notes(self, operation, rows=None):
        if rows is None:
            rows = self.selected_rows()
        if not rows:
            self.status.setText('ติ๊กโน้ตในตารางก่อน หรือกดเลือกทั้งหมด')
            return
        try:
            for row in rows:
                operation(self.game, self.table.item(row, 0).data(Qt.ItemDataRole.UserRole))
        except sqlite3.Error as error:
            self.status.setText(str(error))
            return
        self.refresh()
