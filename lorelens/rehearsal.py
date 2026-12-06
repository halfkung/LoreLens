import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel,
    QPushButton, QVBoxLayout, QWidget,
)

from .appearance import ScreenshotPreview
from .core import LocalClient, prepare_image, render_screenshot
from .task import BackgroundTask


def demo_frames():
    try:
        font = ImageFont.truetype('segoeui.ttf', 32)
    except OSError:
        font = ImageFont.load_default(size=32)
    frames = []
    for text, height, color in (
        ('The journey begins.', 0.48, 'white'),
        ('Wait for me at the gate.', 0.86, 'white'),
        ('Do not open the gate.', 0.86, '#a8b5cc'),
        ('', 0.86, 'white'),
    ):
        frame = Image.new('RGB', (960, 480), '#131e30')
        if text:
            ImageDraw.Draw(frame).text((480, round(frame.height * height)), text,
                                       fill=color, font=font, anchor='mm')
        frames.append(render_screenshot(frame))
    return frames


class RehearsalDialog(QDialog):
    drained = Signal()
    reading_ms = 3600
    scene_ms = 4000

    def __init__(self, model, profile, parent=None):
        super().__init__(parent)
        self.model = model
        self.profile = profile
        self.frames = demo_frames()
        self.index = -1
        self.generation = 0
        self.active_generation = None
        self.worker = None
        self.ended = False
        self.current_image = None
        self.shown_at = 0.0
        self.outcomes = {}
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.advance)
        self.setWindowTitle(f'LoreLens · ลองซับบนภาพ · {profile["name"]}')
        self.resize(860, 540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        heading = QLabel('ลองซับบนภาพ')
        heading.setObjectName('heading')
        layout.addWidget(heading)
        self.description = QLabel(f'{profile["name"]}  ·  {model}  ·  ซับไทยแสดงในหน้าต่างนี้')
        layout.addWidget(self.description)
        self.stage = QWidget()
        stack = QGridLayout(self.stage)
        stack.setContentsMargins(0, 0, 0, 0)
        self.preview = ScreenshotPreview()
        stack.addWidget(self.preview, 0, 0)
        self.caption = QLabel()
        self.caption.setWordWrap(True)
        self.caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caption.setTextFormat(Qt.TextFormat.PlainText)
        self.caption.setStyleSheet('background: #101622; color: white; font: 600 20px "Segoe UI";'
                                  'padding: 8px 16px; border: 1px solid #748ba8; border-radius: 7px;')
        stack.addWidget(self.caption, 0, 0, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter)
        self.caption.hide()
        layout.addWidget(self.stage, 1)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        controls = QHBoxLayout()
        self.files = QPushButton('เลือกชุดภาพ…')
        self.files.clicked.connect(self.choose_files)
        controls.addWidget(self.files)
        self.pace = QComboBox()
        self.pace.setAccessibleName('จังหวะเปลี่ยนภาพ')
        self.pace.addItems(['รอให้อ่านซับก่อน', 'เปลี่ยนภาพทุก 4 วินาที'])
        self.pace.currentIndexChanged.connect(self.restart)
        controls.addWidget(self.pace)
        controls.addStretch()
        self.replay = QPushButton('เริ่มใหม่')
        self.replay.clicked.connect(self.restart)
        controls.addWidget(self.replay)
        close = QPushButton('ปิด')
        close.clicked.connect(self.reject)
        controls.addWidget(close)
        layout.addLayout(controls)
        self.finished.connect(self.stop)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.caption.setFixedWidth(max(1, round(self.stage.width() * 0.78)))

    @Slot()
    def restart(self):
        self.index = -1
        self.outcomes = {}
        self.advance()

    def choose_files(self):
        self.timer.stop()
        self.generation += 1
        self.current_image = None
        paths, _ = QFileDialog.getOpenFileNames(self, 'เลือกภาพตามลำดับที่ต้องการอ่าน', '',
                                               'Images (*.png *.jpg *.jpeg *.webp)')
        if paths:
            self.frames = [Path(path) for path in paths]
            self.restart()
        else:
            self.index = max(-1, self.index - 1)
            self.advance()

    def advance(self):
        self.timer.stop()
        if self.ended:
            return
        if self.index + 1 >= len(self.frames):
            self.generation += 1
            self.current_image = None
            self.status.setText(f'จบชุดภาพแล้ว · {self.summary()} · กดเริ่มใหม่ หรือเลือกชุดภาพของคุณ')
            return
        self.index += 1
        self.generation += 1
        self.current_image = None
        self.caption.hide()
        self.caption.clear()
        frame = self.frames[self.index]
        try:
            self.current_image = prepare_image(frame) if isinstance(frame, Path) else frame
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            self.preview.clear_image()
            self.status.setText(f'เปิดภาพ {self.index + 1} ไม่สำเร็จ · {error}')
            self.timer.start(self.reading_ms)
            return
        pixmap = QPixmap()
        pixmap.loadFromData(self.current_image)
        self.preview.set_image(pixmap)
        self.shown_at = time.monotonic()
        self.status.setText(f'ภาพ {self.index + 1}/{len(self.frames)} · กำลังแปลในเครื่อง…')
        if self.pace.currentIndex() == 1:
            self.timer.start(self.scene_ms)
        if self.worker is None:
            self.translate_current()

    def translate_current(self):
        self.active_generation = self.generation
        image = self.current_image
        self.worker = BackgroundTask(lambda: LocalClient().translate_result(
            self.model, self.profile, image=image), self)
        self.worker.ready.connect(self.show_result)
        self.worker.failed.connect(self.show_error)
        self.worker.finished.connect(self.worker_finished)
        self.worker.start()

    @Slot(object)
    def show_result(self, result):
        if self.ended or self.active_generation != self.generation:
            return
        self.outcomes[self.index] = ('blank' if result.status == 'no_text' else 'shown',
                                     time.monotonic() - self.shown_at)
        message = {'ok': 'แปลแล้ว', 'unclear': 'อ่านข้อความบางส่วนไม่ชัด',
                   'no_text': 'ไม่พบข้อความ'}.get(result.status, '')
        if result.status != 'no_text':
            self.caption.setText(result.translation)
            self.caption.show()
        if result.missing_terms:
            message += ' · ควรตรวจคำเฉพาะ'
        self.status.setText(f'ภาพ {self.index + 1}/{len(self.frames)} · {message}')
        if self.pace.currentIndex() == 0:
            self.timer.start(self.reading_ms)

    def summary(self):
        shown = [seconds for kind, seconds in self.outcomes.values() if kind == 'shown']
        blank = sum(kind == 'blank' for kind, _ in self.outcomes.values())
        missed = len(self.frames) - len(self.outcomes)
        parts = [f'ซับขึ้นทัน {len(shown)}/{len(self.frames)} ภาพ']
        if blank:
            parts.append(f'ไม่มีข้อความ {blank}')
        if missed:
            parts.append(f'ไม่ทันหรือเปิดไม่ได้ {missed}')
        if shown:
            parts.append(f'ช้าสุด {max(shown):.1f} วินาที')
        return ' · '.join(parts)

    @Slot(str)
    def show_error(self, message):
        if not self.ended and self.active_generation == self.generation:
            self.timer.stop()
            self.status.setText(f'แปลภาพไม่สำเร็จ · {message} · กดเริ่มใหม่เพื่อลองอีกครั้ง')

    @Slot()
    def worker_finished(self):
        self.worker.deleteLater()
        self.worker = None
        if self.ended:
            self.drained.emit()
        elif self.current_image is not None and self.active_generation != self.generation:
            self.translate_current()

    @Slot()
    def stop(self):
        self.timer.stop()
        self.ended = True
        if self.worker is None:
            self.drained.emit()
