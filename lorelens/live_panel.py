"""The แปลสด page: translate the game's subtitles while playing."""
import html
import sqlite3
from datetime import date
from urllib.parse import urlsplit

from PySide6.QtCore import QEventLoop, QSize, QTimer, Qt, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
    QKeySequenceEdit, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from .appearance import card, keycap, page_header, set_state, step_marker
from .core import LocalClient
from .hotkeys import DEFAULT_HOTKEYS, HOTKEY_NAMES, GlobalHotkeys, native_hotkey
from .live import LiveSession, global_area, grab_area, screen_area, screen_named
from .overlay import FONT_SIZES, CaptionOverlay
from .screen_picker import pick_screen_region

NOTICE_VERSION = 1
SIZE_LABELS = {'small': 'เล็ก', 'medium': 'กลาง', 'large': 'ใหญ่'}
# Most games put cutscene subtitles in a band above the bottom edge, centred. A starting point for games that
# open straight into a cutscene, before there is a chance to pick the area.
DEFAULT_REGION = (0.12, 0.78, 0.88, 0.95)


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


class CaptionBox(QPlainTextEdit):
    """The latest Thai line. Asks for little height so the live page fits a 780 px window, then grows."""

    def sizeHint(self):
        return QSize(320, 112)


def step_row(number, title):
    """A numbered setup step: marker, title, detail text and a place for buttons."""
    row = QHBoxLayout()
    row.setSpacing(12)
    marker = step_marker(number)
    row.addWidget(marker, 0, Qt.AlignmentFlag.AlignTop)
    text = QVBoxLayout()
    text.setSpacing(1)
    name = QLabel(title)
    name.setObjectName('stepTitle')
    text.addWidget(name)
    detail = QLabel()
    detail.setObjectName('stepDetail')
    detail.setWordWrap(True)
    text.addWidget(detail)
    row.addLayout(text, 1)
    actions = QHBoxLayout()
    actions.setSpacing(6)
    row.addLayout(actions)
    return row, marker, detail, actions


class LivePanel(QWidget):
    state = Signal(str, str)
    consent_dialog = LiveConsentDialog

    def __init__(self, journal, model_source, profile_source, parent=None):
        super().__init__(parent)
        self.setObjectName('page')
        self.journal = journal
        self.model_source = model_source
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
        self.session = LiveSession(self.grab, self.make_job, self.warm_job, self)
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
        controls = QHBoxLayout()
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
        hero.addLayout(controls)
        layout.addWidget(self.hero)

        self.columns = columns = QHBoxLayout()
        columns.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(14)
        right = QVBoxLayout()
        right.setSpacing(14)

        setup, steps = card('เตรียมครั้งแรก')
        row, self.region_marker, self.region_label, actions = step_row(1, 'บริเวณซับบนจอ')
        self.pick = QPushButton('เลือกบนจอ')
        self.pick.setToolTip('LoreLens จะย่อลง จอจะหยุดภาพให้ลากกรอบรอบซับในเกม (ระหว่างเล่นกด Ctrl+Alt+R)')
        self.pick.clicked.connect(lambda: self.pick_region())
        self.preset = QPushButton('ซับกลางล่างจอ')
        self.preset.setObjectName('ghost')
        self.preset.setToolTip('ใช้แถบกลางล่างของจอหลัก เหมาะกับเกมที่เข้าคัตซีนทันทีจนเลือกบริเวณไม่ทัน')
        self.preset.clicked.connect(self.use_default_region)
        actions.addWidget(self.pick)
        actions.addWidget(self.preset)
        steps.addLayout(row)
        row, self.consent_marker, self.consent_label, actions = step_row(2, 'ยืนยันความเสี่ยงของเกมนี้')
        self.revoke = QPushButton('ยกเลิก')
        self.revoke.setObjectName('danger')
        self.revoke.setToolTip('ยกเลิกการยืนยัน แอปจะถามอีกครั้งเมื่อกดเริ่มแปลสด')
        self.revoke.clicked.connect(self.revoke_consent)
        actions.addWidget(self.revoke)
        steps.addLayout(row)
        row, self.mode_marker, mode_detail, _ = step_row(3, 'ตั้งเกมเป็น Borderless หรือ Windowed')
        mode_detail.setText('ซับไทยลอยทับโหมดเต็มจอจริงไม่ได้ ถ้าเกมเข้าคัตซีนทันที ลองกด Alt+Enter '
                            'แล้วเปลี่ยนในตั้งค่าเกมภายหลัง')
        steps.addLayout(row)
        left.addWidget(setup)

        looks, appearance = card('ซับไทยบนเกม')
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
        left.addWidget(looks)
        left.addStretch(1)

        latest, results = card('ซับล่าสุด')
        self.thai = CaptionBox()
        self.thai.setObjectName('thaiOutput')
        self.thai.setReadOnly(True)
        self.thai.setAccessibleName('คำแปลภาษาไทยล่าสุด')
        self.thai.setPlaceholderText('คำแปลจากเกมจะขึ้นที่นี่ด้วย วางหน้าต่างนี้ไว้จอที่สองได้')
        self.thai.setMinimumHeight(84)
        results.addWidget(self.thai, 1)
        self.source = QLabel()
        self.source.setObjectName('captionSource')
        self.source.setWordWrap(True)
        self.source.setTextFormat(Qt.TextFormat.PlainText)
        self.source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.source.setVisible(False)
        results.addWidget(self.source)
        right.addWidget(latest, 1)

        keys, key_layout = card('ปุ่มลัดระหว่างเล่น')
        self.key_grid = QGridLayout()
        self.key_grid.setHorizontalSpacing(12)
        self.key_grid.setVerticalSpacing(6)
        key_layout.addLayout(self.key_grid)
        row = QHBoxLayout()
        self.key_status = QLabel('ปุ่มลัดทำงานเมื่อเริ่มแปลสด')
        self.key_status.setObjectName('hint')
        self.key_status.setWordWrap(True)
        row.addWidget(self.key_status, 1)
        self.edit_keys = QPushButton('ตั้งปุ่มลัด')
        self.edit_keys.setObjectName('ghost')
        self.edit_keys.clicked.connect(self.edit_hotkeys)
        row.addWidget(self.edit_keys)
        key_layout.addLayout(row)
        right.addWidget(keys)

        columns.addLayout(left, 11)
        columns.addLayout(right, 10)
        layout.addLayout(columns, 1)
        self.status = QLabel()
        self.status.setObjectName('feedback')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)

        self.session.shown.connect(self.show_result)
        self.session.cleared.connect(self.overlay.clear_caption)
        self.session.status.connect(self.status.setText)
        self.session.auto_changed.connect(self.auto_changed)
        self.session.running_changed.connect(self.refresh)
        self.show_keys()
        self.refresh()

    # Game and stored settings
    def set_game(self, game, name, profile=None):
        self.stop()
        self.adjust.setChecked(False)
        self.game, self.game_name, self.profile = game, name, profile or {}
        self.region = None
        self.overlay_settings = {'position': None, 'size': 'medium'}
        if self.journal is not None:
            try:
                self.region = self.journal.live_region(game)
                self.overlay_settings = self.journal.overlay_settings(game)
            except sqlite3.Error as error:
                self.status.setText(f'อ่านการตั้งค่าแปลสดไม่ได้ · {error}')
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
        if region:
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
        self.revoke.setEnabled(not running)
        self.pick.setEnabled(self.journal is not None)
        self.preset.setEnabled(self.journal is not None)
        self.now.setEnabled(running)
        self.auto.setEnabled(running)
        self.adjust.setEnabled(self.region is not None)
        self.reset_position.setEnabled(self.region is not None and self.overlay_settings['position'] is not None)
        self.start_button.setText('หยุดแปลสด' if running else 'เริ่มแปลสด')
        set_state(self.start_button, 'live' if running else 'off')
        set_state(self.hero, 'live' if running else 'off')
        keys = self.bindings
        if running and self.session.auto:
            pill, big, hint = 'แปลอัตโนมัติ', 'กำลังแปลสด', f'แปลเมื่อซับเปลี่ยน · {keys["auto"]} ปิดอัตโนมัติ'
        elif running:
            pill, big, hint = 'เปิดอยู่', 'กำลังแปลสด', (f'กด {keys["translate"]} เพื่อแปลซับ หรือ {keys["auto"]} '
                                                         'ให้แปลอัตโนมัติ')
        elif not region:
            pill, big, hint = 'ยังไม่พร้อม', 'เลือกบริเวณซับก่อน', 'ทำขั้นที่ 1 ด้านล่าง แล้วกดเริ่มแปลสด'
        elif not self.model_source():
            pill, big, hint = 'ยังไม่พร้อม', 'ยังไม่มีโมเดล', 'เปิด Ollama แล้วตรวจโมเดลในหน้าตั้งค่า'
        else:
            pill, big, hint = 'พร้อม', 'พร้อมแปลสด', 'เปิดเกมให้มีซับขึ้น แล้วกดเริ่มแปลสด'
        self.pill.setText(pill)
        set_state(self.pill, 'live' if running else ('ok' if pill == 'พร้อม' else 'warn'))
        self.big_state.setText(big)
        self.next_hint.setText(hint)
        self.state.emit(f'แปลสด · {pill}' if running else 'แปลสดปิดอยู่', 'live' if running else 'off')

    # Region and overlay
    def pick_region(self, from_hotkey=False):
        if self.journal is None or self.game is None:
            return
        window = self.window()
        if not from_hotkey:
            window.showMinimized()
            self.wait(350)
        try:
            chosen = pick_screen_region()
        finally:
            if not from_hotkey:
                window.showNormal()
                window.activateWindow()
        if chosen is None:
            self.status.setText('ยกเลิกการเลือกบริเวณซับ')
            return
        self.save_region(*chosen, 'จำบริเวณซับแล้ว')

    def use_default_region(self):
        screen = QGuiApplication.primaryScreen()
        self.save_region(screen.name(), DEFAULT_REGION,
                         f'ใช้แถบซับกลางล่างจอแล้ว ถ้าซับในเกมอยู่ที่อื่น กด {self.bindings["region"]} '
                         'ระหว่างเล่นเพื่อเลือกใหม่')

    def save_region(self, screen, region, message):
        try:
            self.journal.set_live_region(self.game, screen, region)
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(f'จำบริเวณซับไม่สำเร็จ · {error}')
            return
        self.region = (screen, tuple(region))
        self.session.area_changed()
        self.update_overlay_target()
        self.status.setText(message)
        self.refresh()

    @staticmethod
    def wait(milliseconds):
        loop = QEventLoop()
        QTimer.singleShot(milliseconds, loop.quit)
        loop.exec()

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
        if enabled and self.region is None:
            self.adjust.setChecked(False)
            return
        self.adjust.setText('วางตรงนี้' if enabled else 'ลากย้ายตำแหน่ง')
        self.update_overlay_target()
        self.overlay.set_adjusting(enabled)
        if enabled:
            self.status.setText('ลากกรอบซับไทยบนจอไปวางตรงที่ต้องการ แล้วกด "วางตรงนี้"')

    def overlay_visibility_changed(self, visible):
        if not visible:
            self.overlay.clear_caption()
        elif self.thai.toPlainText():
            self.overlay.show_caption(self.thai.toPlainText())

    # Running
    def grab(self):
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
        journal = self.journal
        return lambda: LocalClient().translate_result(model, profile, image=image, journal=journal, recent=recent)

    def warm_job(self):
        model = self.model_source()
        if not model:
            raise ValueError('ยังไม่มีโมเดล Gemma ที่รองรับ')
        return lambda: LocalClient().load(model)

    def toggle_running(self):
        if self.session.running:
            self.stop()
            return
        if self.region is None:
            self.status.setText('เลือกบริเวณซับบนจอก่อน หรือกดซับกลางล่างจอ')
            return
        if screen_named(self.region[0]) is None:
            self.status.setText('ไม่พบจอที่เลือกไว้ เลือกบริเวณซับใหม่')
            return
        if not self.model_source():
            self.status.setText('ยังไม่มีโมเดล Gemma ที่รองรับ ติดตั้งแล้วกดตรวจอีกครั้งในหน้าตั้งค่า')
            return
        if self.consent() is None and not self.ask_consent():
            self.status.setText('ยังไม่ได้เปิดแปลสด')
            return
        self.adjust.setChecked(False)
        self.update_overlay_target()
        self.session.start()
        self.register_hotkeys()
        self.refresh()

    def ask_consent(self):
        dialog = self.consent_dialog(self, self.game_name, self.profile)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted and dialog.accept_risk.isChecked()
        dialog.deleteLater()
        if not accepted:
            return False
        try:
            self.journal.set_live_consent(self.game, NOTICE_VERSION, date.today().isoformat())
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
        self.refresh()

    def stop(self):
        self.session.stop()
        self.hotkeys.unregister()
        self.auto.blockSignals(True)
        self.auto.setChecked(False)
        self.auto.blockSignals(False)
        self.overlay.clear_caption()
        self.key_status.setText('ปุ่มลัดทำงานเมื่อเริ่มแปลสด')
        self.refresh()

    def new_scene(self):
        self.session.new_scene()
        self.status.setText('ล้างบทก่อนหน้าแล้ว บรรทัดถัดไปจะแปลเป็นฉากใหม่')

    def auto_changed(self, enabled):
        self.auto.blockSignals(True)
        self.auto.setChecked(enabled)
        self.auto.blockSignals(False)
        self.refresh()

    def show_result(self, result, seconds, reused):
        self.thai.setPlainText(result.translation)
        self.source.setText(result.source)
        self.source.setVisible(bool(result.source))
        if self.show_overlay.isChecked():
            self.overlay.show_caption(result.translation)
        if not reused:
            messages = [f'แปลใน {seconds:.1f} วินาที']
            if result.status == 'unclear':
                messages.append('อ่านบางส่วนไม่ชัด')
            if result.missing_terms:
                messages.append(f'ตรวจคำเฉพาะ {", ".join(result.missing_terms)}')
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

    def hotkey_bindings(self):
        return dict(self.bindings)

    def register_hotkeys(self):
        errors = self.hotkeys.register(self.hotkey_bindings())
        if errors:
            self.key_status.setText(' · '.join(f'{HOTKEY_NAMES[name]}: {message}' for name, message in errors.items()))
        else:
            self.key_status.setText('ปุ่มลัดพร้อมใช้ขณะเล่นเกม')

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
                self.key_status.setText(f'บันทึกปุ่มลัดไม่สำเร็จ · {error}')
                return
        self.bindings = dict(bindings)
        self.show_keys()
        if self.session.running:
            self.register_hotkeys()
        self.refresh()

    def on_hotkey(self, name):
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

    def busy(self):
        return self.session.active()

    def shutdown(self):
        self.stop()
        self.hotkeys.close()
        self.overlay.close()
