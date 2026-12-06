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

        def translate(model, profile, image):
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
