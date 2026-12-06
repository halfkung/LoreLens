from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget


IMAGE_PLACEHOLDER = 'เปิดไฟล์ภาพจากเครื่อง\nแล้วครอบเฉพาะส่วนที่มีซับได้ที่นี่'

# One palette for every page: dark slate surfaces, a mint accent for the main action, amber for warnings.
BACKGROUND = '#0f1518'
SIDEBAR = '#0a0f12'
SURFACE = '#162026'
SURFACE_RAISED = '#1c2830'
BORDER = '#26343b'
TEXT = '#e6ecec'
MUTED = '#93a4a8'
ACCENT = '#8fdcc2'
ACCENT_DARK = '#123329'
WARN = '#e6bd62'
DANGER = '#e58b7b'


class ScreenshotPreview(QLabel):
    def __init__(self):
        super().__init__(IMAGE_PLACEHOLDER)
        self.original = None
        self.setObjectName('preview')
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setMargin(12)
        self.setMinimumHeight(160)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)

    def set_image(self, pixmap):
        self.original = pixmap
        self.scale_image()

    def clear_image(self):
        self.original = None
        self.setText(IMAGE_PLACEHOLDER)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.scale_image()

    def scale_image(self):
        if self.original is not None and not self.contentsRect().isEmpty():
            self.setPixmap(self.original.scaled(self.contentsRect().size(), Qt.AspectRatioMode.KeepAspectRatio,
                                                 Qt.TransformationMode.SmoothTransformation))


def set_state(widget, state):
    """Colour a pill or step marker: 'ok', 'warn', 'off' or 'live'."""
    widget.setProperty('state', state)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def card(title=None, hint=None):
    """A rounded surface with an optional heading and one-line hint. Returns (frame, layout)."""
    frame = QFrame()
    frame.setObjectName('surface')
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 14, 18, 16)
    layout.setSpacing(10)
    if title:
        heading = QLabel(title)
        heading.setObjectName('heading')
        layout.addWidget(heading)
    if hint:
        text = QLabel(hint)
        text.setObjectName('hint')
        text.setWordWrap(True)
        layout.addWidget(text)
    return frame, layout


def page_header(title, subtitle, actions=()):
    """Page title, a short explanation and optional buttons on the right."""
    header = QWidget()
    row = QHBoxLayout(header)
    row.setContentsMargins(0, 0, 0, 4)
    row.setSpacing(10)
    text = QVBoxLayout()
    text.setSpacing(2)
    name = QLabel(title)
    name.setObjectName('pageTitle')
    text.addWidget(name)
    detail = QLabel(subtitle)
    detail.setObjectName('pageSubtitle')
    detail.setWordWrap(True)
    text.addWidget(detail)
    row.addLayout(text, 1)
    for action in actions:
        row.addWidget(action, 0, Qt.AlignmentFlag.AlignTop)
    return header


def step_marker(number):
    marker = QLabel(str(number))
    marker.setObjectName('step')
    marker.setAlignment(Qt.AlignmentFlag.AlignCenter)
    marker.setFixedSize(28, 28)
    set_state(marker, 'off')
    return marker


def keycap(text):
    label = QLabel(text)
    label.setObjectName('keycap')
    return label


def apply_theme(app):
    font = QFont('Leelawadee UI', 10)
    font.setFamilies(['Leelawadee UI', 'Segoe UI'])
    font.setPointSizeF(10.5)
    app.setFont(font)
    app.setStyleSheet(f'''
        QWidget {{ color: {TEXT}; }}
        QDialog, QWidget#workspace, QWidget#page, QScrollArea, QScrollArea > QWidget > QWidget,
        QStackedWidget {{ background: {BACKGROUND}; }}
        QFrame#sidebar {{ background: {SIDEBAR}; border-right: 1px solid {BORDER}; }}
        QLabel#brand {{ font-size: 24px; font-weight: 700; color: #f4f7f2; }}
        QLabel#tagline {{ color: {MUTED}; font-size: 12px; }}
        QLabel#sideLabel {{ color: {MUTED}; font-size: 12px; font-weight: 600; }}
        QPushButton#nav {{
            text-align: left; padding: 10px 14px; border: 0; border-radius: 9px; background: transparent;
            color: #c3cfd1; font-size: 15px;
        }}
        QPushButton#nav:hover {{ background: #16222a; color: {TEXT}; }}
        QPushButton#nav:checked {{ background: #17302a; color: #d8f6e8; font-weight: 700;
                                   border-left: 3px solid {ACCENT}; }}
        QPushButton#link {{ background: transparent; border: 0; color: {ACCENT}; padding: 2px 0; text-align: left; }}
        QPushButton#link:hover {{ color: #c9f3e2; text-decoration: underline; }}
        QFrame#surface {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 14px; }}
        QFrame#surface QLabel, QFrame#hero QLabel {{ background: transparent; }}
        QFrame#hero {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #17302a, stop:1 #142229);
                       border: 1px solid #2c4a42; border-radius: 16px; }}
        QFrame#hero[state="live"] {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #1d4236, stop:1 #15302a);
                                     border-color: {ACCENT}; }}
        QFrame#divider {{ background: {BORDER}; max-height: 1px; border: 0; }}
        QLabel#pageTitle {{ font-size: 24px; font-weight: 700; color: #f4f7f2; }}
        QLabel#pageSubtitle, QLabel#hint {{ color: {MUTED}; }}
        QLabel#heading {{ font-size: 16px; font-weight: 700; color: #f1f5f0; }}
        QLabel#bigState {{ font-size: 22px; font-weight: 700; color: #f4f7f2; }}
        QLabel#feedback {{ background: #13232a; border-left: 3px solid {ACCENT}; border-radius: 6px;
                           color: #d5e2e4; padding: 8px 12px; }}
        QLabel#preview {{ background: #0c1316; border: 1px dashed #3d5258; border-radius: 10px; color: {MUTED}; }}
        QLabel#pill {{ border-radius: 10px; padding: 3px 10px; font-size: 12px; font-weight: 600;
                       background: #1e2a30; color: {MUTED}; }}
        QLabel#pill[state="ok"] {{ background: #173a30; color: #a9ecd2; }}
        QLabel#pill[state="live"] {{ background: {ACCENT}; color: {ACCENT_DARK}; }}
        QLabel#pill[state="warn"] {{ background: #3a3020; color: {WARN}; }}
        QLabel#step {{ border-radius: 14px; font-weight: 700; background: #1e2a30; color: {MUTED};
                       border: 1px solid #34454c; }}
        QLabel#step[state="ok"] {{ background: {ACCENT}; color: {ACCENT_DARK}; border-color: {ACCENT}; }}
        QLabel#step[state="warn"] {{ background: #3a3020; color: {WARN}; border-color: #6b5a33; }}
        QLabel#stepTitle {{ font-weight: 700; font-size: 14px; }}
        QLabel#stepDetail {{ color: {MUTED}; }}
        QLabel#keycap {{ background: #0f171b; border: 1px solid #3b4c53; border-bottom-width: 3px;
                         border-radius: 6px; padding: 2px 8px; font-family: "Segoe UI"; font-weight: 600;
                         color: #e9f1ef; }}
        QLabel#captionSource {{ color: {MUTED}; font-size: 13px; }}
        QPlainTextEdit, QLineEdit, QComboBox, QTableWidget, QListWidget, QKeySequenceEdit {{
            background: #0f171b; color: #edf2f1; border: 1px solid #33444b; border-radius: 8px;
            padding: 6px 9px; selection-background-color: #2f6a5d; selection-color: #ffffff;
        }}
        QPlainTextEdit:focus, QLineEdit:focus, QComboBox:focus, QListWidget:focus {{ border-color: {ACCENT}; }}
        QPlainTextEdit#thaiOutput {{
            font-family: "Leelawadee UI", "Segoe UI"; font-size: 21px; padding: 12px 14px;
            background: #0c1417; color: #f3f8f4; border: 1px solid #2c4a42; border-left: 4px solid {ACCENT};
        }}
        QListWidget::item {{ padding: 6px 4px; border-radius: 6px; }}
        QListWidget::item:selected {{ background: #1f3a33; }}
        QComboBox {{ min-width: 108px; }}
        QComboBox::drop-down {{ border: 0; width: 22px; }}
        QComboBox QAbstractItemView {{ background: #1c2830; color: #edf2f1; border: 1px solid #33444b;
                                       selection-background-color: #2f6a5d; }}
        QCheckBox {{ spacing: 8px; background: transparent; }}
        QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid #4b5f66;
                                background: #0f171b; }}
        QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
        QAbstractItemView::indicator {{ width: 16px; height: 16px; border-radius: 4px; border: 1px solid #5a6f76;
                                        background: #0f171b; }}
        QAbstractItemView::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
        QPushButton {{
            background: #1f2d34; border: 1px solid #354851; border-radius: 8px; color: #edf2f1;
            padding: 8px 14px; min-height: 18px;
        }}
        QPushButton:hover, QPushButton:focus {{ background: #283b43; border-color: #7fc9b2; }}
        QPushButton:pressed {{ background: #182429; }}
        QPushButton:checked {{ background: #1d4236; border-color: {ACCENT}; color: #d8f6e8; font-weight: 700; }}
        QPushButton:disabled, QComboBox:disabled {{ color: #6f7f84; background: #172126; border-color: #243238; }}
        QPushButton#primary {{ background: {ACCENT}; border-color: {ACCENT}; color: {ACCENT_DARK}; font-weight: 700; }}
        QPushButton#primary:hover, QPushButton#primary:focus {{ background: #b3ecd7; border-color: #f5fff8; }}
        QPushButton#primary:disabled {{ background: #3c5249; border-color: #3c5249; color: #a9bcb3; }}
        QPushButton#big {{ background: {ACCENT}; border-color: {ACCENT}; color: {ACCENT_DARK}; font-weight: 700;
                           font-size: 17px; padding: 12px 28px; border-radius: 12px; }}
        QPushButton#big:hover, QPushButton#big:focus {{ background: #b3ecd7; }}
        QPushButton#big[state="live"] {{ background: #3a2a26; border-color: {DANGER}; color: #ffd9d1; }}
        QPushButton#big[state="live"]:hover {{ background: #4a332d; }}
        QPushButton#ghost {{ background: transparent; border-color: #33444b; }}
        QPushButton#ghost:hover {{ background: #1c2a31; }}
        QPushButton#danger {{ background: transparent; border-color: #5a3a34; color: {DANGER}; }}
        QPushButton#danger:hover {{ background: #2c1d1a; }}
        QPushButton#rehearsal {{ background: #193a31; color: #c7f0de; border-color: #3f7a68; }}
        QPushButton#rehearsal:hover, QPushButton#rehearsal:focus {{ background: #22493d; border-color: #b9edd8; }}
        QTabWidget::pane {{ border: 0; }}
        QHeaderView::section {{ background: #1c2830; color: #c9d6d6; border: 0; padding: 6px 8px; font-weight: 600; }}
        QTableWidget {{ gridline-color: #223037; alternate-background-color: #121c20; }}
        QTableCornerButton::section {{ background: #1c2830; border: 0; }}
        QSplitter::handle {{ background: {BACKGROUND}; }}
        QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
        QScrollBar::handle:vertical {{ background: #2c3c43; border-radius: 4px; min-height: 30px; }}
        QScrollBar::handle:vertical:hover {{ background: #3d525a; }}
        QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
        QScrollBar::handle:horizontal {{ background: #2c3c43; border-radius: 4px; min-width: 30px; }}
        QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
            background: none; border: 0; width: 0; height: 0; }}
        QToolTip {{ color: #edf4ef; background: #1f2f33; border: 1px solid #4f6f66; padding: 4px; }}
    ''')
