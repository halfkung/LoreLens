"""Pick the subtitle area on screen, Snipping Tool style.

The selector is transparent to let the user see the live desktop. It never reads screen pixels.
"""
from PySide6.QtCore import QEventLoop, QRect, Qt
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

MIN_SIZE = (24, 12)
HINT = 'ลากกรอบรอบซับในเกม ให้กว้างพอสำหรับบรรทัดที่ยาวที่สุด · Esc ยกเลิก'


def region_from_selection(rect, size):
    """Selection in the screen's logical pixels -> (left, top, right, bottom) fractions of the screen."""
    width, height = size
    left = max(0.0, rect.left() / width)
    top = max(0.0, rect.top() / height)
    right = min(1.0, (rect.right() + 1) / width)
    bottom = min(1.0, (rect.bottom() + 1) / height)
    return (left, top, right, bottom)


class _PickerWindow(QWidget):
    def __init__(self, screen, finish):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.screen_ref = screen
        self.finish = finish
        self.origin = None
        self.selection = QRect()
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setScreen(screen)
        self.setGeometry(screen.geometry())

    def paintEvent(self, event):
        painter = QPainter(self)
        # Nonzero alpha gives the transparent selection window a mouse hit area on Windows.
        painter.fillRect(self.rect(), QColor(0, 0, 0, 1))
        shade = QColor(0, 0, 0, 100)
        if self.selection.isNull():
            painter.fillRect(self.rect(), shade)
        else:
            outside = self.rect()
            selected = self.selection
            painter.fillRect(QRect(outside.left(), outside.top(), outside.width(), selected.top()), shade)
            painter.fillRect(QRect(outside.left(), selected.bottom() + 1, outside.width(),
                                   outside.bottom() - selected.bottom()), shade)
            painter.fillRect(QRect(outside.left(), selected.top(), selected.left(), selected.height()), shade)
            painter.fillRect(QRect(selected.right() + 1, selected.top(), outside.right() - selected.right(),
                                   selected.height()), shade)
            painter.setPen(QPen(QColor('#e0b85a'), 2))
            painter.drawRect(selected.adjusted(0, 0, -1, -1))
        painter.setPen(QColor('white'))
        font = painter.font()
        font.setPointSize(13)
        painter.setFont(font)
        band = QRect(0, 24, self.width(), 40)
        painter.fillRect(band.adjusted(self.width() // 4, 0, -self.width() // 4, 0), QColor(16, 22, 34, 220))
        painter.drawText(band, Qt.AlignmentFlag.AlignCenter, HINT)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.origin = event.position().toPoint()
            self.selection = QRect(self.origin, self.origin)
            self.update()
        elif event.button() == Qt.MouseButton.RightButton:
            self.finish(None, None)

    def mouseMoveEvent(self, event):
        if self.origin is not None:
            self.selection = QRect(self.origin, event.position().toPoint()).normalized().intersected(self.rect())
            self.update()

    def mouseReleaseEvent(self, event):
        if self.origin is None or event.button() != Qt.MouseButton.LeftButton:
            return
        self.origin = None
        if self.selection.width() >= MIN_SIZE[0] and self.selection.height() >= MIN_SIZE[1]:
            self.finish(self.screen_ref, QRect(self.selection))
        else:
            self.selection = QRect()
            self.update()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.finish(None, None)

    def closeEvent(self, event):
        self.finish(None, None)
        super().closeEvent(event)


def pick_screen_region():
    """Returns (screen name, fractions of that screen) or None if the user cancelled."""
    loop = QEventLoop()
    chosen = {}
    windows = []

    def finish(screen, rect):
        if not chosen:
            chosen['value'] = (screen, rect)
        loop.quit()

    for screen in QGuiApplication.screens():
        window = _PickerWindow(screen, finish)
        windows.append(window)
    for window in windows:
        window.showFullScreen()
    cursor_screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
    for window in windows:
        if window.screen_ref is cursor_screen:
            window.activateWindow()
            window.setFocus()
    if not chosen:
        loop.exec()
    for window in windows:
        window.close()
        window.deleteLater()
    screen, rect = chosen.get('value', (None, None))
    if screen is None:
        return None
    geometry = screen.geometry()
    return screen.name(), region_from_selection(rect, (geometry.width(), geometry.height()))
