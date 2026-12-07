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
    checking_models = Signal()
    model_check_failed = Signal(str)

    def __init__(self, journal, profiles, current, parent, installed_models=None, ollama=None):
        super().__init__(parent)
        self.setWindowTitle('ตั้งค่าและตรวจระบบ LoreLens')
        self.resize(610, 400)
        self.journal = journal
        self.worker = None
        self.ollama = ollama
        layout = QVBoxLayout(self)
        choices = QFormLayout()
        self.game_id = current.get('game', '')
        self.model = QComboBox()
        set_model_choices(self.model, installed_models, current['model'])
        choices.addRow('โมเดลเมื่อเปิดแอป', self.model)
        layout.addLayout(choices)
        name = profiles.get(self.game_id, {}).get('name', '')
        self.reopen_game = QCheckBox(f'เปิดเกมล่าสุด ({name}) ให้เลยเมื่อเปิด LoreLens' if name
                                     else 'เปิดเกมล่าสุดให้เลยเมื่อเปิด LoreLens')
        self.reopen_game.setToolTip('ปิดไว้: เปิดแอปแล้วเลือกเกมเองทุกครั้ง '
                                    'เปิดไว้: จำเกมที่ใช้ล่าสุดและเปิดให้เลยถ้าเกมนั้นยังอยู่ในรายการ')
        self.reopen_game.setChecked(current.get('reopen_game', '0') == '1')
        layout.addWidget(self.reopen_game)
        self.auto_start = QCheckBox('เปิด Ollama และโหลดโมเดลให้พร้อมเมื่อเปิด LoreLens')
        self.auto_start.setToolTip('ถ้า Ollama ยังไม่ได้เปิด LoreLens จะเปิด Ollama ที่ติดตั้งในเครื่องให้ '
                                   'และปิดให้เมื่อปิด LoreLens ไม่ดาวน์โหลดหรือติดตั้งอะไรเพิ่ม')
        self.auto_start.setChecked(current.get('ollama_start', '1') != '0')
        layout.addWidget(self.auto_start)
        self.diagnostics = QCheckBox('บันทึกตัวเลขวิเคราะห์แปลสด (ช่วยปรับความเร็ว)')
        self.diagnostics.setToolTip('บันทึกเฉพาะตัวเลข เช่น เวลาจับภาพ เวลาโมเดล และการตัดสินใจอ่านหรือข้าม '
                                    'ไม่เก็บภาพหรือข้อความในเกม ไฟล์ live-diagnostics.jsonl อยู่ในโฟลเดอร์ข้อมูล LoreLens '
                                    'ในเครื่องเท่านั้น ลบได้ตลอด')
        self.diagnostics.setChecked(current.get('live_diagnostics', '0') == '1')
        layout.addWidget(self.diagnostics)
        self.low_vram = QCheckBox('ประหยัด VRAM ให้เกม (คืนการ์ดจอราว 1.2 GB แต่แปลช้าลงราว 0.8 วินาทีต่อบรรทัด)')
        self.low_vram.setToolTip('ให้ส่วนอ่านภาพของโมเดลทำงานบน CPU แทนการ์ดจอ เหมาะกับการ์ดจอ 8 GB ที่เกมใช้ VRAM '
                                 'จนเต็มแล้วกระตุก วัดบน RTX 4070 Laptop: VRAM ของโมเดลจาก 3.0 เหลือ 1.8 GB '
                                 'เปลี่ยนแล้วโมเดลจะโหลดใหม่หนึ่งครั้ง')
        self.low_vram.setChecked(current.get('low_vram', '0') == '1')
        layout.addWidget(self.low_vram)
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
        self.checking_models.emit()
        self.start_task(check, self.show_models, 'กำลังตรวจโมเดลที่ติดตั้ง…', self.model_check_failed.emit)

    def save_backup(self):
        suggested = f'LoreLens-backup-{date.today().isoformat()}.sqlite3'
        path, _ = QFileDialog.getSaveFileName(self, 'สำรองข้อมูล LoreLens ทั้งหมด', suggested, 'SQLite (*.sqlite3)',
                                              options=QFileDialog.Option.DontConfirmOverwrite)
        if not path:
            return
        self.start_task(lambda: backup_database(self.journal.path, path), self.show_backup, 'กำลังสำรองข้อมูล…')

    def start_task(self, operation, on_ready, message, on_error=None):
        self.check.setEnabled(False)
        self.backup_button.setEnabled(False)
        self.buttons.setEnabled(False)
        self.report.setPlainText(f'{self.details()}\n{message}')
        self.worker = BackgroundTask(operation, self)
        self.worker.ready.connect(on_ready)
        self.worker.failed.connect(self.show_error)
        if on_error is not None:
            self.worker.failed.connect(on_error)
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
            reopen = self.reopen_game.isChecked()
            self.journal.save_preferences({'game': self.game_id if reopen else '', 'model': self.model.currentText(),
                                           'reopen_game': '1' if reopen else '0',
                                           'ollama_start': '1' if self.auto_start.isChecked() else '0',
                                           'live_diagnostics': '1' if self.diagnostics.isChecked() else '0',
                                           'low_vram': '1' if self.low_vram.isChecked() else '0'})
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
