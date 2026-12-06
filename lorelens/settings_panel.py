import sqlite3
import sys
from datetime import date

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QPlainTextEdit,
    QPushButton, QVBoxLayout,
)

from .backup import backup_database
from .core import BASE, MODELS, LocalClient
from .task import BackgroundTask


def set_model_choices(combo, available, preferred):
    choices = MODELS if available is None else [model for model in MODELS if model in available]
    combo.setPlaceholderText('No local model')
    combo.clear()
    combo.addItems(choices)
    if choices:
        combo.setCurrentText(preferred if preferred in choices else choices[0])


class SettingsDialog(QDialog):
    models_found = Signal(list)

    def __init__(self, journal, profiles, current, parent, installed_models=None):
        super().__init__(parent)
        self.setWindowTitle('LoreLens settings and diagnostics')
        self.resize(610, 400)
        self.journal = journal
        self.worker = None
        layout = QVBoxLayout(self)
        choices = QFormLayout()
        self.game = QComboBox()
        for identifier, profile in profiles.items():
            self.game.addItem(profile['name'], identifier)
        self.game.setCurrentIndex(max(0, self.game.findData(current['game'])))
        self.model = QComboBox()
        set_model_choices(self.model, installed_models, current['model'])
        self.memory = QCheckBox('Use reviewed dialogue and events')
        self.memory.setChecked(current['memory'] == '1')
        choices.addRow('Game on startup', self.game)
        choices.addRow('Model on startup', self.model)
        choices.addRow('Session context', self.memory)
        layout.addLayout(choices)
        self.check = QPushButton('Check local Ollama')
        self.check.clicked.connect(self.diagnose)
        self.backup_button = QPushButton('Back up all data')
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
        storage = str(self.journal.path) if self.journal is not None else 'Unavailable'
        return f'Python {sys.version.split()[0]}\nSQLite {sqlite3.sqlite_version}\nJournal {storage}\nOllama {BASE}'

    def diagnose(self):
        self.start_task(lambda: LocalClient().models(), self.show_models, 'Checking installed models…')

    def save_backup(self):
        suggested = f'LoreLens-backup-{date.today().isoformat()}.sqlite3'
        path, _ = QFileDialog.getSaveFileName(self, 'Back up all LoreLens data', suggested, 'SQLite (*.sqlite3)',
                                              options=QFileDialog.Option.DontConfirmOverwrite)
        if not path:
            return
        self.start_task(lambda: backup_database(self.journal.path, path), self.show_backup, 'Creating full backup…')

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
        self.report.setPlainText(f'{self.details()}\nFull backup saved to {path}')

    def show_models(self, tags):
        installed = [tag for tag in tags if tag in MODELS]
        previous = self.model.currentText()
        set_model_choices(self.model, installed, previous)
        message = ', '.join(installed) if installed else 'Install a supported Gemma model, then check again.'
        self.report.setPlainText(f'{self.details()}\nInstalled supported models\n{message}')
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
                                           'memory': '1' if self.memory.isChecked() else '0'})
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
