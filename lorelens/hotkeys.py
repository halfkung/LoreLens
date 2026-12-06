"""System-wide shortcuts registered with the Windows RegisterHotKey API.

Windows delivers WM_HOTKEY to LoreLens when the user presses a registered combination, even while the game has
focus. This is not a keyboard hook: LoreLens sees no other keys, and it never sends or simulates input.
"""
import ctypes
import sys
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication, QObject, Qt, Signal
from PySide6.QtGui import QKeySequence

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
DEFAULT_HOTKEYS = {'translate': 'Ctrl+Alt+T', 'auto': 'Ctrl+Alt+A', 'toggle': 'Ctrl+Alt+H', 'region': 'Ctrl+Alt+R'}
HOTKEY_NAMES = {'translate': 'แปลซับตอนนี้', 'auto': 'เปิด/ปิดแปลอัตโนมัติ', 'toggle': 'ซ่อน/แสดงซับไทย',
                'region': 'เลือกบริเวณซับใหม่'}


def native_hotkey(text):
    """Translate a shortcut such as 'Ctrl+Alt+T' into RegisterHotKey modifiers and a virtual-key code."""
    sequence = QKeySequence(text)
    if sequence.count() != 1:
        raise ValueError('ปุ่มลัดต้องเป็นปุ่มเดียวพร้อม Ctrl หรือ Alt')
    combination = sequence[0]
    key = combination.key()
    modifiers = combination.keyboardModifiers()
    native = 0
    if modifiers & Qt.KeyboardModifier.ControlModifier:
        native |= MOD_CONTROL
    if modifiers & Qt.KeyboardModifier.AltModifier:
        native |= MOD_ALT
    if modifiers & Qt.KeyboardModifier.ShiftModifier:
        native |= MOD_SHIFT
    if modifiers & Qt.KeyboardModifier.MetaModifier:
        native |= MOD_WIN
    # Shift alone would take an ordinary character away from chat and every other app.
    if not native & (MOD_CONTROL | MOD_ALT | MOD_WIN):
        raise ValueError('ปุ่มลัดต้องมี Ctrl หรือ Alt')
    value = key.value if hasattr(key, 'value') else int(key)
    if Qt.Key.Key_A.value <= value <= Qt.Key.Key_Z.value:
        return native, ord('A') + value - Qt.Key.Key_A.value
    if Qt.Key.Key_0.value <= value <= Qt.Key.Key_9.value:
        return native, ord('0') + value - Qt.Key.Key_0.value
    if Qt.Key.Key_F1.value <= value <= Qt.Key.Key_F12.value:
        return native, 0x70 + value - Qt.Key.Key_F1.value
    raise ValueError('ใช้ได้เฉพาะตัวอักษร A-Z ตัวเลข 0-9 หรือ F1-F12')


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    def nativeEventFilter(self, event_type, message):
        # Qt reports thread messages, which is how hotkeys registered without a window arrive, as
        # "windows_generic_MSG" in Qt 6; the dispatcher name is accepted too.
        address = int(message)
        if address and bytes(event_type) in (b'windows_generic_MSG', b'windows_dispatcher_MSG'):
            msg = wintypes.MSG.from_address(address)
            if msg.message == WM_HOTKEY and self.owner.handle(int(msg.wParam)):
                return True, 0
        return False, 0


class GlobalHotkeys(QObject):
    triggered = Signal(str)

    def __init__(self, parent=None, user32=None):
        super().__init__(parent)
        if user32 is None and sys.platform == 'win32':
            user32 = ctypes.WinDLL('user32', use_last_error=True)
        self.user32 = user32
        self.ids = {}
        self.filter = None
        self.base = 0xB000

    def available(self):
        return self.user32 is not None

    def register(self, bindings):
        """Register name -> shortcut pairs. Returns name -> error message for the ones that failed."""
        self.unregister()
        errors = {}
        if self.user32 is None:
            return {name: 'ปุ่มลัดทั้งระบบใช้ได้เฉพาะบน Windows' for name in bindings}
        if self.filter is None:
            self.filter = _Filter(self)
            QCoreApplication.instance().installNativeEventFilter(self.filter)
        for offset, (name, text) in enumerate(bindings.items()):
            try:
                modifiers, key = native_hotkey(text)
            except ValueError as error:
                errors[name] = str(error)
                continue
            identifier = self.base + offset
            if self.user32.RegisterHotKey(None, identifier, modifiers | MOD_NOREPEAT, key):
                self.ids[identifier] = name
            else:
                errors[name] = f'{text} ถูกโปรแกรมอื่นใช้อยู่ เลือกปุ่มลัดอื่น'
        return errors

    def unregister(self):
        for identifier in list(self.ids):
            self.user32.UnregisterHotKey(None, identifier)
        self.ids.clear()

    def handle(self, identifier):
        name = self.ids.get(identifier)
        if name is None:
            return False
        self.triggered.emit(name)
        return True

    def close(self):
        self.unregister()
        if self.filter is not None:
            QCoreApplication.instance().removeNativeEventFilter(self.filter)
            self.filter = None
