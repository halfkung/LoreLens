import json
import sqlite3
import sys
import time
from pathlib import Path
from uuid import uuid4
from PySide6.QtCore import QEvent, QSignalBlocker, QThread, QTimer, Signal, Qt
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication, QBoxLayout, QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout,
    QFrame, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSplitter, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)
from PIL import Image
from .appearance import ScreenshotPreview, apply_theme, card, page_header, set_state
from .core import (
    DEFAULT_MODEL, Journal, LocalClient, OllamaConnectionError, RecentLines, caption_fingerprint, load_profile, read_screenshot, render_screenshot,
    low_vram, same_caption, set_low_vram,
)
from .crop import CropDialog
from .discovery import find_installed_games, game_name
from .game_picker import GamePicker
from .library_panel import LibraryPanel
from .game_watch import GameWatcher
from .live_panel import LivePanel
from .ollama_service import OllamaService
from .rehearsal import RehearsalDialog
from .settings_panel import SettingsDialog, set_model_choices
from .storage import crop_from_region, journal_path, region_from_crop
from .task import BackgroundTask


WIDE_CONTENT = 880  # content width (px) below which page columns stack vertically
CHOOSE_GAME_HINT = 'เลือกเกมที่ติดตั้งไว้ หรือเพิ่มด้วยชื่อเพื่อแปลภาพและบทพูดของเกมอื่น'


class GlossaryDialog(QDialog):
    def __init__(self, parent, journal, profile, entries):
        super().__init__(parent)
        self.journal = journal
        self.profile = profile
        self.setWindowTitle(f'คำศัพท์เกม · {profile["name"]}')
        self.resize(550, 360)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel('ชื่อเฉพาะที่ต้องการคงไว้ ให้ใส่คำเดิมทั้งสองช่อง'))
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(['คำต้นฉบับ', 'คำที่ใช้ในคำแปล'])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 220)
        layout.addWidget(self.table)
        actions = QHBoxLayout()
        add = QPushButton('เพิ่มคำ')
        remove = QPushButton('ลบแถวที่เลือก')
        restore = QPushButton('คืนค่าเริ่มต้น')
        add.clicked.connect(self.add_row)
        remove.clicked.connect(self.remove_row)
        restore.clicked.connect(lambda: self.load_entries(profile['glossary']))
        for button in (add, remove, restore):
            actions.addWidget(button)
        layout.addLayout(actions)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.message)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText('บันทึก')
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('ยกเลิก')
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.load_entries(entries)

    def load_entries(self, entries):
        self.table.setRowCount(0)
        for source, target in sorted(entries.items(), key=lambda entry: entry[0].casefold()):
            row = self.table.rowCount()
            self.table.insertRow(row)
            self.table.setItem(row, 0, QTableWidgetItem(source))
            self.table.setItem(row, 1, QTableWidgetItem(target))

    def add_row(self):
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setCurrentCell(row, 0)

    def remove_row(self):
        if self.table.currentRow() >= 0:
            self.table.removeRow(self.table.currentRow())

    def accept(self):
        entries = {}
        seen = set()
        for row in range(self.table.rowCount()):
            source, target = [(self.table.item(row, column) or QTableWidgetItem()).text().strip() for column in (0, 1)]
            if not source and not target:
                continue
            if not source or not target or max(len(source), len(target)) > 80:
                self.message.setText(f'แถว {row + 1} ต้องมีคำทั้งสองช่อง ช่องละ 1–80 ตัวอักษร')
                return
            if source.casefold() in seen:
                self.message.setText(f'แถว {row + 1} มีคำต้นฉบับซ้ำกับแถวอื่น')
                return
            seen.add(source.casefold())
            entries[source] = target
        try:
            self.journal.set_glossary(self.profile['id'], entries)
        except sqlite3.Error as error:
            self.message.setText(f'บันทึกคำศัพท์ไม่สำเร็จ · {error}')
            return
        super().accept()


class Worker(QThread):
    finished_result = Signal(object, float)
    failed = Signal(str)
    connection_failed = Signal(str)

    def __init__(self, args, parent):
        super().__init__(parent)
        self.args = args

    def run(self):
        try:
            start = time.monotonic()
            result = LocalClient().translate_result(**self.args)
            self.finished_result.emit(result, time.monotonic() - start)
        except OllamaConnectionError as error:
            self.connection_failed.emit(str(error))
            self.failed.emit(str(error))
        except Exception as error:
            self.failed.emit(str(error))


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName('workspace')
        self.setMinimumSize(740, 600)
        self.resize(1160, 780)
        self.tracks_screen = False
        self.profile = None
        self.setWindowTitle('LoreLens')
        self.image = None
        self.image_name = ''
        self.worker = None
        self.original_image = None
        self.full_preview = None
        self.image_crop = None
        self.region = None
        self.result = None
        self.recent = RecentLines()
        self.result_in_context = False
        self.repeat = None
        self.pending_repeat = None
        self.model_check = None
        self.rehearsal_dialog = None
        self.installed_models = None
        self.model_phase = 'checking'
        self.ollama = OllamaService()
        self.preload_after_check = False
        self.model_warm = None
        journal_error = None
        preferences = {}
        try:
            self.journal = Journal(journal_path())
            preferences = self.journal.preferences()
        except (OSError, sqlite3.Error) as error:
            self.journal = None
            journal_error = str(error)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName('sidebar')
        sidebar.setFixedWidth(236)
        self.sidebar = sidebar
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(18, 22, 18, 18)
        side.setSpacing(8)
        brand = QLabel('LoreLens')
        brand.setObjectName('brand')
        side.addWidget(brand)
        tagline = QLabel('แปลซับเกมเป็นไทยด้วยโมเดลในเครื่อง')
        tagline.setObjectName('tagline')
        tagline.setWordWrap(True)
        side.addWidget(tagline)
        side.addSpacing(16)
        side.addWidget(self.side_label('เกมที่เล่น'))
        self.game = QComboBox(self)
        self.game.hide()
        self.game_label = QLabel('ยังไม่ได้เลือกเกม')
        self.game_label.setWordWrap(True)
        default_profile = load_profile()
        self.profiles = {default_profile['id']: default_profile}
        # Games with a profile shipped in LoreLens stay listed even when no launcher scan finds them (AION 2 is
        # installable through NC's own launcher, which the Steam/Epic scan cannot see).
        self.builtin_games = {default_profile['id']}
        self.manual_games = {name.removeprefix('manual_game:') for name, value in preferences.items()
                             if name.startswith('manual_game:') and value == '1'}
        # A shipped profile the user deleted: its data is gone and it is no longer listed until chosen by name.
        self.hidden_games = {name.removeprefix('hidden_game:') for name, value in preferences.items()
                             if name.startswith('hidden_game:') and value == '1'}
        side.addWidget(self.game_label)
        self.add_game = QPushButton('เลือกเกม…')
        self.add_game.setObjectName('link')
        self.add_game.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_game.clicked.connect(self.create_game)
        side.addWidget(self.add_game)
        if self.journal is not None:
            for identifier, name in self.journal.library.games():
                self.add_game_profile(identifier, name)
        side.addSpacing(14)
        side.addWidget(self.side_label('เมนู'))
        self.nav = QButtonGroup(self)
        self.nav.setExclusive(True)
        self.nav_buttons = []
        self.nav_area = QVBoxLayout()
        self.nav_area.setSpacing(4)
        side.addLayout(self.nav_area)
        side.addStretch(1)
        self.live_status = QLabel('แปลสดปิดอยู่')
        self.live_status.setObjectName('pill')
        side.addWidget(self.live_status, 0, Qt.AlignmentFlag.AlignLeft)
        side.addSpacing(10)
        side.addWidget(self.side_label('โมเดลในเครื่อง'))
        self.model = QComboBox()
        self.model.setAccessibleName('โมเดลในเครื่อง')
        self.model.setToolTip('โมเดล Gemma ใน Ollama ที่ใช้แปลทุกหน้า')
        set_model_choices(self.model, None, preferences.get('model', DEFAULT_MODEL))
        side.addWidget(self.model)
        self.model_state = QLabel('กำลังตรวจ Ollama…')
        self.model_state.setObjectName('pill')
        side.addWidget(self.model_state, 0, Qt.AlignmentFlag.AlignLeft)
        side.addSpacing(8)
        self.settings = QPushButton('ตั้งค่าและตรวจระบบ')
        self.settings.setObjectName('ghost')
        self.settings.clicked.connect(self.open_settings)
        side.addWidget(self.settings)
        root.addWidget(sidebar)
        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)

        self.live_page = LivePanel(self.journal, self.ready_model, self.current_glossary_profile, self,
                                   model_status=lambda: (self.model_state.text(), self.model_phase in ('checking', 'loading')))
        self.live_page.settings_requested.connect(self.open_settings)
        self.live_page.rehearsal_requested.connect(self.open_rehearsal)
        self.live_page.session.connection_failed.connect(self.model_check_failed)
        self.live_page.state.connect(self.show_live_state)
        self.watcher = GameWatcher(self)
        self.watcher.entered.connect(self.game_in_front)
        self.watcher.left.connect(lambda: self.live_page.set_game_in_front(False))
        self.watcher.closed.connect(self.live_page.game_closed)
        self.live_page.executables_changed.connect(self.load_game_executables)
        self.add_page(self.live_page, 'แปลสด')

        self.rehearsal = QPushButton('ลองซับบนภาพ')
        self.rehearsal.setObjectName('rehearsal')
        self.rehearsal.setToolTip('ดูซับไทยบนชุดภาพตัวอย่างหรือภาพเกมที่บันทึกไว้')
        self.rehearsal.clicked.connect(self.open_rehearsal)
        self.glossary = QPushButton('คำศัพท์เกม')
        self.glossary.setToolTip('กำหนดคำแปลหรือเก็บชื่อเฉพาะตามต้นฉบับ')
        self.glossary.clicked.connect(self.edit_glossary)
        self.translator = QWidget()
        self.translator.setObjectName('page')
        self.add_page(self.translator, 'แปลภาพและข้อความ')
        layout = QVBoxLayout(self.translator)
        layout.setContentsMargins(28, 22, 28, 18)
        layout.setSpacing(14)
        layout.addWidget(page_header('แปลภาพและข้อความ', 'เปิดภาพหน้าจอที่บันทึกไว้หรือวางข้อความ แล้วแปลเป็นไทย',
                                     (self.rehearsal, self.glossary)))

        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(14)
        input_card, inputs = card('ต้นฉบับ')
        output_card, results = card('คำแปลภาษาไทย')
        self.split.addWidget(input_card)
        self.split.addWidget(output_card)
        self.split.setSizes([500, 520])
        layout.addWidget(self.split, 1)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.choose = QPushButton('เปิดไฟล์ภาพ')
        self.choose.setToolTip('เปิดภาพที่บันทึกไว้ในเครื่อง (Ctrl+O)')
        self.choose.clicked.connect(self.open_image)
        self.crop_image = QPushButton('เลือกบริเวณซับ')
        self.crop_image.setToolTip('ลากกรอบรอบซับ แอปจะจำบริเวณนี้ไว้ใช้กับภาพถัดไปของเกมนี้')
        self.crop_image.clicked.connect(self.edit_image_crop)
        self.clear_image = QPushButton('ล้างภาพ')
        self.clear_image.setObjectName('ghost')
        self.clear_image.clicked.connect(self.remove_image)
        row.addWidget(self.choose)
        row.addWidget(self.crop_image)
        row.addStretch(1)
        row.addWidget(self.clear_image)
        inputs.addLayout(row)
        self.preview = ScreenshotPreview()
        inputs.addWidget(self.preview, 3)
        label = QLabel('หรือวางข้อความ')
        label.setObjectName('hint')
        inputs.addWidget(label)
        self.source = QPlainTextEdit()
        self.source.setAccessibleName('บทพูดต้นฉบับ')
        self.source.setPlaceholderText('วางบทสนทนาหรือข้อความเควสต์ภาษาอังกฤษที่นี่')
        inputs.addWidget(self.source, 1)
        self.go = QPushButton('แปลเป็นไทย')
        self.go.setToolTip('แปลด้วยโมเดลในเครื่อง (Ctrl+Enter)')
        self.go.setObjectName('primary')
        self.go.setCursor(Qt.CursorShape.PointingHandCursor)
        self.go.clicked.connect(self.translate)
        inputs.addWidget(self.go)

        self.output = QPlainTextEdit()
        self.output.setObjectName('thaiOutput')
        self.output.setAccessibleName('คำแปลภาษาไทย')
        self.output.setPlaceholderText('คำแปลจะแสดงที่นี่')
        self.result_input = QLabel()
        self.result_input.setObjectName('hint')
        self.result_input.setWordWrap(True)
        self.result_input.setTextFormat(Qt.TextFormat.PlainText)
        self.result_input.hide()
        self.translation_input = ''
        results.addWidget(self.result_input)
        results.addWidget(self.output, 3)
        row = QHBoxLayout()
        label = QLabel('ต้นฉบับที่โมเดลอ่านได้')
        label.setObjectName('hint')
        row.addWidget(label, 1)
        self.retranslate = QPushButton('แปลต้นฉบับอีกครั้ง')
        self.retranslate.setEnabled(False)
        self.retranslate.clicked.connect(self.translate_edited_source)
        row.addWidget(self.retranslate)
        results.addLayout(row)
        self.transcript = QPlainTextEdit()
        self.transcript.setAccessibleName('ต้นฉบับที่โมเดลอ่านได้')
        self.transcript.setPlaceholderText('หากโมเดลอ่านผิด แก้คำที่นี่แล้วกดแปลอีกครั้ง')
        results.addWidget(self.transcript, 2)
        row = QHBoxLayout()
        self.context_label = QLabel()
        self.context_label.setObjectName('hint')
        self.context_label.setToolTip('บรรทัดที่แปลล่าสุดจะส่งไปเป็นบริบทให้โมเดลรู้ว่าใครพูดถึงใคร '
                                      'เก็บไว้ในหน่วยความจำเท่านั้น ปิดแอปหรือเปลี่ยนเกมแล้วหายไป')
        row.addWidget(self.context_label)
        self.new_scene = QPushButton('เริ่มฉากใหม่')
        self.new_scene.setObjectName('ghost')
        self.new_scene.setToolTip('ล้างบรรทัดก่อนหน้าที่จำไว้ ใช้เมื่อเปลี่ยนฉากหรือบทสนทนาใหม่')
        self.new_scene.clicked.connect(self.start_new_scene)
        row.addWidget(self.new_scene)
        row.addStretch(1)
        results.addLayout(row)
        self.status = QLabel('เปิดไฟล์ภาพหรือวางบทพูด แล้วกดแปลเป็นไทย')
        self.status.setObjectName('feedback')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.transcript.textChanged.connect(self.update_retranslate)
        self.library_page = LibraryPanel(self.journal, self.ready_model, self)
        self.library_page.glossary_requested.connect(self.edit_glossary)
        self.add_page(self.library_page, 'คลังข้อมูลเกม')
        # Tab follows the sidebar from top to bottom, then the page; the menu buttons were created after the pages.
        order = [self.add_game, *self.nav_buttons, self.model, self.settings]
        for first, second in zip(order, order[1:]):
            QWidget.setTabOrder(first, second)
        empty = QWidget()
        empty.setObjectName('page')
        empty_layout = QVBoxLayout(empty)
        empty_layout.setContentsMargins(28, 24, 28, 24)
        empty_layout.addStretch()
        empty_card, empty_content = card('ยังไม่ได้เลือกเกม')
        empty_card.setMaximumWidth(510)
        self.empty_hint = QLabel(CHOOSE_GAME_HINT)
        self.empty_hint.setObjectName('muted')
        self.empty_hint.setWordWrap(True)
        empty_content.addWidget(self.empty_hint)
        self.empty_choose = QPushButton('เลือกเกม…')
        self.empty_choose.setObjectName('primary')
        self.empty_choose.clicked.connect(self.create_game)
        empty_content.addWidget(self.empty_choose, 0, Qt.AlignmentFlag.AlignLeft)
        empty_layout.addWidget(empty_card, 0, Qt.AlignmentFlag.AlignHCenter)
        empty_layout.addStretch()
        self.empty_index = self.pages.addWidget(empty)
        self.library_page.set_game(None, '')
        self.library_page.busy.connect(self.update_game_actions)
        self.game.currentIndexChanged.connect(self.select_game)
        self.game.activated.connect(self.remember_choice)
        self.model.currentIndexChanged.connect(lambda: self.live_page.refresh())
        self.reopen_game = preferences.get('reopen_game') == '1'
        self.apply_diagnostics(preferences.get('live_diagnostics') == '1')
        set_low_vram(preferences.get('low_vram') == '1')
        self.refresh_game_choices(find_installed_games(), preferences.get('game', '') if self.reopen_game else '')
        QShortcut(QKeySequence('Ctrl+O'), self.translator, activated=self.choose.click)
        QShortcut(QKeySequence('Ctrl+Return'), self.translator, activated=self.go.click)
        self.show_page(self.nav.checkedId() if self.nav.checkedId() >= 0 else 0)
        self.update_game_actions()
        self.update_image_actions()
        self.load_game_executables()
        self.watcher.start()
        self.update_context_label()
        if journal_error is not None:
            self.glossary.setEnabled(False)
            self.status.setText(f'เปิดไฟล์ข้อมูลในเครื่องไม่ได้ ยังแปลได้ตามปกติ · {journal_error}')

    @staticmethod
    def side_label(text):
        label = QLabel(text)
        label.setObjectName('sideLabel')
        return label

    def add_page(self, page, title):
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        scroll.setAccessibleName(title)
        index = self.pages.addWidget(scroll)
        button = QPushButton(title)
        button.setObjectName('nav')
        button.setCheckable(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda: self.show_page(index))
        self.nav.addButton(button, index)
        self.nav_buttons.append(button)
        self.nav_area.addWidget(button)

    def show_page(self, index):
        self.pages.setCurrentIndex(index if self.profile else self.empty_index)
        self.nav_buttons[index].setChecked(True)

    def load_game_executables(self):
        if self.journal is None:
            return
        try:
            self.watcher.set_games(self.journal.game_executables())
        except sqlite3.Error:
            pass

    def game_in_front(self, game):
        """Switch only when there is no other live session, pending work or draft.

        The watcher only knows games whose window the user linked in the live page, so a game in front is an
        explicit choice even when no game is selected yet (AION 2 is not found by the Steam/Epic scan)."""
        if game != self.game.currentData():
            self.live_page.set_game_in_front(False)
            if (not self.game.isEnabled() or self.live_page.session.running or self.live_page.picking
                    or QApplication.activeModalWidget() is not None
                    or self.source.toPlainText().strip() or self.image is not None
                    or self.library_page.note.toPlainText().strip()):
                return
            index = self.game.findData(game)
            if index > 0:
                self.game.setCurrentIndex(index)
        if game == self.game.currentData():
            self.live_page.set_game_in_front(True)

    def show_live_state(self, text, state):
        self.live_status.setText(text)
        set_state(self.live_status, state)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_columns()

    def fit_columns(self):
        """Put each page's two columns side by side on a wide window and one above the other on a narrow one."""
        if not hasattr(self, 'library_page'):
            return
        wide = self.width() - self.sidebar.width() >= WIDE_CONTENT
        direction = QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom
        for columns in (self.live_page.columns, self.library_page.columns):
            if columns.direction() != direction:
                columns.setDirection(direction)
        live_margin = 28 if wide else 14
        self.live_page.layout().setContentsMargins(live_margin, 16, live_margin, 12)
        self.library_page.set_compact(not wide)
        orientation = Qt.Orientation.Horizontal if wide else Qt.Orientation.Vertical
        if self.split.orientation() != orientation:
            self.split.setOrientation(orientation)

    def showEvent(self, event):
        super().showEvent(event)
        if not self.tracks_screen and self.windowHandle() is not None:
            self.windowHandle().screenChanged.connect(self.schedule_screen_fit)
            self.tracks_screen = True
        self.schedule_screen_fit()

    def changeEvent(self, event):
        super().changeEvent(event)
        if (event.type() != QEvent.Type.ActivationChange or not hasattr(self, 'empty_index') or not self.isActiveWindow()
                or not self.profile or self.always_listed(self.profile['id']) or not self.add_game.isEnabled()
                or self.library_page.note.toPlainText().strip()
                or self.source.toPlainText().strip() or self.image is not None):
            return
        installed = find_installed_games()
        if not any(game.name.casefold() == self.profile['name'].casefold() for game in installed):
            self.refresh_game_choices(installed, self.profile['id'])

    def schedule_screen_fit(self):
        # Windows may resize a window again when the display scaling changes.
        QTimer.singleShot(60, self.fit_current_screen)

    def fit_current_screen(self):
        if not self.isVisible() or self.isMaximized() or self.isFullScreen():
            return
        area = self.screen().availableGeometry()
        margins = self.windowHandle().frameMargins()
        self.resize(min(self.width(), area.width() - margins.left() - margins.right()),
                    min(self.height(), area.height() - margins.top() - margins.bottom()))
        frame = self.frameGeometry()
        x = max(area.left(), min(frame.left(), area.right() - frame.width() + 1))
        y = max(area.top(), min(frame.top(), area.bottom() - frame.height() + 1))
        if x != frame.left() or y != frame.top():
            self.move(x, y)

    def current_glossary_profile(self):
        if self.profile is None:
            raise ValueError('เลือกเกมก่อนเริ่มแปล')
        if self.journal is None:
            return self.profile
        return {**self.profile, 'glossary': self.journal.glossary(self.profile['id'], self.profile['glossary'])}

    def open_rehearsal(self):
        if self.rehearsal_dialog is not None or self.worker is not None or self.model_check is not None:
            return
        model = self.ready_model()
        if not model:
            self.status.setText('ตรวจสอบโมเดล Gemma ในหน้าตั้งค่าก่อนเริ่มลองซับ')
            return
        try:
            profile = self.current_glossary_profile()
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(f'อ่านคำศัพท์เกมไม่ได้ · {error}')
            return
        self.rehearsal_dialog = RehearsalDialog(model, profile, self, journal=self.journal)
        self.rehearsal_dialog.drained.connect(self.finish_rehearsal)
        self.update_game_actions()
        self.rehearsal_dialog.open()
        self.rehearsal_dialog.restart()

    def apply_diagnostics(self, enabled):
        self.live_page.set_diagnostics(journal_path().parent / 'live-diagnostics.jsonl' if enabled else None)

    def finish_rehearsal(self):
        self.rehearsal_dialog.deleteLater()
        self.rehearsal_dialog = None
        self.load_region()
        self.update_game_actions()

    def open_settings(self):
        current = {'model': self.model.currentText()}
        if self.journal is not None:
            try:
                current.update(self.journal.preferences())
            except sqlite3.Error as error:
                QMessageBox.warning(self, 'อ่านการตั้งค่าไม่ได้', str(error))
        current['game'] = self.game.currentData() or ''
        dialog = SettingsDialog(self.journal, self.profiles, current, self, self.installed_models, self.ollama)
        dialog.models_found.connect(self.show_installed_models)
        dialog.checking_models.connect(lambda: self.set_model_status('checking', 'กำลังตรวจ Ollama…'))
        dialog.model_check_failed.connect(self.model_check_failed)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.reopen_game = dialog.reopen_game.isChecked()
            self.apply_diagnostics(dialog.diagnostics.isChecked())
            self.status.setText('บันทึกการตั้งค่าแล้ว จะใช้ตอนเปิดแอปครั้งถัดไป')
            if dialog.low_vram.isChecked() != low_vram():
                set_low_vram(dialog.low_vram.isChecked())
                model = self.ready_model()
                if model:
                    # Load it again now with the new GPU split, instead of on the next subtitle.
                    self.preload_model(model, reload=True)
        dialog.deleteLater()

    def auto_start_enabled(self):
        if self.journal is None:
            return True
        try:
            return self.journal.preferences().get('ollama_start', '1') != '0'
        except sqlite3.Error:
            return True

    def check_local_models(self, startup=False):
        """Find the installed models. At startup, also start the local Ollama and preload the model if enabled."""
        if self.model_check is not None or self.model_warm is not None:
            return
        self.go.setEnabled(False)
        self.model.setEnabled(False)
        self.settings.setEnabled(False)
        self.preload_after_check = startup and self.auto_start_enabled()
        if self.preload_after_check:
            ollama = self.ollama
            operation = lambda: (ollama.ensure(), ollama.client.models())[1]  # noqa: E731
            self.set_model_status('checking', 'กำลังเปิด Ollama…')
            self.status.setText('กำลังเปิด Ollama ในเครื่องและเตรียมโมเดล…')
        else:
            operation = lambda: LocalClient().models()  # noqa: E731
            self.set_model_status('checking', 'กำลังตรวจ Ollama…')
            self.status.setText('กำลังตรวจโมเดลในเครื่อง…')
        self.model_check = BackgroundTask(operation, self)
        self.update_game_actions()
        self.model_check.ready.connect(self.show_installed_models)
        self.model_check.failed.connect(self.model_check_failed)
        self.model_check.finished.connect(self.finish_model_check)
        self.model_check.start()

    def show_installed_models(self, tags):
        self.installed_models = tags
        previous = self.model.currentText()
        was_ready = self.model_phase == 'ready'
        set_model_choices(self.model, tags, previous)
        selected = self.model.currentText()
        if not selected:
            self.set_model_status('unavailable', 'ไม่พบโมเดล Gemma')
            self.show_model_status('ยังไม่มีโมเดล Gemma ที่รองรับ ติดตั้งแล้วกดตรวจอีกครั้งในหน้าตั้งค่า')
        elif self.preload_after_check:
            self.preload_model(selected)
        else:
            self.set_model_status('ready', 'พร้อมใช้')
            if not was_ready or selected != previous:
                self.show_model_status(f'{selected} พร้อมแล้ว เปิดไฟล์ภาพหรือวางบทพูดเพื่อเริ่มแปล')
        self.preload_after_check = False

    def preload_model(self, model, reload=False):
        """Load the model into memory now, so the first caption does not wait for a cold start. reload: take it
        out first, so a changed GPU split (VRAM saving) applies."""
        if self.model_warm is not None:
            return
        self.set_model_status('loading', 'กำลังโหลดโมเดล…')
        self.show_model_status(f'กำลังโหลด {model} ให้พร้อม ใช้งานหน้าอื่นได้ระหว่างรอ '
                               '(ครั้งแรกหลังอัปเดตไดรเวอร์การ์ดจออาจนาน 1–2 นาที)')

        def job():
            client = LocalClient()
            if reload:
                client.unload(model)
            # warm_up runs the model once, so a driver update's one-time GPU rebuild happens here, not on a subtitle.
            client.load(model, keep_alive='10m', warm_up=True)
        self.model_warm = BackgroundTask(job, self)
        self.model_warm.ready.connect(lambda _: self.model_loaded(model))
        self.model_warm.failed.connect(self.model_load_failed)
        self.model_warm.finished.connect(self.finish_preload)
        self.model_warm.start()

    def model_loaded(self, model):
        self.set_model_status('ready', 'พร้อมใช้')
        self.show_model_status(f'{model} โหลดพร้อมแล้ว เริ่มแปลสดหรือเปิดภาพได้เลย')

    def model_load_failed(self, message):
        self.set_model_status('unavailable', 'โหลดโมเดลไม่สำเร็จ')
        self.show_model_status(message)

    def finish_preload(self):
        self.model_warm.deleteLater()
        self.model_warm = None
        self.update_game_actions()

    def model_check_failed(self, message):
        self.preload_after_check = False
        self.set_model_status('unavailable', 'เชื่อมต่อ Ollama ไม่ได้')
        self.show_model_status(message)

    def set_model_status(self, phase, label):
        self.model_phase = phase
        self.model_state.setText(label)
        set_state(self.model_state, 'ok' if phase == 'ready' else 'warn' if phase == 'unavailable' else 'off')
        if phase != 'ready' and self.live_page.session.running:
            self.live_page.stop()
        self.live_page.refresh()
        self.update_game_actions()
        self.update_retranslate()

    def ready_model(self):
        return self.model.currentText() if self.model_phase == 'ready' else ''

    def show_model_status(self, message):
        if self.journal is None:
            message += ' · เปิดไฟล์ข้อมูลในเครื่องไม่ได้'
        self.status.setText(message)

    def finish_model_check(self):
        self.model_check.deleteLater()
        self.model_check = None
        self.update_game_actions()

    def add_game_profile(self, identifier, name):
        self.profiles[identifier] = {
            'id': identifier, 'name': name, 'style': 'Natural Thai game dialogue. Preserve names and quest identifiers.',
            'facts': [], 'glossary': {},
        }
        self.game.addItem(name, identifier)

    def always_listed(self, identifier):
        return ((identifier in self.builtin_games and identifier not in self.hidden_games)
                or identifier in self.manual_games)

    def refresh_game_choices(self, installed, selected):
        self.detected_games = {game.name.casefold(): game.launcher for game in installed}
        with QSignalBlocker(self.game):
            self.game.clear()
            self.game.addItem('ยังไม่ได้เลือกเกม', '')
            for identifier, profile in self.profiles.items():
                name = profile['name']
                launcher = self.detected_games.get(name.casefold())
                if self.always_listed(identifier) or launcher:
                    status = f'ตรวจพบจาก {launcher}' if launcher else 'โปรไฟล์'
                    self.game.addItem(f'{name} · {status}', identifier)
            # At startup the last game reopens only when the user turned that on in settings (off by default);
            # it then opens if it is still listed: found by a launcher, built in, or chosen before as a profile.
            self.game.setCurrentIndex(max(0, self.game.findData(selected)))
        self.select_game()
        if self.profile is None and selected:
            self.empty_hint.setText('ไม่พบเกมที่เลือกไว้ในเครื่อง เลือกเกมอื่น หรือเพิ่มด้วยชื่อเพื่อใช้กับภาพที่บันทึกไว้')

    def remember_choice(self, index):
        """Keep an explicitly chosen offline profile in the game list."""
        identifier = self.game.itemData(index)
        if (identifier not in self.builtin_games or identifier in self.manual_games or self.journal is None
                or self.game.currentData() != identifier):
            return
        name = self.profiles[identifier]['name'].casefold()
        if any(game.name.casefold() == name for game in find_installed_games()):
            return
        try:
            self.journal.save_preferences({f'manual_game:{identifier}': '1'})
        except sqlite3.Error as error:
            self.status.setText(f'จำเกมที่เลือกไม่สำเร็จ · {error}')
            return
        self.manual_games.add(identifier)

    def create_game(self):
        if not self.add_game.isEnabled():
            return
        names = [profile['name'] for identifier, profile in self.profiles.items()
                 if identifier not in self.hidden_games]
        picker = GamePicker(self, names, game_selected=self.profile is not None,
                            removable=names if self.journal is not None else ())
        accepted = picker.exec() == QDialog.DialogCode.Accepted
        name = game_name(picker.selected_name)
        installed = picker.installed_games
        manual = not picker.selected_installed
        picker.deleteLater()
        if accepted and picker.remove_name:
            self.remove_game_profile(picker.remove_name, installed)
            return
        if accepted and picker.clear_selection:
            self.refresh_game_choices(installed, '')
            return
        if not accepted or not name:
            if accepted:
                QMessageBox.warning(self, 'ชื่อเกมไม่ถูกต้อง', 'กรอกชื่อเกมยาวไม่เกิน 80 ตัวอักษร')
            self.refresh_game_choices(installed, self.game.currentData())
            return
        identifier = next((key for key, profile in self.profiles.items()
                           if profile['name'].casefold() == name.casefold()), None)
        new_game = identifier is None
        try:
            if new_game:
                identifier = self.journal.library.add_game(name) if self.journal else uuid4().hex
                self.add_game_profile(identifier, name)
            if self.journal is not None and (manual or identifier in self.manual_games):
                self.journal.save_preferences({f'manual_game:{identifier}': '1' if manual else '0'})
            if self.journal is not None and identifier in self.hidden_games:
                self.journal.save_preferences({f'hidden_game:{identifier}': '0'})
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, 'เพิ่มเกมไม่สำเร็จ', str(error))
            return
        self.hidden_games.discard(identifier)
        if manual:
            self.manual_games.add(identifier)
        else:
            self.manual_games.discard(identifier)
        self.refresh_game_choices(installed, identifier)
        if new_game and self.journal is not None and self.game.currentData() == identifier:
            # No question box: the player can translate right away. Looking up the game stays one click away.
            self.status.setText(f'เพิ่ม {name} แล้ว แปลได้เลย · หาข้อมูลพื้นหลังของเกมได้ที่หน้าคลังข้อมูลเกม')

    def remove_game_profile(self, name, installed):
        identifier = next((key for key, profile in self.profiles.items()
                           if profile['name'].casefold() == name.casefold()), None)
        if identifier is None or self.journal is None:
            return
        builtin = identifier in self.builtin_games
        try:
            notes = len(self.journal.library.notes(identifier))
        except sqlite3.Error as error:
            QMessageBox.warning(self, 'ลบโปรไฟล์ไม่สำเร็จ', str(error))
            return
        answer = QMessageBox.question(
            self, 'ลบโปรไฟล์เกม',
            f'ลบโปรไฟล์ {name} ออกจาก LoreLens ใช่ไหม?\n\nจะลบโน้ต {notes} รายการ คำศัพท์เกม แหล่งข้อมูล บริเวณซับ '
            'การยืนยันแปลสด ตำแหน่งซับไทย และโปรแกรมที่ผูกไว้ของเกมนี้ ย้อนกลับไม่ได้ '
            'ถ้าอยากเก็บไว้ก่อน ให้สำรองข้อมูลในหน้าตั้งค่า\n\nไม่แตะไฟล์ของเกม '
            + (f'{name} มากับ LoreLens จึงจะถูกซ่อนจากรายการ ถ้าจะใช้อีกให้กด “เพิ่มด้วยชื่อ…” แล้วพิมพ์ {name} '
               'จะได้คำศัพท์ตั้งต้นของแอปกลับมา' if builtin else 'ถ้าเกมยังติดตั้งอยู่ จะยังเลือกเกมนี้ได้ใหม่'),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self.game.currentData() == identifier:
            self.refresh_game_choices(installed, '')
            if self.profile is not None:  # kept an unsaved note draft
                return
        try:
            self.journal.delete_game(identifier)
            if builtin:
                self.journal.save_preferences({f'hidden_game:{identifier}': '1'})
        except sqlite3.Error as error:
            QMessageBox.warning(self, 'ลบโปรไฟล์ไม่สำเร็จ', str(error))
            return
        if builtin:
            self.hidden_games.add(identifier)
        else:
            del self.profiles[identifier]
        self.manual_games.discard(identifier)
        self.load_game_executables()
        self.refresh_game_choices(installed, self.game.currentData() or '')
        self.status.setText(f'ลบโปรไฟล์ {name} แล้ว')

    def select_game(self):
        identifier = self.game.currentData()
        previous = self.profile['id'] if self.profile else ''
        if identifier == previous:
            return
        if self.library_page.note.toPlainText().strip():
            answer = QMessageBox.question(self, 'เปลี่ยนเกม', 'ทิ้งโน้ตที่ยังไม่บันทึกแล้วเปลี่ยนเกมใช่ไหม?')
            if answer != QMessageBox.StandardButton.Yes:
                with QSignalBlocker(self.game):
                    index = self.game.findData(previous)
                    if index < 0:
                        self.game.addItem(self.profile['name'], previous)
                        index = self.game.count() - 1
                    self.game.setCurrentIndex(index)
                return
        self.result = None
        self.result_input.hide()
        self.recent.clear()
        self.result_in_context = False
        self.forget_repeat()
        self.update_context_label()
        self.profile = self.profiles.get(identifier)
        name = self.profile['name'] if self.profile else ''
        self.game_label.setText(name or 'ยังไม่ได้เลือกเกม')
        self.add_game.setText('เปลี่ยนเกม…' if name else 'เลือกเกม…')
        self.setWindowTitle(f'LoreLens · {name}' if name else 'LoreLens')
        self.source.clear()
        self.transcript.clear()
        self.output.clear()
        self.remove_image()
        self.load_region()
        self.library_page.set_game(identifier or None, name, self.profile)
        self.live_page.set_game(identifier or None, name, self.profile)
        if self.watcher.current == identifier:
            self.live_page.set_game_in_front(True)
        self.status.setText(f'พร้อมแปล {name}' if name else 'เลือกเกมก่อนเริ่มแปล')
        self.empty_hint.setText(CHOOSE_GAME_HINT)
        if self.reopen_game and identifier and self.journal is not None:
            try:
                self.journal.save_preferences({'game': identifier})
            except sqlite3.Error as error:
                self.status.setText(f'จำเกมล่าสุดไม่สำเร็จ · {error}')
        self.glossary.setEnabled(self.profile is not None and self.journal is not None)
        self.show_page(max(0, self.nav.checkedId()))
        self.update_game_actions()

    def load_region(self):
        self.region = None
        if self.journal is not None and self.profile:
            try:
                self.region = self.journal.subtitle_region(self.profile['id'])
            except sqlite3.Error:
                self.region = None

    def save_region(self, region):
        self.region = region
        if self.journal is None or self.profile is None:
            return True
        try:
            self.journal.set_subtitle_region(self.profile['id'], region)
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(f'จำบริเวณซับไม่สำเร็จ · {error}')
            return False
        return True

    def update_game_actions(self):
        ready = self.worker is None and self.library_page.worker is None and self.rehearsal_dialog is None
        self.game.setEnabled(ready)
        can_translate = self.profile is not None and self.ready_model() and self.worker is None
        self.go.setEnabled(bool(can_translate))
        self.rehearsal.setEnabled(ready and bool(can_translate))
        self.add_game.setEnabled(ready)
        self.empty_choose.setEnabled(ready)
        system_busy = self.model_check is not None or self.model_warm is not None
        self.settings.setEnabled(not system_busy)
        self.model.setEnabled(not system_busy)

    def open_image(self):
        path, _ = QFileDialog.getOpenFileName(self, 'เปิดไฟล์ภาพ', '', 'Images (*.png *.jpg *.jpeg *.webp)')
        if not path:
            return
        try:
            original_image = read_screenshot(path)
            full_preview = QPixmap()
            if not full_preview.loadFromData(render_screenshot(original_image)):
                raise ValueError('แสดงตัวอย่างภาพไม่ได้')
            crop = crop_from_region(self.region, original_image.size) if self.region else None
            self.show_screenshot(render_screenshot(original_image, crop))
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            QMessageBox.warning(self, 'เปิดภาพไม่ได้', str(error))
            return
        self.original_image = original_image
        self.full_preview = full_preview
        self.image_name = Path(path).name
        self.image_crop = crop
        self.update_image_actions()
        if crop is None:
            self.image_status(f'เปิด {self.image_name} แล้ว · กดเลือกบริเวณซับเพื่อให้แอปจำไว้ใช้กับภาพถัดไป')
        else:
            self.image_status(f'เปิด {self.image_name} แล้ว · ใช้บริเวณซับที่จำไว้ของเกมนี้')

    def edit_image_crop(self):
        if self.original_image is None:
            return
        dialog = CropDialog(self, self.full_preview, self.original_image.size, self.image_crop)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        crop = dialog.crop
        dialog.deleteLater()
        if not accepted:
            return
        try:
            self.show_screenshot(render_screenshot(self.original_image, crop))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, 'ใช้บริเวณนี้ไม่ได้', str(error))
            return
        self.image_crop = crop
        region = None if crop is None else region_from_crop(crop, self.original_image.size)
        if not self.save_region(region):
            return
        if crop is None:
            self.image_status(f'ใช้ภาพเต็มของ {self.image_name} · ล้างบริเวณซับที่จำไว้แล้ว')
        else:
            self.image_status('จำบริเวณซับแล้ว · ภาพถัดไปของเกมนี้จะครอบบริเวณเดียวกันให้อัตโนมัติ')

    def show_screenshot(self, image_data):
        preview = QPixmap()
        if not preview.loadFromData(image_data):
            raise ValueError('แสดงตัวอย่างภาพไม่ได้')
        self.image = image_data
        self.preview.set_image(preview)
        return preview

    def image_status(self, message):
        if self.result is not None:
            self.result_input.setText(f'คำแปลก่อนเปลี่ยนภาพ · {self.translation_input}')
        self.status.setText(message)

    def update_image_actions(self):
        ready = self.worker is None
        self.choose.setEnabled(ready)
        self.crop_image.setEnabled(ready and self.original_image is not None)
        self.clear_image.setEnabled(ready and self.original_image is not None)

    def remove_image(self):
        self.image = None
        self.image_name = ''
        self.original_image = None
        self.full_preview = None
        self.image_crop = None
        self.preview.clear_image()
        self.update_image_actions()
        self.image_status('ล้างภาพแล้ว')

    def edit_glossary(self):
        if self.profile is None or self.journal is None:
            return
        try:
            entries = self.journal.glossary(self.profile['id'], self.profile['glossary'])
        except ValueError:
            entries = self.profile['glossary']
            self.status.setText('อ่านคำศัพท์ที่บันทึกไว้ไม่ได้ ถ้ากดบันทึกจะแทนที่ด้วยรายการนี้')
        except sqlite3.Error as error:
            self.status.setText(f'เปิดคำศัพท์เกมไม่ได้ · {error}')
            return
        dialog = GlossaryDialog(self, self.journal, self.profile, entries)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.status.setText('บันทึกคำศัพท์เกมแล้ว จะใช้ตั้งแต่การแปลครั้งถัดไป')

    def update_context_label(self):
        self.context_label.setText(f'จำบทก่อนหน้า {len(self.recent)}/{self.recent.size} บรรทัด')
        self.new_scene.setEnabled(self.worker is None and len(self.recent) > 0)

    def start_new_scene(self):
        self.recent.clear()
        self.result_in_context = False
        self.update_context_label()
        self.status.setText('ล้างบทก่อนหน้าแล้ว บรรทัดถัดไปจะแปลเป็นฉากใหม่')

    def translate(self):
        self.start_translation(self.source.toPlainText().strip(), self.image)

    def translate_edited_source(self):
        if self.worker is not None or not self.ready_model():
            return
        # The edited source corrects the last line, so its misread version must not be context for itself.
        if self.result_in_context and self.worker is None:
            self.recent.drop_last()
            self.result_in_context = False
        # The stored image result holds the misread source, so the same image must be read again.
        self.forget_repeat()
        self.start_translation(self.transcript.toPlainText().strip(), None, self.translation_input)

    def start_translation(self, text, image, source_label=None):
        if self.profile is None or self.worker is not None or self.model_check is not None:
            return
        model = self.ready_model()
        if not model:
            self.status.setText(f'{self.model_state.text()} · ดูที่ตั้งค่าและตรวจระบบ')
            return
        if not text and not image:
            QMessageBox.warning(self, 'ยังไม่มีข้อความ', 'วางบทพูดหรือเปิดไฟล์ภาพก่อนกดแปล')
            return
        try:
            profile = self.current_glossary_profile()
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(f'อ่านคำศัพท์เกมไม่ได้ เปิดหน้าคำศัพท์เกมเพื่อตรวจ · {error}')
            return
        self.translation_input = source_label or (f'ภาพ {self.image_name}' if image else 'ข้อความที่วาง')
        key = (model, text, json.dumps(profile['glossary'], sort_keys=True))
        fingerprint = caption_fingerprint(image) if image else None
        if (fingerprint is not None and self.repeat is not None and self.repeat[0] == key
                and same_caption(fingerprint, self.repeat[1])):
            self.show_repeated_caption(self.repeat[2])
            return
        self.pending_repeat = (key, fingerprint) if fingerprint is not None else None
        self.result = None
        self.result_input.hide()
        self.go.setEnabled(False)
        self.glossary.setEnabled(False)
        self.transcript.clear()
        self.output.clear()
        self.status.setText('กำลังแปลในเครื่อง…')
        self.worker = Worker(dict(model=model, profile=profile, text=text,
                                  image=image, journal=self.journal, recent=self.recent.snapshot()), self)
        self.update_game_actions()
        self.update_image_actions()
        self.update_retranslate()
        self.update_context_label()
        self.worker.finished_result.connect(self.success)
        self.worker.failed.connect(self.failure)
        self.worker.connection_failed.connect(self.model_check_failed)
        self.worker.finished.connect(self.finish_translation)
        self.worker.start()

    def show_repeated_caption(self, result):
        # The same subtitle again: show the Thai already produced without another model request.
        self.result = result
        self.result_in_context = False
        self.transcript.setPlainText(result.source)
        self.output.setPlainText(result.translation)
        self.result_input.setText(self.translation_input)
        self.result_input.show()
        self.status.setText('ซับเหมือนภาพก่อนหน้า ใช้คำแปลเดิมโดยไม่ต้องรอโมเดล '
                            '· ถ้าต้องการแปลใหม่ ให้กดแปลต้นฉบับอีกครั้ง')

    def forget_repeat(self):
        self.repeat = None
        self.pending_repeat = None

    def success(self, result, seconds):
        self.result = result
        if self.pending_repeat is not None and result.status != 'no_text':
            self.repeat = (*self.pending_repeat, result)
        self.pending_repeat = None
        self.result_in_context = self.recent.add(result)
        self.transcript.setPlainText(result.source)
        self.output.setPlainText(result.translation)
        self.result_input.setText(self.translation_input)
        self.result_input.show()
        messages = [f'แปลเสร็จใน {seconds:.2f} วินาที']
        if result.status == 'no_text':
            messages.append('ไม่พบบทพูดหรือคำบรรยายในภาพ')
        elif result.status == 'unclear':
            messages.append('มีบางส่วนอ่านไม่ชัด ตรวจต้นฉบับก่อนใช้')
        if result.missing_terms:
            messages.append(f'ตรวจคำเฉพาะ {", ".join(result.missing_terms)}')
        self.status.setText(' · '.join(messages))

    def failure(self, message):
        self.status.setText(message)
        self.result = None
        self.pending_repeat = None

    def finish_translation(self):
        self.worker.deleteLater()
        self.worker = None
        self.update_game_actions()
        self.update_image_actions()
        self.glossary.setEnabled(self.journal is not None)
        self.update_retranslate()
        self.update_context_label()

    def update_retranslate(self):
        self.retranslate.setEnabled(self.worker is None and bool(self.ready_model() and self.transcript.toPlainText().strip()))

    def closeEvent(self, event):
        if (self.worker is not None or self.library_page.worker is not None
                or self.rehearsal_dialog is not None and self.rehearsal_dialog.worker is not None
                or self.live_page.busy()):
            self.live_page.stop()
            QMessageBox.information(self, 'กำลังแปลอยู่', 'รอให้งานที่กำลังทำเสร็จก่อนปิดแอป')
            event.ignore()
            return
        self.watcher.stop()
        live_warm = self.live_page.warming()
        self.live_page.shutdown()
        if self.model_check is not None or self.model_warm is not None or live_warm is not None:
            # Starting Ollama, checking models or warming the model up (up to minutes after a graphics driver
            # update) is not the user's work: close now and wait out of sight.
            self.hide()
        if self.model_check is not None:
            self.preload_after_check = False  # the check's queued result must not start a model load now
            self.ollama.cancel()
            self.model_check.wait()
        # Stop only an Ollama that LoreLens started; that also ends a model load still in progress.
        self.ollama.stop()
        if self.model_warm is not None:
            self.model_warm.wait()
        if live_warm is not None:
            live_warm.wait()
        event.accept()


def main():
    app = QApplication(sys.argv)
    apply_theme(app)
    window = Window()
    window.show()
    window.check_local_models(startup=True)
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
