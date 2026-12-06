from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QLabel, QSizePolicy


IMAGE_PLACEHOLDER = 'เปิดไฟล์ภาพจากเครื่อง\nแล้วครอบเฉพาะส่วนที่มีซับได้ที่นี่'


class ScreenshotPreview(QLabel):
    def __init__(self):
        super().__init__(IMAGE_PLACEHOLDER)
        self.original = None
        self.setObjectName('preview')
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setMargin(12)
        self.setMinimumHeight(180)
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


def apply_theme(app):
    font = QFont('Leelawadee UI', 11)
    font.setFamilies(['Leelawadee UI', 'Segoe UI'])
    app.setFont(font)
    app.setStyleSheet('''
        QWidget { color: #e7ebeb; }
        QDialog, QWidget#workspace, QScrollArea, QScrollArea > QWidget > QWidget { background: #10171a; }
        QFrame#surface { background: #1a2328; border: 1px solid #39464b; border-radius: 13px; }
        QLabel#brand { font-size: 29px; font-weight: 700; color: #f3f5ec; }
        QLabel#heading { font-size: 19px; font-weight: 700; color: #f3f5ec; }
        QLabel#feedback { background: #1d2c30; border-left: 3px solid #82ccba; border-radius: 4px;
                           color: #d5e2e4; padding: 7px 10px; }
        QLabel#preview { background: #0e171b; border: 1px dashed #496167; border-radius: 7px; color: #b6c7ca; }
        QPlainTextEdit, QLineEdit, QComboBox, QTableWidget {
            background: #111b20; color: #edf2f1; border: 1px solid #46575d; border-radius: 6px;
            padding: 5px 8px; selection-background-color: #326b64; selection-color: #ffffff;
        }
        QPlainTextEdit:focus, QLineEdit:focus, QComboBox:focus { border-color: #a4dfce; }
        QPlainTextEdit#thaiOutput {
            font-family: "Leelawadee UI", "Segoe UI"; font-size: 20px; padding: 10px 12px;
            background: #e9eee7; color: #162a25; border: 2px solid #cbd6cb;
            placeholder-text-color: #53665e;
        }
        QPlainTextEdit#thaiOutput:focus { border-color: #579382; }
        QComboBox { min-width: 108px; }
        QComboBox QAbstractItemView { background: #253137; color: #edf2f1; }
        QPushButton {
            background: #26343b; border: 1px solid #4b5c62; border-radius: 6px; color: #edf2f1;
            padding: 7px 11px; min-height: 17px;
        }
        QPushButton:hover, QPushButton:focus { background: #34494e; border-color: #a4dfce; }
        QPushButton:pressed { background: #1b2b30; }
        QPushButton:disabled, QComboBox:disabled { color: #99a3a6; background: #202a2e; border-color: #344247; }
        QPushButton#rehearsal { background: #27473f; color: #c7f0de; border-color: #639a89; }
        QPushButton#rehearsal:hover, QPushButton#rehearsal:focus { background: #32584c; border-color: #b9edd8; }
        QPushButton#primary { background: #a5e2c9; border-color: #a5e2c9; color: #102b22; font-weight: 700; }
        QPushButton#primary:hover, QPushButton#primary:focus { background: #c2efd9; border-color: #f5fff8; }
        QPushButton#primary:disabled { background: #4f655c; border-color: #4f655c; color: #d6e2db; }
        QTabWidget::pane { border: 0; }
        QTabBar::tab { padding: 8px 16px; color: #b9c8ca; border-bottom: 2px solid transparent; }
        QTabBar::tab:selected { color: #c8f2dc; font-weight: 700; border-bottom-color: #a5e2c9; }
        QTabBar::tab:hover { background: #253438; }
        QHeaderView::section { background: #27363b; color: #d6e2e2; border: 0; padding: 5px 8px; }
        QTableCornerButton::section { background: #27363b; border: 0; }
        QSplitter::handle { background: #10171a; }
        QToolTip { color: #edf4ef; background: #29393c; border: 1px solid #69847d; }
    ''')
