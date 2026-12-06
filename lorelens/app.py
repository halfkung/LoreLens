import json
import sqlite3
import sys
import time
from pathlib import Path
from PySide6.QtCore import QThread, QTimer, Signal, Qt
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout,
    QFrame, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSplitter, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)
from PIL import Image
from .appearance import ScreenshotPreview, apply_theme
from .core import (
    Journal, LocalClient, MODELS, RecentLines, caption_fingerprint, load_profile, read_screenshot, render_screenshot,
    same_caption,
)
from .crop import CropDialog
from .game_picker import GamePicker
from .library_panel import LibraryPanel
from .live_panel import LivePanel
from .rehearsal import RehearsalDialog
from .settings_panel import SettingsDialog, set_model_choices
from .storage import crop_from_region, journal_path, region_from_crop
from .task import BackgroundTask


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

    def __init__(self, args, parent):
        super().__init__(parent)
        self.args = args

    def run(self):
        try:
            start = time.monotonic()
            result = LocalClient().translate_result(**self.args)
            self.finished_result.emit(result, time.monotonic() - start)
        except Exception as error:
            self.failed.emit(str(error))


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName('workspace')
        self.setMinimumSize(740, 600)
        self.resize(1160, 780)
        self.tracks_screen = False
        self.profile = load_profile()
        self.setWindowTitle(f'LoreLens · {self.profile["name"]}')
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
        journal_error = None
        preferences = {}
        try:
            self.journal = Journal(journal_path())
            preferences = self.journal.preferences()
        except (OSError, sqlite3.Error) as error:
            self.journal = None
            journal_error = str(error)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 16, 22, 16)
        layout.setSpacing(13)
        game_row = QHBoxLayout()
        title_area = QVBoxLayout()
        title_area.setSpacing(0)
        brand = QLabel('LoreLens')
        brand.setObjectName('brand')
        title_area.addWidget(brand)
        self.live_status = QLabel('แปลสดปิดอยู่')
        self.live_status.setObjectName('liveStatus')
        title_area.addWidget(self.live_status)
        game_row.addLayout(title_area)
        game_row.addStretch(1)
        self.game = QComboBox()
        self.game.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.game.setMinimumContentsLength(12)
        self.profiles = {self.profile['id']: self.profile}
        self.game.addItem(self.profile['name'], self.profile['id'])
        self.add_game = QPushButton('เพิ่มเกม')
        self.add_game.clicked.connect(self.create_game)
        self.add_game.setEnabled(self.journal is not None)
        if self.journal is not None:
            for identifier, name in self.journal.library.games():
                self.add_game_profile(identifier, name)
        self.settings = QPushButton('ตั้งค่า')
        self.settings.clicked.connect(self.open_settings)
        self.rehearsal = QPushButton('ลองซับบนภาพ')
        self.rehearsal.setObjectName('rehearsal')
        self.rehearsal.setToolTip('ดูซับไทยบนชุดภาพตัวอย่างหรือภาพเกมที่บันทึกไว้')
        self.rehearsal.clicked.connect(self.open_rehearsal)
        self.model = QComboBox()
        self.model.setToolTip('โมเดล Gemma ในเครื่องที่ใช้แปลทุกแท็บ')
        set_model_choices(self.model, None, preferences.get('model', MODELS[0]))
        game_row.addWidget(QLabel('เกม'))
        game_row.addWidget(self.game)
        game_row.addWidget(self.add_game)
        game_row.addWidget(QLabel('โมเดล'))
        game_row.addWidget(self.model)
        game_row.addWidget(self.rehearsal)
        game_row.addWidget(self.settings)
        layout.addLayout(game_row)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.live_page = LivePanel(self.journal, self.model.currentText, self.current_glossary_profile, self)
        self.live_page.state.connect(self.live_status.setText)
        self.add_scroll_tab(self.live_page, 'แปลสด')
        self.translator = QWidget()
        self.add_scroll_tab(self.translator, 'แปลบทพูด')
        layout = QVBoxLayout(self.translator)
        layout.setContentsMargins(0, 9, 0, 0)
        layout.setSpacing(11)
        row = QHBoxLayout()
        self.context_label = QLabel()
        self.context_label.setToolTip('บรรทัดที่แปลล่าสุดจะส่งไปเป็นบริบทให้โมเดลรู้ว่าใครพูดถึงใคร '
                                      'เก็บไว้ในหน่วยความจำเท่านั้น ปิดแอปหรือเปลี่ยนเกมแล้วหายไป')
        row.addWidget(self.context_label)
        self.new_scene = QPushButton('เริ่มฉากใหม่')
        self.new_scene.setToolTip('ล้างบรรทัดก่อนหน้าที่จำไว้ ใช้เมื่อเปลี่ยนฉากหรือบทสนทนาใหม่')
        self.new_scene.clicked.connect(self.start_new_scene)
        row.addWidget(self.new_scene)
        row.addStretch(1)
        self.glossary = QPushButton('คำศัพท์เกม')
        self.glossary.setToolTip('กำหนดคำแปลหรือเก็บชื่อเฉพาะตามต้นฉบับ')
        self.glossary.clicked.connect(self.edit_glossary)
        row.addWidget(self.glossary)
        layout.addLayout(row)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(10)
        input_card, inputs = self.workspace_card('ภาพและบทพูด')
        output_card, results = self.workspace_card('คำแปลภาษาไทย')
        split.addWidget(input_card)
        split.addWidget(output_card)
        split.setSizes([520, 540])
        layout.addWidget(split, 1)

        row = QHBoxLayout()
        self.choose = QPushButton('เปิดไฟล์ภาพ')
        self.choose.setToolTip('เปิดภาพที่บันทึกไว้ในเครื่อง (Ctrl+O)')
        self.choose.clicked.connect(self.open_image)
        self.crop_image = QPushButton('เลือกบริเวณซับ')
        self.crop_image.setToolTip('ลากกรอบรอบซับ แอปจะจำบริเวณนี้ไว้ใช้กับภาพถัดไปของเกมนี้')
        self.crop_image.clicked.connect(self.edit_image_crop)
        self.clear_image = QPushButton('ล้างภาพ')
        self.clear_image.clicked.connect(self.remove_image)
        for button in (self.choose, self.crop_image, self.clear_image):
            row.addWidget(button)
        inputs.addLayout(row)
        self.preview = ScreenshotPreview()
        inputs.addWidget(self.preview, 3)
        inputs.addWidget(QLabel('บทพูดต้นฉบับ'))
        self.source = QPlainTextEdit()
        self.source.setAccessibleName('บทพูดต้นฉบับ')
        self.source.setPlaceholderText('วางบทสนทนาหรือข้อความเควสต์ที่นี่')
        inputs.addWidget(self.source, 1)
        self.go = QPushButton('แปลเป็นไทย')
        self.go.setToolTip('แปลด้วยโมเดลในเครื่อง (Ctrl+Enter)')
        self.go.setObjectName('primary')
        self.go.clicked.connect(self.translate)
        inputs.addWidget(self.go)

        self.output = QPlainTextEdit()
        self.output.setObjectName('thaiOutput')
        self.output.setAccessibleName('คำแปลภาษาไทย')
        self.output.setPlaceholderText('คำแปลจะแสดงที่นี่')
        results.addWidget(self.output, 3)
        row = QHBoxLayout()
        row.addWidget(QLabel('ต้นฉบับที่โมเดลอ่านได้'), 1)
        self.retranslate = QPushButton('แปลต้นฉบับอีกครั้ง')
        self.retranslate.setEnabled(False)
        self.retranslate.clicked.connect(self.translate_edited_source)
        row.addWidget(self.retranslate)
        results.addLayout(row)
        self.transcript = QPlainTextEdit()
        self.transcript.setAccessibleName('ต้นฉบับที่โมเดลอ่านได้')
        self.transcript.setPlaceholderText('หากโมเดลอ่านผิด แก้คำที่นี่แล้วกดแปลอีกครั้ง')
        results.addWidget(self.transcript, 2)
        self.status = QLabel('เปิดไฟล์ภาพหรือวางบทพูด แล้วกดแปลเป็นไทย')
        self.status.setObjectName('feedback')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.transcript.textChanged.connect(self.update_retranslate)
        self.library_page = LibraryPanel(self.journal, self.model.currentText, self)
        self.add_scroll_tab(self.library_page, 'คลังข้อมูลเกม')
        self.library_page.set_game(self.profile['id'], self.profile['name'], self.profile)
        self.live_page.set_game(self.profile['id'], self.profile['name'], self.profile)
        self.library_page.busy.connect(self.update_game_actions)
        self.game.currentIndexChanged.connect(self.select_game)
        self.load_region()
        startup_game = self.game.findData(preferences.get('game', 'aion2'))
        if startup_game > 0:
            self.game.setCurrentIndex(startup_game)
        QShortcut(QKeySequence('Ctrl+O'), self.translator, activated=self.choose.click)
        QShortcut(QKeySequence('Ctrl+Return'), self.translator, activated=self.go.click)
        self.update_image_actions()
        self.update_context_label()
        if journal_error is not None:
            self.glossary.setEnabled(False)
            self.status.setText(f'เปิดไฟล์ข้อมูลในเครื่องไม่ได้ ยังแปลได้ตามปกติ · {journal_error}')

    def workspace_card(self, title):
        panel = QFrame()
        panel.setObjectName('surface')
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(15, 11, 15, 13)
        layout.setSpacing(9)
        heading = QLabel(title)
        heading.setObjectName('heading')
        layout.addWidget(heading)
        return panel, layout

    def add_scroll_tab(self, page, title):
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        self.tabs.addTab(scroll, title)

    def showEvent(self, event):
        super().showEvent(event)
        if not self.tracks_screen and self.windowHandle() is not None:
            self.windowHandle().screenChanged.connect(self.schedule_screen_fit)
            self.tracks_screen = True
        self.schedule_screen_fit()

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
        if self.journal is None:
            return self.profile
        return {**self.profile, 'glossary': self.journal.glossary(self.profile['id'], self.profile['glossary'])}

    def open_rehearsal(self):
        if self.rehearsal_dialog is not None or self.worker is not None or self.model_check is not None:
            return
        model = self.model.currentText()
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

    def finish_rehearsal(self):
        self.rehearsal_dialog.deleteLater()
        self.rehearsal_dialog = None
        self.load_region()
        self.update_game_actions()

    def open_settings(self):
        current = {'game': self.profile['id'], 'model': self.model.currentText()}
        if self.journal is not None:
            try:
                current.update(self.journal.preferences())
            except sqlite3.Error as error:
                QMessageBox.warning(self, 'อ่านการตั้งค่าไม่ได้', str(error))
        dialog = SettingsDialog(self.journal, self.profiles, current, self, self.installed_models)
        dialog.models_found.connect(self.show_installed_models)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.status.setText('บันทึกการตั้งค่าแล้ว จะใช้ตอนเปิดแอปครั้งถัดไป')
        dialog.deleteLater()

    def check_local_models(self):
        if self.model_check is not None:
            return
        self.go.setEnabled(False)
        self.model.setEnabled(False)
        self.settings.setEnabled(False)
        self.status.setText('กำลังตรวจโมเดลในเครื่อง…')
        self.model_check = BackgroundTask(lambda: LocalClient().models(), self)
        self.update_game_actions()
        self.model_check.ready.connect(self.show_installed_models)
        self.model_check.failed.connect(self.show_model_status)
        self.model_check.finished.connect(self.finish_model_check)
        self.model_check.start()

    def show_installed_models(self, tags):
        self.installed_models = tags
        previous = self.model.currentText()
        set_model_choices(self.model, tags, previous)
        selected = self.model.currentText()
        if not selected:
            self.show_model_status('ยังไม่มีโมเดล Gemma ที่รองรับ ติดตั้งแล้วกดตรวจอีกครั้งในหน้าตั้งค่า')
        elif self.model_check is not None or selected != previous:
            self.show_model_status(f'{selected} พร้อมแล้ว เปิดไฟล์ภาพหรือวางบทพูดเพื่อเริ่มแปล')

    def show_model_status(self, message):
        if self.journal is None:
            message += ' · เปิดไฟล์ข้อมูลในเครื่องไม่ได้'
        self.status.setText(message)

    def finish_model_check(self):
        self.model_check.deleteLater()
        self.model_check = None
        self.model.setEnabled(True)
        self.update_game_actions()
        self.settings.setEnabled(True)
        self.go.setEnabled(True)

    def add_game_profile(self, identifier, name):
        self.profiles[identifier] = {
            'id': identifier, 'name': name, 'style': 'Natural Thai game dialogue. Preserve names and quest identifiers.',
            'facts': [], 'glossary': {},
        }
        self.game.addItem(name, identifier)

    def create_game(self):
        picker = GamePicker(self)
        accepted = picker.exec() == QDialog.DialogCode.Accepted
        name = picker.selected_name
        picker.deleteLater()
        if not accepted or not name:
            return
        for identifier, profile in self.profiles.items():
            if profile['name'].casefold() == name.casefold():
                self.game.setCurrentIndex(self.game.findData(identifier))
                return
        try:
            identifier = self.journal.library.add_game(name)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, 'เพิ่มเกมไม่สำเร็จ', str(error))
            return
        self.add_game_profile(identifier, name)
        self.game.setCurrentIndex(self.game.findData(identifier))

    def select_game(self):
        identifier = self.game.currentData()
        if identifier == self.profile['id']:
            return
        if self.library_page.note.toPlainText().strip():
            answer = QMessageBox.question(self, 'เปลี่ยนเกม', 'ทิ้งโน้ตที่ยังไม่บันทึกแล้วเปลี่ยนเกมใช่ไหม?')
            if answer != QMessageBox.StandardButton.Yes:
                self.game.blockSignals(True)
                self.game.setCurrentIndex(self.game.findData(self.profile['id']))
                self.game.blockSignals(False)
                return
        self.result = None
        self.recent.clear()
        self.result_in_context = False
        self.forget_repeat()
        self.update_context_label()
        self.profile = self.profiles[identifier]
        self.setWindowTitle(f'LoreLens · {self.profile["name"]}')
        self.source.clear()
        self.transcript.clear()
        self.output.clear()
        self.remove_image()
        self.load_region()
        self.library_page.set_game(identifier, self.profile['name'], self.profile)
        self.live_page.set_game(identifier, self.profile['name'], self.profile)
        self.status.setText(f'พร้อมแปล {self.profile["name"]}')

    def load_region(self):
        self.region = None
        if self.journal is not None:
            try:
                self.region = self.journal.subtitle_region(self.profile['id'])
            except sqlite3.Error:
                self.region = None

    def save_region(self, region):
        self.region = region
        if self.journal is None:
            return True
        try:
            self.journal.set_subtitle_region(self.profile['id'], region)
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(f'จำบริเวณซับไม่สำเร็จ · {error}')
            return False
        return True

    def update_game_actions(self):
        ready = self.worker is None and self.library_page.worker is None
        self.game.setEnabled(ready)
        self.rehearsal.setEnabled(ready and self.rehearsal_dialog is None and self.model_check is None)
        self.add_game.setEnabled(ready and self.journal is not None)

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
            message += ' · คำแปลด้านขวาเป็นของภาพก่อนหน้า'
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
        # The edited source corrects the last line, so its misread version must not be context for itself.
        if self.result_in_context and self.worker is None:
            self.recent.drop_last()
            self.result_in_context = False
        # The stored image result holds the misread source, so the same image must be read again.
        self.forget_repeat()
        self.start_translation(self.transcript.toPlainText().strip(), None)

    def start_translation(self, text, image):
        if self.worker is not None or self.model_check is not None:
            return
        if not self.model.currentText():
            self.status.setText('ยังไม่มีโมเดล Gemma ที่รองรับ ติดตั้งแล้วกดตรวจอีกครั้งในหน้าตั้งค่า')
            return
        if not text and not image:
            QMessageBox.warning(self, 'ยังไม่มีข้อความ', 'วางบทพูดหรือเปิดไฟล์ภาพก่อนกดแปล')
            return
        try:
            profile = self.current_glossary_profile()
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(f'อ่านคำศัพท์เกมไม่ได้ เปิดหน้าคำศัพท์เกมเพื่อตรวจ · {error}')
            return
        key = (self.model.currentText(), text, json.dumps(profile['glossary'], sort_keys=True))
        fingerprint = caption_fingerprint(image) if image else None
        if (fingerprint is not None and self.repeat is not None and self.repeat[0] == key
                and same_caption(fingerprint, self.repeat[1])):
            self.show_repeated_caption(self.repeat[2])
            return
        self.pending_repeat = (key, fingerprint) if fingerprint is not None else None
        self.result = None
        self.go.setEnabled(False)
        self.glossary.setEnabled(False)
        self.transcript.clear()
        self.output.clear()
        self.status.setText('กำลังแปลในเครื่อง…')
        self.worker = Worker(dict(model=self.model.currentText(), profile=profile, text=text,
                                  image=image, journal=self.journal, recent=self.recent.snapshot()), self)
        self.update_game_actions()
        self.update_image_actions()
        self.update_retranslate()
        self.update_context_label()
        self.worker.finished_result.connect(self.success)
        self.worker.failed.connect(self.failure)
        self.worker.finished.connect(self.finish_translation)
        self.worker.start()

    def show_repeated_caption(self, result):
        # The same subtitle again: show the Thai already produced without another model request.
        self.result = result
        self.result_in_context = False
        self.transcript.setPlainText(result.source)
        self.output.setPlainText(result.translation)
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
        self.go.setEnabled(True)
        self.update_game_actions()
        self.update_image_actions()
        self.glossary.setEnabled(self.journal is not None)
        self.update_retranslate()
        self.update_context_label()

    def update_retranslate(self):
        self.retranslate.setEnabled(self.worker is None and bool(self.transcript.toPlainText().strip()))

    def closeEvent(self, event):
        if (self.worker is not None or self.library_page.worker is not None or self.model_check is not None
                or self.rehearsal_dialog is not None and self.rehearsal_dialog.worker is not None
                or self.live_page.busy()):
            self.live_page.stop()
            QMessageBox.information(self, 'กำลังแปลอยู่', 'รอให้งานที่กำลังทำเสร็จก่อนปิดแอป')
            event.ignore()
        else:
            self.live_page.shutdown()
            event.accept()


def main():
    app = QApplication(sys.argv)
    apply_theme(app)
    window = Window()
    window.show()
    window.check_local_models()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
