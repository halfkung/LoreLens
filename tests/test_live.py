import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from PySide6.QtCore import QRect, QSize
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from lorelens.core import LocalClient, TranslationResult, load_profile, render_screenshot
from lorelens.hotkeys import MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, GlobalHotkeys, native_hotkey
from lorelens.live import LiveSession, caption_changed, caption_growing, caption_mask, looks_black
from lorelens.overlay import caption_geometry, position_fraction
from lorelens.screen_picker import region_from_selection
from lorelens.storage import Journal

WIDTH, HEIGHT = 1400, 150


def scene(text, *, seed=None, style='outline', kind='dark'):
    """A subtitle over a freshly randomized background, like a moving cutscene behind the text."""
    noise = Image.effect_noise((WIDTH, HEIGHT), 100).convert('L')
    if kind == 'dark':
        layer = noise.filter(ImageFilter.GaussianBlur(14)).point(lambda value: value // 2)
    else:
        layer = noise.filter(ImageFilter.GaussianBlur(10)).point(lambda value: min(255, value + 90))
    image = Image.merge('RGB', (layer, layer, layer))
    if text:
        try:
            font = ImageFont.truetype('segoeui.ttf', 30)
        except OSError:
            font = ImageFont.load_default(size=30)
        draw = ImageDraw.Draw(image)
        if style == 'outline':
            draw.text((40, HEIGHT // 2), text, fill='white', font=font, anchor='lm', stroke_width=2, stroke_fill='black')
        else:
            draw.text((42, HEIGHT // 2 + 2), text, fill='black', font=font, anchor='lm')
            draw.text((40, HEIGHT // 2), text, fill='white', font=font, anchor='lm')
    return image


LINE = 'Hold the Bulwark until the Daevas return at dawn.'


class TestCaptionChange(unittest.TestCase):
    def test_moving_background_is_not_a_new_subtitle(self):
        for kind in ('dark', 'bright'):
            for style in ('outline', 'shadow'):
                with self.subTest(kind=kind, style=style):
                    first = caption_mask(scene(LINE, kind=kind, style=style))
                    for _ in range(3):
                        self.assertFalse(caption_changed(first, caption_mask(scene(LINE, kind=kind, style=style))))

    def test_changed_letter_word_line_and_disappearing_text_are_new(self):
        first = caption_mask(scene(LINE))
        for other in (LINE.replace('dawn', 'dawm'), LINE.replace('Bulwark', 'Fortress'),
                      'Then we march for Pandaemonium.', ''):
            with self.subTest(other=other):
                self.assertTrue(caption_changed(first, caption_mask(scene(other))))

    def test_text_typing_out_counts_as_growing_but_a_new_line_does_not(self):
        for length in (8, 20, 35):
            self.assertTrue(caption_growing(caption_mask(scene(LINE[:length])), caption_mask(scene(LINE[:length + 4]))))
        self.assertFalse(caption_growing(caption_mask(scene(LINE)), caption_mask(scene(LINE))))
        self.assertFalse(caption_growing(caption_mask(scene(LINE)), caption_mask(scene('Then we march for Pandaemonium.'))))
        self.assertFalse(caption_growing(None, caption_mask(scene(LINE))))

    def test_bright_scenery_sliding_behind_the_same_line_is_not_typing(self):
        font = ImageFont.truetype('segoeui.ttf', 30)

        def frame(left):
            image = Image.new('RGB', (WIDTH, HEIGHT), (40, 50, 60))
            ImageDraw.Draw(image).rectangle((left, 10, left + 260, HEIGHT - 10), fill=(235, 235, 235))
            image = image.filter(ImageFilter.GaussianBlur(6))
            ImageDraw.Draw(image).text((40, HEIGHT // 2), LINE, fill='white', font=font, anchor='lm',
                                       stroke_width=2, stroke_fill='black')
            return caption_mask(image)
        for left in (-200, 200, 440, 700):
            with self.subTest(left=left):
                self.assertFalse(caption_growing(frame(left), frame(left + 60)))

    def test_empty_areas_and_missing_masks(self):
        self.assertFalse(caption_changed(caption_mask(scene('')), caption_mask(scene(''))))
        self.assertTrue(caption_changed(None, caption_mask(scene(LINE))))
        self.assertFalse(caption_changed(None, None))
        self.assertTrue(caption_changed(caption_mask(scene(LINE)), caption_mask(scene(LINE).crop((0, 0, 900, 150)))))
        self.assertTrue(looks_black(Image.new('RGB', (40, 20), 'black')))
        self.assertFalse(looks_black(scene(LINE)))


class FakeScreen:
    """Frames the session will see, one per capture."""

    def __init__(self, frames):
        self.frames = list(frames)
        self.current = self.frames[0]

    def grab(self):
        if self.frames:
            self.current = self.frames.pop(0)
        return self.current


class TestLiveSession(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QApplication.instance() or QApplication([])

    def make(self, frames, results, *, delay=None):
        screen = FakeScreen(frames)
        self.calls = []
        self.recents = []

        def make_job(image, recent):
            self.calls.append(image)
            self.recents.append(recent)
            outcome = results.pop(0)

            def job():
                if delay is not None:
                    delay.wait(2)
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome
            return job

        session = LiveSession(screen.grab, make_job)
        session.tick_ms = 10
        session.max_wait_ms = 60
        session.min_gap_ms = 0
        self.shown, self.cleared, self.statuses, self.superseded = [], [], [], []
        session.superseded.connect(lambda: self.superseded.append(True))
        session.shown.connect(lambda result, seconds, reused: self.shown.append((result.translation, reused)))
        session.cleared.connect(lambda: self.cleared.append(True))
        session.status.connect(self.statuses.append)
        self.addCleanup(session.stop)
        return session, screen

    def wait_for(self, condition, timeout=5):
        deadline = time.monotonic() + timeout
        while not condition() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(condition())

    def test_hotkey_translates_once_and_reuses_the_same_subtitle(self):
        frame = scene(LINE)
        session, _ = self.make([frame, frame], [TranslationResult(LINE, 'ยึด Bulwark ไว้')])
        session.translate_now()
        self.assertEqual(self.calls, [], 'nothing happens before live mode starts')
        session.start()
        session.translate_now()
        self.wait_for(lambda: session.worker is None and self.shown)
        session.translate_now()
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.shown, [('ยึด Bulwark ไว้', False), ('ยึด Bulwark ไว้', True)])
        self.assertEqual(len(session.recent), 1)

    def test_auto_waits_for_settled_text_then_translates_each_new_line(self):
        typing = scene(LINE[:20])
        frames = [scene('')] * 3 + [typing] + [scene(LINE)] * 12 + \
                 [scene('Then we march for Pandaemonium.')] * 4 + [scene('')] * 4
        results = [TranslationResult(LINE, 'บรรทัดแรก'), TranslationResult('Then we march.', 'บรรทัดสอง')]
        session, screen = self.make(frames, results)
        session.start()
        session.set_auto(True)
        self.wait_for(lambda: not screen.frames and session.worker is None and len(self.cleared) >= 1)
        QTest.qWait(50)
        self.assertEqual([text for text, _ in self.shown], ['บรรทัดแรก', 'บรรทัดสอง'])
        self.assertEqual(len(self.calls), 2, 'the half-typed line and the blank frames never reach the model')
        self.assertEqual(self.recents[1][0]['source'], LINE)
        self.assertTrue(self.cleared, 'the caption hides when the subtitle disappears')

    def test_same_line_over_a_moving_background_does_not_flicker_or_repeat_context(self):
        # The scenery changes the text-like pixels a little, so the area is read again; the model finds the same line.
        frames = [scene(LINE, kind='bright') for _ in range(2)] + [scene(LINE.replace('dawn', 'dawm'))] * 3
        results = [TranslationResult(LINE, 'บรรทัดแรก'), TranslationResult(f' {LINE} ', 'บรรทัดแรก อีกแบบ')]
        session, screen = self.make(frames, results)
        session.start()
        session.translate_now()
        self.wait_for(lambda: session.worker is None and self.shown)
        session.set_auto(True)
        self.wait_for(lambda: len(self.calls) == 2 and session.worker is None)
        self.assertEqual([text for text, _ in self.shown], ['บรรทัดแรก'])
        self.assertEqual(len(session.recent), 1)
        self.assertGreater(session.gap_ms, session.min_gap_ms)

    def test_a_clearly_new_line_dims_the_old_caption_at_once_and_discards_its_late_result(self):
        release = threading.Event()
        second = 'Then we march for Pandaemonium.'
        frames = [scene(LINE)] * 2 + [scene(second)] * 30
        results = [TranslationResult(LINE, 'บรรทัดแรก'), TranslationResult(second, 'บรรทัดสอง')]
        session, screen = self.make(frames, results, delay=release)
        session.min_gap_ms = 5000  # a new line does not wait for the back-off
        session.start()
        session.translate_now()
        self.wait_for(lambda: len(self.calls) == 1)
        session.set_auto(True)
        self.wait_for(lambda: bool(self.superseded))  # old caption dimmed before the new line is translated
        self.assertEqual(self.cleared, [], 'kept, dimmed, so the player can finish reading it')
        release.set()
        self.wait_for(lambda: len(self.calls) == 2 and session.worker is None and self.shown)
        self.assertEqual([text for text, _ in self.shown], ['บรรทัดสอง'], 'the late first line is never shown')
        self.assertEqual([line['source'] for line in session.recent.snapshot()], [second])

    def test_a_small_change_while_translating_keeps_the_translation_in_flight(self):
        release = threading.Event()
        frames = [scene(LINE)] + [scene(LINE.replace('dawn', 'dawm'))] * 30
        results = [TranslationResult(LINE, 'บรรทัดแรก'), TranslationResult(f' {LINE} ', 'อ่านซ้ำ')]
        session, screen = self.make(frames, results, delay=release)
        session.start()
        session.translate_now()
        self.wait_for(lambda: len(self.calls) == 1)
        session.set_auto(True)
        self.wait_for(lambda: session.pending is not None)  # scenery or a letter changed: read again afterwards
        release.set()
        self.wait_for(lambda: len(self.calls) == 2 and session.worker is None)
        self.assertEqual([text for text, _ in self.shown], ['บรรทัดแรก'], 'the first result is shown, once')
        self.assertEqual(self.cleared, [])
        self.assertEqual(len(session.recent), 1)

    def test_scenery_the_model_confirmed_as_the_same_line_is_not_read_again(self):
        # In an AION 2 cutscene 60 of 117 image reads found a line already shown, because the scenery moved.
        same, moved, second = scene(LINE), scene(LINE.replace('dawn', 'dawm')), scene('Then we march for Pandaemonium.')
        frames = [same] + [moved] * 30 + [same] * 30 + [second] * 30
        results = [TranslationResult(LINE, 'หนึ่ง'), TranslationResult(LINE, 'หนึ่ง อ่านซ้ำ'),
                   TranslationResult('Then we march for Pandaemonium.', 'สอง')]
        session, screen = self.make(frames, results)
        session.max_gap_ms = 0  # without the back-off, only what was learned keeps the line from being sent
        session.start()
        session.translate_now()
        self.wait_for(lambda: session.worker is None and self.shown)
        session.set_auto(True)
        self.wait_for(lambda: len(self.calls) == 2 and session.worker is None)
        self.assertGreater(session.noise, 0, 'the change the model confirmed as the same line is learned')
        self.wait_for(lambda: len(self.shown) == 2 and session.worker is None, timeout=8)
        self.assertEqual(len(self.calls), 3, 'the same amount of movement was not sent again; the new line was')
        self.assertEqual(self.calls[2], render_screenshot(second), 'the third read is the new line')
        self.assertEqual([text for text, _ in self.shown], ['หนึ่ง', 'สอง'])
        self.assertEqual(session.noise, 0, 'a new line starts learning again')

    def test_the_same_line_after_a_scene_flash_is_shown_again_without_repeating_context(self):
        session, _ = self.make([scene(LINE)], [TranslationResult(LINE, 'บรรทัดแรก'), TranslationResult(LINE, 'บรรทัดแรก')])
        session.start()
        session.translate_now()
        self.wait_for(lambda: session.worker is None and self.shown)
        session.drop_old_caption()  # e.g. a white flash looked like a new subtitle
        session.last_result = None
        session.translate_now()
        self.wait_for(lambda: session.worker is None and len(self.shown) == 2)
        self.assertEqual(len(session.recent), 1)

    def test_only_the_latest_frame_waits_while_the_model_is_busy(self):
        release = threading.Event()
        first, second, third = scene(LINE), scene('Second line arrives.'), scene('Third line wins.')
        results = [TranslationResult(LINE, 'หนึ่ง'), TranslationResult('Third line wins.', 'สาม')]
        session, screen = self.make([first, second, third], results, delay=release)
        session.start()
        session.translate_now()
        self.wait_for(lambda: len(self.calls) == 1)
        session.translate_now()
        session.translate_now()
        release.set()
        self.wait_for(lambda: len(self.calls) == 2 and session.worker is None)
        self.assertEqual([text for text, _ in self.shown], ['สาม'])
        self.assertEqual(self.recents[1], ())

    def test_blank_discards_inflight_caption_and_queued_frame(self):
        release = threading.Event()
        blank = Image.new('RGB', (300, 60), 'black')
        session, _ = self.make([scene(LINE), scene('Second line.'), blank, blank],
                               [TranslationResult(LINE, 'ซับเก่า')], delay=release)
        session.start()
        session.translate_now()
        session.translate_now()
        self.assertIsNotNone(session.pending)
        session.set_auto(True)
        self.wait_for(lambda: bool(self.cleared))
        release.set()
        self.wait_for(lambda: session.worker is None)
        self.assertIsNone(session.pending)
        self.assertEqual(self.shown, [])
        self.assertEqual(len(session.recent), 0)

    def test_stop_discards_a_late_result_and_errors_stop_auto(self):
        release = threading.Event()
        session, _ = self.make([scene(LINE)], [TranslationResult(LINE, 'ช้าไป')], delay=release)
        session.start()
        session.translate_now()
        self.wait_for(lambda: len(self.calls) == 1)
        session.stop()
        release.set()
        self.wait_for(lambda: session.worker is None)
        self.assertEqual(self.shown, [])

        frames = [scene(f'Line number {index} appears.') for index in range(12)]
        session, _ = self.make(frames, [RuntimeError('offline')] * 12)
        session.start()
        session.set_auto(True)
        self.wait_for(lambda: not session.auto)
        self.assertEqual(len(self.calls), session.error_limit)
        self.assertIn('offline', self.statuses[-1])

    def test_no_text_result_hides_caption_and_black_area_is_reported(self):
        session, _ = self.make([scene(LINE)], [TranslationResult('', '', 'no_text')])
        session.start()
        session.translate_now()
        self.wait_for(lambda: session.worker is None and self.cleared)
        self.assertEqual(self.shown, [])
        session, _ = self.make([Image.new('RGB', (300, 60), 'black')], [])
        session.start()
        session.translate_now()
        self.assertEqual(self.calls, [])
        self.assertIn('Borderless', self.statuses[-1])

    def test_new_scene_clears_context_and_warm_loads_the_model(self):
        loaded = []
        session = LiveSession(lambda: scene(LINE), lambda image, recent: (lambda: TranslationResult(LINE, 'x')),
                              warm=lambda: (lambda: loaded.append(True)))
        self.addCleanup(session.stop)
        session.recent.add(TranslationResult(LINE, 'x'))
        session.new_scene()
        self.assertEqual(len(session.recent), 0)
        session.start()
        self.wait_for(lambda: loaded and session.warmer is None)
        self.assertTrue(session.warm_timer.isActive())
        session.stop()
        self.assertFalse(session.warm_timer.isActive())


class TestLocalLoad(unittest.TestCase):
    def test_load_requests_the_model_and_rejects_unknown_models(self):
        client = LocalClient()
        with patch.object(client, '_request', return_value={}) as request:
            client.load('gemma4:e2b')
        self.assertEqual(request.call_args.args[:2], ('/api/generate', {'model': 'gemma4:e2b', 'keep_alive': '10m'}))
        with self.assertRaises(ValueError):
            client.load('llama3')
        with patch.object(client, '_request', side_effect=RuntimeError('Ollama ตอบกลับ HTTP 404 ตรวจ log ของ Ollama')):
            with self.assertRaisesRegex(RuntimeError, 'ไม่พบโมเดล'):
                client.load('gemma4:e2b')


class TestLiveStorage(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.journal = Journal(Path(directory.name) / 'journal.sqlite3')

    def test_region_consent_overlay_and_hotkeys_are_per_game_and_validated(self):
        self.journal.set_live_region('aion2', 'DISPLAY1', (0.1, 0.8, 0.9, 0.95))
        self.assertEqual(self.journal.live_region('aion2'), ('DISPLAY1', (0.1, 0.8, 0.9, 0.95)))
        self.assertIsNone(self.journal.live_region('other'))
        with self.assertRaises(ValueError):
            self.journal.set_live_region('aion2', 'DISPLAY1', (0.9, 0.8, 0.1, 0.95))
        self.journal.set_live_region('aion2', None, None)
        self.assertIsNone(self.journal.live_region('aion2'))

        self.journal.set_live_consent('aion2', 1, '2026-12-07')
        self.assertEqual(self.journal.live_consent('aion2'), {'version': 1, 'date': '2026-12-07'})
        self.assertIsNone(self.journal.live_consent('other'))
        self.journal.clear_live_consent('aion2')
        self.assertIsNone(self.journal.live_consent('aion2'))

        self.journal.set_overlay_settings('aion2', {'position': (0.5, 0.7), 'size': 'large'})
        self.assertEqual(self.journal.overlay_settings('aion2'), {'position': (0.5, 0.7), 'size': 'large'})
        self.assertEqual(self.journal.overlay_settings('other'), {'position': None, 'size': 'medium'})
        self.journal.set_hotkeys({'translate': 'Ctrl+Alt+Y'})
        self.assertEqual(self.journal.hotkeys(), {'translate': 'Ctrl+Alt+Y'})

    def test_corrupt_values_fall_back_safely(self):
        self.journal.save_preferences({'live_region:aion2': 'not json', 'live_consent:aion2': '{"version": "1"}',
                                       'overlay:aion2': json.dumps({'position': [3, 3], 'size': 'huge'}),
                                       'hotkeys': '[1, 2]'})
        self.assertIsNone(self.journal.live_region('aion2'))
        self.assertIsNone(self.journal.live_consent('aion2'))
        self.assertEqual(self.journal.overlay_settings('aion2'), {'position': None, 'size': 'medium'})
        self.assertEqual(self.journal.hotkeys(), {})


class TestOverlayDimming(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QApplication.instance() or QApplication([])

    def test_the_previous_caption_stays_dimmed_until_the_next_or_a_timeout(self):
        from lorelens.overlay import CaptionOverlay
        overlay = CaptionOverlay()
        self.addCleanup(overlay.deleteLater)
        overlay.set_target(QRect(0, 0, 1920, 1080), QRect(200, 800, 1500, 150))
        overlay.dim_caption()
        self.assertFalse(overlay.dimmed, 'nothing to dim')
        overlay.show_caption('บรรทัดแรก')
        bright = overlay.label.styleSheet()
        overlay.dim_caption()
        self.assertTrue(overlay.dimmed and overlay.isVisible())
        self.assertEqual(overlay.label.text(), 'บรรทัดแรก')
        self.assertNotEqual(overlay.label.styleSheet(), bright)
        overlay.show_caption('บรรทัดสอง')
        self.assertFalse(overlay.dimmed)
        self.assertEqual(overlay.label.styleSheet(), bright)
        overlay.dim_caption(keep_ms=30)
        QTest.qWait(80)
        self.assertFalse(overlay.isVisible(), 'a dimmed line does not stay when no translation follows')
        self.assertEqual(overlay.text, '')


class TestOverlayPlacement(unittest.TestCase):
    def test_caption_goes_above_the_subtitle_or_below_and_stays_on_screen(self):
        screen = QRect(-1920, 0, 1536, 960)
        area = QRect(-1700, 800, 1000, 100)
        above = caption_geometry(screen, area, QSize(900, 60))
        self.assertEqual(above.bottom(), area.top() - 9)
        self.assertEqual(above.center().x(), area.center().x())
        top_area = QRect(-1700, 10, 1000, 80)
        below = caption_geometry(screen, top_area, QSize(900, 60))
        self.assertEqual(below.top(), top_area.bottom() + 9)
        edge = caption_geometry(screen, QRect(-1920, 800, 200, 100), QSize(900, 60))
        self.assertEqual(edge.left(), screen.left())
        chosen = caption_geometry(screen, area, QSize(900, 60), (0.5, 0.2))
        self.assertAlmostEqual(position_fraction(screen, chosen)[0], 0.5, places=2)
        self.assertAlmostEqual(position_fraction(screen, chosen)[1], 0.2, places=2)
        corner = caption_geometry(screen, area, QSize(900, 60), (1.0, 1.0))
        self.assertTrue(screen.contains(corner))

    def test_screen_selection_becomes_fractions(self):
        self.assertEqual(region_from_selection(QRect(0, 720, 1280, 180), (1280, 960)), (0.0, 0.75, 1.0, 0.9375))


class TestHotkeys(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QApplication.instance() or QApplication([])

    def test_shortcuts_need_ctrl_or_alt_and_a_supported_key(self):
        self.assertEqual(native_hotkey('Ctrl+Alt+T'), (MOD_CONTROL | MOD_ALT, ord('T')))
        self.assertEqual(native_hotkey('Alt+F9'), (MOD_ALT, 0x78))
        self.assertEqual(native_hotkey('Ctrl+7'), (MOD_CONTROL, ord('7')))
        for text in ('T', 'Shift+T', 'Ctrl+Alt+Space', '', 'Ctrl+A, Ctrl+B'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                native_hotkey(text)

    def test_register_reports_conflicts_and_dispatches_only_known_ids(self):
        user32 = MagicMock()
        user32.RegisterHotKey.side_effect = [1, 0]
        hotkeys = GlobalHotkeys(user32=user32)
        self.addCleanup(hotkeys.close)
        errors = hotkeys.register({'translate': 'Ctrl+Alt+T', 'auto': 'Ctrl+Alt+A', 'toggle': 'H'})
        self.assertEqual(set(errors), {'auto', 'toggle'})
        args = user32.RegisterHotKey.call_args_list[0].args
        self.assertEqual(args[2], MOD_CONTROL | MOD_ALT | MOD_NOREPEAT)
        fired = []
        hotkeys.triggered.connect(fired.append)
        self.assertTrue(hotkeys.handle(next(iter(hotkeys.ids))))
        self.assertFalse(hotkeys.handle(12345))
        self.assertEqual(fired, ['translate'])
        hotkeys.unregister()
        self.assertEqual(user32.UnregisterHotKey.call_count, 1)
        self.assertEqual(hotkeys.ids, {})


class TestLivePanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.journal = Journal(Path(directory.name) / 'journal.sqlite3')
        from lorelens.live_panel import LivePanel
        self.profile = load_profile()
        self.panel = LivePanel(self.journal, lambda: 'gemma4:e2b', lambda: self.profile)
        self.panel.hotkeys = GlobalHotkeys(user32=MagicMock(**{'RegisterHotKey.return_value': 1}))
        self.panel.hotkeys.triggered.connect(self.panel.on_hotkey)
        self.addCleanup(self.panel.shutdown)
        self.panel.set_game('aion2', 'AION 2', self.profile)
        screen = QApplication.primaryScreen()
        self.journal.set_live_region('aion2', screen.name(), (0.1, 0.7, 0.9, 0.9))
        self.journal.set_game_executable('aion2', 'sample.exe')
        self.front = self.enterContext(patch('lorelens.live_panel.foreground_exe', return_value=('sample.exe', 42)))
        self.panel.session.warm = None
        self.panel.set_game('aion2', 'AION 2', self.profile)

    def fake_dialog(self, accept):
        class Dialog:
            def __init__(dialog, *args):
                dialog.accept_risk = MagicMock(**{'isChecked.return_value': accept})

            def exec(dialog):
                return QDialog.DialogCode.Accepted if accept else QDialog.DialogCode.Rejected

            def deleteLater(dialog):
                pass
        return Dialog

    def test_live_mode_needs_consent_per_game_and_can_be_revoked(self):
        self.panel.consent_dialog = self.fake_dialog(False)
        self.panel.start_button.click()
        self.assertFalse(self.panel.session.running)
        self.assertIsNone(self.journal.live_consent('aion2'))
        self.panel.consent_dialog = self.fake_dialog(True)
        self.panel.start_button.click()
        self.assertTrue(self.panel.session.running)
        self.assertEqual(self.journal.live_consent('aion2')['version'], 2)
        self.assertEqual(len(self.panel.hotkeys.ids), 4)
        self.panel.start_button.click()
        self.assertFalse(self.panel.session.running)
        self.assertEqual(self.panel.hotkeys.ids, {}, 'hotkeys are released when live mode stops')
        self.assertIsNone(self.journal.live_consent('other'))
        self.panel.revoke.click()
        self.assertIsNone(self.journal.live_consent('aion2'))

    def test_start_requires_a_region_and_switching_game_stops(self):
        self.journal.set_live_consent('aion2', 2, '2026-12-07')
        self.journal.set_live_region('aion2', None, None)
        self.panel.set_game('aion2', 'AION 2', self.profile)
        self.panel.start_button.click()
        self.assertFalse(self.panel.session.running)
        self.assertIsNotNone(self.journal.live_region('aion2'), 'the main action sets the default area')
        self.journal.set_live_region('aion2', QApplication.primaryScreen().name(), (0.1, 0.7, 0.9, 0.9))
        self.panel.set_game('aion2', 'AION 2', self.profile)
        self.panel.start_button.click()
        self.assertTrue(self.panel.session.running)
        self.panel.set_game('other', 'Other', {})
        self.assertFalse(self.panel.session.running)

    def test_hotkeys_drive_the_session_and_overlay(self):
        self.journal.set_live_consent('aion2', 2, '2026-12-07')
        self.panel.start_button.click()
        self.assertTrue(self.panel.session.auto)
        self.panel.session.set_auto(False)
        with patch.object(self.panel.session, 'translate_now') as translate:
            self.panel.hotkeys.triggered.emit('translate')
        translate.assert_called_once()
        self.panel.hotkeys.triggered.emit('auto')
        self.assertTrue(self.panel.session.auto)
        self.assertTrue(self.panel.auto.isChecked())
        self.panel.hotkeys.triggered.emit('auto')
        self.assertFalse(self.panel.session.auto)
        self.panel.session.shown.emit(TranslationResult(LINE, 'ยึดไว้'), 1.2, False)
        self.assertEqual(self.panel.thai.toPlainText(), 'ยึดไว้')
        self.assertEqual(self.panel.overlay.label.text(), 'ยึดไว้')
        self.assertTrue(self.panel.overlay.isVisible())
        self.panel.hotkeys.triggered.emit('toggle')
        self.assertFalse(self.panel.overlay.isVisible())
        self.panel.hotkeys.triggered.emit('toggle')
        self.assertTrue(self.panel.overlay.isVisible())
        self.panel.session.cleared.emit()
        self.assertFalse(self.panel.overlay.isVisible())

    def test_job_uses_the_current_model_glossary_and_context(self):
        with patch('lorelens.live_panel.LocalClient.translate_result', return_value='ok') as translate:
            job = self.panel.make_job(b'png', ({'source': 'a', 'thai': 'ก'},))
            self.assertEqual(job(), 'ok')
        self.assertEqual(translate.call_args.args[:2], ('gemma4:e2b', self.profile))
        self.assertEqual(translate.call_args.kwargs['image'], b'png')
        self.assertIs(translate.call_args.kwargs['journal'], self.journal)
        self.panel.model_source = lambda: ''
        with self.assertRaises(ValueError):
            self.panel.make_job(b'png', ())

    def test_two_slow_translations_in_a_row_suggest_freeing_the_gpu(self):
        from lorelens.live_panel import SLOW_HINT
        line = TranslationResult('Hold.', 'ยึดไว้')
        self.panel.show_result(line, 4.2, False)
        self.assertNotIn(SLOW_HINT, self.panel.status.text(), 'one slow line can be a hiccup')
        self.panel.show_result(line, 0.5, True)  # reused lines take no model time and do not count
        self.panel.show_result(line, 3.5, False)
        self.assertIn(SLOW_HINT, self.panel.status.text())
        self.panel.show_result(line, 0.8, False)
        self.assertNotIn(SLOW_HINT, self.panel.status.text())

    def test_notice_links_are_limited_to_web_addresses(self):
        from lorelens.live_panel import notice_html, policy_links
        profile = {'live_policy': {'note': '<b>x</b>', 'links': [
            {'title': 'ok', 'url': 'https://example.com/policy'}, {'title': 'bad', 'url': 'file:///C:/x'},
            {'title': 'js', 'url': 'javascript:alert(1)'}]}}
        self.assertEqual(policy_links(profile), [('ok', 'https://example.com/policy')])
        text = notice_html('<Game>', profile)
        self.assertIn('&lt;Game&gt;', text)
        self.assertIn('&lt;b&gt;x&lt;/b&gt;', text)
        self.assertNotIn('javascript', text)
        self.assertTrue(policy_links(load_profile()))


    def test_preset_region_and_region_hotkey_reset_change_tracking(self):
        self.journal.set_live_region('aion2', None, None)
        self.panel.set_game('aion2', 'AION 2', self.profile)
        self.panel.session.reference = object()
        self.panel.session.last_result = object()
        self.panel.preset.click()
        saved = self.journal.live_region('aion2')
        self.assertEqual(saved[1], (0.12, 0.78, 0.88, 0.95))
        self.assertIsNone(self.panel.session.reference, 'a new area starts change tracking again')
        self.assertIsNone(self.panel.session.last_result)
        self.assertIn('Ctrl+Alt+R', self.panel.status.text())
        self.assertIsNone(self.journal.live_region('other'))
        self.journal.set_live_consent('aion2', 2, '2026-12-07')
        self.panel.start_live()
        with patch('lorelens.live_panel.pick_screen_region', return_value=('screen-2', (0.2, 0.6, 0.8, 0.7))),                 patch.object(self.panel.window(), 'showMinimized') as minimized:
            self.panel.hotkeys.triggered.emit('region')
            QTest.qWait(20)
        minimized.assert_not_called()
        self.assertEqual(self.journal.live_region('aion2')[0], 'screen-2')
        with patch('lorelens.live_panel.pick_screen_region', return_value=None):
            self.panel.hotkeys.triggered.emit('region')
            QTest.qWait(20)
        self.assertEqual(self.journal.live_region('aion2')[0], 'screen-2', 'cancel keeps the old area')

    def test_hotkey_dialog_rejects_invalid_and_duplicate_shortcuts(self):
        from lorelens.hotkeys import DEFAULT_HOTKEYS
        from lorelens.live_panel import HotkeyDialog
        dialog = HotkeyDialog(None, {'translate': 'Ctrl+Alt+T'})
        self.addCleanup(dialog.deleteLater)
        dialog.edits['auto'].setKeySequence('Ctrl+Alt+T')
        dialog.check()
        self.assertEqual(dialog.result(), 0)
        self.assertIn('ไม่ซ้ำ', dialog.error.text())
        dialog.edits['auto'].setKeySequence('Shift+A')
        dialog.check()
        self.assertIn('Ctrl หรือ Alt', dialog.error.text())
        dialog.restore_defaults()
        self.assertEqual(dialog.bindings(), DEFAULT_HOTKEYS)
        dialog.check()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.journal.set_live_consent('aion2', 2, '2026-12-07')
        self.panel.start_button.click()
        changed = dict(DEFAULT_HOTKEYS, translate='Ctrl+Alt+F9')
        self.panel.save_hotkeys(changed)
        self.assertEqual(self.journal.hotkeys(), changed)
        self.assertEqual(len(self.panel.hotkeys.ids), 4, 'new shortcuts are registered while running')


if __name__ == '__main__':
    unittest.main()
