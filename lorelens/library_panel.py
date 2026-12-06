import sqlite3
from datetime import date
from html import escape

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .core import LocalClient
from .research import fetch_source, source_url
from .task import BackgroundTask


class LibraryPanel(QWidget):
    busy = Signal(bool)

    def __init__(self, journal, model, parent):
        super().__init__(parent)
        self.store = journal.library if journal is not None else None
        self.model = model
        self.game = None
        self.game_name = ''
        self.worker = None
        self.origin = ''
        self.source_date = ''
        self.draft_origin = ''
        self.draft_date = ''

        layout = QVBoxLayout(self)
        self.url = QLineEdit()
        self.url.setPlaceholderText('Public introductory source URL (optional)')
        self.fetch = QPushButton('Read source')
        self.fetch.clicked.connect(self.read_source)
        row = QHBoxLayout()
        row.addWidget(self.url, 1)
        row.addWidget(self.fetch)
        layout.addLayout(row)
        self.permission = QCheckBox('I may use this public introductory source')
        layout.addWidget(self.permission)
        self.excerpt = QPlainTextEdit()
        self.excerpt.setReadOnly(True)
        self.excerpt.setPlaceholderText('Public source preview')
        self.excerpt.setMaximumHeight(92)
        layout.addWidget(self.excerpt)
        self.draft = QPushButton('Draft notes with Ollama')
        self.draft.clicked.connect(self.draft_notes)
        layout.addWidget(self.draft, alignment=Qt.AlignmentFlag.AlignLeft)
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText('Write or edit a short introductory note on each line.')
        self.note.setMaximumHeight(90)
        layout.addWidget(self.note)
        save = QPushButton('Save drafts')
        save.clicked.connect(self.stage_notes)
        layout.addWidget(save, alignment=Qt.AlignmentFlag.AlignLeft)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(['Note', 'Source', 'Date', 'Status'])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)
        actions = QHBoxLayout()
        approve = QPushButton('Approve as intro reference')
        approve.clicked.connect(self.approve_selected)
        edit = QPushButton('Copy selected note to editor')
        edit.clicked.connect(self.copy_selected)
        remove = QPushButton('Delete note')
        remove.clicked.connect(self.delete_selected)
        for button in (approve, edit, remove):
            actions.addWidget(button)
        layout.addLayout(actions)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.url.textChanged.connect(self.source_changed)
        self.note.textChanged.connect(self.note_changed)
        self.draft.setEnabled(False)
        self.setEnabled(self.store is not None)

    def set_game(self, game, name):
        self.game, self.game_name = game, name
        self.url.clear()
        self.note.clear()
        self.permission.setChecked(False)
        self.status.clear()
        self.source_changed()
        self.refresh()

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
            self.status.setText('Confirm you may use this public introductory source before reading it.')
            return
        url = self.url.text()
        self.source_changed()
        self.start_task(lambda: fetch_source(url), self.show_source)

    def show_source(self, result):
        self.origin, text = result
        self.source_date = date.today().isoformat()
        self.excerpt.setPlainText(text)
        self.status.setText('Review the source excerpt or ask Ollama to draft short notes.')

    def draft_notes(self):
        if self.worker is not None or not self.origin:
            return
        if self.note.toPlainText().strip():
            self.status.setText('Save or clear the existing note before drafting from a source.')
            return
        text = self.excerpt.toPlainText()
        model, game = self.model(), self.game_name
        self.start_task(lambda: LocalClient().draft_notes(model, game, text), self.show_drafts)

    def show_drafts(self, drafts):
        if drafts:
            self.draft_origin = self.origin
            self.draft_date = self.source_date
            self.note.setPlainText('\n'.join(drafts))
        self.status.setText('Review the draft notes before saving.' if drafts else 'Ollama returned no suitable introductory notes.')

    def start_task(self, operation, callback):
        self.status.setText('Working…')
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
        self.status.setText('Drafts saved. Approve an introductory note to use it in translations.')

    def refresh(self):
        self.table.setRowCount(0)
        if self.store is None:
            return
        try:
            notes = self.store.notes(self.game)
        except sqlite3.Error as error:
            self.status.setText(str(error))
            return
        for note_id, note, url, retrieved, approved in notes:
            row = self.table.rowCount()
            self.table.insertRow(row)
            for column, value in enumerate((note, url or 'Manual note', retrieved, 'Approved' if approved else 'Draft')):
                item = QTableWidgetItem(value)
                item.setToolTip(f'<qt>{escape(value)}</qt>')
                self.table.setItem(row, column, item)
            self.table.item(row, 0).setData(Qt.ItemDataRole.UserRole, note_id)
        self.table.resizeRowsToContents()

    def approve_selected(self):
        self.update_note(self.store.approve)

    def copy_selected(self):
        row = self.table.currentRow()
        item = self.table.item(row, 0)
        if item is None:
            return
        if self.note.toPlainText().strip():
            self.status.setText('Save or clear the existing note before copying another one.')
            return
        source = self.table.item(row, 1).text()
        self.url.setText('' if source == 'Manual note' else source)
        self.draft_origin = '' if source == 'Manual note' else source
        self.draft_date = self.table.item(row, 2).text()
        self.note.setPlainText(item.text())

    def delete_selected(self):
        if self.table.currentRow() >= 0 and QMessageBox.question(self, 'Delete note', 'Delete the selected note?') == QMessageBox.StandardButton.Yes:
            self.update_note(self.store.delete)

    def update_note(self, operation):
        item = self.table.item(self.table.currentRow(), 0)
        if item is not None:
            try:
                operation(self.game, item.data(Qt.ItemDataRole.UserRole))
            except sqlite3.Error as error:
                self.status.setText(str(error))
                return
            self.refresh()
