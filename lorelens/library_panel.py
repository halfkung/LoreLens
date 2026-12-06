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


MANUAL_NOTE = 'เขียนเอง'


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
        self.url.setPlaceholderText('URL แหล่งข้อมูลสาธารณะเกี่ยวกับเกม (ไม่บังคับ)')
        self.fetch = QPushButton('อ่านแหล่งข้อมูล')
        self.fetch.clicked.connect(self.read_source)
        row = QHBoxLayout()
        row.addWidget(self.url, 1)
        row.addWidget(self.fetch)
        layout.addLayout(row)
        self.permission = QCheckBox('ฉันมีสิทธิ์ใช้ข้อมูลสาธารณะจากแหล่งนี้')
        layout.addWidget(self.permission)
        self.excerpt = QPlainTextEdit()
        self.excerpt.setReadOnly(True)
        self.excerpt.setPlaceholderText('ตัวอย่างเนื้อหาจากแหล่งข้อมูล')
        self.excerpt.setMaximumHeight(92)
        layout.addWidget(self.excerpt)
        self.draft = QPushButton('ให้โมเดลสรุปเป็นโน้ต')
        self.draft.clicked.connect(self.draft_notes)
        layout.addWidget(self.draft, alignment=Qt.AlignmentFlag.AlignLeft)
        self.note = QPlainTextEdit()
        self.note.setPlaceholderText('เขียนหรือแก้โน้ตสั้นๆ บรรทัดละหนึ่งเรื่อง เช่น ชื่อสถานที่ ฝ่าย หรือคำเฉพาะ')
        self.note.setMaximumHeight(90)
        layout.addWidget(self.note)
        save = QPushButton('บันทึกเป็นร่าง')
        save.clicked.connect(self.stage_notes)
        layout.addWidget(save, alignment=Qt.AlignmentFlag.AlignLeft)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(['โน้ต', 'แหล่งที่มา', 'วันที่', 'สถานะ'])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self.table, 1)
        actions = QHBoxLayout()
        approve = QPushButton('อนุมัติให้ใช้ตอนแปล')
        approve.clicked.connect(self.approve_selected)
        edit = QPushButton('คัดลอกไปแก้')
        edit.clicked.connect(self.copy_selected)
        remove = QPushButton('ลบโน้ต')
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
            self.status.setText('ติ๊กยืนยันสิทธิ์ใช้แหล่งข้อมูลนี้ก่อนอ่าน')
            return
        url = self.url.text()
        self.source_changed()
        self.start_task(lambda: fetch_source(url), self.show_source)

    def show_source(self, result):
        self.origin, text = result
        self.source_date = date.today().isoformat()
        self.excerpt.setPlainText(text)
        self.status.setText('ตรวจเนื้อหาด้านบน หรือกดให้โมเดลสรุปเป็นโน้ต')

    def draft_notes(self):
        if self.worker is not None or not self.origin:
            return
        if self.note.toPlainText().strip():
            self.status.setText('บันทึกหรือล้างโน้ตที่ค้างอยู่ก่อนให้โมเดลสรุปใหม่')
            return
        text = self.excerpt.toPlainText()
        model, game = self.model(), self.game_name
        self.start_task(lambda: LocalClient().draft_notes(model, game, text), self.show_drafts)

    def show_drafts(self, drafts):
        if drafts:
            self.draft_origin = self.origin
            self.draft_date = self.source_date
            self.note.setPlainText('\n'.join(drafts))
        self.status.setText('ตรวจโน้ตที่ได้ก่อนบันทึก' if drafts else 'โมเดลไม่พบข้อมูลพื้นฐานที่เหมาะจะเก็บ')

    def start_task(self, operation, callback):
        self.status.setText('กำลังทำงาน…')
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
        self.status.setText('บันทึกร่างแล้ว กดอนุมัติโน้ตที่ต้องการให้ใช้ตอนแปล')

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
            for column, value in enumerate((note, url or MANUAL_NOTE, retrieved, 'อนุมัติแล้ว' if approved else 'ร่าง')):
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
            self.status.setText('บันทึกหรือล้างโน้ตที่ค้างอยู่ก่อนคัดลอกโน้ตอื่น')
            return
        source = self.table.item(row, 1).text()
        self.url.setText('' if source == MANUAL_NOTE else source)
        self.draft_origin = '' if source == MANUAL_NOTE else source
        self.draft_date = self.table.item(row, 2).text()
        self.note.setPlainText(item.text())

    def delete_selected(self):
        if self.table.currentRow() >= 0 and QMessageBox.question(self, 'ลบโน้ต', 'ลบโน้ตที่เลือกใช่ไหม?') == QMessageBox.StandardButton.Yes:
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
