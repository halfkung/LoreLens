import json
import sqlite3
from html import escape
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QHeaderView,
    QLabel, QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)

from .core import LocalClient
from .task import BackgroundTask


class EntryDialog(QDialog):
    def __init__(self, entry, parent):
        super().__init__(parent)
        self.setWindowTitle('Edit dialogue entry')
        self.resize(620, 430)
        layout = QVBoxLayout(self)
        self.source = QPlainTextEdit(entry['source'])
        self.translation = QPlainTextEdit(entry['translation'])
        self.reviewed = QCheckBox('Source and translation reviewed')
        self.reviewed.setChecked(bool(entry['verified']))
        for label, editor in (('Source', self.source), ('Thai translation', self.translation)):
            layout.addWidget(QLabel(label))
            layout.addWidget(editor)
            editor.textChanged.connect(lambda: self.reviewed.setChecked(False))
        layout.addWidget(self.reviewed)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class EventDialog(QDialog):
    def __init__(self, entries, model, summary, parent):
        super().__init__(parent)
        self.setWindowTitle('Review a story event')
        self.resize(600, 360)
        self.entries = entries
        self.model = model
        self.worker = None
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f'{len(entries)} reviewed dialogue entries linked as evidence'))
        self.editor = QPlainTextEdit(summary)
        self.editor.setPlaceholderText('Summarize what the selected dialogue establishes.')
        layout.addWidget(self.editor)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.draft = QPushButton('Draft with Ollama')
        self.draft.clicked.connect(self.draft_summary)
        layout.addWidget(self.draft, alignment=Qt.AlignmentFlag.AlignLeft)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def draft_summary(self):
        if self.editor.toPlainText().strip():
            self.status.setText('Clear the current summary before requesting a new draft.')
            return
        self.draft.setEnabled(False)
        self.buttons.setEnabled(False)
        self.editor.setReadOnly(True)
        self.status.setText('Drafting a summary locally…')
        self.worker = BackgroundTask(lambda: LocalClient().draft_event(self.model, self.entries), self)
        self.worker.ready.connect(self.show_draft)
        self.worker.failed.connect(self.status.setText)
        self.worker.finished.connect(self.finish_draft)
        self.worker.start()

    def show_draft(self, summary):
        self.editor.setPlainText(summary)
        self.status.setText('Review the draft against the linked dialogue before approving it.')

    def finish_draft(self):
        self.worker.deleteLater()
        self.worker = None
        self.draft.setEnabled(True)
        self.buttons.setEnabled(True)
        self.editor.setReadOnly(False)

    def accept(self):
        if not 1 <= len(self.editor.toPlainText().strip()) <= 1200:
            self.status.setText('Enter a summary of up to 1,200 characters.')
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


class JournalPanel(QWidget):
    def __init__(self, journal, model, parent):
        super().__init__(parent)
        self.store = journal.story if journal is not None else None
        self.model = model
        self.game = None
        self.entry_rows = []
        self.event_rows = []
        layout = QVBoxLayout(self)
        sessions = QHBoxLayout()
        sessions.addWidget(QLabel('Session'))
        self.session = QComboBox()
        self.session.currentTextChanged.connect(self.refresh)
        sessions.addWidget(self.session, 1)
        export = QPushButton('Export session')
        export.clicked.connect(self.export_session)
        sessions.addWidget(export)
        layout.addLayout(sessions)
        splitter = QSplitter(Qt.Orientation.Vertical)
        dialogue, self.entries = self.make_table(
            'Dialogue', ['Source', 'Thai', 'Review'],
            [('Edit entry', self.edit_entry), ('Delete entry', self.delete_entry), ('New event from selection', self.create_event)],
        )
        events, self.events = self.make_table(
            'Story events', ['Summary', 'Evidence', 'Review'],
            [('Edit event', self.edit_event), ('Approve event', self.approve_event), ('Delete event', self.delete_event)],
        )
        splitter.addWidget(dialogue)
        splitter.addWidget(events)
        layout.addWidget(splitter, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.setEnabled(self.store is not None)

    def make_table(self, title, headers, actions):
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel(title))
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        if title == 'Dialogue':
            table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
            table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        else:
            table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(table)
        row = QHBoxLayout()
        for label, callback in actions:
            button = QPushButton(label)
            button.clicked.connect(callback)
            row.addWidget(button)
        layout.addLayout(row)
        return panel, table

    def set_game(self, game, session):
        self.game = game
        self.reload_sessions(session)

    def reload_sessions(self, preferred):
        if self.store is None:
            return
        try:
            sessions = self.store.sessions(self.game)
        except sqlite3.Error as error:
            self.status.setText(str(error))
            return
        if preferred and preferred not in sessions:
            sessions.append(preferred)
        self.session.blockSignals(True)
        self.session.clear()
        self.session.addItems(sessions)
        self.session.setCurrentText(preferred)
        self.session.blockSignals(False)
        self.refresh()

    def refresh(self):
        if self.store is None:
            return
        try:
            session = self.session.currentText()
            self.entry_rows = self.store.entries(self.game, session)
            self.event_rows = self.store.events(self.game, session)
        except sqlite3.Error as error:
            self.status.setText(str(error))
            return
        self.fill_table(self.entries, ((entry['source'], entry['translation'], 'Reviewed' if entry['verified'] else 'Draft')
                                       for entry in self.entry_rows))
        self.fill_table(self.events, ((event['summary'], ', '.join(map(str, event['evidence'])),
                                      'Approved' if event['approved'] else 'Draft') for event in self.event_rows))

    def fill_table(self, table, rows):
        table.setRowCount(0)
        for row, values in enumerate(rows):
            table.insertRow(row)
            if table is self.entries:
                table.setVerticalHeaderItem(row, QTableWidgetItem(str(self.entry_rows[row]['id'])))
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(f'<qt>{escape(value)}</qt>')
                table.setItem(row, column, item)
        table.resizeRowsToContents()

    def current(self, table, rows):
        row = table.currentRow()
        return rows[row] if 0 <= row < len(rows) else None

    def selected_entries(self):
        return [self.entry_rows[index.row()] for index in sorted(self.entries.selectionModel().selectedRows(),
                                                                key=lambda item: item.row())]

    def edit_entry(self):
        entry = self.current(self.entries, self.entry_rows)
        if entry is None:
            return
        dialog = EntryDialog(entry, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.change(self.store.edit_entry, entry['id'], dialog.source.toPlainText().strip(),
                        dialog.translation.toPlainText().strip(), dialog.reviewed.isChecked())
        dialog.deleteLater()

    def delete_entry(self):
        entry = self.current(self.entries, self.entry_rows)
        if entry and QMessageBox.question(self, 'Delete entry', 'Delete this entry and return linked events to draft?') == QMessageBox.StandardButton.Yes:
            self.change(self.store.delete_entry, entry['id'])

    def create_event(self):
        self.open_event(self.selected_entries(), None)

    def edit_event(self):
        event = self.current(self.events, self.event_rows)
        if event:
            entries = self.selected_entries() or [entry for entry in self.entry_rows if entry['id'] in event['evidence']]
            self.open_event(entries, event)

    def open_event(self, entries, event):
        if not entries or not all(entry['verified'] for entry in entries):
            self.status.setText('Select reviewed dialogue from this session to link as evidence.')
            return
        dialog = EventDialog(entries, self.model(), event['summary'] if event else '', self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.change(self.store.save_event, dialog.editor.toPlainText(), [entry['id'] for entry in entries],
                        event['id'] if event else None)
        dialog.deleteLater()

    def approve_event(self):
        event = self.current(self.events, self.event_rows)
        if event:
            self.change(self.store.approve, event['id'])

    def delete_event(self):
        event = self.current(self.events, self.event_rows)
        if event and QMessageBox.question(self, 'Delete event', 'Delete this story event?') == QMessageBox.StandardButton.Yes:
            self.change(self.store.delete_event, event['id'])

    def change(self, operation, *args):
        try:
            operation(self.game, self.session.currentText(), *args)
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(str(error))
            return
        self.status.clear()
        self.refresh()

    def export_session(self):
        session = self.session.currentText()
        if not session:
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Export session', 'lorelens-session.json', 'JSON (*.json)')
        if not path:
            return
        try:
            snapshot = self.store.export(self.game, session)
            with Path(path).open('x', encoding='utf-8') as stream:
                json.dump(snapshot, stream, ensure_ascii=False, indent=2)
        except (OSError, sqlite3.Error) as error:
            self.status.setText(str(error))
            return
        self.status.setText('Session exported.')
