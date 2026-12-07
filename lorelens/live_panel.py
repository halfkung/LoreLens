"""The แปลสด page: translate the game's subtitles while playing."""
import html
import sqlite3
from datetime import date
from urllib.parse import urlsplit

from PySide6.QtCore import QSize, QTimer, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
    QKeySequenceEdit, QLabel, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from .appearance import card, keycap, page_header, set_state, step_marker
from .core import LocalClient
from .game_watch import foreground_exe, restore_foreground, visible_windows
from .hotkeys import DEFAULT_HOTKEYS, HOTKEY_NAMES, GlobalHotkeys, native_hotkey
from .live import (DiagnosticsLog, LiveSession, global_area, grab_area, screen_area, screen_named,
                   screen_of_window)
from .storage import valid_region
from .overlay import FONT_SIZES, CaptionOverlay
from .quick_bar import QuickBar
from .screen_picker import pick_screen_region

NOTICE_VERSION = 2
SIZE_LABELS = {'small': 'เล็ก', 'medium': 'กลาง', 'large': 'ใหญ่'}
# Most games put cutscene subtitles in a band above the bottom edge, centred. Used until the user picks an area,
# unless the game's profile gives its own `live_region`, so live mode can start without dragging a frame first.
DEFAULT_REGION = (0.12, 0.78, 0.88, 0.95)
CENTER_REGION = (0.12, 0.35, 0.88, 0.66)
# With the GPU to itself, gemma4:e2b translated a line in 0.8 s (median, real capture). Two lines in a row above
# the round 3 target usually mean the game is taking the GPU.
SLOW_SECONDS = 3.0
SLOW_HINT = 'แปลช้ากว่าปกติ การ์ดจออาจถูกเกมใช้เต็ม ลองลดกราฟิกหรือจำกัด FPS ของเกม'


def policy_links(profile):
    policy = profile.get('live_policy') if isinstance(profile, dict) else None
    links = policy.get('links', []) if isinstance(policy, dict) else []
    safe = []
    for link in links:
        if not isinstance(link, dict) or not isinstance(link.get('url'), str):
            continue
        parts = urlsplit(link['url'])
        if parts.scheme in ('http', 'https') and parts.hostname:
            safe.append((str(link.get('title') or link['url']), link['url']))
    return safe


def notice_html(name, profile):
    policy = profile.get('live_policy') if isinstance(profile.get('live_policy'), dict) else {}
    parts = [
        f'<p><b>ก่อนเปิดแปลสดสำหรับ {html.escape(name)}</b></p>',
        '<p><b>LoreLens จะทำ</b><br>'
        '• อ่านเฉพาะพิกเซลในบริเวณซับที่คุณเลือก ด้วยการจับภาพหน้าจอแบบเดียวกับการแชร์จอ<br>'
        '• แสดงซับไทยในหน้าต่างแยกที่ลอยเหนือเกม และรับปุ่มลัดที่ลงทะเบียนกับ Windows<br>'
        '• แปลด้วยโมเดลในเครื่อง ภาพที่จับอยู่ในหน่วยความจำเท่านั้น ไม่บันทึกลงดิสก์</p>',
        '<p><b>LoreLens ไม่ทำ</b><br>'
        '• ไม่แก้ไขเกม ไม่ฉีดโค้ด ไม่อ่านหน่วยความจำหรือข้อมูลเครือข่ายของเกม<br>'
        '• ไม่กดปุ่มหรือเล่นแทน และไม่เลี่ยงระบบป้องกันโปรแกรมโกง</p>',
        '<p><b>ความเสี่ยง</b><br>ผู้ให้บริการเกมอาจห้ามหรือลงโทษบัญชีที่ใช้โปรแกรมภายนอก แม้โปรแกรมจะไม่แตะตัวเกม '
        'LoreLens ตรวจแทนคุณไม่ได้ว่าเกมนี้อนุญาตหรือไม่ อ่านนโยบายของเกมก่อน และถามฝ่ายบริการลูกค้าของเกมหากไม่แน่ใจ</p>',
    ]
    if isinstance(policy.get('note'), str):
        checked = html.escape(str(policy.get('checked', '')))
        parts.append(f'<p>{html.escape(policy["note"])}' + (f' (ตรวจเมื่อ {checked})' if checked else '') + '</p>')
    links = policy_links(profile)
    if links:
        parts.append('<p>' + '<br>'.join(f'<a href="{html.escape(url, quote=True)}">{html.escape(title)}</a>'
                                         for title, url in links) + '</p>')
    else:
        parts.append('<p>ยังไม่มีลิงก์นโยบายของเกมนี้ในโปรไฟล์ ตรวจข้อตกลงการใช้งานของเกมเอง</p>')
    return ''.join(parts)


class LiveConsentDialog(QDialog):
    def __init__(self, parent, name, profile):
        super().__init__(parent)
        self.setWindowTitle(f'ยืนยันก่อนเปิดแปลสด · {name}')
        self.resize(640, 500)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        self.notice = QLabel(notice_html(name, profile))
        self.notice.setWordWrap(True)
        self.notice.setTextFormat(Qt.TextFormat.RichText)
        self.notice.setOpenExternalLinks(True)
        layout.addWidget(self.notice, 1)
        self.accept_risk = QCheckBox('ฉันอ่านนโยบายของเกมแล้ว และยอมรับความเสี่ยงต่อบัญชีเกมของฉันเอง')
        layout.addWidget(self.accept_risk)
        self.buttons = QDialogButtonBox()
        self.confirm = self.buttons.addButton('เปิดแปลสด', QDialogButtonBox.ButtonRole.AcceptRole)
        self.confirm.setObjectName('primary')
        self.buttons.addButton('ยกเลิก', QDialogButtonBox.ButtonRole.RejectRole)
        self.confirm.setEnabled(False)
        self.accept_risk.toggled.connect(self.confirm.setEnabled)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)


class HotkeyDialog(QDialog):
    def __init__(self, parent, bindings):
        super().__init__(parent)
        self.setWindowTitle('ตั้งปุ่มลัด')
        self.resize(460, 300)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        hint = QLabel('คลิกช่องแล้วกดปุ่มที่ต้องการ ต้องมี Ctrl หรือ Alt ร่วมกับตัวอักษร ตัวเลข หรือ F1-F12 '
                      'เลือกปุ่มที่เกมไม่ได้ใช้')
        hint.setObjectName('hint')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        form = QFormLayout()
        self.edits = {}
        for name in DEFAULT_HOTKEYS:
            edit = QKeySequenceEdit(bindings.get(name, DEFAULT_HOTKEYS[name]))
            edit.setMaximumSequenceLength(1)
            self.edits[name] = edit
            form.addRow(HOTKEY_NAMES[name], edit)
        layout.addLayout(form)
        self.error = QLabel()
        self.error.setStyleSheet('color: #e6bd62;')
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        buttons = QDialogButtonBox()
        save = buttons.addButton('บันทึก', QDialogButtonBox.ButtonRole.AcceptRole)
        save.setObjectName('primary')
        defaults = buttons.addButton('ค่าเริ่มต้น', QDialogButtonBox.ButtonRole.ResetRole)
        buttons.addButton('ยกเลิก', QDialogButtonBox.ButtonRole.RejectRole)
        defaults.clicked.connect(self.restore_defaults)
        buttons.accepted.connect(self.check)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def bindings(self):
        return {name: edit.keySequence().toString() for name, edit in self.edits.items()}

    def restore_defaults(self):
        for name, edit in self.edits.items():
            edit.setKeySequence(DEFAULT_HOTKEYS[name])

    def check(self):
        bindings = self.bindings()
        for name, text in bindings.items():
            try:
                native_hotkey(text)
            except ValueError as error:
                self.error.setText(f'{HOTKEY_NAMES[name]}: {error}')
                return
        if len(set(bindings.values())) != len(bindings):
            self.error.setText('ปุ่มลัดแต่ละอย่างต้องไม่ซ้ำกัน')
            return
        self.accept()


class GameWindowDialog(QDialog):
    """Pick the game's window once, so LoreLens knows the game's program file name."""

    def __init__(self, parent, list_windows, current=None):
        super().__init__(parent)
        self.setWindowTitle('เลือกหน้าต่างเกม')
        self.resize(520, 380)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        hint = QLabel('เปิดเกมไว้ก่อน แล้วเลือกหน้าต่างเกมจากรายการ LoreLens จำแค่ชื่อไฟล์โปรแกรมของเกม '
                      'เพื่อแสดงแถบลัดเมื่อเกมอยู่หน้าจอ ไม่แตะตัวเกม')
        hint.setObjectName('hint')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.list = QListWidget()
        self.list_windows = list_windows
        self.list.itemDoubleClicked.connect(lambda _: self.accept_selection())
        layout.addWidget(self.list, 1)
        buttons = QDialogButtonBox()
        self.use = buttons.addButton('ใช้หน้าต่างนี้', QDialogButtonBox.ButtonRole.AcceptRole)
        self.use.setObjectName('primary')
        refresh = buttons.addButton('รีเฟรช', QDialogButtonBox.ButtonRole.ActionRole)
        refresh.clicked.connect(lambda: self.reload(self.chosen()))
        self.forget = buttons.addButton('เลิกจำเกมนี้', QDialogButtonBox.ButtonRole.DestructiveRole)
        self.forget.setVisible(current is not None)
        buttons.addButton('ยกเลิก', QDialogButtonBox.ButtonRole.RejectRole)
        self.forget_chosen = False
        self.forget.clicked.connect(self.forget_game)
        buttons.accepted.connect(self.accept_selection)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.list.currentItemChanged.connect(lambda *_: self.use.setEnabled(self.chosen() is not None))
        self.reload(current)

    def reload(self, current):
        self.list.clear()
        windows = self.list_windows()
        for title, exe in windows:
            item = QListWidgetItem(f'{title}  ·  {exe}')
            item.setData(Qt.ItemDataRole.UserRole, exe)
            self.list.addItem(item)
            if exe == current:
                self.list.setCurrentItem(item)
        if not windows:
            item = QListWidgetItem('เปิดเกมแล้วกดรีเฟรช')
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(item)
        self.use.setEnabled(self.chosen() is not None)

    def accept_selection(self):
        if self.chosen() is not None:
            self.accept()

    def forget_game(self):
        self.forget_chosen = True
        self.accept()

    def chosen(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item is not None else None


class CaptionBox(QPlainTextEdit):
    """The latest Thai line. Asks for little height so the live page fits a 780 px window, then grows."""

    def sizeHint(self):
        return QSize(320, 80)


def step_row(number, title, *, actions_below=False):
    """A numbered setup step: marker, title, detail text and a place for buttons."""
    row = QHBoxLayout()
    row.setSpacing(12)
    marker = step_marker(number)
    row.addWidget(marker, 0, Qt.AlignmentFlag.AlignTop)
    text = QVBoxLayout()
    text.setSpacing(1)
    name = QLabel(title)
    name.setObjectName('stepTitle')
    name.setWordWrap(True)
    text.addWidget(name)
    detail = QLabel()
    detail.setObjectName('stepDetail')
    detail.setWordWrap(True)
    text.addWidget(detail)
    row.addLayout(text, 1)
    actions = QHBoxLayout()
    actions.setSpacing(6)
    if actions_below:
        column = QVBoxLayout()
        column.setSpacing(5)
        column.addLayout(row)
        column.addLayout(actions)
        row = column
    else:
        row.addLayout(actions)
    return row, marker, detail, actions


class LivePanel(QWidget):
    state = Signal(str, str)
    executables_changed = Signal()
    settings_requested = Signal()
    rehearsal_requested = Signal()
    window_dialog = GameWindowDialog
    consent_dialog = LiveConsentDialog

    def __init__(self, journal, model_source, profile_source, parent=None, *, model_status=None):
        super().__init__(parent)
        self.setObjectName('page')
        self.journal = journal
        self.model_source = model_source
        self.model_status = model_status or (lambda: ('ไม่พบโมเดล Gemma', False))
        self.profile_source = profile_source
        self.game = None
        self.game_name = ''
        self.profile = {}
        self.region = None
        self.overlay_settings = {'position': None, 'size': 'medium'}
        self.bindings = dict(DEFAULT_HOTKEYS)
        if journal is not None:
            try:
                saved = journal.hotkeys()
            except sqlite3.Error:
                saved = {}
            self.bindings.update({name: key for name, key in saved.items() if name in DEFAULT_HOTKEYS})
        self.user_paused = False
        self.picking = False
        self.exe_cache = None  # (game id, program) read from the journal
        self.translations = {}  # lines already translated in this game, reused when read again
        self.slow_results = 0
        self.session = LiveSession(self.grab, self.make_job, self.warm_job, self,
                                   can_capture=self.capture_allowed)
        self.overlay = CaptionOverlay()
        self.overlay.moved.connect(self.save_overlay_position)
        self.hotkeys = GlobalHotkeys(self)
        self.hotkeys.triggered.connect(self.on_hotkey)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 18)
        layout.setSpacing(14)
        layout.addWidget(page_header('แปลสด', 'แปลซับขณะเล่นเกม ซับไทยลอยเหนือซับเดิมโดยไม่ต้องสลับหน้าต่าง'))

        # Hero: the state and the one main action.
        self.hero = QFrame()
        self.hero.setObjectName('hero')
        hero = QVBoxLayout(self.hero)
        hero.setContentsMargins(22, 18, 22, 18)
        hero.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(16)
        text = QVBoxLayout()
        text.setSpacing(4)
        self.pill = QLabel('ปิดอยู่')
        self.pill.setObjectName('pill')
        text.addWidget(self.pill, 0, Qt.AlignmentFlag.AlignLeft)
        self.big_state = QLabel()
        self.big_state.setObjectName('bigState')
        self.big_state.setWordWrap(True)
        text.addWidget(self.big_state)
        self.next_hint = QLabel()
        self.next_hint.setObjectName('hint')
        self.next_hint.setWordWrap(True)
        text.addWidget(self.next_hint)
        top.addLayout(text, 1)
        self.start_button = QPushButton('เริ่มแปลสด')
        self.start_button.setObjectName('big')
        self.start_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.start_button.clicked.connect(self.toggle_running)
        top.addWidget(self.start_button, 0, Qt.AlignmentFlag.AlignVCenter)
        hero.addLayout(top)
        self.play_controls = QWidget()
        controls = QHBoxLayout(self.play_controls)
        controls.setContentsMargins(0, 0, 0, 0)
        controls.setSpacing(8)
        self.now = QPushButton('แปลซับตอนนี้')
        self.now.setToolTip('จับบริเวณซับแล้วแปลหนึ่งครั้ง')
        self.now.clicked.connect(self.session.translate_now)
        controls.addWidget(self.now)
        self.auto = QPushButton('แปลอัตโนมัติ')
        self.auto.setCheckable(True)
        self.auto.setToolTip('แปลทุกครั้งที่ซับเปลี่ยน และซ่อนซับไทยเมื่อซับหายไป')
        self.auto.toggled.connect(self.session.set_auto)
        controls.addWidget(self.auto)
        self.scene = QPushButton('เริ่มฉากใหม่')
        self.scene.setObjectName('ghost')
        self.scene.setToolTip('ล้างบรรทัดก่อนหน้าที่ส่งเป็นบริบทให้โมเดล')
        self.scene.clicked.connect(self.new_scene)
        controls.addWidget(self.scene)
        controls.addStretch(1)
        hero.addWidget(self.play_controls)
        options = QHBoxLayout()
        self.region_summary = QLabel()
        self.region_summary.setObjectName('hint')
        self.region_summary.setWordWrap(True)
        self.region_summary.setTextFormat(Qt.TextFormat.PlainText)
        options.addWidget(self.region_summary, 1)
        self.rehearse = QPushButton('ลองซับ')
        self.rehearse.clicked.connect(self.rehearsal_requested)
        options.addWidget(self.rehearse)
        self.details_toggle = QPushButton('ปรับซับและปุ่มลัด')
        self.details_toggle.setCheckable(True)
        self.details_toggle.toggled.connect(self.refresh)
        options.addWidget(self.details_toggle)
        hero.addLayout(options)
        layout.addWidget(self.hero)

        self.columns = columns = QHBoxLayout()
        columns.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(14)
        right = QVBoxLayout()
        right.setSpacing(14)

        self.setup_card, steps = card('เตรียมครั้งแรก')
        row, self.region_marker, self.region_label, actions = step_row(1, 'บริเวณซับบนจอ', actions_below=True)
        self.pick = QPushButton('เลือกบนจอ')
        self.pick.setToolTip('ลากกรอบรอบซับบนจอ (ระหว่างเล่นกด Ctrl+Alt+R)')
        self.pick.clicked.connect(lambda: self.pick_region())
        self.preset = QPushButton('ค่าเริ่มต้น')
        self.preset.setObjectName('ghost')
        self.preset.setToolTip('กลับไปใช้บริเวณซับมาตรฐานของเกมนี้ (ไม่มีก็ใช้แถบกลางล่างจอ) บนจอที่เกมเปิดอยู่')
        self.preset.clicked.connect(lambda: self.use_default_region())
        actions.addWidget(self.pick)
        actions.addWidget(self.preset)
        self.center = QPushButton('ข้อความกลางจอ')
        self.center.setObjectName('ghost')
        self.center.clicked.connect(lambda: self.use_default_region(CENTER_REGION))
        actions.addWidget(self.center)
        steps.addLayout(row)
        row, self.consent_marker, self.consent_label, actions = step_row(2, 'ยืนยันความเสี่ยงของเกมนี้')
        self.revoke = QPushButton('ยกเลิก')
        self.revoke.setObjectName('danger')
        self.revoke.setToolTip('ยกเลิกการยืนยัน แอปจะถามอีกครั้งเมื่อกดเริ่มแปลสด')
        self.revoke.clicked.connect(self.revoke_consent)
        actions.addWidget(self.revoke)
        steps.addLayout(row)
        row, self.mode_marker, mode_detail, _ = step_row(3, 'ตั้งเกมเป็น Borderless หรือ Windowed')
        mode_detail.setText('โหมดเต็มจอจริงซับไทยทับไม่ได้ ลองกด Alt+Enter')
        steps.addLayout(row)
        row, self.window_marker, self.window_label, actions = step_row(4, 'ให้รู้จักหน้าต่างเกม')
        self.choose_window = QPushButton('เลือกหน้าต่างเกม')
        self.choose_window.setObjectName('ghost')
        self.choose_window.setToolTip('เปิดเกมไว้ก่อน แล้วเลือกหน้าต่างเกม เพื่อให้แถบลัดขึ้นเองเมื่อเกมอยู่หน้าจอ')
        self.choose_window.clicked.connect(self.choose_game_window)
        actions.addWidget(self.choose_window)
        steps.addLayout(row)
        left.addWidget(self.setup_card)

        self.looks_card, appearance = card('ซับไทยบนเกม')
        row = QHBoxLayout()
        self.show_overlay = QCheckBox('แสดงซับไทยลอยบนเกม')
        self.show_overlay.setChecked(True)
        self.show_overlay.toggled.connect(self.overlay_visibility_changed)
        row.addWidget(self.show_overlay)
        row.addStretch(1)
        row.addWidget(QLabel('ขนาด'))
        self.font_size = QComboBox()
        for key in FONT_SIZES:
            self.font_size.addItem(SIZE_LABELS[key], key)
        self.font_size.setCurrentIndex(1)
        self.font_size.currentIndexChanged.connect(self.font_size_changed)
        row.addWidget(self.font_size)
        appearance.addLayout(row)
        row = QHBoxLayout()
        self.adjust = QPushButton('ลากย้ายตำแหน่ง')
        self.adjust.setCheckable(True)
        self.adjust.toggled.connect(self.adjust_overlay)
        row.addWidget(self.adjust)
        self.reset_position = QPushButton('กลับตำแหน่งเดิม')
        self.reset_position.setObjectName('ghost')
        self.reset_position.clicked.connect(self.reset_overlay_position)
        row.addWidget(self.reset_position)
        row.addStretch(1)
        appearance.addLayout(row)
        left.addWidget(self.looks_card)
        left.addStretch(1)

        latest, results = card('ซับล่าสุด')
        self.thai = CaptionBox()
        self.thai.setObjectName('thaiOutput')
        self.thai.setReadOnly(True)
        self.thai.setAccessibleName('คำแปลภาษาไทยล่าสุด')
        self.thai.setPlaceholderText('คำแปลจากเกมจะขึ้นที่นี่ด้วย วางหน้าต่างนี้ไว้จอที่สองได้')
        self.thai.setMinimumHeight(72)
        results.addWidget(self.thai, 1)
        self.source = QLabel()
        self.source.setObjectName('captionSource')
        self.source.setWordWrap(True)
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        self.source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.source.setVisible(False)
        results.addWidget(self.source)
        right.addWidget(latest, 1)

        self.keys_card, key_layout = card('ระหว่างเล่น')
        row = QHBoxLayout()
        self.quick_enabled = QCheckBox('แถบลัดบนจอเกม')
        self.quick_enabled.setToolTip('แถบเล็กๆ จางๆ ที่ขึ้นเมื่อเกมอยู่หน้าจอ มีปุ่มลากแปล แปลซับ และอัตโนมัติ')
        self.quick_enabled.setChecked(True)
        self.quick_enabled.toggled.connect(self.quick_enabled_changed)
        row.addWidget(self.quick_enabled)
        row.addStretch(1)
        self.show_quick = QPushButton('แสดงแถบ')
        self.show_quick.setObjectName('ghost')
        self.show_quick.setToolTip('แสดงแถบลัดบนจอตอนนี้ แม้ปิดไปแล้ว')
        self.show_quick.clicked.connect(lambda: self.show_quick_bar(force=True))
        row.addWidget(self.show_quick)
        self.edit_keys = QPushButton('ตั้งปุ่มลัด')
        self.edit_keys.setObjectName('ghost')
        self.edit_keys.setToolTip('ปุ่มลัดทำงานเมื่อเริ่มแปลสด')
        self.edit_keys.clicked.connect(self.edit_hotkeys)
        row.addWidget(self.edit_keys)
        key_layout.addLayout(row)
        self.key_grid = QGridLayout()
        self.key_grid.setHorizontalSpacing(12)
        self.key_grid.setVerticalSpacing(5)
        key_layout.addLayout(self.key_grid)
        self.key_status = QLabel()
        self.key_status.setObjectName('hint')
        self.key_status.setWordWrap(True)
        self.key_status.setVisible(False)
        key_layout.addWidget(self.key_status)
        right.addWidget(self.keys_card)

        columns.addLayout(left, 11)
        columns.addLayout(right, 10)
        layout.addLayout(columns, 1)
        self.status = QLabel()
        self.status.setObjectName('feedback')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)

        self.session.shown.connect(self.show_result)
        self.session.cleared.connect(self.clear_caption)
        self.session.superseded.connect(self.overlay.dim_caption)
        self.session.status.connect(self.status.setText)
        self.session.auto_changed.connect(self.auto_changed)
        self.session.running_changed.connect(self.refresh)
        self.session.paused_changed.connect(self.refresh)
        self.session.paused_changed.connect(self.update_live_hotkeys)
        self.session.running_changed.connect(self.update_overlay_armed)
        self.session.paused_changed.connect(self.update_overlay_armed)
        self.show_overlay.toggled.connect(self.update_overlay_armed)
        self.quick = QuickBar()
        self.quick.pick.connect(self.quick_pick)
        self.quick.translate.connect(self.quick_translate)
        self.quick.auto_toggled.connect(self.quick_auto)
        self.quick.pause_toggled.connect(self.set_user_paused)
        self.quick.stop_requested.connect(self.stop)
        self.quick.region_requested.connect(self.switch_preset)
        self.quick.dismissed.connect(self.quick_dismissed)
        self.quick.moved.connect(self.save_quick_position)
        self.session.busy.connect(self.quick.set_busy)
        # Repeated every second while waiting, so keep each one short: it must not outlast the wait.
        self.session.waiting.connect(lambda text: self.quick.notice(text, 2000))
        self.quick_settings = {'enabled': True, 'position': None, 'screen': None}
        self.quick_closed_for = None
        if self.journal is not None:
            try:
                self.quick_settings = self.journal.quick_bar()
            except sqlite3.Error:
                pass
        self.quick_enabled.blockSignals(True)
        self.quick_enabled.setChecked(self.quick_settings['enabled'])
        self.quick_enabled.blockSignals(False)
        self.show_keys()
        self.refresh()

    # Game and stored settings
    def set_game(self, game, name, profile=None):
        self.stop()
        self.quick.hide()
        self.adjust.setChecked(False)
        self.details_toggle.setChecked(False)
        self.game, self.game_name, self.profile = game, name, profile or {}
        self.exe_cache = None
        self.translations = {}
        self.region = None
        self.overlay_settings = {'position': None, 'size': 'medium'}
        if self.journal is not None:
            try:
                self.region = self.journal.live_region(game)
                self.overlay_settings = self.journal.overlay_settings(game)
            except sqlite3.Error as error:
                self.status.setText(f'อ่านการตั้งค่าแปลสดไม่ได้ · {error}')
        if self.region is None:
            # Nothing picked yet: start from the game's standard subtitle area instead of asking for a frame.
            self.region = (QGuiApplication.primaryScreen().name(), self.default_region())
        self.font_size.blockSignals(True)
        self.font_size.setCurrentIndex(max(0, self.font_size.findData(self.overlay_settings['size'])))
        self.font_size.blockSignals(False)
        self.session.recent.clear()
        self.thai.clear()
        self.source.clear()
        self.source.setVisible(False)
        self.status.setText('สถานะการแปลสดจะแสดงที่นี่')
        self.update_overlay_target()
        self.refresh()

    def consent(self):
        if self.journal is None or self.game is None:
            return None
        try:
            value = self.journal.live_consent(self.game)
        except sqlite3.Error:
            return None
        return value if value and value['version'] >= NOTICE_VERSION else None

    def region_text(self):
        if self.region is None:
            return None
        screen = screen_named(self.region[0])
        if screen is None:
            return None
        area = screen_area(screen, self.region[1])
        ratio = screen.devicePixelRatio()
        return f'{screen.name()} · {round(area.width() * ratio)}×{round(area.height() * ratio)} พิกเซล'

    def refresh(self, *_):
        running = self.session.running
        region = self.region_text()
        if region and self.region_is_default():
            self.region_label.setText(f'{self.region_caption()} · {region} · ถ้าไม่ตรงซับ กดเลือกบนจอ')
        elif region:
            self.region_label.setText(region)
        elif self.region is not None:
            self.region_label.setText('ไม่พบจอที่เลือกไว้ เลือกบริเวณซับใหม่')
        else:
            self.region_label.setText('ลากกรอบรอบซับในเกม หรือใช้ซับกลางล่างจอไปก่อน')
        set_state(self.region_marker, 'ok' if region else 'off')
        consent = self.consent()
        self.consent_label.setText(f'ยืนยันแล้วเมื่อ {consent["date"]}' if consent else
                                   'แอปจะแสดงนโยบายของเกมให้อ่านเมื่อกดเริ่มแปลสดครั้งแรก')
        set_state(self.consent_marker, 'ok' if consent else 'off')
        self.revoke.setVisible(consent is not None)
        exe = self.game_executable()
        details = self.details_toggle.isChecked()
        self.setup_card.setVisible(not (region and consent and exe) or details)
        self.looks_card.setVisible(details)
        self.keys_card.setVisible(details)
        # Set up and details closed: the left column is empty, so the latest caption uses the whole width.
        left_shown = not self.setup_card.isHidden() or details
        self.columns.setStretch(0, 11 if left_shown else 0)
        self.play_controls.setVisible(running)
        self.rehearse.setEnabled(bool(self.model_source()))
        self.region_summary.setText(f'{self.game_name} · {self.region_caption()}')
        self.window_label.setText(f'รู้จักแล้ว · {exe}' if exe else 'ให้แถบลัดขึ้นบนจอเกมเอง')
        self.window_label.setToolTip('แถบลัดจะขึ้นเมื่อเกมนี้อยู่หน้าจอ' if exe else
                                     'เปิดเกมไว้ก่อน แล้วกดเลือกหน้าต่างเกม')
        set_state(self.window_marker, 'ok' if exe else 'off')
        self.choose_window.setEnabled(self.journal is not None and not running)
        self.revoke.setEnabled(not running)
        self.pick.setEnabled(self.journal is not None)
        self.preset.setEnabled(self.journal is not None)
        self.now.setEnabled(running and not self.session.paused)
        self.auto.setEnabled(running)
        self.adjust.setEnabled(bool(region and consent))
        self.center.setEnabled(self.journal is not None)
        self.show_quick.setEnabled(bool(consent and exe))
        self.reset_position.setEnabled(self.region is not None and self.overlay_settings['position'] is not None)
        self.start_button.setEnabled(self.journal is not None)
        self.start_button.setText('หยุดแปลสด' if running else 'เตรียมแปลก่อนเล่น')
        set_state(self.start_button, 'live' if running else 'off')
        set_state(self.hero, 'live' if running else 'off')
        keys = self.bindings
        if running and self.user_paused:
            pill, big, hint = 'พักอยู่', 'พักการแปล', 'กลับไปที่เกม แล้วกดแปลต่อบนแถบลัด'
        elif running and self.session.paused:
            pill, big, hint = 'รอเกม', 'รอให้เกมอยู่ด้านหน้า', 'เปิดเกมหรือสลับกลับไปที่หน้าต่างเกมเพื่อแปลต่อ'
        elif running and self.session.auto:
            pill, big, hint = 'แปลอัตโนมัติ', 'กำลังแปลสด', f'แปลเมื่อซับเปลี่ยน · {keys["auto"]} ปิดอัตโนมัติ'
        elif running:
            pill, big, hint = 'เปิดอยู่', 'กำลังแปลสด', (f'กด {keys["translate"]} เพื่อแปลซับ หรือ {keys["auto"]} '
                                                         'ให้แปลอัตโนมัติ')
        elif not self.model_source():
            big, checking = self.model_status()
            pill = 'กำลังเตรียม' if checking else 'ยังไม่พร้อม'
            hint = 'เลือกเกมหรือเตรียมภาพได้ระหว่างรอ' if checking else 'ตรวจ Ollama และโมเดลในหน้าตั้งค่า'
            self.start_button.setText('รอโมเดล' if checking else 'ตรวจโมเดล')
            self.start_button.setEnabled(not checking and self.journal is not None)
        elif not consent:
            pill, big, hint = 'ตั้งค่าครั้งแรก', 'เตรียมแปลระหว่างเล่น', 'อ่านนโยบายและยืนยันสำหรับเกมนี้'
        elif not region:
            pill, big, hint = 'ตั้งค่าครั้งแรก', 'เลือกตำแหน่งซับ', 'ไม่พบจอที่เลือกไว้ ใช้บริเวณซับมาตรฐานหรือเลือกกรอบใหม่'
            self.start_button.setText('ใช้ค่าเริ่มต้น')
        elif not exe:
            pill, big, hint = 'ตั้งค่าครั้งแรก', 'จดจำหน้าต่างเกม', 'เปิดเกมหนึ่งครั้งแล้วเลือกหน้าต่าง เพื่อให้แอปแปลเฉพาะตอนอยู่ในเกม'
            self.start_button.setText('เลือกหน้าต่างเกม')
        else:
            pill, big, hint = 'พร้อม', 'พร้อมรอเกม', 'เปิดเกมได้เลยหลังเริ่ม เมื่อเกมอยู่ด้านหน้า แอปจะแปลอัตโนมัติ'
            self.start_button.setText('รอเกมและแปลอัตโนมัติ')
        self.quick.set_mode(running, self.user_paused, self.session.auto)
        self.quick.region_button.setText('ซับล่าง' if self.region and self.region[1] == CENTER_REGION else 'กลางจอ')
        self.pill.setText(pill)
        set_state(self.pill, 'live' if running else ('ok' if pill == 'พร้อม' else 'warn'))
        self.big_state.setText(big)
        self.next_hint.setText(hint)
        self.state.emit(f'แปลสด · {pill}' if running else 'แปลสดปิดอยู่', 'live' if running else 'off')

    def region_caption(self):
        if self.region is None:
            return 'ยังไม่ได้เลือกกรอบ'
        if self.region[1] == CENTER_REGION:
            return 'ข้อความกลางจอ'
        if self.region_is_default():
            return 'บริเวณซับมาตรฐานของเกม' if self.profile_region() else 'ซับกลางล่างจอ'
        return 'กรอบที่เลือกเอง'

    def profile_region(self):
        """The game's standard subtitle area from its profile (fractions of the screen), or None."""
        value = self.profile.get('live_region') if isinstance(self.profile, dict) else None
        try:
            region = tuple(float(part) for part in value)
        except (TypeError, ValueError):
            return None
        return region if valid_region(region) else None

    def default_region(self):
        return self.profile_region() or DEFAULT_REGION

    def region_is_default(self):
        return self.region is not None and tuple(self.region[1]) == tuple(self.default_region())

    def follow_game_screen(self, hwnd):
        """A default area belongs on the screen the game is on, which is not known until the game is in front."""
        if not self.region_is_default():
            return
        screen = screen_of_window(hwnd)
        if screen is None or screen.name() == self.region[0]:
            return
        self.region = (screen.name(), self.region[1])
        self.session.area_changed()
        self.update_overlay_target()
        self.refresh()

    # Region and overlay
    def pick_region(self, from_hotkey=False):
        """Let the user drag the subtitle area. From the game (hotkey or quick bar) LoreLens stays where it is and
        gives focus back to the game afterwards. Returns True when an area was chosen."""
        if self.journal is None or self.game is None or self.picking:
            return False
        window = self.window()
        previous = self.game_foreground() if from_hotkey else None
        if from_hotkey and (not previous or self.consent() is None):
            return False
        self.picking = True
        self.sync_focus()
        if not from_hotkey:
            window.showMinimized()
        try:
            chosen = pick_screen_region()
        finally:
            if from_hotkey:
                restore_foreground(previous)
            else:
                window.showNormal()
                window.activateWindow()
            self.picking = False
            self.sync_focus()
        if chosen is None:
            self.status.setText('ยกเลิกการเลือกบริเวณซับ')
            return False
        return self.save_region(*chosen, 'จำบริเวณซับแล้ว')

    def use_default_region(self, region=None):
        region = region or self.default_region()
        hwnd = self.game_foreground()
        screen = ((screen_of_window(hwnd) if hwnd else None)
                  or (screen_named(self.region[0]) if self.region else None) or QGuiApplication.primaryScreen())
        name = 'ข้อความกลางจอ' if region == CENTER_REGION else (
            'บริเวณซับมาตรฐานของเกม' if self.profile_region() else 'ซับกลางล่างจอ')
        return self.save_region(screen.name(), region, f'ใช้{name} · กด {self.bindings["region"]} เพื่อเลือกใหม่')

    def switch_preset(self):
        region = self.default_region() if self.region and self.region[1] == CENTER_REGION else CENTER_REGION
        if self.game_foreground() and self.consent():
            self.use_default_region(region)

    def save_region(self, screen, region, message):
        try:
            self.journal.set_live_region(self.game, screen, region)
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(f'จำบริเวณซับไม่สำเร็จ · {error}')
            return False
        self.region = (screen, tuple(region))
        self.session.area_changed()
        self.update_overlay_target()
        self.status.setText(message)
        self.refresh()
        return True

    def update_overlay_target(self):
        screen = screen_named(self.region[0]) if self.region else None
        if screen is None:
            self.overlay.clear_caption()
            return
        self.overlay.set_target(screen.geometry(), global_area(screen, self.region[1]),
                                self.overlay_settings['position'], self.overlay_settings['size'])

    def save_overlay(self):
        if self.journal is not None and self.game is not None:
            try:
                self.journal.set_overlay_settings(self.game, self.overlay_settings)
            except sqlite3.Error as error:
                self.status.setText(f'จำตำแหน่งซับไทยไม่สำเร็จ · {error}')

    def save_overlay_position(self, x, y):
        self.overlay_settings['position'] = (x, y)
        self.save_overlay()
        self.refresh()

    def reset_overlay_position(self):
        self.overlay_settings['position'] = None
        self.overlay.reset_position()
        self.save_overlay()
        self.refresh()

    def font_size_changed(self):
        self.overlay_settings['size'] = self.font_size.currentData()
        self.save_overlay()
        self.update_overlay_target()

    def adjust_overlay(self, enabled):
        if enabled and (self.region_text() is None or self.consent() is None):
            self.adjust.setChecked(False)
            return
        self.adjust.setText('วางตรงนี้' if enabled else 'ลากย้ายตำแหน่ง')
        self.update_overlay_target()
        self.overlay.set_adjusting(enabled)
        self.sync_focus()
        if enabled:
            self.status.setText('ลากกรอบซับไทยบนจอไปวางตรงที่ต้องการ แล้วกด "วางตรงนี้"')

    def overlay_visibility_changed(self, visible):
        if not visible:
            self.overlay.clear_caption()
        elif self.capture_allowed() and not self.session.paused and self.thai.toPlainText():
            self.overlay.show_caption(self.thai.toPlainText())

    def update_overlay_armed(self, *_):
        """Keep the caption window up while live mode reads the game in front, so it is not shown and hidden
        over the game on every line."""
        self.overlay.set_armed(self.session.running and not self.session.paused and self.show_overlay.isChecked()
                               and self.region_text() is not None)

    def clear_caption(self):
        self.overlay.clear_caption()
        self.thai.clear()
        self.source.clear()
        self.source.hide()

    def game_foreground(self):
        exe, hwnd = foreground_exe()
        return hwnd if exe and exe == self.game_executable() else None

    def capture_allowed(self):
        return (self.session.running and not self.picking and not self.overlay.adjusting
                and bool(self.game_foreground()))

    def sync_focus(self):
        if self.session.running and self.region_is_default():
            hwnd = self.game_foreground()
            if hwnd:
                self.follow_game_screen(hwnd)
        self.session.set_paused(self.user_paused or not self.capture_allowed())

    def set_user_paused(self, paused):
        self.user_paused = paused
        self.sync_focus()
        self.refresh()

    # Running
    def grab(self):
        if not self.capture_allowed() or self.session.paused:
            raise ValueError('รอให้หน้าต่างเกมอยู่ด้านหน้า')
        if self.region is None:
            raise ValueError('ยังไม่ได้เลือกบริเวณซับ')
        screen = screen_named(self.region[0])
        if screen is None:
            raise OSError('ไม่พบจอที่เลือกไว้ เลือกบริเวณซับใหม่')
        return grab_area(screen, self.region[1])

    def make_job(self, image, recent):
        model = self.model_source()
        if not model:
            raise ValueError('ยังไม่มีโมเดล Gemma ที่รองรับ')
        try:
            profile = self.profile_source()
        except sqlite3.Error as error:
            raise ValueError(f'อ่านคำศัพท์เกมไม่ได้ · {error}') from error
        journal, reuse = self.journal, self.translations
        return lambda: LocalClient().translate_result(model, profile, image=image, journal=journal, recent=recent,
                                                      reuse=reuse)

    def warm_job(self, first=False):
        model = self.model_source()
        if not model:
            raise ValueError('ยังไม่มีโมเดล Gemma ที่รองรับ')
        return lambda: LocalClient().load(model, warm_up=first)

    def toggle_running(self):
        if self.session.running:
            self.stop()
            return
        if not self.model_source():
            self.settings_requested.emit()
            return
        if self.consent() is None and not self.ask_consent():
            return
        if not self.region_text():
            # The saved screen is gone (a monitor was unplugged): fall back to the standard area and go on.
            self.use_default_region()
        if not self.game_executable():
            self.choose_game_window()
        elif self.start_live():
            self.session.set_auto(True)
            if self.session.paused:
                self.status.setText('พร้อมรอเกม · จะเริ่มแปลเมื่อเกมอยู่ด้านหน้า')
        self.refresh()

    def start_live(self):
        """Arm live mode, leaving capture paused until the selected game is foreground."""
        if self.session.running:
            return True
        if self.region is None:
            self.status.setText('เลือกบริเวณซับบนจอก่อน หรือกดซับกลางล่างจอ')
            return False
        if screen_named(self.region[0]) is None:
            self.status.setText('ไม่พบจอที่เลือกไว้ เลือกบริเวณซับใหม่')
            return False
        if not self.model_source():
            label, _ = self.model_status()
            self.status.setText(f'{label} · ดูที่ตั้งค่าและตรวจระบบ')
            return False
        if self.consent() is None or not self.game_executable():
            self.status.setText('ยืนยันความเสี่ยงและเลือกหน้าต่างเกมในหน้าแปลสด')
            return False
        self.adjust.setChecked(False)
        hwnd = self.game_foreground()
        if hwnd:
            self.follow_game_screen(hwnd)
        self.update_overlay_target()
        self.session.start(paused=not hwnd)
        self.update_live_hotkeys()
        self.refresh()
        return True

    def ask_consent(self):
        game = self.game
        dialog = self.consent_dialog(self, self.game_name, self.profile)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted and dialog.accept_risk.isChecked()
        dialog.deleteLater()
        if not accepted or game != self.game:
            return False
        try:
            self.journal.set_live_consent(game, NOTICE_VERSION, date.today().isoformat())
        except (AttributeError, sqlite3.Error) as error:
            self.status.setText(f'บันทึกการยืนยันไม่สำเร็จ · {error}')
            return False
        return True

    def revoke_consent(self):
        if self.journal is None or self.game is None or self.session.running:
            return
        try:
            self.journal.clear_live_consent(self.game)
        except sqlite3.Error as error:
            self.status.setText(f'ยกเลิกการยืนยันไม่สำเร็จ · {error}')
            return
        self.status.setText('ยกเลิกการยืนยันแล้ว จะถามอีกครั้งเมื่อกดเริ่มแปลสด')
        self.quick.hide()
        self.adjust.setChecked(False)
        self.refresh()

    def stop(self):
        self.user_paused = False
        self.adjust.setChecked(False)
        self.session.stop()
        self.hotkeys.unregister()
        self.auto.blockSignals(True)
        self.auto.setChecked(False)
        self.auto.blockSignals(False)
        self.overlay.clear_caption()
        self.show_key_status('')
        self.refresh()

    def new_scene(self):
        self.session.new_scene()
        self.status.setText('ล้างบทก่อนหน้าแล้ว บรรทัดถัดไปจะแปลเป็นฉากใหม่')

    def auto_changed(self, enabled):
        self.auto.blockSignals(True)
        self.auto.setChecked(enabled)
        self.auto.blockSignals(False)
        self.quick.set_auto(enabled)
        self.refresh()

    def show_result(self, result, seconds, reused):
        self.thai.setPlainText(result.translation)
        self.source.setText(result.source)
        self.source.setVisible(bool(result.source))
        if self.show_overlay.isChecked() and self.capture_allowed() and not self.session.paused:
            self.overlay.show_caption(result.translation)
        if not reused:
            messages = [f'แปลใน {seconds:.1f} วินาที']
            if result.status == 'unclear':
                messages.append('อ่านบางส่วนไม่ชัด')
            if result.missing_terms:
                messages.append(f'ตรวจคำเฉพาะ {", ".join(result.missing_terms)}')
            self.slow_results = self.slow_results + 1 if seconds >= SLOW_SECONDS else 0
            if self.slow_results >= 2:
                messages.append(SLOW_HINT)
            self.status.setText(' · '.join(messages))

    # Hotkeys
    def show_keys(self):
        while self.key_grid.count():
            item = self.key_grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        for row, name in enumerate(DEFAULT_HOTKEYS):
            self.key_grid.addWidget(keycap(self.bindings[name]), row, 0, Qt.AlignmentFlag.AlignLeft)
            self.key_grid.addWidget(QLabel(HOTKEY_NAMES[name]), row, 1)
        self.key_grid.setColumnStretch(1, 1)

    def show_key_status(self, text):
        """Shown only when something needs attention, such as a shortcut taken by another program."""
        self.key_status.setText(text)
        self.key_status.setVisible(bool(text))

    def hotkey_bindings(self):
        return dict(self.bindings)

    def register_hotkeys(self):
        errors = self.hotkeys.register(self.hotkey_bindings())
        if errors:
            self.show_key_status(' · '.join(f'{HOTKEY_NAMES[name]}: {message}' for name, message in errors.items()))
        else:
            self.show_key_status('')

    def update_live_hotkeys(self, *_):
        if self.session.running and not self.session.paused:
            self.register_hotkeys()
        else:
            self.hotkeys.unregister()
            self.show_key_status('')

    def edit_hotkeys(self):
        dialog = HotkeyDialog(self, self.bindings)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        bindings = dialog.bindings()
        dialog.deleteLater()
        if accepted:
            self.save_hotkeys(bindings)

    def save_hotkeys(self, bindings):
        if self.journal is not None:
            try:
                self.journal.set_hotkeys(bindings)
            except sqlite3.Error as error:
                self.show_key_status(f'บันทึกปุ่มลัดไม่สำเร็จ · {error}')
                return
        self.bindings = dict(bindings)
        self.show_keys()
        self.update_live_hotkeys()
        self.refresh()

    def on_hotkey(self, name):
        if self.session.paused or not self.capture_allowed():
            return
        if name == 'translate':
            self.session.translate_now()
        elif name == 'auto':
            self.session.set_auto(not self.session.auto)
        elif name == 'toggle':
            hidden = self.overlay.toggle_hidden()
            self.status.setText('ซ่อนซับไทยแล้ว' if hidden else 'แสดงซับไทยแล้ว')
        elif name == 'region':
            # Leave the native event handler before opening the picker's own event loop.
            QTimer.singleShot(0, lambda: self.pick_region(from_hotkey=True))

    # Quick bar over the game
    def game_executable(self):
        """The selected game's program, read once per game: live mode checks it several times a second."""
        if self.journal is None or self.game is None:
            return None
        if self.exe_cache is None or self.exe_cache[0] != self.game:
            try:
                exe = self.journal.game_executable(self.game)
            except sqlite3.Error:
                return None
            self.exe_cache = (self.game, exe)
        return self.exe_cache[1]

    def choose_game_window(self):
        game = self.game
        dialog = self.window_dialog(self, visible_windows, self.game_executable())
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        forget, exe = dialog.forget_chosen, dialog.chosen()
        dialog.deleteLater()
        if not accepted or game != self.game or not forget and exe is None:
            return
        if self.session.running:
            self.stop()
        try:
            moved_from = self.journal.set_game_executable(self.game, None if forget else exe)
        except (ValueError, sqlite3.Error) as error:
            self.exe_cache = None
            self.status.setText(f'จำหน้าต่างเกมไม่สำเร็จ · {error}')
            return
        self.exe_cache = None
        self.status.setText('เลิกจำหน้าต่างเกมแล้ว' if forget else
                            f'รู้จัก {self.game_name} จาก {exe} แล้ว แถบลัดจะขึ้นเมื่อเกมอยู่หน้าจอ'
                            + (' · เลิกใช้โปรแกรมนี้กับเกมอื่นแล้ว' if moved_from else ''))
        self.executables_changed.emit()
        self.refresh()

    def set_game_in_front(self, in_front):
        self.sync_focus()
        if in_front:
            self.show_quick_bar()
        else:
            self.adjust.setChecked(False)
            self.quick.hide()

    def show_quick_bar(self, force=False):
        if force:
            self.quick_closed_for = None
            self.quick_enabled.setChecked(True)
            self.status.setText('แถบลัดจะแสดงเมื่อกลับไปที่เกม')
        elif not self.quick_settings['enabled'] or self.quick_closed_for == self.game:
            return
        if not self.game_foreground() or self.consent() is None or self.picking:
            return
        # Where the user last dragged the bar, if that monitor is still connected; else the subtitle's monitor.
        screen = (screen_named(self.quick_settings['screen']) if self.quick_settings['screen'] else None)             or (screen_named(self.region[0]) if self.region else None) or QGuiApplication.primaryScreen()
        self.quick.set_auto(self.session.auto)
        self.quick.show_on(screen.geometry(), self.quick_settings['position'])

    def game_closed(self, game):
        if self.quick_closed_for == game:
            self.quick_closed_for = None
        if game == self.game and self.session.running:
            self.stop()

    def quick_dismissed(self):
        self.quick_closed_for = self.game
        self.status.setText('ปิดแถบลัดแล้ว จะขึ้นอีกเมื่อเปิดเกมรอบหน้า หรือกด "แสดงแถบลัดตอนนี้"')

    def quick_enabled_changed(self, enabled):
        self.quick_settings['enabled'] = enabled
        self.save_quick()
        if not enabled:
            self.quick.hide()
        else:
            self.show_quick_bar()

    def save_quick_position(self, screen, x, y):
        self.quick_settings['position'] = (x, y)
        self.quick_settings['screen'] = screen or None
        self.save_quick()

    def save_quick(self):
        if self.journal is not None:
            try:
                self.journal.set_quick_bar(self.quick_settings)
            except sqlite3.Error as error:
                self.status.setText(f'จำการตั้งค่าแถบลัดไม่สำเร็จ · {error}')

    def quick_start(self):
        if not self.game_foreground():
            self.quick.notice('กลับไปที่หน้าต่างเกมก่อนแปล')
            return False
        if self.start_live():
            return True
        self.quick.notice(self.status.text())
        return False

    def quick_pick(self):
        previous = self.game_foreground()
        if not previous or not self.pick_region(from_hotkey=True):
            return
        if self.game_foreground() != previous:
            self.quick.notice('จำกรอบแล้ว · กลับไปที่หน้าต่างเกมก่อนแปล')
            return
        if self.quick_start():
            self.sync_focus()
            if not self.session.paused:
                self.session.translate_now()

    def quick_translate(self):
        if self.region is None:
            self.quick_pick()
        elif self.quick_start():
            self.session.translate_now()

    def quick_auto(self, enabled):
        if enabled and not self.quick_start():
            self.quick.set_auto(False)
            return
        self.session.set_auto(enabled)

    def busy(self):
        """A translation is running. Keeping the model warm is not the user's work and does not count."""
        return self.session.worker is not None

    def warming(self):
        return self.session.warmer

    def set_diagnostics(self, path):
        """path: where to write the numbers-only live log, or None to stop writing it."""
        if isinstance(self.session.trace, DiagnosticsLog):
            self.session.trace.close()
        self.session.trace = DiagnosticsLog(path) if path else None

    def shutdown(self):
        self.set_diagnostics(None)
        self.stop()
        self.hotkeys.close()
        self.overlay.close()
        self.quick.close()
