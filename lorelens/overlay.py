"""The Thai caption window that floats above the game.

It is a separate top-level window: it does not draw inside the game, never takes focus, and lets clicks pass
through to the game unless the user is moving it.
"""
import ctypes
import sys

from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

WDA_EXCLUDEFROMCAPTURE = 0x11
FONT_SIZES = {'small': 18, 'medium': 24, 'large': 32}
SAMPLE = 'ลากซับไทยไปวางตรงที่ต้องการ แล้วกด "จัดตำแหน่งเสร็จ"'


def exclude_from_capture(widget):
    """Keep the caption out of screen captures, including LoreLens's own, so it is never read back as a subtitle.

    Windows 10 2004 or later. The caption then also does not appear in recordings or streams.
    """
    if sys.platform != 'win32':
        return False
    try:
        return bool(ctypes.windll.user32.SetWindowDisplayAffinity(int(widget.winId()), WDA_EXCLUDEFROMCAPTURE))
    except (AttributeError, OSError):
        return False


def caption_geometry(screen, area, size, position=None, gap=8):
    """Where the caption goes, in global logical coordinates.

    Default: centred over the subtitle area, above it when there is room, otherwise below. `position` is a
    user-chosen (centre x, top y) as fractions of the screen. The result always stays on the screen.
    """
    width, height = size.width(), size.height()
    if position is not None:
        x = screen.x() + round(position[0] * screen.width()) - width // 2
        y = screen.y() + round(position[1] * screen.height())
    else:
        x = area.center().x() - width // 2
        y = area.top() - gap - height
        if y < screen.top():
            y = area.bottom() + 1 + gap
    x = max(screen.left(), min(x, screen.right() + 1 - width))
    y = max(screen.top(), min(y, screen.bottom() + 1 - height))
    return QRect(x, y, width, height)


def position_fraction(screen, rect):
    return ((rect.center().x() - screen.x()) / screen.width(), (rect.top() - screen.y()) / screen.height())


class CaptionOverlay(QWidget):
    moved = Signal(float, float)

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus
                         | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle('LoreLens ซับไทย')
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.label)
        self.screen_rect = QRect()
        self.area = QRect()
        self.position = None
        self.size_name = 'medium'
        self.adjusting = False
        self.user_hidden = False
        self.drag_offset = None
        self.excluded = False
        self.text = ''
        self.dimmed = False
        # Armed while live mode reads the game: the window then stays up, empty and see-through, between lines.
        # Showing and hiding a top-most window over a full-screen game on every line can make Windows switch the
        # game in and out of its direct presentation path, which may show as a hitch; staying up avoids that.
        self.armed = False
        # A dimmed caption belongs to the previous line. It stays so the player can finish reading, but not for
        # long if the new line's translation does not come.
        self.dim_timer = QTimer(self)
        self.dim_timer.setSingleShot(True)
        self.dim_timer.timeout.connect(self.clear_caption)
        self.apply_style()

    def apply_style(self):
        border = '#e0b85a' if self.adjusting else '#4a5568' if self.dimmed else '#748ba8'
        background, color = ('rgba(16, 22, 34, 150)', '#8f9bb0') if self.dimmed else ('rgba(16, 22, 34, 215)', 'white')
        self.label.setStyleSheet(
            f'background: {background}; color: {color}; font: 600 {FONT_SIZES[self.size_name]}px "Segoe UI";'
            f'padding: 8px 18px; border: 1px solid {border}; border-radius: 8px;')

    def set_target(self, screen_rect, area, position=None, size_name='medium'):
        self.screen_rect = QRect(screen_rect)
        self.area = QRect(area)
        self.position = position
        self.size_name = size_name if size_name in FONT_SIZES else 'medium'
        self.apply_style()
        if self.isVisible():
            self.place()

    def caption_width(self):
        # Fit short lines; wrap long ones within the subtitle area's width.
        widest = max(420, min(self.area.width(), round(self.screen_rect.width() * 0.9)))
        margins = 2 * 18 + 2 * 2
        self.label.ensurePolished()
        natural = max(self.label.fontMetrics().horizontalAdvance(line) for line in (self.label.text() or ' ').split('\n'))
        return max(160, min(widest, natural + margins + 8))

    def place(self):
        width = self.caption_width()
        self.label.setFixedWidth(width)
        height = max(self.label.heightForWidth(width), self.label.sizeHint().height())
        self.setGeometry(caption_geometry(self.screen_rect, self.area, QSize(width, height), self.position))

    def show_caption(self, text):
        self.text = text
        self.set_dimmed(False)
        if self.adjusting:
            return
        self.label.setText(text)
        if not self.user_hidden:
            self.reveal()

    def reveal(self):
        self.label.show()
        self.place()
        self.show()
        if not self.excluded:
            self.excluded = exclude_from_capture(self)

    def set_armed(self, armed):
        self.armed = armed
        if self.adjusting or self.text and not self.user_hidden:
            return
        self.rest()

    def rest(self):
        """No caption: keep an empty, see-through window while armed, otherwise hide it."""
        if self.armed and not self.user_hidden:
            self.label.hide()
            if not self.isVisible():
                self.place()
                self.show()
                if not self.excluded:
                    self.excluded = exclude_from_capture(self)
        else:
            self.hide()

    def dim_caption(self, keep_ms=6000):
        """A new line is being translated: keep the previous caption, dimmed, so it can still be read."""
        if not self.text:
            return
        self.set_dimmed(True)
        self.dim_timer.start(keep_ms)

    def set_dimmed(self, dimmed):
        if not dimmed:
            self.dim_timer.stop()
        if dimmed != self.dimmed:
            self.dimmed = dimmed
            self.apply_style()

    def clear_caption(self):
        self.set_dimmed(False)
        self.text = ''
        if not self.adjusting:
            self.rest()

    def toggle_hidden(self):
        self.user_hidden = not self.user_hidden
        if self.user_hidden:
            self.hide()
        elif self.text:
            self.reveal()
        else:
            self.rest()
        return self.user_hidden

    def set_adjusting(self, enabled):
        self.adjusting = enabled
        self.setWindowFlag(Qt.WindowType.WindowTransparentForInput, not enabled)
        self.excluded = False
        self.apply_style()
        if enabled:
            self.label.setText(self.text or SAMPLE)
            self.reveal()
        else:
            self.label.setText(self.text)
            if self.text and not self.user_hidden:
                self.reveal()
            else:
                self.rest()

    def mousePressEvent(self, event):
        if self.adjusting and event.button() == Qt.MouseButton.LeftButton:
            self.drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self.adjusting and self.drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self.drag_offset)

    def mouseReleaseEvent(self, event):
        if self.adjusting and self.drag_offset is not None:
            self.drag_offset = None
            rect = caption_geometry(self.screen_rect, self.area, self.size(),
                                    position_fraction(self.screen_rect, self.geometry()))
            self.setGeometry(rect)
            self.position = position_fraction(self.screen_rect, rect)
            self.moved.emit(*self.position)

    def reset_position(self):
        self.position = None
        if self.isVisible():
            self.place()
