import os
import sqlite3
import sys
import time
from pathlib import Path
from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)
from PIL import Image
from .core import Journal, LocalClient, MODELS, load_profile, read_screenshot, render_screenshot
from .crop import CropDialog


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
        super().__init__(); self.setWindowTitle('LoreLens | AION 2 | Local only'); self.resize(820,820)
        self.profile=load_profile(); self.image=None; self.image_name=''; self.worker=None
        self.original_image = None
        self.full_preview = None
        self.image_crop = None
        self.pending_session = None
        self.result = None
        journal_error = None
        try:
            self.journal = Journal(Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'LoreLens' / 'journal.sqlite3')
        except (OSError, sqlite3.Error) as error:
            self.journal = None
            journal_error = str(error)
        layout=QVBoxLayout(self)
        layout.addWidget(QLabel('LoreLens — AION 2 | EN → TH | Local AI'))
        layout.addWidget(QLabel('Offline screenshot / pasted text only. No live game integration.'))
        row=QHBoxLayout(); self.model=QComboBox(); self.model.addItems(MODELS); row.addWidget(QLabel('Local model')); row.addWidget(self.model); layout.addLayout(row)
        self.glossary = QPushButton('Edit game glossary')
        self.glossary.clicked.connect(self.edit_glossary)
        row.addWidget(self.glossary)
        self.session=QLineEdit('aion2-first-play'); layout.addWidget(QLabel('Session / character identifier (separate memories)')); layout.addWidget(self.session)
        row = QHBoxLayout()
        self.choose = QPushButton('Open screenshot')
        self.choose.clicked.connect(self.open_image)
        self.crop_image = QPushButton('Crop screenshot')
        self.crop_image.clicked.connect(self.edit_image_crop)
        self.clear_image = QPushButton('Clear image')
        self.clear_image.clicked.connect(self.remove_image)
        for button in (self.choose, self.crop_image, self.clear_image):
            row.addWidget(button)
        layout.addLayout(row)
        self.preview=QLabel('No image selected'); self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter); self.preview.setMinimumHeight(120); layout.addWidget(self.preview)
        self.source=QPlainTextEdit(); self.source.setPlaceholderText('Optional: paste dialogue or quest text here.'); self.source.setMaximumHeight(100); layout.addWidget(self.source)
        self.memory=QCheckBox('Use recent dialogue from this session'); self.memory.setChecked(True); layout.addWidget(self.memory)
        self.go=QPushButton('Translate locally'); self.go.clicked.connect(self.translate); layout.addWidget(self.go)
        self.status=QLabel('Ready. Start Ollama and download the chosen model first.'); self.status.setWordWrap(True); layout.addWidget(self.status)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        row = QHBoxLayout()
        row.addWidget(QLabel('Source text / screenshot transcription'))
        self.retranslate = QPushButton('Translate edited source')
        self.retranslate.setEnabled(False)
        self.retranslate.clicked.connect(self.translate_edited_source)
        row.addWidget(self.retranslate)
        layout.addLayout(row)
        self.transcript = QPlainTextEdit()
        self.transcript.setMaximumHeight(92)
        self.transcript.setPlaceholderText('Review and correct the source before saving.')
        layout.addWidget(self.transcript)
        self.output=QPlainTextEdit(); self.output.setPlaceholderText('Thai translation — review and correct before saving.'); layout.addWidget(self.output)
        self.verified=QCheckBox('I reviewed the source and translation'); layout.addWidget(self.verified)
        row=QHBoxLayout(); self.save=QPushButton('Save to local journal'); self.save.clicked.connect(self.save_result); self.save.setEnabled(False); row.addWidget(self.save); self.reset=QPushButton('Clear this session memory'); self.reset.clicked.connect(self.clear_history); row.addWidget(self.reset); layout.addLayout(row)
        self.session.textChanged.connect(self.update_save_button)
        self.transcript.textChanged.connect(self.result_edited)
        self.output.textChanged.connect(self.result_edited)
        self.update_image_actions()
        if journal_error is not None:
            self.memory.setChecked(False)
            self.memory.setEnabled(False)
            self.reset.setEnabled(False)
            self.glossary.setEnabled(False)
            self.status.setText(f'Local journal is unavailable. You can still translate. {journal_error}')

    def open_image(self):
        path,_=QFileDialog.getOpenFileName(self,'Select saved screenshot','','Images (*.png *.jpg *.jpeg *.webp)')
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
        self.preview.setPixmap(preview.scaled(680, 150, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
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
        self.preview.setText('No image selected')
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
        if self.worker is not None:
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
                                  image=image, history=history, journal=self.journal, session=session), self)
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
        self.status.setText(f'Cleared session "{session}".')

    def closeEvent(self,event):
        if self.worker is not None:
            QMessageBox.information(self,'Translation running','Wait for the current request to finish before closing.'); event.ignore()
        else: event.accept()

def main():
    app=QApplication(sys.argv); w=Window(); w.show(); sys.exit(app.exec())

if __name__=='__main__': main()
