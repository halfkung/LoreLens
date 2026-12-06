import sqlite3
import sys
import time
from pathlib import Path
from PySide6.QtCore import QThread, QTimer, Signal, Qt
from PySide6.QtGui import QKeySequence, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout,
    QFrame, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSplitter, QTableWidget,
    QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)
from PIL import Image
from .appearance import ScreenshotPreview, apply_theme
from .core import Journal, LocalClient, MODELS, load_profile, read_screenshot, render_screenshot
from .crop import CropDialog
from .game_picker import GamePicker
from .journal_panel import JournalPanel
from .library_panel import LibraryPanel
from .rehearsal import RehearsalDialog
from .settings_panel import SettingsDialog, set_model_choices
from .storage import journal_path
from .task import BackgroundTask


class GlossaryDialog(QDialog):
    def __init__(self, parent, journal, profile, entries):
        super().__init__(parent)
        self.journal = journal
        self.profile = profile
        self.setWindowTitle(f'{profile["name"]} glossary')
        self.resize(550, 360)
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(['Original term', 'Preferred spelling'])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setColumnWidth(0, 220)
        layout.addWidget(self.table)
        actions = QHBoxLayout()
        add = QPushButton('Add term')
        remove = QPushButton('Remove selected row')
        restore = QPushButton('Restore defaults')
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
                self.message.setText(f'Row {row + 1} needs two terms of 1–80 characters each.')
                return
            if source.casefold() in seen:
                self.message.setText(f'Row {row + 1} repeats an original term.')
                return
            seen.add(source.casefold())
            entries[source] = target
        try:
            self.journal.set_glossary(self.profile['id'], entries)
        except sqlite3.Error as error:
            self.message.setText(f'Could not save the glossary. {error}')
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
            start=time.monotonic(); result=LocalClient().translate_result(**self.args)
            self.finished_result.emit(result,time.monotonic()-start)
        except Exception as e: self.failed.emit(str(e))

class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName('workspace')
        self.setWindowTitle('LoreLens | AION 2 | Local only')
        self.setMinimumSize(740, 600)
        self.resize(1160, 780)
        self.tracks_screen = False
        self.profile=load_profile(); self.image=None; self.image_name=''; self.worker=None
        self.original_image = None
        self.full_preview = None
        self.image_crop = None
        self.pending_session = None
        self.result = None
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
        live_status = QLabel('ซับบนหน้าจอเกมยังไม่เปิดใช้')
        live_status.setObjectName('liveStatus')
        title_area.addWidget(live_status)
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
        self.rehearsal.setToolTip('ดูตำแหน่งซับไทยบนภาพตัวอย่างหรือลองกับภาพเกมที่บันทึกไว้')
        self.rehearsal.clicked.connect(self.open_rehearsal)
        game_row.addWidget(QLabel('เกม'))
        game_row.addWidget(self.game)
        game_row.addWidget(self.add_game)
        game_row.addWidget(self.rehearsal)
        game_row.addWidget(self.settings)
        layout.addLayout(game_row)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.translator = QWidget()
        self.add_scroll_tab(self.translator, 'แปลบทพูด')
        layout = QVBoxLayout(self.translator)
        layout.setContentsMargins(0, 9, 0, 0)
        layout.setSpacing(11)
        row = QHBoxLayout()
        self.session = QLineEdit('aion2-first-play')
        self.session.setAccessibleName('รอบการเล่นหรือตัวละคร')
        self.session.setToolTip('ตั้งชื่อแยกตามรอบการเล่นหรือตัวละคร เพื่อเก็บบทสนทนาไว้ด้วยกัน')
        row.addWidget(QLabel('รอบการเล่น'))
        row.addWidget(self.session, 1)
        self.model = QComboBox()
        set_model_choices(self.model, None, preferences.get('model', MODELS[0]))
        row.addWidget(QLabel('โมเดลในเครื่อง'))
        row.addWidget(self.model)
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
        self.crop_image = QPushButton('ครอบภาพ')
        self.crop_image.setToolTip('ลากเลือกเฉพาะบริเวณที่มีซับในไฟล์ภาพที่เปิด')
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
        self.memory = QCheckBox('ใช้บทพูดที่ตรวจแล้วในรอบนี้เป็นบริบท')
        self.memory.setChecked(preferences.get('memory', '1') == '1')
        inputs.addWidget(self.memory)
        self.go = QPushButton('แปลเป็นไทย')
        self.go.setToolTip('แปลด้วยโมเดลในเครื่อง (Ctrl+Enter)')
        self.go.setObjectName('primary')
        self.go.clicked.connect(self.translate)
        inputs.addWidget(self.go)

        self.output = QPlainTextEdit()
        self.output.setObjectName('thaiOutput')
        self.output.setAccessibleName('คำแปลภาษาไทย')
        self.output.setPlaceholderText('อ่านและแก้คำแปลได้ที่นี่')
        results.addWidget(self.output, 3)
        row = QHBoxLayout()
        row.addWidget(QLabel('ต้นฉบับที่ใช้แปล'), 1)
        self.retranslate = QPushButton('แปลต้นฉบับอีกครั้ง')
        self.retranslate.setEnabled(False)
        self.retranslate.clicked.connect(self.translate_edited_source)
        row.addWidget(self.retranslate)
        results.addLayout(row)
        self.transcript = QPlainTextEdit()
        self.transcript.setAccessibleName('ต้นฉบับที่ใช้แปล')
        self.transcript.setPlaceholderText('หากโมเดลอ่านผิด แก้คำที่นี่แล้วกดแปลอีกครั้ง')
        results.addWidget(self.transcript, 2)
        self.verified = QCheckBox('ตรวจต้นฉบับและคำแปลแล้ว')
        results.addWidget(self.verified)
        row = QHBoxLayout()
        self.save = QPushButton('บันทึกบทพูด')
        self.save.clicked.connect(self.save_result)
        self.save.setEnabled(False)
        self.reset = QPushButton('ลบประวัติรอบนี้')
        self.reset.clicked.connect(self.clear_history)
        row.addWidget(self.save, 1)
        row.addWidget(self.reset)
        results.addLayout(row)
        self.status = QLabel('เปิดไฟล์ภาพหรือวางบทพูด แล้วกดแปลเป็นไทย')
        self.status.setObjectName('feedback')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.session.textChanged.connect(self.update_save_button)
        self.transcript.textChanged.connect(self.result_edited)
        self.output.textChanged.connect(self.result_edited)
        self.library_page = LibraryPanel(self.journal, self.model.currentText, self)
        self.add_scroll_tab(self.library_page, 'คลังข้อมูลเกม')
        self.library_page.set_game(self.profile['id'], self.profile['name'])
        self.library_page.busy.connect(self.update_game_actions)
        self.journal_page = JournalPanel(self.journal, self.model.currentText, self)
        self.add_scroll_tab(self.journal_page, 'บันทึกการเล่น')
        self.journal_page.set_game(self.profile['id'], self.session.text().strip())
        self.session.editingFinished.connect(self.sync_journal)
        self.game.currentIndexChanged.connect(self.select_game)
        startup_game = self.game.findData(preferences.get('game', 'aion2'))
        if startup_game > 0:
            self.game.setCurrentIndex(startup_game)
        QShortcut(QKeySequence('Ctrl+O'), self.translator, activated=self.choose.click)
        QShortcut(QKeySequence('Ctrl+Return'), self.translator, activated=self.go.click)
        self.update_image_actions()
        if journal_error is not None:
            self.memory.setChecked(False)
            self.memory.setEnabled(False)
            self.reset.setEnabled(False)
            self.glossary.setEnabled(False)
            self.status.setText(f'Local journal is unavailable. You can still translate. {journal_error}')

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

    def open_rehearsal(self):
        if self.rehearsal_dialog is not None or self.worker is not None or self.model_check is not None:
            return
        model = self.model.currentText()
        if not model:
            self.status.setText('ตรวจสอบโมเดล Gemma ในหน้าตั้งค่าก่อนเริ่มลองซับ')
            return
        profile = self.profile.copy()
        if self.journal is not None:
            try:
                profile['glossary'] = self.journal.glossary(profile['id'], profile['glossary'])
            except (ValueError, sqlite3.Error) as error:
                self.status.setText(f'อ่านกลอสซารีไม่ได้ · {error}')
                return
        self.rehearsal_dialog = RehearsalDialog(model, profile, self)
        self.rehearsal_dialog.drained.connect(self.finish_rehearsal)
        self.update_game_actions()
        self.rehearsal_dialog.open()
        self.rehearsal_dialog.restart()

    def finish_rehearsal(self):
        self.rehearsal_dialog.deleteLater()
        self.rehearsal_dialog = None
        self.update_game_actions()

    def open_settings(self):
        current = {'game': self.profile['id'], 'model': self.model.currentText(),
                   'memory': '1' if self.memory.isChecked() else '0'}
        if self.journal is not None:
            try:
                current.update(self.journal.preferences())
            except sqlite3.Error as error:
                QMessageBox.warning(self, 'Could not read startup settings', str(error))
        dialog = SettingsDialog(self.journal, self.profiles, current, self, self.installed_models)
        dialog.models_found.connect(self.show_installed_models)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.status.setText('Settings saved for the next launch.')
        dialog.deleteLater()

    def check_local_models(self):
        if self.model_check is not None:
            return
        self.go.setEnabled(False)
        self.model.setEnabled(False)
        self.settings.setEnabled(False)
        self.status.setText('Checking installed local models…')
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
            self.show_model_status('Install a supported Gemma model, then check again in Settings.')
        elif self.model_check is not None or selected != previous:
            self.show_model_status(f'{selected} is ready. Open a saved image or paste dialogue to begin.')

    def show_model_status(self, message):
        if self.journal is None:
            message += ' Local journal is unavailable.'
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
            QMessageBox.warning(self, 'Could not add game', str(error))
            return
        self.add_game_profile(identifier, name)
        self.game.setCurrentIndex(self.game.findData(identifier))

    def select_game(self):
        identifier = self.game.currentData()
        if identifier == self.profile['id']:
            return
        unsaved_translation = self.pending_session and self.result is not None and self.result.status != 'no_text'
        unsaved_note = bool(self.library_page.note.toPlainText().strip())
        if unsaved_translation or unsaved_note:
            answer = QMessageBox.question(self, 'Switch game', 'Discard unsaved work and switch games?')
            if answer != QMessageBox.StandardButton.Yes:
                self.game.blockSignals(True)
                self.game.setCurrentIndex(self.game.findData(self.profile['id']))
                self.game.blockSignals(False)
                return
        self.pending_session = None
        self.result = None
        self.profile = self.profiles[identifier]
        self.setWindowTitle(f'LoreLens | {self.profile["name"]} | Local only')
        self.session.setText('aion2-first-play' if identifier == 'aion2' else 'first-play')
        self.source.clear()
        self.transcript.clear()
        self.output.clear()
        self.remove_image()
        self.library_page.set_game(identifier, self.profile['name'])
        self.journal_page.set_game(identifier, self.session.text().strip())
        self.status.setText(f'{self.profile["name"]} is ready.')

    def sync_journal(self):
        self.journal_page.reload_sessions(self.session.text().strip())

    def update_game_actions(self):
        ready = self.worker is None and self.library_page.worker is None
        self.game.setEnabled(ready)
        self.rehearsal.setEnabled(ready and self.rehearsal_dialog is None and self.model_check is None)
        self.add_game.setEnabled(ready and self.journal is not None)

    def open_image(self):
        path,_=QFileDialog.getOpenFileName(self,'Open saved image','','Images (*.png *.jpg *.jpeg *.webp)')
        if not path:
            return
        try:
            original_image = read_screenshot(path)
            preview = self.show_screenshot(render_screenshot(original_image))
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            QMessageBox.warning(self, 'Invalid image', str(error))
            return
        self.original_image = original_image
        self.full_preview = preview
        self.image_name = Path(path).name
        self.image_crop = None
        self.update_image_actions()
        self.image_status(f'Opened {self.image_name}.')

    def edit_image_crop(self):
        if self.original_image is None:
            return
        dialog = CropDialog(self, self.full_preview, self.original_image.size, self.image_crop)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        crop = dialog.crop
        dialog.deleteLater()
        if not accepted or crop == self.image_crop:
            return
        try:
            self.show_screenshot(render_screenshot(self.original_image, crop))
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, 'Invalid crop', str(error))
            return
        self.image_crop = crop
        if crop is None:
            self.image_status(f'Using the full image for {self.image_name}.')
        else:
            self.image_status(f'Using the selected area of {self.image_name}.')

    def show_screenshot(self, image_data):
        preview = QPixmap()
        if not preview.loadFromData(image_data):
            raise ValueError('Could not display the screenshot preview.')
        self.image = image_data
        self.preview.set_image(preview)
        return preview

    def image_status(self, message):
        if self.result is not None:
            message += ' The result below is from the earlier request.'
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
        self.image_status('Screenshot cleared.')

    def edit_glossary(self):
        try:
            entries = self.journal.glossary(self.profile['id'], self.profile['glossary'])
        except ValueError:
            entries = self.profile['glossary']
            self.status.setText('The saved glossary could not be read. Saving these entries will replace it.')
        except sqlite3.Error as error:
            self.status.setText(f'Could not open the glossary. {error}')
            return
        dialog = GlossaryDialog(self, self.journal, self.profile, entries)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.status.setText('Game glossary saved locally. The next translation will use it.')

    def translate(self):
        self.start_translation(self.source.toPlainText().strip(), self.image)

    def translate_edited_source(self):
        self.start_translation(self.transcript.toPlainText().strip(), None)

    def start_translation(self, text, image):
        if self.worker is not None or self.model_check is not None:
            return
        if not self.model.currentText():
            self.status.setText('Install a supported Gemma model, then check again in Settings.')
            return
        session = self.session.text().strip()
        if not session or (not text and not image):
            QMessageBox.warning(self, 'Missing input', 'Enter session and text or choose an image.')
            return
        history = []
        profile = self.profile
        if self.journal is not None:
            try:
                terms = self.journal.glossary(profile['id'], profile['glossary'])
            except (ValueError, sqlite3.Error) as error:
                self.status.setText(f'Could not load the game glossary. Open the glossary to check it. {error}')
                return
            profile = {**profile, 'glossary': terms}
        if self.journal is not None and self.memory.isChecked():
            try:
                history = self.journal.recent(self.profile['id'], session)
            except sqlite3.Error as error:
                self.status.setText(f'Could not read session memory. Disable memory to translate. {error}')
                return
        self.pending_session = session
        self.result = None
        self.verified.setChecked(False)
        self.go.setEnabled(False)
        self.reset.setEnabled(False)
        self.glossary.setEnabled(False)
        self.transcript.clear()
        self.output.clear()
        self.update_save_button()
        self.status.setText('Translating on this computer…')
        self.worker = Worker(dict(model=self.model.currentText(), profile=profile, text=text,
                                  image=image, history=history, journal=self.journal, session=session,
                                  use_story=self.memory.isChecked()), self)
        self.update_game_actions()
        self.update_image_actions()
        self.worker.finished_result.connect(self.success)
        self.worker.failed.connect(self.failure)
        self.worker.finished.connect(self.finish_translation)
        self.worker.start()

    def success(self, result, seconds):
        self.result = result
        self.transcript.setPlainText(result.source)
        self.output.setPlainText(result.translation)
        action = 'Loaded reviewed result' if result.from_cache else 'Completed'
        messages = [f'{action} in {seconds:.2f} s for session "{self.pending_session}".']
        if result.status == 'no_text':
            messages.append('No dialogue or narration found.')
        elif result.status == 'unclear':
            messages.append('Review the unclear text before saving.')
        elif not result.from_cache:
            messages.append('Review the source and translation before saving.')
        if result.missing_terms:
            messages.append(f'Review glossary terms {", ".join(result.missing_terms)}.')
        if self.journal is None:
            messages.append('Local journal is unavailable.')
        self.status.setText(' '.join(messages))

    def failure(self, message):
        self.status.setText(message)
        self.pending_session = None
        self.result = None

    def finish_translation(self):
        self.worker.deleteLater()
        self.worker = None
        self.go.setEnabled(True)
        self.update_game_actions()
        self.update_image_actions()
        self.reset.setEnabled(self.journal is not None)
        self.glossary.setEnabled(self.journal is not None)
        self.update_save_button()

    def result_edited(self):
        self.verified.setChecked(False)
        self.update_save_button()

    def update_save_button(self):
        has_source = bool(self.transcript.toPlainText().strip())
        self.retranslate.setEnabled(self.worker is None and has_source)
        can_save = (self.worker is None and self.journal is not None and self.result is not None
                    and self.result.status != 'no_text' and has_source
                    and self.pending_session == self.session.text().strip()
                    and bool(self.output.toPlainText().strip()))
        self.save.setEnabled(can_save)

    def save_result(self):
        if not self.save.isEnabled():
            return
        session = self.pending_session
        source = self.transcript.toPlainText().strip()
        translation = self.output.toPlainText().strip()
        unchanged = (source == self.result.source and translation == self.result.translation)
        cache_key = self.result.cache_key if unchanged else None
        try:
            self.journal.add(self.profile['id'], session, source, translation, self.verified.isChecked(), cache_key=cache_key)
        except sqlite3.Error as error:
            self.status.setText(f'Could not save to the local journal. You can retry. {error}')
            return
        self.pending_session = None
        self.update_save_button()
        self.sync_journal()
        self.status.setText(f'Saved locally in session "{session}".')

    def clear_history(self):
        session = self.session.text().strip()
        if not self.reset.isEnabled() or not session:
            return
        if QMessageBox.question(self, 'Clear memory', f'Delete journal for {session}?') != QMessageBox.StandardButton.Yes:
            return
        try:
            self.journal.clear(self.profile['id'], session)
        except sqlite3.Error as error:
            self.status.setText(f'Could not clear session memory. {error}')
            return
        if self.pending_session == session:
            self.pending_session = None
            self.update_save_button()
        self.sync_journal()
        self.status.setText(f'Cleared session "{session}".')

    def closeEvent(self,event):
        if (self.worker is not None or self.library_page.worker is not None or self.model_check is not None
                or self.rehearsal_dialog is not None and self.rehearsal_dialog.worker is not None):
            QMessageBox.information(self,'Request running','Wait for the current request to finish before closing.'); event.ignore()
        else: event.accept()

def main():
    app = QApplication(sys.argv)
    apply_theme(app)
    window = Window()
    window.show()
    window.check_local_models()
    sys.exit(app.exec())

if __name__=='__main__': main()
