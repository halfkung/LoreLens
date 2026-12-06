import sqlite3
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
)

from .appearance import ScreenshotPreview
from .core import LocalClient, RecentLines, caption_fingerprint, read_screenshot, render_screenshot, same_caption
from .crop import CropDialog
from .storage import crop_from_region, region_from_crop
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

    def __init__(self, model, profile, parent=None, *, journal=None):
        super().__init__(parent)
        self.model = model
        self.profile = profile
        self.journal = journal
        self.region = None
        if journal is not None:
            try:
                self.region = journal.subtitle_region(profile['id'])
            except sqlite3.Error:
                self.region = None
        self.current_original = None
        self.current_crop = None
        self.recent = RecentLines()
        self.recent_index = None
        self.last_result = None
        self.last_fingerprint = None
        self.active_fingerprint = None
        self.reused_generation = None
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
        self.preview = ScreenshotPreview()
        self.caption = QLabel(self.preview)
        self.caption.setWordWrap(True)
        self.caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.caption.setTextFormat(Qt.TextFormat.PlainText)
        self.caption.setStyleSheet('background: #101622; color: white; font: 600 20px "Segoe UI";'
                                  'padding: 8px 16px; border: 1px solid #748ba8; border-radius: 7px;')
        self.caption.hide()
        layout.addWidget(self.preview, 1)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        controls = QHBoxLayout()
        self.files = QPushButton('เลือกชุดภาพ…')
        self.files.clicked.connect(self.choose_files)
        controls.addWidget(self.files)
        self.choose_region = QPushButton('เลือกบริเวณซับ')
        self.choose_region.setToolTip('ลากกรอบรอบซับในภาพนี้ แอปจะส่งเฉพาะบริเวณนี้ไปแปลและจำไว้ตามเกม')
        self.choose_region.setEnabled(False)
        self.choose_region.clicked.connect(self.edit_region)
        controls.addWidget(self.choose_region)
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
        self.place_caption()

    def image_rect(self):
        area = self.preview.contentsRect()
        if self.preview.original is None or area.isEmpty():
            return area
        size = self.preview.original.size().scaled(area.size(), Qt.AspectRatioMode.KeepAspectRatio)
        return QRect(area.x() + (area.width() - size.width()) // 2,
                     area.y() + (area.height() - size.height()) // 2, size.width(), size.height())

    def place_caption(self):
        # Keep the Thai caption above the original subtitle instead of covering it.
        image = self.image_rect()
        width = max(1, round(image.width() * 0.78))
        self.caption.setFixedWidth(width)
        height = self.caption.heightForWidth(width)
        if height <= 0:
            height = self.caption.sizeHint().height()
        self.caption.resize(QSize(width, height))
        x = image.x() + (image.width() - width) // 2
        gap = 8
        if self.current_crop is not None:
            top = image.y() + round(self.current_crop[1] * image.height())
            bottom = image.y() + round(self.current_crop[3] * image.height())
            y = top - gap - height if top - gap - height >= image.y() else min(bottom + gap, image.bottom() - height)
        else:
            y = image.bottom() - height - gap
        self.caption.move(x, max(image.y(), y))

    @Slot()
    def restart(self):
        self.index = -1
        self.outcomes = {}
        self.recent.clear()
        self.forget_last_result()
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
        self.current_original = None
        self.current_crop = None
        self.choose_region.setEnabled(False)
        self.caption.hide()
        self.caption.clear()
        frame = self.frames[self.index]
        try:
            if isinstance(frame, Path):
                # The built-in demo frames are always sent whole; saved game frames use the remembered region.
                original = read_screenshot(frame)
                display = render_screenshot(original)
                crop = crop_from_region(self.region, original.size) if self.region else None
                self.current_image = render_screenshot(original, crop) if crop else display
                self.current_original = original
                self.current_crop = self.region if crop else None
            else:
                display = self.current_image = frame
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
            self.preview.clear_image()
            self.status.setText(f'เปิดภาพ {self.index + 1} ไม่สำเร็จ · {error}')
            self.timer.start(self.reading_ms)
            return
        pixmap = QPixmap()
        pixmap.loadFromData(display)
        self.preview.set_image(pixmap)
        self.choose_region.setEnabled(self.current_original is not None)
        self.shown_at = time.monotonic()
        self.status.setText(f'ภาพ {self.index + 1}/{len(self.frames)} · กำลังแปลในเครื่อง…')
        if self.pace.currentIndex() == 1:
            self.timer.start(self.scene_ms)
        if self.last_result is not None and same_caption(caption_fingerprint(self.current_image), self.last_fingerprint):
            # Mark this frame as answered so an older worker finishing later does not translate it again.
            self.reused_generation = self.generation
            self.apply_result(self.last_result, reused=True)
            return
        if self.worker is None:
            self.translate_current()

    def translate_current(self):
        self.active_generation = self.generation
        image = self.current_image
        self.active_fingerprint = caption_fingerprint(image)
        model, profile, journal, recent = self.model, self.profile, self.journal, self.recent.snapshot()
        self.worker = BackgroundTask(lambda: LocalClient().translate_result(
            model, profile, image=image, journal=journal, recent=recent), self)
        self.worker.ready.connect(self.show_result)
        self.worker.failed.connect(self.show_error)
        self.worker.finished.connect(self.worker_finished)
        self.worker.start()

    @Slot(object)
    def show_result(self, result):
        if self.ended or self.active_generation != self.generation:
            return
        self.last_result = result
        self.last_fingerprint = self.active_fingerprint
        self.apply_result(result)

    def forget_last_result(self):
        self.last_result = None
        self.last_fingerprint = None

    def apply_result(self, result, reused=False):
        # A repeated subtitle reuses the Thai already shown and is not added to the context twice.
        if not reused and self.recent.add(result):
            self.recent_index = self.index
        self.outcomes[self.index] = ('blank' if result.status == 'no_text' else 'shown',
                                     time.monotonic() - self.shown_at)
        message = {'ok': 'แปลแล้ว', 'unclear': 'อ่านข้อความบางส่วนไม่ชัด',
                   'no_text': 'ไม่พบข้อความ'}.get(result.status, '')
        if reused:
            message = 'ซับเหมือนภาพก่อน ใช้คำแปลเดิม'
        if result.status != 'no_text':
            self.caption.setText(result.translation)
            self.caption.show()
            self.place_caption()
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
        elif (self.current_image is not None and self.active_generation != self.generation
              and self.reused_generation != self.generation):
            self.translate_current()

    def edit_region(self):
        if self.current_original is None:
            return
        self.timer.stop()
        preview = QPixmap()
        preview.loadFromData(render_screenshot(self.current_original))
        previous = crop_from_region(self.region, self.current_original.size) if self.region else None
        dialog = CropDialog(self, preview, self.current_original.size, previous,
                            'ลากกรอบรอบซับในภาพนี้ ภาพอื่นในชุดและหน้าแปลของเกมนี้จะใช้บริเวณเดียวกัน')
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        crop = dialog.crop
        dialog.deleteLater()
        if self.ended:
            return
        if accepted:
            region = None if crop is None else region_from_crop(crop, self.current_original.size)
            if self.journal is not None:
                try:
                    self.journal.set_subtitle_region(self.profile['id'], region)
                except (ValueError, sqlite3.Error) as error:
                    self.status.setText(f'จำบริเวณซับไม่สำเร็จ · {error}')
                    return
            self.region = region
        self.forget_last_result()
        if self.recent_index == self.index:
            # This frame is translated again, so its earlier result must not become its own context.
            self.recent.drop_last()
            self.recent_index = None
        self.index -= 1
        self.advance()

    @Slot()
    def stop(self):
        self.timer.stop()
        self.ended = True
        if self.worker is None:
            self.drained.emit()
