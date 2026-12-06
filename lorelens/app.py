import io
import os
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
    def __init__(self, args):
        super().__init__(); self.args=args
    def run(self):
        try:
            start=time.monotonic(); result=LocalClient().translate(**self.args)
            self.finished_result.emit(result,time.monotonic()-start)
        except Exception as e: self.failed.emit(str(e))

class Window(QWidget):
    def __init__(self):
        super().__init__(); self.setWindowTitle('LoreLens | AION 2 | Local only'); self.resize(820,760)
        self.profile=load_profile(); self.image=None; self.image_name=''; self.worker=None; self.pending=None
        self.journal=Journal(Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'LoreLens'/'journal.sqlite3')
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
        self.output=QPlainTextEdit(); self.output.setPlaceholderText('Thai translation — review and correct before saving.'); layout.addWidget(self.output)
        self.verified=QCheckBox('I reviewed this translation'); layout.addWidget(self.verified)
        row=QHBoxLayout(); self.save=QPushButton('Save to local journal'); self.save.clicked.connect(self.save_result); self.save.setEnabled(False); row.addWidget(self.save); self.reset=QPushButton('Clear this session memory'); self.reset.clicked.connect(self.clear_history); row.addWidget(self.reset); layout.addLayout(row)
    def open_image(self):
        path,_=QFileDialog.getOpenFileName(self,'Select cropped screenshot','','Images (*.png *.jpg *.jpeg *.webp)')
        if not path: return
        try:
            with Image.open(path) as img:
                img=ImageOps.exif_transpose(img).convert('RGB'); img.thumbnail((1600,1600)); b=io.BytesIO(); img.save(b,format='PNG'); self.image=b.getvalue()
            self.image_name=Path(path).name; pix=QPixmap(); pix.loadFromData(self.image); self.preview.setPixmap(pix.scaled(680,150,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
        except Exception as e: QMessageBox.warning(self,'Invalid image',str(e))
    def remove_image(self):
        self.image=None; self.image_name=''; self.preview.clear(); self.preview.setText('No image selected')
    def translate(self):
        if self.worker and self.worker.isRunning(): return
        text=self.source.toPlainText(); session=self.session.text().strip()
        if not session or (not text.strip() and not self.image): QMessageBox.warning(self,'Missing input','Enter session and text or choose an image.'); return
        history=self.journal.recent(self.profile['id'],session) if self.memory.isChecked() else []
        self.pending=(session,text or '[Screenshot: '+self.image_name+']'); self.verified.setChecked(False); self.save.setEnabled(False); self.go.setEnabled(False); self.output.clear(); self.status.setText('Translating on this computer…')
        self.worker=Worker(dict(model=self.model.currentText(),profile=self.profile,text=text,image=self.image,history=history)); self.worker.finished_result.connect(self.success); self.worker.failed.connect(self.failure); self.worker.finished.connect(lambda: self.go.setEnabled(True)); self.worker.start()
    def success(self,text,seconds):
        self.output.setPlainText(text); self.status.setText(f'Completed in {seconds:.2f} s. Review before saving.'); self.save.setEnabled(True)
    def failure(self,msg): self.status.setText(msg); self.pending=None
    def save_result(self):
        if not self.pending or not self.output.toPlainText().strip(): return
        session,source=self.pending; self.journal.add(self.profile['id'],session,source,self.output.toPlainText().strip(),self.verified.isChecked()); self.pending=None; self.save.setEnabled(False); self.status.setText('Saved locally.')
    def clear_history(self):
        session=self.session.text().strip()
        if session and QMessageBox.question(self,'Clear memory',f'Delete journal for {session}?')==QMessageBox.StandardButton.Yes:
            self.journal.clear(self.profile['id'],session); self.status.setText('Session cleared.')
    def closeEvent(self,event):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self,'Translation running','Wait for the current request to finish before closing.'); event.ignore()
        else: event.accept()

def main():
    app=QApplication(sys.argv); w=Window(); w.show(); sys.exit(app.exec())

if __name__=='__main__': main()
