import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from lorelens.core import LocalClient, TranslationResult, load_profile
from lorelens.rehearsal import RehearsalDialog


class TestRehearsal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dialog = RehearsalDialog('gemma4:e2b', load_profile())
        self.dialog.show()
        self.addCleanup(self.dialog.deleteLater)
        self.addCleanup(self.dialog.reject)

    def wait_for(self, condition):
        deadline = time.monotonic() + 5
        while not condition() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(condition())

    def test_timed_changes_keep_only_latest_frame(self):
        pending = threading.Event()
        calls = []

        def translate(model, profile, image, **kwargs):
            calls.append(image)
            if len(calls) == 1:
                pending.wait(2)
                return TranslationResult('first', 'เก่า')
            return TranslationResult('third', 'ใหม่')

        with patch.object(LocalClient, 'translate_result', side_effect=translate):
            self.dialog.scene_ms = 60000
            self.dialog.pace.setCurrentIndex(1)
            self.wait_for(lambda: len(calls) == 1)
            self.dialog.advance()
            self.dialog.advance()
            self.assertTrue(self.dialog.caption.isHidden())
            pending.set()
            self.wait_for(lambda: self.dialog.worker is None)
        self.assertEqual(calls, [self.dialog.frames[0], self.dialog.frames[2]])
        self.assertEqual(self.dialog.caption.text(), 'ใหม่')
        self.assertTrue(self.dialog.timer.isActive())

    def test_blank_and_error_clear_caption_then_retry(self):
        responses = [TranslationResult('hello', 'สวัสดี'), TranslationResult('', '', 'no_text'),
                     RuntimeError('offline'), TranslationResult('hello', 'สวัสดี')]
        with patch.object(LocalClient, 'translate_result', side_effect=responses):
            self.dialog.restart()
            self.wait_for(lambda: self.dialog.worker is None)
            self.assertTrue(self.dialog.caption.isVisible())
            self.dialog.advance()
            self.wait_for(lambda: self.dialog.worker is None)
            self.assertTrue(self.dialog.caption.isHidden())
            self.assertIn('ไม่พบข้อความ', self.dialog.status.text())
            self.dialog.advance()
            self.wait_for(lambda: self.dialog.worker is None)
            self.assertIn('offline', self.dialog.status.text())
            self.assertFalse(self.dialog.timer.isActive())
            self.dialog.replay.click()
            self.wait_for(lambda: self.dialog.worker is None)
            self.assertEqual(self.dialog.caption.text(), 'สวัสดี')

    def test_close_discards_inflight_result_and_does_not_start_next(self):
        gate = threading.Event()
        drained = []
        self.dialog.drained.connect(lambda: drained.append(True))

        def translate(*args, **kwargs):
            gate.wait(2)
            return TranslationResult('hello', 'สวัสดี')

        with patch.object(LocalClient, 'translate_result', side_effect=translate) as client:
            self.dialog.restart()
            self.dialog.advance()
            self.dialog.reject()
            gate.set()
            self.wait_for(lambda: bool(drained))
        self.assertEqual(client.call_count, 1)
        self.assertEqual(self.dialog.caption.text(), '')
        self.assertFalse(self.dialog.timer.isActive())

    def test_missing_file_advances_without_inference(self):
        with tempfile.TemporaryDirectory() as directory:
            self.dialog.frames = [Path(directory) / 'missing.png']
            with patch.object(LocalClient, 'translate_result') as client:
                self.dialog.restart()
                self.assertTrue(self.dialog.timer.isActive())
                self.assertIn('เปิดภาพ 1 ไม่สำเร็จ', self.dialog.status.text())
                self.dialog.advance()
                self.assertIn('จบชุดภาพ', self.dialog.status.text())
                client.assert_not_called()

    def test_summary_counts_shown_blank_and_missed_frames(self):
        responses = [TranslationResult('a', 'ก'), TranslationResult('b', 'ข'),
                     TranslationResult('c', 'ค'), TranslationResult('', '', 'no_text')]
        with patch.object(LocalClient, 'translate_result', side_effect=responses):
            self.dialog.reading_ms = 1
            self.dialog.restart()
            self.wait_for(lambda: 'จบชุดภาพ' in self.dialog.status.text())
        status = self.dialog.status.text()
        self.assertIn('ซับขึ้นทัน 3/4 ภาพ', status)
        self.assertIn('ไม่มีข้อความ 1', status)
        self.assertNotIn('ไม่ทัน', status.replace('ซับขึ้นทัน', ''))

    def test_summary_counts_frames_replaced_before_result(self):
        gate = threading.Event()

        def translate(*args, **kwargs):
            gate.wait(2)
            return TranslationResult('late', 'ช้า')

        with patch.object(LocalClient, 'translate_result', side_effect=translate):
            self.dialog.restart()
            for _ in range(len(self.dialog.frames)):
                self.dialog.advance()
            gate.set()
            self.wait_for(lambda: self.dialog.worker is None)
        self.assertIn('ซับขึ้นทัน 0/4 ภาพ', self.dialog.status.text())
        self.assertIn('ไม่ทันหรือเปิดไม่ได้ 4', self.dialog.status.text())
        self.assertTrue(self.dialog.caption.isHidden())

    def test_saved_region_crops_user_frames_and_caption_sits_above_it(self):
        from PIL import Image
        import io
        from lorelens.core import Journal
        from lorelens.crop import CropDialog
        with tempfile.TemporaryDirectory() as directory:
            journal = Journal(Path(directory) / 'j.db')
            journal.set_subtitle_region('aion2', (0.25, 0.8, 0.75, 0.95))
            frame = Path(directory) / 'frame.png'
            Image.new('RGB', (1600, 900), 'gray').save(frame)
            dialog = RehearsalDialog('gemma4:e2b', load_profile(), journal=journal)
            dialog.resize(860, 540)
            dialog.show()
            self.addCleanup(dialog.deleteLater)
            self.addCleanup(dialog.reject)
            dialog.frames = [frame, frame]
            images = []

            def translate(model, profile, image, **kwargs):
                images.append(image)
                return TranslationResult('Hold the line.', 'ยึดแนวไว้')

            with patch.object(LocalClient, 'translate_result', side_effect=translate):
                dialog.restart()
                deadline = time.monotonic() + 5
                while dialog.worker is not None and time.monotonic() < deadline:
                    QTest.qWait(10)
                with Image.open(io.BytesIO(images[0])) as sent:
                    self.assertEqual(sent.size, (800, 135))
                image = dialog.image_rect()
                region_top = image.y() + round(0.8 * image.height())
                self.assertLessEqual(dialog.caption.geometry().bottom(), region_top)
                self.assertTrue(dialog.choose_region.isEnabled())

                def full(crop_dialog):
                    crop_dialog.use_full_image()
                    return crop_dialog.result()

                with patch.object(CropDialog, 'exec', new=full):
                    dialog.choose_region.click()
                while dialog.worker is not None and time.monotonic() < deadline:
                    QTest.qWait(10)
                with Image.open(io.BytesIO(images[-1])) as sent:
                    self.assertEqual(sent.size, (1600, 900))
            self.assertIsNone(journal.subtitle_region('aion2'))

    def test_demo_frames_ignore_saved_region(self):
        self.assertFalse(self.dialog.choose_region.isEnabled())
        with patch.object(LocalClient, 'translate_result', return_value=TranslationResult('a', 'ก')):
            self.dialog.region = (0.0, 0.0, 0.1, 0.1)
            self.dialog.restart()
            self.wait_for(lambda: self.dialog.worker is None)
        self.assertIs(self.dialog.current_image, self.dialog.frames[0])
        self.assertFalse(self.dialog.choose_region.isEnabled())

    def test_previous_frame_is_context_for_next_frame_and_restart_clears_it(self):
        contexts = []

        def translate(model, profile, image, **kwargs):
            contexts.append([line['source'] for line in kwargs['recent']])
            return TranslationResult(f'line {len(contexts)}', 'บรรทัด')

        with patch.object(LocalClient, 'translate_result', side_effect=translate):
            self.dialog.reading_ms = 60000
            self.dialog.restart()
            self.wait_for(lambda: self.dialog.worker is None)
            self.dialog.advance()
            self.wait_for(lambda: self.dialog.worker is None)
            self.dialog.restart()
            self.wait_for(lambda: self.dialog.worker is None)
        self.assertEqual(contexts, [[], ['line 1'], []])
