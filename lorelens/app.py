import io
import os
import sqlite3
import sys
import time
from pathlib import Path
from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QPlainTextEdit,QComboBox,QLineEdit,QFileDialog,QMessageBox,QCheckBox)
from PIL import Image, ImageOps
from .core import Journal, LocalClient, MODELS, load_profile

class Worker(QThread):
    finished_result = Signal(str, float)
    failed = Signal(str)
    def __init__(self, args, parent):
        super().__init__(parent)
        self.args = args
    def run(self):
        try:
            start=time.monotonic(); result=LocalClient().translate(**self.args)
            self.finished_result.emit(result,time.monotonic()-start)
        except Exception as e: self.failed.emit(str(e))

class Window(QWidget):
    def __init__(self):
        super().__init__(); self.setWindowTitle('LoreLens | AION 2 | Local only'); self.resize(820,760)
        self.profile=load_profile(); self.image=None; self.image_name=''; self.worker=None; self.pending=None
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
        self.session=QLineEdit('aion2-first-play'); layout.addWidget(QLabel('Session / character identifier (separate memories)')); layout.addWidget(self.session)
        row=QHBoxLayout(); self.choose=QPushButton('Open screenshot (crop externally first)'); self.choose.clicked.connect(self.open_image); row.addWidget(self.choose); self.clear_image=QPushButton('Clear image'); self.clear_image.clicked.connect(self.remove_image); row.addWidget(self.clear_image); layout.addLayout(row)
        self.preview=QLabel('No image selected'); self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter); self.preview.setMinimumHeight(120); layout.addWidget(self.preview)
        self.source=QPlainTextEdit(); self.source.setPlaceholderText('Optional: paste dialogue or quest text here.'); self.source.setMaximumHeight(100); layout.addWidget(self.source)
        self.memory=QCheckBox('Use recent dialogue from this session'); self.memory.setChecked(True); layout.addWidget(self.memory)
        self.go=QPushButton('Translate locally'); self.go.clicked.connect(self.translate); layout.addWidget(self.go)
        self.status=QLabel('Ready. Start Ollama and download the chosen model first.'); self.status.setWordWrap(True); layout.addWidget(self.status)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.output=QPlainTextEdit(); self.output.setPlaceholderText('Thai translation — review and correct before saving.'); layout.addWidget(self.output)
        self.verified=QCheckBox('I reviewed this translation'); layout.addWidget(self.verified)
        row=QHBoxLayout(); self.save=QPushButton('Save to local journal'); self.save.clicked.connect(self.save_result); self.save.setEnabled(False); row.addWidget(self.save); self.reset=QPushButton('Clear this session memory'); self.reset.clicked.connect(self.clear_history); row.addWidget(self.reset); layout.addLayout(row)
        self.session.textChanged.connect(self.update_save_button)
        self.output.textChanged.connect(self.update_save_button)
        if journal_error is not None:
            self.memory.setChecked(False)
            self.memory.setEnabled(False)
            self.reset.setEnabled(False)
            self.status.setText(f'Local journal is unavailable. You can still translate. {journal_error}')

    def open_image(self):
        path,_=QFileDialog.getOpenFileName(self,'Select cropped screenshot','','Images (*.png *.jpg *.jpeg *.webp)')
        if not path:
            return
        try:
            with Image.open(path, formats=('PNG', 'JPEG', 'WEBP')) as original:
                if original.width * original.height > Image.MAX_IMAGE_PIXELS:
                    raise ValueError('Crop the screenshot before opening it.')
                image = ImageOps.exif_transpose(original)
                image.thumbnail((1600, 1600))
                buffer = io.BytesIO()
                image.convert('RGB').save(buffer, format='PNG')
                image_data = buffer.getvalue()
            preview = QPixmap()
            if not preview.loadFromData(image_data):
                raise ValueError('Could not display the screenshot preview.')
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            QMessageBox.warning(self, 'Invalid image', str(error))
            return
        self.image = image_data
        self.image_name = Path(path).name
        self.preview.setPixmap(preview.scaled(680, 150, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def remove_image(self):
        self.image=None; self.image_name=''; self.preview.clear(); self.preview.setText('No image selected')

    def translate(self):
        if self.worker is not None:
            return
        text = self.source.toPlainText().strip()
        session = self.session.text().strip()
        if not session or (not text and not self.image):
            QMessageBox.warning(self, 'Missing input', 'Enter session and text or choose an image.')
            return
        history = []
        if self.journal is not None and self.memory.isChecked():
            try:
                history = self.journal.recent(self.profile['id'], session)
            except sqlite3.Error as error:
                self.status.setText(f'Could not read session memory. Disable memory to translate. {error}')
                return
        self.pending = (session, text or f'[Screenshot: {self.image_name}]')
        self.verified.setChecked(False)
        self.go.setEnabled(False)
        self.reset.setEnabled(False)
        self.output.clear()
        self.status.setText('Translating on this computer…')
        self.worker = Worker(dict(model=self.model.currentText(), profile=self.profile, text=text,
                                  image=self.image, history=history), self)
        self.worker.finished_result.connect(self.success)
        self.worker.failed.connect(self.failure)
        self.worker.finished.connect(self.finish_translation)
        self.worker.start()

    def success(self, text, seconds):
        self.output.setPlainText(text)
        session, _ = self.pending
        message = f'Completed in {seconds:.2f} s for session "{session}".'
        if self.journal is None:
            self.status.setText(f'{message} Local journal is unavailable.')
        else:
            self.status.setText(f'{message} Review before saving.')

    def failure(self, message):
        self.status.setText(message)
        self.pending = None

    def finish_translation(self):
        self.worker.deleteLater()
        self.worker = None
        self.go.setEnabled(True)
        self.reset.setEnabled(self.journal is not None)
        self.update_save_button()

    def update_save_button(self):
        can_save = (self.worker is None and self.journal is not None and self.pending is not None
                    and self.pending[0] == self.session.text().strip()
                    and bool(self.output.toPlainText().strip()))
        self.save.setEnabled(can_save)

    def save_result(self):
        if not self.save.isEnabled():
            return
        session, source = self.pending
        try:
            self.journal.add(self.profile['id'], session, source, self.output.toPlainText().strip(), self.verified.isChecked())
        except sqlite3.Error as error:
            self.status.setText(f'Could not save to the local journal. You can retry. {error}')
            return
        self.pending = None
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
        if self.pending is not None and self.pending[0] == session:
            self.pending = None
            self.update_save_button()
        self.status.setText(f'Cleared session "{session}".')

    def closeEvent(self,event):
        if self.worker is not None:
            QMessageBox.information(self,'Translation running','Wait for the current request to finish before closing.'); event.ignore()
        else: event.accept()

def main():
    app=QApplication(sys.argv); w=Window(); w.show(); sys.exit(app.exec())

if __name__=='__main__': main()
