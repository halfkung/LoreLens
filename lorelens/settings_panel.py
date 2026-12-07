import sqlite3
import sys
from datetime import date

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QPlainTextEdit,
    QPushButton, QVBoxLayout,
)

from .backup import backup_database
from .core import BASE, DEFAULT_MODEL, MODELS, LocalClient
from .task import BackgroundTask


def set_model_choices(combo, available, preferred):
    choices = MODELS if available is None else [model for model in MODELS if model in available]
    combo.setPlaceholderText('ไม่พบโมเดล')
    combo.clear()
    combo.addItems(choices)
    if choices:
        fallback = DEFAULT_MODEL if DEFAULT_MODEL in choices else choices[0]
        combo.setCurrentText(preferred if preferred in choices else fallback)


class SettingsDialog(QDialog):
    models_found = Signal(list)

    def __init__(self, journal, profiles, current, parent, installed_models=None, ollama=None):
        super().__init__(parent)
        self.setWindowTitle('ตั้งค่าและตรวจระบบ LoreLens')
        self.resize(610, 400)
        self.journal = journal
        self.worker = None
        self.ollama = ollama
        layout = QVBoxLayout(self)
        choices = QFormLayout()
        self.game = QComboBox()
        self.game.addItem('ยังไม่ได้เลือกเกม', '')
        for identifier, profile in profiles.items():
            self.game.addItem(profile['name'], identifier)
        self.game.setCurrentIndex(max(0, self.game.findData(current['game'])))
        self.model = QComboBox()
        set_model_choices(self.model, installed_models, current['model'])
        choices.addRow('เกมเมื่อเปิดแอป', self.game)
        choices.addRow('โมเดลเมื่อเปิดแอป', self.model)
        layout.addLayout(choices)
        self.auto_start = QCheckBox('เปิด Ollama และโหลดโมเดลให้พร้อมเมื่อเปิด LoreLens')
        self.auto_start.setToolTip('ถ้า Ollama ยังไม่ได้เปิด LoreLens จะเปิด Ollama ที่ติดตั้งในเครื่องให้ '
                                   'และปิดให้เมื่อปิด LoreLens ไม่ดาวน์โหลดหรือติดตั้งอะไรเพิ่ม')
        self.auto_start.setChecked(current.get('ollama_start', '1') != '0')
        layout.addWidget(self.auto_start)
        self.check = QPushButton('ตรวจ Ollama ในเครื่อง')
        self.check.clicked.connect(self.diagnose)
        self.backup_button = QPushButton('สำรองข้อมูลทั้งหมด')
        self.backup_button.setEnabled(self.journal is not None)
        self.backup_button.clicked.connect(self.save_backup)
        actions = QHBoxLayout()
        actions.addWidget(self.check)
        actions.addWidget(self.backup_button)
        layout.addLayout(actions)
        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        self.report.setPlainText(self.details())
        layout.addWidget(self.report)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.update_save_button()
        layout.addWidget(self.buttons)

    def update_save_button(self):
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setEnabled(
            self.journal is not None and self.worker is None and bool(self.model.currentText()))

    def details(self):
        storage = str(self.journal.path) if self.journal is not None else 'ใช้งานไม่ได้'
        return f'Python {sys.version.split()[0]}\nSQLite {sqlite3.sqlite_version}\nไฟล์ข้อมูล {storage}\nOllama {BASE}'

    def diagnose(self):
        ollama = self.ollama if self.auto_start.isChecked() else None

        def check():
            if ollama is not None:
                ollama.ensure()
            return LocalClient().models()
        self.start_task(check, self.show_models, 'กำลังตรวจโมเดลที่ติดตั้ง…')

    def save_backup(self):
        suggested = f'LoreLens-backup-{date.today().isoformat()}.sqlite3'
        path, _ = QFileDialog.getSaveFileName(self, 'สำรองข้อมูล LoreLens ทั้งหมด', suggested, 'SQLite (*.sqlite3)',
                                              options=QFileDialog.Option.DontConfirmOverwrite)
        if not path:
            return
        self.start_task(lambda: backup_database(self.journal.path, path), self.show_backup, 'กำลังสำรองข้อมูล…')

    def start_task(self, operation, on_ready, message):
        self.check.setEnabled(False)
        self.backup_button.setEnabled(False)
        self.buttons.setEnabled(False)
        self.report.setPlainText(f'{self.details()}\n{message}')
        self.worker = BackgroundTask(operation, self)
        self.worker.ready.connect(on_ready)
        self.worker.failed.connect(self.show_error)
        self.worker.finished.connect(self.finish)
        self.worker.start()

    def show_backup(self, path):
        self.report.setPlainText(f'{self.details()}\nสำรองข้อมูลไว้ที่ {path}')

    def show_models(self, tags):
        installed = [tag for tag in tags if tag in MODELS]
        previous = self.model.currentText()
        set_model_choices(self.model, installed, previous)
        message = ', '.join(installed) if installed else 'ยังไม่มีโมเดล Gemma ที่รองรับ ติดตั้งแล้วกดตรวจอีกครั้ง'
        self.report.setPlainText(f'{self.details()}\nโมเดลที่รองรับในเครื่อง\n{message}')
        self.models_found.emit(installed)

    def show_error(self, error):
        self.report.setPlainText(f'{self.details()}\n{error}')

    def finish(self):
        self.worker.deleteLater()
        self.worker = None
        self.check.setEnabled(True)
        self.backup_button.setEnabled(self.journal is not None)
        self.buttons.setEnabled(True)
        self.update_save_button()

    def accept(self):
        if self.journal is None or self.worker is not None or not self.model.currentText():
            return
        try:
            self.journal.save_preferences({'game': self.game.currentData(), 'model': self.model.currentText(),
                                           'ollama_start': '1' if self.auto_start.isChecked() else '0'})
        except sqlite3.Error as error:
            self.show_error(str(error))
            return
        super().accept()

    def reject(self):
        if self.worker is None:
            super().reject()

    def closeEvent(self, event):
        if self.worker is not None:
            event.ignore()
        else:
            super().closeEvent(event)
