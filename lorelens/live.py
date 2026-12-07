"""Live caption mode: read the user-selected screen area, notice new subtitles and translate them locally.

Only the pixels of the chosen area are read, through the standard desktop capture Qt provides (the same path
screen sharing uses). Nothing touches the game process, its memory, files, network traffic or input. Captured
frames stay in memory and are never written to disk.
"""
import ctypes
import json
import sys
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter
from PySide6.QtCore import QObject, QRect, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QImage

from .core import RecentLines, caption_fingerprint, render_screenshot, same_caption
from .task import BackgroundTask

# Subtitle text is drawn bright with a dark outline, shadow or backing so players can read it over any scene.
# The mask keeps bright pixels that sit next to a strong contrast, which ignores most of a moving background.
# Measured on synthetic 30 px subtitles over freshly randomized dark, mid-tone and bright backgrounds:
# the same line differed by at most 0.007 of its mask, one changed letter by at least 0.014.
TEXT_LEVEL = 180
EDGE_LEVEL = 100
CHANGE_RATIO = 0.010
MIN_PIXELS = 12
# Bright, moving scenery leaks into the mask: over blurred blocks up to 230 bright, the same line differed by up
# to 0.49 of its mask, while the next line always differed by at least 1.27 (30 synthetic AION-style lines,
# 1459x184). A change this large is a different subtitle for certain: it is translated without waiting out the
# back-off for repeated reads, and the old Thai caption is taken down at once instead of staying over new text.
CLEAR_CHANGE = 0.8
TYPING_REACH = 8  # device pixels; see caption_growing


class DiagnosticsLog:
    """Opt-in local log of live-mode numbers, one JSON object per line. Only timings, change ratios and
    decisions are written: no images, no subtitle text, no game data."""

    def __init__(self, path):
        self.path = Path(path)
        self.file = None
        self.failed = False

    def __call__(self, event, fields):
        if self.failed:
            return
        try:
            if self.file is None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.file = self.path.open('a', encoding='utf-8')
            self.file.write(json.dumps({'t': round(time.time(), 3), 'event': event, **fields}) + '\n')
            self.file.flush()
        except OSError:
            self.failed = True

    def close(self):
        if self.file is not None:
            self.file.close()
            self.file = None


def screen_named(name):
    for screen in QGuiApplication.screens():
        if screen.name() == name:
            return screen
    return None


def screen_of_window(hwnd):
    """The screen showing most of a window, or None. Qt on Windows keeps each screen's native top-left corner
    (a 125% screen at -1920,0 reports a 1536x960 geometry at -1920,0), so the monitor's corner identifies it."""
    if sys.platform != 'win32' or not hwnd:
        return None

    class MonitorInfo(ctypes.Structure):
        _fields_ = [('cbSize', ctypes.c_ulong), ('rcMonitor', ctypes.c_long * 4), ('rcWork', ctypes.c_long * 4),
                    ('dwFlags', ctypes.c_ulong)]

    try:
        user32 = ctypes.windll.user32
        user32.MonitorFromWindow.restype = ctypes.c_void_p
        user32.MonitorFromWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        monitor = user32.MonitorFromWindow(ctypes.c_void_p(int(hwnd)), 2)  # MONITOR_DEFAULTTONEAREST
        info = MonitorInfo()
        info.cbSize = ctypes.sizeof(MonitorInfo)
        if not monitor or not user32.GetMonitorInfoW(ctypes.c_void_p(monitor), ctypes.byref(info)):
            return None
    except (AttributeError, OSError, ValueError):
        return None
    left, top, right, bottom = info.rcMonitor
    for screen in QGuiApplication.screens():
        geometry = screen.geometry()
        if (geometry.x(), geometry.y()) == (left, top):
            return screen
    for screen in QGuiApplication.screens():
        geometry, ratio = screen.geometry(), screen.devicePixelRatio()
        if (round(geometry.width() * ratio), round(geometry.height() * ratio)) == (right - left, bottom - top):
            return screen
    return None


def screen_area(screen, region):
    """The region (fractions of the screen) as a rectangle in the screen's own logical coordinates."""
    geometry = screen.geometry()
    left, top, right, bottom = region
    x, y = round(left * geometry.width()), round(top * geometry.height())
    return QRect(x, y, max(1, round(right * geometry.width()) - x), max(1, round(bottom * geometry.height()) - y))


def global_area(screen, region):
    return screen_area(screen, region).translated(screen.geometry().topLeft())


def qimage_to_pil(image):
    image = image.convertToFormat(QImage.Format.Format_RGB888)
    data = bytes(image.constBits())
    return Image.frombuffer('RGB', (image.width(), image.height()), data, 'raw', 'RGB',
                            image.bytesPerLine(), 1).copy()


def grab_area(screen, region):
    """Capture the area in device pixels. Coordinates are relative to the screen, verified at 100% and 125%."""
    area = screen_area(screen, region)
    pixmap = screen.grabWindow(0, area.x(), area.y(), area.width(), area.height())
    if pixmap.isNull():
        raise OSError('จับภาพหน้าจอไม่ได้')
    return qimage_to_pil(pixmap.toImage())


def caption_mask(image):
    """Text-like pixels: bright, with a sharp edge within 2 px.

    The 5x5 edge filters are run only on the box around bright pixels (plus their 2 px reach), which gives the
    same mask: dark pixels are never text. It runs on the GUI thread four times a second; at 2175x358 the whole
    area took about 61 ms, the box 2.6 ms over dark scenery and 47 ms over bright scenery."""
    if image is None:
        return None
    gray = image.convert('L')
    bright = gray.point(lambda value: 255 if value >= TEXT_LEVEL else 0)
    box = bright.getbbox()
    if box is None:
        return bright
    reach = 2
    left, top = max(box[0] - reach, 0), max(box[1] - reach, 0)
    part = gray.crop((left, top, min(box[2] + reach, gray.width), min(box[3] + reach, gray.height)))
    spread = ImageChops.subtract(part.filter(ImageFilter.MaxFilter(5)), part.filter(ImageFilter.MinFilter(5)))
    edges = Image.new('L', gray.size, 0)
    edges.paste(spread.point(lambda value: 255 if value >= EDGE_LEVEL else 0), (left, top))
    return ImageChops.multiply(bright, edges)


def mask_pixels(mask):
    return 0 if mask is None else mask.histogram()[255]


def caption_changed(first, second):
    """True when the text-like pixels differ enough to be a different subtitle (or one appeared or vanished)."""
    if first is None or second is None:
        return (first is None) != (second is None)
    if first.size != second.size:
        return True
    largest = max(mask_pixels(first), mask_pixels(second))
    if largest < MIN_PIXELS:
        return False
    difference = ImageChops.difference(first, second).histogram()[255]
    return difference >= MIN_PIXELS and difference / largest > CHANGE_RATIO


def change_ratio(first, second):
    """Differing text-like pixels as a share of the larger mask (0 = same, above 1 = mostly different)."""
    largest = max(mask_pixels(first), mask_pixels(second))
    if largest < MIN_PIXELS:
        return 0.0
    return ImageChops.difference(first, second).histogram()[255] / largest


def mask_ratio(first, second):
    """change_ratio, or infinity when one side is missing or the sizes differ."""
    if first is None or second is None or first.size != second.size:
        return float('inf')
    return change_ratio(first, second)


def clearly_new(first, second):
    """True when the subtitle is certainly another one, not the same line over moving scenery."""
    if first is None or second is None or first.size != second.size:
        return caption_changed(first, second)
    return change_ratio(first, second) >= CLEAR_CHANGE


def caption_growing(earlier, later):
    """True while text is still being typed out: the text reaches further left, right, up or down than before.

    Counting gained pixels alone mistook bright scenery sliding behind the same line for typing (up to 242 of
    270 looks on one synthetic background), which held the translation back for seconds. Typing stretches the
    edge of the text by a letter or a new row; over the same backgrounds the edge never moved by TYPING_REACH,
    while two more letters stretched it in 91 of 94 cases (left-aligned and centred, 30 px text).
    """
    if earlier is None or later is None or earlier.size != later.size:
        return False
    if ImageChops.subtract(later, earlier).histogram()[255] < MIN_PIXELS:
        return False
    before, after = earlier.getbbox(), later.getbbox()
    if after is None:
        return False
    if before is None:
        return True
    reach = TYPING_REACH
    return (after[0] <= before[0] - reach or after[1] <= before[1] - reach
            or after[2] >= before[2] + reach or after[3] >= before[3] + reach)


def source_matches(source, shown):
    return bool(shown) and normalized(source) == shown


def looks_black(image):
    return image.convert('L').getextrema()[1] <= 10


def normalized(text):
    return ' '.join(text.split()).casefold()


READY_MESSAGE = 'แปลสดพร้อมใช้ · กดปุ่มลัดเพื่อแปลซับ หรือเปิดแปลอัตโนมัติ'


class LiveSession(QObject):
    """Translate the subtitle area on request or whenever it changes, one model request at a time.

    `grab()` returns the current area as a PIL image on the GUI thread. `make_job(image_bytes, recent)` and
    `warm(first)` are called on the GUI thread and return callables that run in a worker thread: the first produces
    a TranslationResult, the second loads the model (and on `first`, when live mode starts, runs it once so the
    GPU is ready before the first subtitle).
    """
    shown = Signal(object, float, bool)
    cleared = Signal()
    superseded = Signal()  # a new line is on screen: keep the old Thai caption, dimmed, until its translation
    status = Signal(str)
    waiting = Signal(str)  # short notice for the bar over the game while the model is slow to answer
    busy = Signal(bool)
    auto_changed = Signal(bool)
    running_changed = Signal(bool)
    paused_changed = Signal(bool)
    connection_failed = Signal(str)

    # Measured end to end against a moving test scene with local gemma4:e2b (docs/STATUS.md): a 250 ms look
    # finds a new line sooner, and capping the back-off keeps a changed word from waiting long.
    tick_ms = 250
    max_wait_ms = 1200
    typing_wait_ms = 4000
    settle_ms = 100  # second look soon after a change, instead of a full tick later
    min_gap_ms = 800
    max_gap_ms = 4000  # a line confirmed again over moving scenery; a clearly new line never waits for it
    warm_ms = 90_000
    slow_wait_s = 8  # say that the model is still working once a request takes this long
    error_limit = 3
    dark_ticks_hint = 10

    def __init__(self, grab, make_job, warm=None, parent=None, *, can_capture=lambda: True):
        super().__init__(parent)
        self.grab = grab
        self.make_job = make_job
        self.warm = warm
        self.can_capture = can_capture
        self.recent = RecentLines()
        self.running = False
        self.auto = False
        self.paused = False
        self.generation = 0
        self.worker = None
        self.warmer = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.warm_timer = QTimer(self)
        self.warm_timer.timeout.connect(self.keep_warm)
        self.busy_since = None
        self.warming_since = None  # the first warm-up of a start is running
        self.wait_timer = QTimer(self)
        self.wait_timer.setInterval(1000)
        self.wait_timer.timeout.connect(self.report_wait)
        # Optional diagnostics: trace(event, fields) receives numbers only (timings, change ratios, decisions),
        # never images or text, so thresholds can be tuned against a real game.
        self.trace = None
        self.reset()

    def note(self, event, **fields):
        if self.trace is not None:
            self.trace(event, fields)

    def reset(self):
        self.pending = None
        self.reference = None
        self.candidate = None
        self.change_since = 0.0
        self.last_request = float('-inf')
        self.gap_ms = self.min_gap_ms
        self.last_result = None
        self.last_fingerprint = None
        self.shown_source = None
        self.dropped = False
        self.pending_ratio = 0.0
        self.errors = 0
        self.dark_ticks = 0

    def active(self):
        return self.worker is not None or self.warmer is not None

    def start(self, *, paused=False):
        if self.running:
            return
        self.running = True
        self.paused = paused
        self.generation += 1
        self.reset()
        self.recent.clear()
        self.running_changed.emit(True)
        self.status.emit(READY_MESSAGE)
        if self.warm is not None:
            self.keep_warm(first=True)
            self.warm_timer.start(self.warm_ms)

    def stop(self):
        if not self.running:
            return
        self.running = False
        self.paused = False
        self.generation += 1
        self.timer.stop()
        self.warm_timer.stop()
        self.wait_timer.stop()
        self.warming_since = None
        self.pending = None
        if self.auto:
            self.auto = False
            self.auto_changed.emit(False)
        self.cleared.emit()
        self.running_changed.emit(False)
        self.status.emit('หยุดแปลสดแล้ว')

    def set_auto(self, enabled):
        enabled = bool(enabled) and self.running
        if enabled == self.auto:
            self.auto_changed.emit(self.auto)
            return
        self.auto = enabled
        self.candidate = None
        if enabled:
            self.errors = 0
            if not self.paused:
                self.timer.start(self.tick_ms)
            self.status.emit('แปลอัตโนมัติเมื่อซับเปลี่ยน')
        else:
            self.timer.stop()
            self.pending = None
            self.status.emit('ปิดแปลอัตโนมัติ · ยังกดปุ่มลัดเพื่อแปลได้')
        self.auto_changed.emit(enabled)

    def new_scene(self):
        self.recent.clear()
        self.area_changed()

    def area_changed(self):
        # A new subtitle area: compare and reuse nothing from the old one.
        self.generation += 1
        self.reset()
        self.cleared.emit()

    def set_paused(self, paused):
        if not self.running or self.paused == paused:
            return
        self.paused = paused
        self.area_changed()
        if paused:
            self.timer.stop()
        elif self.auto:
            self.timer.start(self.tick_ms)
        self.paused_changed.emit(paused)

    def keep_warm(self, first=False):
        if not self.running or self.warm is None or self.warmer is not None:
            return
        try:
            job = self.warm(first)
        except (ValueError, OSError, RuntimeError) as error:
            self.status.emit(f'เตรียมโมเดลไม่สำเร็จ · {error}')
            return
        self.warmer = BackgroundTask(job, self)
        generation = self.generation
        if first:
            self.warming_since = time.monotonic()
            self.wait_timer.start()
            self.warmer.ready.connect(self.warm_ready)
        self.warmer.failed.connect(lambda message: self.warm_failed(message, generation))
        self.warmer.connection_failed.connect(lambda message: self.report_connection_failure(message, generation))
        self.warmer.finished.connect(self.warm_finished)
        self.warmer.start()

    def warm_ready(self, _result):
        waited = time.monotonic() - self.warming_since if self.warming_since is not None else 0.0
        self.warming_since = None  # `finished` comes later; the wait notice must not fire in between
        if self.worker is None:
            self.wait_timer.stop()
        if self.running and self.worker is None and waited >= self.slow_wait_s:
            # The slow-wait notice was showing; say that the wait is over.
            self.status.emit(READY_MESSAGE)
            self.waiting.emit('โมเดลพร้อมแล้ว')

    def warm_failed(self, message, generation):
        if generation == self.generation:
            self.status.emit(f'เตรียมโมเดลไม่สำเร็จ · {message}')

    def warm_finished(self):
        self.warmer.deleteLater()
        self.warmer = None
        self.warming_since = None
        if self.worker is None:
            self.wait_timer.stop()

    def report_wait(self):
        """Once a request has taken long, say so every second: the first request after a graphics driver update
        can take a minute or two, and silence looks like the app has stopped working."""
        now = time.monotonic()
        if self.worker is not None and self.busy_since is not None:
            seconds = int(now - self.busy_since)
        elif self.warming_since is not None:
            seconds = int(now - self.warming_since)
        else:
            self.wait_timer.stop()
            return
        if seconds < self.slow_wait_s:
            return
        self.status.emit(f'ยังรอโมเดลอยู่ {seconds} วินาที · ครั้งแรกหลังติดตั้งหรืออัปเดตไดรเวอร์การ์ดจอ '
                         'อาจนาน 1–2 นาที ครั้งต่อไปจะเร็วขึ้น')
        self.waiting.emit(f'รอโมเดล {seconds} วิ · ครั้งแรกหลังอัปเดตไดรเวอร์อาจนาน 1–2 นาที')

    def capture(self):
        try:
            return self.grab()
        except (OSError, ValueError) as error:
            self.status.emit(f'จับภาพบริเวณซับไม่ได้ · {error}')
            return None

    def translate_now(self):
        """Hotkey: translate the area once. The same subtitle again reuses the result without the model."""
        if not self.running or self.paused or not self.can_capture():
            return
        image = self.capture()
        if image is None:
            return
        if looks_black(image):
            self.area_changed()
            self.status.emit('บริเวณซับเป็นสีดำทั้งหมด ถ้าเกมอยู่ในโหมด Fullscreen ให้เปลี่ยนเป็น Borderless')
            return
        data = render_screenshot(image)
        fingerprint = caption_fingerprint(data)
        mask = caption_mask(image)
        if caption_changed(self.reference, mask):
            self.generation += 1
            self.pending = None
        self.reference = mask
        self.candidate = None
        self.dropped = False
        if self.last_result is not None and same_caption(fingerprint, self.last_fingerprint):
            self.shown.emit(self.last_result, 0.0, True)
            self.status.emit('ซับเดิม ใช้คำแปลเดิมโดยไม่ต้องรอโมเดล')
            return
        if self.worker is not None:
            self.pending = image
            self.status.emit('กำลังแปลบรรทัดก่อนหน้า · จะอ่านบรรทัดนี้ต่อทันทีที่เสร็จ')
            self.waiting.emit('กำลังแปลบรรทัดก่อนหน้า · จะอ่านบรรทัดนี้ต่อ')
            return
        self.submit(data, fingerprint)

    def tick(self):
        if not (self.running and self.auto) or self.paused or not self.can_capture():
            return
        began = time.perf_counter()
        image = self.capture()
        grabbed = time.perf_counter()
        decision = self.look(image)
        if self.trace is not None:
            self.note('look', decision=decision, grab_ms=round((grabbed - began) * 1000, 1),
                      look_ms=round((time.perf_counter() - began) * 1000, 1), ratio=self.last_ratio,
                      pixels=self.last_pixels, busy=self.worker is not None)

    def look(self, image):
        """One look at the subtitle area in auto mode. Returns what was decided, for diagnostics."""
        self.last_ratio = None
        self.last_pixels = None
        if image is None:
            self.errors += 1
            if self.errors >= self.error_limit:
                self.set_auto(False)
            return 'no-image'
        if looks_black(image):
            self.dark_ticks += 1
            if self.dark_ticks == self.dark_ticks_hint:
                self.status.emit('บริเวณซับเป็นสีดำนานผิดปกติ ถ้าเกมอยู่ในโหมด Fullscreen ให้เปลี่ยนเป็น Borderless')
        else:
            self.dark_ticks = 0
        mask = caption_mask(image)
        self.last_pixels = mask_pixels(mask)
        ratio = mask_ratio(self.reference, mask)
        self.last_ratio = round(ratio, 3) if ratio != float('inf') else None
        if not caption_changed(self.reference, mask):
            self.candidate = None
            return 'same'
        now = time.monotonic()
        new_line = clearly_new(self.reference, mask)
        if new_line and not self.dropped:
            # Checked on every look: scenery may have started the wait before the new line appeared.
            self.drop_old_caption()
        if self.candidate is None:
            # Look again shortly so text that is still typing out or fading is read once it settles.
            self.candidate = mask
            self.change_since = now
            QTimer.singleShot(self.settle_ms, self.tick)
            return 'new-line' if new_line else 'changed'
        # Scenery moving behind the same text is settled; text still typing out or fading in is not.
        growing = caption_growing(self.candidate, mask)
        settled = not growing and not clearly_new(self.candidate, mask)
        self.candidate = mask
        waited = (now - self.change_since) * 1000
        # A moving background never settles, so give up waiting after a short time, but let text that is
        # still typing out finish first.
        if not settled and (waited < self.max_wait_ms or growing and waited < self.typing_wait_ms):
            return 'typing' if growing else 'settling'
        if mask_pixels(mask) < MIN_PIXELS:
            # The subtitle disappeared: hide the Thai caption without asking the model.
            self.reference = mask
            self.candidate = None
            self.generation += 1
            self.pending = None
            self.last_result = None
            self.last_fingerprint = None
            self.shown_source = None
            self.cleared.emit()
            return 'blank'
        if self.worker is None and not new_line and (now - self.last_request) * 1000 < self.gap_ms:
            return 'gap'
        self.reference = mask
        self.candidate = None
        self.dropped = False
        if self.worker is not None:
            # Keep the translation in flight: unless the line clearly changed (drop_old_caption has discarded it
            # then), it is for the text still on screen, and scenery moving behind it used to throw away result
            # after result. The latest look is read once it returns; the same line read again is not shown twice.
            self.pending = image
            self.pending_ratio = ratio
            return 'queued'
        self.generation += 1
        data = render_screenshot(image)
        self.submit(data, caption_fingerprint(data), ratio)
        return 'sent'

    def drop_old_caption(self):
        """A different subtitle is on screen: the Thai caption and any translation in flight belong to the old one."""
        self.generation += 1
        self.pending = None
        self.shown_source = None
        self.gap_ms = self.min_gap_ms
        self.dropped = True
        self.superseded.emit()

    def submit(self, data, fingerprint, ratio=0.0):
        try:
            job = self.make_job(data, self.recent.snapshot())
        except (ValueError, OSError, RuntimeError) as error:
            self.status.emit(f'เริ่มแปลไม่ได้ · {error}')
            return
        generation = self.generation
        started = time.monotonic()
        self.last_request = started
        self.worker = BackgroundTask(job, self)
        self.worker.ready.connect(lambda result: self.finish(result, started, fingerprint, generation, ratio))
        self.worker.failed.connect(lambda message: self.fail(message, generation))
        self.worker.connection_failed.connect(lambda message: self.report_connection_failure(message, generation))
        self.worker.finished.connect(self.worker_finished)
        self.busy_since = started
        self.wait_timer.start()
        self.busy.emit(True)
        self.worker.start()

    def finish(self, result, started, fingerprint, generation, ratio=0.0):
        if generation != self.generation or self.paused or not self.can_capture():
            self.note('result', kind='discarded', model_s=round(time.monotonic() - started, 3))
            return
        self.errors = 0
        seconds = time.monotonic() - started
        self.note('result', kind='no-text' if result.status == 'no_text' else
                  'same-line' if source_matches(result.source, self.shown_source) else 'shown',
                  model_s=round(seconds, 3))
        if result.status == 'no_text':
            self.last_result = None
            self.last_fingerprint = None
            self.shown_source = None
            self.cleared.emit()
            self.status.emit(f'ไม่พบซับในบริเวณที่เลือก · {seconds:.1f} วินาที')
            return
        self.last_result = result
        self.last_fingerprint = fingerprint
        source = normalized(result.source)
        if source and source == self.shown_source:
            # The background moved but the line is the same: keep the caption and look less often.
            self.gap_ms = min(max(self.gap_ms, 400) * 2, self.max_gap_ms)
            return
        self.gap_ms = self.min_gap_ms
        self.shown_source = source
        last = self.recent.snapshot()[-1:]
        if not last or normalized(last[0]['source']) != source:  # shown again after a flash: not a new line
            self.recent.add(result)
        self.shown.emit(result, seconds, False)

    def report_connection_failure(self, message, generation):
        if generation == self.generation:
            self.connection_failed.emit(message)

    def fail(self, message, generation):
        # A failure counts even when its line has already gone: Ollama failing is not about the line, and
        # auto mode must stop after repeated failures even when subtitles change faster than requests fail.
        if not self.running:
            return
        self.errors += 1
        self.note('result', kind='error')
        self.status.emit(f'แปลไม่สำเร็จ · {message}')
        if self.auto and self.errors >= self.error_limit:
            self.set_auto(False)
            self.status.emit(f'หยุดแปลอัตโนมัติหลังผิดพลาด {self.errors} ครั้งติดกัน · {message}')

    def worker_finished(self):
        self.worker.deleteLater()
        self.worker = None
        self.busy_since = None
        if self.warming_since is None:
            self.wait_timer.stop()
        self.busy.emit(False)
        image, self.pending = self.pending, None
        if self.running and not self.paused and self.can_capture() and image is not None and self.candidate is None:
            self.reference = caption_mask(image)
            self.candidate = None
            self.dropped = False
            data = render_screenshot(image)
            self.submit(data, caption_fingerprint(data), self.pending_ratio)
