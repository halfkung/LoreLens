"""A small, faint toolbar that floats over the game while it is in front.

It never takes focus from the game (WS_EX_NOACTIVATE through Qt's WindowDoesNotAcceptFocus), stays out of screen
captures, can be dragged anywhere and closed. It only asks LoreLens to act; it does not touch the game.
"""
from PySide6.QtCore import QPoint, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from .overlay import exclude_from_capture

IDLE_OPACITY = 0.55
HOVER_OPACITY = 0.97
STYLE = '''
QFrame#quickBar { background: rgba(14, 22, 26, 225); border: 1px solid rgba(143, 224, 191, 90); border-radius: 12px; }
QLabel#quickGrip { color: #7f969c; font-size: 15px; padding: 0 2px; }
QLabel#quickTitle { color: #8fe0bf; font-weight: 700; font-size: 12px; }
QPushButton { background: #1f2d34; border: 1px solid #354851; border-radius: 7px; color: #edf2f1;
              padding: 4px 10px; font-size: 12px; min-height: 18px; }
QPushButton:hover { background: #29404a; }
QPushButton:checked { background: #8fe0bf; color: #0d1f1a; border-color: #8fe0bf; }
QPushButton#quickClose { background: transparent; border: 0; color: #7f969c; padding: 2px 6px; font-size: 14px; }
QPushButton#quickClose:hover { color: #f0a08f; }
'''


def bar_position(screen, size, fraction=None, margin=16):
    """Top-left corner of the bar: a saved (x, y) fraction of the screen, or top centre. Always on the screen."""
    if fraction is None:
        x = screen.x() + (screen.width() - size.width()) // 2
        y = screen.y() + margin
    else:
        x = screen.x() + round(fraction[0] * screen.width())
        y = screen.y() + round(fraction[1] * screen.height())
    x = max(screen.left(), min(x, screen.right() + 1 - size.width()))
    y = max(screen.top(), min(y, screen.bottom() + 1 - size.height()))
    return QPoint(x, y)


class QuickBar(QWidget):
    pick = Signal()
    translate = Signal()
    auto_toggled = Signal(bool)
    pause_toggled = Signal(bool)
    stop_requested = Signal()
    region_requested = Signal()
    dismissed = Signal()
    moved = Signal(str, float, float)  # screen name, position as fractions of that screen

    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle('LoreLens แถบลัด')
        self.setStyleSheet(STYLE)
        frame = QFrame(self)
        frame.setObjectName('quickBar')
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(frame)
        row = QHBoxLayout(frame)
        row.setContentsMargins(8, 5, 6, 5)
        row.setSpacing(6)
        grip = QLabel('⠿')
        grip.setObjectName('quickGrip')
        grip.setToolTip('ลากเพื่อย้ายแถบ')
        grip.setCursor(Qt.CursorShape.SizeAllCursor)
        row.addWidget(grip)
        self.title = QLabel('LoreLens')
        self.title.setObjectName('quickTitle')
        row.addWidget(self.title)
        self.notice_timer = QTimer(self)
        self.notice_timer.setSingleShot(True)
        self.mode = 'แปลสดปิดอยู่'
        self.notice_timer.timeout.connect(lambda: self.show_title(self.mode))
        self.pick_button = QPushButton('ลากแปล')
        self.pick_button.setToolTip('ลากกรอบรอบซับหรือข้อความบนจอ แล้วแปลทันที แอปจำบริเวณนี้ไว้ใช้ต่อ')
        self.pick_button.clicked.connect(self.pick)
        self.translate_button = QPushButton('แปลซับ')
        self.translate_button.setToolTip('แปลบริเวณซับที่จำไว้หนึ่งครั้ง')
        self.translate_button.clicked.connect(self.translate)
        self.auto_button = QPushButton('อัตโนมัติ')
        self.auto_button.setCheckable(True)
        self.auto_button.setToolTip('แปลทุกครั้งที่ซับเปลี่ยน')
        self.auto_button.toggled.connect(self.auto_toggled)
        self.pause_button = QPushButton('พัก')
        self.pause_button.setCheckable(True)
        self.pause_button.toggled.connect(self.pause_toggled)
        self.stop_button = QPushButton('หยุด')
        self.stop_button.clicked.connect(self.stop_requested)
        self.region_button = QPushButton('กลางจอ')
        self.region_button.clicked.connect(self.region_requested)
        close = QPushButton('×')
        close.setObjectName('quickClose')
        close.setToolTip('ปิดแถบลัด จะขึ้นอีกครั้งเมื่อเปิดเกมรอบหน้า หรือกดแสดงในหน้าแปลสด')
        close.clicked.connect(self.dismiss)
        for button in (self.pick_button, self.region_button, self.translate_button, self.auto_button,
                       self.pause_button, self.stop_button, close):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(button)
        self.drag_offset = None
        self.screen_rect = QRect()
        self.setWindowOpacity(IDLE_OPACITY)
        self.adjustSize()

    def show_on(self, screen_rect, fraction=None):
        self.screen_rect = QRect(screen_rect)
        self.adjustSize()
        self.move(bar_position(self.screen_rect, self.size(), fraction))
        if not self.isVisible():
            self.setWindowOpacity(IDLE_OPACITY)
            self.show()
            exclude_from_capture(self)

    def dismiss(self):
        self.hide()
        self.dismissed.emit()

    def set_auto(self, enabled):
        self.auto_button.blockSignals(True)
        self.auto_button.setChecked(enabled)
        self.auto_button.blockSignals(False)

    def show_title(self, text):
        self.title.setText(text)
        self.adjustSize()

    def set_mode(self, running, paused, auto):
        self.mode = 'พักอยู่' if paused else 'แปลอัตโนมัติ' if auto else 'พร้อมแปล' if running else 'แปลสดปิดอยู่'
        self.pause_button.blockSignals(True)
        self.pause_button.setChecked(paused)
        self.pause_button.setText('แปลต่อ' if paused else 'พัก')
        self.pause_button.blockSignals(False)
        self.pause_button.setVisible(running)
        self.stop_button.setVisible(running)
        self.translate_button.setEnabled(not paused)
        self.auto_button.setEnabled(not paused)
        if not self.notice_timer.isActive():
            self.show_title(self.mode)

    def notice(self, text, milliseconds=5000):
        """Show a short message where the title is, e.g. why live mode could not start."""
        text = ' '.join(text.split())
        self.show_title(text if len(text) <= 70 else text[:69] + '…')
        self.notice_timer.start(milliseconds)

    def set_busy(self, busy):
        self.translate_button.setText('กำลังแปล…' if busy else 'แปลซับ')
        self.adjustSize()

    def enterEvent(self, event):
        self.setWindowOpacity(HOVER_OPACITY)
        super().enterEvent(event)

    def leaveEvent(self, event):
        if self.drag_offset is None:
            self.setWindowOpacity(IDLE_OPACITY)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self.drag_offset is not None:
            self.move(event.globalPosition().toPoint() - self.drag_offset)

    def mouseReleaseEvent(self, event):
        if self.drag_offset is None:
            return
        self.drag_offset = None
        # The screen under the bar's centre, so a bar dragged to another monitor is shown there next time.
        target = QGuiApplication.screenAt(self.frameGeometry().center()) or self.screen()
        screen = target.geometry() if target is not None else self.screen_rect
        self.screen_rect = QRect(screen)
        fraction = ((self.x() - screen.x()) / screen.width(), (self.y() - screen.y()) / screen.height())
        fraction = tuple(min(1.0, max(0.0, part)) for part in fraction)
        self.move(bar_position(screen, self.size(), fraction))
        self.moved.emit(target.name() if target is not None else '', *fraction)
