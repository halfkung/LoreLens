"""The แปลสด tab: translate the game's subtitles while playing."""
import html
import sqlite3
from datetime import date
from urllib.parse import urlsplit

from PySide6.QtCore import QEventLoop, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFrame, QGridLayout, QHBoxLayout, QKeySequenceEdit, QLabel,
    QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from .core import LocalClient
from .hotkeys import DEFAULT_HOTKEYS, HOTKEY_NAMES, GlobalHotkeys, native_hotkey
from .live import LiveSession, global_area, grab_area, screen_area, screen_named
from .overlay import FONT_SIZES, CaptionOverlay
from .screen_picker import pick_screen_region

NOTICE_VERSION = 1
SIZE_LABELS = {'small': 'เล็ก', 'medium': 'กลาง', 'large': 'ใหญ่'}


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
        self.resize(620, 480)
        layout = QVBoxLayout(self)
        self.notice = QLabel(notice_html(name, profile))
        self.notice.setWordWrap(True)
        self.notice.setTextFormat(Qt.TextFormat.RichText)
        self.notice.setOpenExternalLinks(True)
        layout.addWidget(self.notice, 1)
        self.accept_risk = QCheckBox('ฉันอ่านนโยบายของเกมแล้ว และยอมรับความเสี่ยงต่อบัญชีเกมของฉันเอง')
        layout.addWidget(self.accept_risk)
        self.buttons = QDialogButtonBox()
        self.confirm = self.buttons.addButton('เปิดแปลสด', QDialogButtonBox.ButtonRole.AcceptRole)
        self.buttons.addButton('ยกเลิก', QDialogButtonBox.ButtonRole.RejectRole)
        self.confirm.setEnabled(False)
        self.accept_risk.toggled.connect(self.confirm.setEnabled)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)


class LivePanel(QWidget):
    state = Signal(str)
    consent_dialog = LiveConsentDialog

    def __init__(self, journal, model_source, profile_source, parent=None):
        super().__init__(parent)
        self.journal = journal
        self.model_source = model_source
        self.profile_source = profile_source
        self.game = None
        self.game_name = ''
        self.profile = {}
        self.region = None
        self.overlay_settings = {'position': None, 'size': 'medium'}
        self.session = LiveSession(self.grab, self.make_job, self.warm_job, self)
        self.overlay = CaptionOverlay()
        self.overlay.moved.connect(self.save_overlay_position)
        self.hotkeys = GlobalHotkeys(self)
        self.hotkeys.triggered.connect(self.on_hotkey)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 9, 0, 0)
        layout.setSpacing(11)
        intro = QLabel('เลือกบริเวณซับบนจอครั้งเดียว แล้วกดเริ่มแปลสด ระหว่างเล่นกดปุ่มลัดเพื่อแปลซับ '
                       'หรือเปิดแปลอัตโนมัติให้แปลเมื่อซับเปลี่ยน ซับไทยจะลอยเหนือซับเดิมบนเกม')
        intro.setWordWrap(True)
        layout.addWidget(intro)

        card = QFrame()
        card.setObjectName('surface')
        grid = QGridLayout(card)
        grid.setContentsMargins(15, 11, 15, 13)
        grid.setHorizontalSpacing(10)
        heading = QLabel('ความพร้อม')
        heading.setObjectName('heading')
        grid.addWidget(heading, 0, 0, 1, 3)
        grid.addWidget(QLabel('บริเวณซับบนจอ'), 1, 0)
        self.region_label = QLabel()
        self.region_label.setWordWrap(True)
        grid.addWidget(self.region_label, 1, 1)
        self.pick = QPushButton('เลือกบริเวณซับบนจอ')
        self.pick.setToolTip('หน้าต่าง LoreLens จะย่อลง แล้วจอจะหยุดภาพให้ลากกรอบรอบซับในเกม')
        self.pick.clicked.connect(self.pick_region)
        grid.addWidget(self.pick, 1, 2)
        grid.addWidget(QLabel('การยืนยันความเสี่ยง'), 2, 0)
        self.consent_label = QLabel()
        self.consent_label.setWordWrap(True)
        grid.addWidget(self.consent_label, 2, 1)
        self.revoke = QPushButton('ยกเลิกการยืนยัน')
        self.revoke.clicked.connect(self.revoke_consent)
        grid.addWidget(self.revoke, 2, 2)
        tip = QLabel('ตั้งเกมเป็นโหมด Borderless หรือ Windowed ซับไทยจึงจะลอยทับเกมได้ '
                     'และอย่าวางหน้าต่าง LoreLens ทับบริเวณซับ')
        tip.setWordWrap(True)
        grid.addWidget(tip, 3, 0, 1, 3)
        grid.setColumnStretch(1, 1)
        layout.addWidget(card)

        row = QHBoxLayout()
        self.start_button = QPushButton('เริ่มแปลสด')
        self.start_button.setObjectName('primary')
        self.start_button.clicked.connect(self.toggle_running)
        row.addWidget(self.start_button, 2)
        self.now = QPushButton('แปลตอนนี้')
        self.now.clicked.connect(self.session.translate_now)
        row.addWidget(self.now)
        self.auto = QPushButton('แปลอัตโนมัติ')
        self.auto.setCheckable(True)
        self.auto.toggled.connect(self.session.set_auto)
        row.addWidget(self.auto)
        self.scene = QPushButton('เริ่มฉากใหม่')
        self.scene.setToolTip('ล้างบรรทัดก่อนหน้าที่ส่งเป็นบริบท')
        self.scene.clicked.connect(self.new_scene)
        row.addWidget(self.scene)
        layout.addLayout(row)

        row = QHBoxLayout()
        self.show_overlay = QCheckBox('แสดงซับไทยลอยบนเกม')
        self.show_overlay.setChecked(True)
        self.show_overlay.toggled.connect(self.overlay_visibility_changed)
        row.addWidget(self.show_overlay)
        row.addWidget(QLabel('ขนาดตัวอักษร'))
        self.font_size = QComboBox()
        for key in FONT_SIZES:
            self.font_size.addItem(SIZE_LABELS[key], key)
        self.font_size.setCurrentIndex(1)
        self.font_size.currentIndexChanged.connect(self.font_size_changed)
        row.addWidget(self.font_size)
        self.adjust = QPushButton('จัดตำแหน่งซับไทย')
        self.adjust.setCheckable(True)
        self.adjust.toggled.connect(self.adjust_overlay)
        row.addWidget(self.adjust)
        self.reset_position = QPushButton('ตำแหน่งเริ่มต้น')
        self.reset_position.clicked.connect(self.reset_overlay_position)
        row.addWidget(self.reset_position)
        row.addStretch(1)
        layout.addLayout(row)

        keys = QFrame()
        keys.setObjectName('surface')
        key_grid = QGridLayout(keys)
        key_grid.setContentsMargins(15, 11, 15, 13)
        heading = QLabel('ปุ่มลัด (ใช้ได้ขณะเล่นเกม)')
        heading.setObjectName('heading')
        key_grid.addWidget(heading, 0, 0, 1, 3)
        self.key_edits = {}
        saved = journal.hotkeys() if journal is not None else {}
        for index, name in enumerate(DEFAULT_HOTKEYS, start=1):
            key_grid.addWidget(QLabel(HOTKEY_NAMES[name]), index, 0)
            edit = QKeySequenceEdit(saved.get(name, DEFAULT_HOTKEYS[name]))
            edit.setMaximumSequenceLength(1)
            self.key_edits[name] = edit
            key_grid.addWidget(edit, index, 1)
        self.save_keys = QPushButton('ใช้ปุ่มลัดนี้')
        self.save_keys.clicked.connect(self.save_hotkeys)
        key_grid.addWidget(self.save_keys, 1, 2)
        self.default_keys = QPushButton('ค่าเริ่มต้น')
        self.default_keys.clicked.connect(self.restore_hotkeys)
        key_grid.addWidget(self.default_keys, 2, 2)
        self.key_status = QLabel('ปุ่มลัดเริ่มทำงานเมื่อกดเริ่มแปลสด และหยุดเมื่อหยุดแปลสด')
        self.key_status.setWordWrap(True)
        key_grid.addWidget(self.key_status, 4, 0, 1, 3)
        key_grid.setColumnStretch(1, 1)
        layout.addWidget(keys)

        output = QFrame()
        output.setObjectName('surface')
        results = QVBoxLayout(output)
        results.setContentsMargins(15, 11, 15, 13)
        heading = QLabel('ซับล่าสุด')
        heading.setObjectName('heading')
        results.addWidget(heading)
        self.thai = QPlainTextEdit()
        self.thai.setObjectName('thaiOutput')
        self.thai.setReadOnly(True)
        self.thai.setAccessibleName('คำแปลภาษาไทยล่าสุด')
        self.thai.setPlaceholderText('คำแปลจากเกมจะแสดงที่นี่ด้วย เหมาะกับคนที่มีจอที่สอง')
        results.addWidget(self.thai, 2)
        self.source = QPlainTextEdit()
        self.source.setReadOnly(True)
        self.source.setAccessibleName('ต้นฉบับที่โมเดลอ่านได้')
        self.source.setPlaceholderText('ต้นฉบับที่โมเดลอ่านได้')
        results.addWidget(self.source, 1)
        layout.addWidget(output, 1)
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

    def refresh(self, *_):
        running = self.session.running
        if self.region is None:
            self.region_label.setText('ยังไม่ได้เลือก')
        else:
            screen = screen_named(self.region[0])
            if screen is None:
                self.region_label.setText('ไม่พบจอที่เลือกไว้ เลือกบริเวณซับใหม่')
            else:
                area = screen_area(screen, self.region[1])
                ratio = screen.devicePixelRatio()
                self.region_label.setText(f'{screen.name()} · {round(area.width() * ratio)}×'
                                          f'{round(area.height() * ratio)} พิกเซล')
        consent = self.consent()
        self.consent_label.setText(f'ยืนยันแล้วเมื่อ {consent["date"]}' if consent else
                                   'ยังไม่ยืนยัน จะถามเมื่อกดเริ่มแปลสดครั้งแรก')
        self.revoke.setEnabled(consent is not None and not running)
        self.pick.setEnabled(not running and self.journal is not None)
        self.start_button.setText('หยุดแปลสด' if running else 'เริ่มแปลสด')
        self.now.setEnabled(running)
        self.auto.setEnabled(running)
        self.adjust.setEnabled(self.region is not None)
        self.reset_position.setEnabled(self.region is not None and self.overlay_settings['position'] is not None)
        if not running:
            self.state.emit('แปลสดปิดอยู่')
        elif self.session.auto:
            self.state.emit('แปลสดเปิดอยู่ · แปลอัตโนมัติ')
        else:
            self.state.emit('แปลสดเปิดอยู่ · กดปุ่มลัดเพื่อแปล')
        if not running and not self.status.text():
            self.status.setText('เลือกบริเวณซับบนจอ แล้วกดเริ่มแปลสด')

    # Region and overlay
    def pick_region(self):
        window = self.window()
        window.showMinimized()
        self.wait(350)
        try:
            chosen = pick_screen_region()
        finally:
            window.showNormal()
            window.activateWindow()
        if chosen is None:
            self.status.setText('ยกเลิกการเลือกบริเวณซับ')
            return
        try:
            self.journal.set_live_region(self.game, *chosen)
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(f'จำบริเวณซับไม่สำเร็จ · {error}')
            return
        self.region = chosen
        self.update_overlay_target()
        self.status.setText('จำบริเวณซับแล้ว กดเริ่มแปลสดได้เลย')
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
        self.adjust.setText('จัดตำแหน่งเสร็จ' if enabled else 'จัดตำแหน่งซับไทย')
        self.update_overlay_target()
        self.overlay.set_adjusting(enabled)
        if enabled:
            self.status.setText('ลากกรอบซับไทยไปวางตรงที่ต้องการ แล้วกดจัดตำแหน่งเสร็จ')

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
            self.status.setText('เลือกบริเวณซับบนจอก่อน')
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
        self.source.setPlainText(result.source)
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
    def hotkey_bindings(self):
        return {name: edit.keySequence().toString() for name, edit in self.key_edits.items()}

    def register_hotkeys(self):
        bindings = self.hotkey_bindings()
        errors = self.hotkeys.register(bindings)
        if errors:
            self.key_status.setText(' · '.join(f'{HOTKEY_NAMES[name]}: {message}' for name, message in errors.items()))
        else:
            self.key_status.setText('ปุ่มลัดพร้อม · ' + ' · '.join(
                f'{bindings[name]} {HOTKEY_NAMES[name]}' for name in bindings))

    def save_hotkeys(self):
        bindings = self.hotkey_bindings()
        for name, text in bindings.items():
            try:
                native_hotkey(text)
            except ValueError as error:
                self.key_status.setText(f'{HOTKEY_NAMES[name]}: {error}')
                return
        if len(set(bindings.values())) != len(bindings):
            self.key_status.setText('ปุ่มลัดแต่ละอย่างต้องไม่ซ้ำกัน')
            return
        if self.journal is not None:
            try:
                self.journal.set_hotkeys(bindings)
            except sqlite3.Error as error:
                self.key_status.setText(f'บันทึกปุ่มลัดไม่สำเร็จ · {error}')
                return
        if self.session.running:
            self.register_hotkeys()
        else:
            self.key_status.setText('บันทึกปุ่มลัดแล้ว จะเริ่มทำงานเมื่อกดเริ่มแปลสด')

    def restore_hotkeys(self):
        for name, edit in self.key_edits.items():
            edit.setKeySequence(DEFAULT_HOTKEYS[name])
        self.save_hotkeys()

    def on_hotkey(self, name):
        if name == 'translate':
            self.session.translate_now()
        elif name == 'auto':
            self.session.set_auto(not self.session.auto)
        elif name == 'toggle':
            hidden = self.overlay.toggle_hidden()
            self.status.setText('ซ่อนซับไทยแล้ว' if hidden else 'แสดงซับไทยแล้ว')

    def busy(self):
        return self.session.active()

    def shutdown(self):
        self.stop()
        self.hotkeys.close()
        self.overlay.close()
