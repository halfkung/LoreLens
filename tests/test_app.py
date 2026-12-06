import os
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from lorelens.app import Window


class TestWindow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, {'LOCALAPPDATA': self.directory}))
        self.window = Window()
        self.addCleanup(self.window.close)
        self.window.show()

    def click(self, button):
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)

    def wait_for_worker(self):
        deadline = time.monotonic() + 5
        while self.window.worker is not None and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertIsNone(self.window.worker)

    def test_empty_input_warning(self):
        with patch.object(QMessageBox, 'warning') as warning:
            self.click(self.window.go)
        warning.assert_called_once()
        self.assertIsNone(self.window.worker)
        self.assertFalse(self.window.save.isEnabled())

    def test_invalid_image_preserves_selected_screenshot(self):
        screenshot = Path(self.directory) / 'screenshot.png'
        invalid = Path(self.directory) / 'invalid.png'
        Image.new('RGB', (1800, 300)).save(screenshot)
        invalid.write_bytes(b'not an image')
        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(screenshot), '')):
            self.click(self.window.choose)
        self.assertEqual(self.window.image_name, screenshot.name)
        self.assertFalse(self.window.preview.pixmap().isNull())
        image = self.window.image
        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(invalid), '')):
            with patch.object(QMessageBox, 'warning') as warning:
                self.click(self.window.choose)
        warning.assert_called_once()
        self.assertEqual(self.window.image, image)
        self.assertEqual(self.window.image_name, screenshot.name)

    def test_session_specific_memory_and_manually_edited_save(self):
        journal = self.window.journal
        journal.add('aion2', 'aion2-first-play', 'Private to this session', 'คำเดิม', True)
        journal.add('aion2', 'other-session', 'Other session', 'อื่น')
        journal.add('other-game', 'aion2-first-play', 'Other game', 'อื่น')
        self.window.source.setPlainText('Wait here.')
        with patch('lorelens.app.LocalClient.translate', return_value='รอที่นี่') as translate:
            self.click(self.window.go)
            self.wait_for_worker()
            first_history = translate.call_args.kwargs['history']
            self.assertEqual([row['source'] for row in first_history], ['Private to this session'])
            self.window.memory.setChecked(False)
            self.click(self.window.go)
            self.wait_for_worker()
            self.assertEqual(translate.call_args.kwargs['history'], [])

        self.window.session.setText('other-session')
        self.assertFalse(self.window.save.isEnabled())
        self.window.session.setText('aion2-first-play')
        self.window.output.setPlainText('โปรดรอที่นี่')
        self.window.verified.setChecked(True)
        self.click(self.window.save)
        self.assertFalse(self.window.save.isEnabled())
        self.assertEqual(journal.recent('aion2', 'aion2-first-play')[-1], {
            'source': 'Wait here.', 'translation': 'โปรดรอที่นี่', 'user_verified': True,
        })
        self.assertEqual(len(journal.recent('aion2', 'other-session')), 1)
        self.assertEqual(len(journal.recent('other-game', 'aion2-first-play')), 1)

    def test_worker_failure_recovers_and_reports_error(self):
        self.window.source.setPlainText('Wait here.')
        with patch('lorelens.app.LocalClient.translate', side_effect=RuntimeError('Ollama timed out.')):
            self.click(self.window.go)
            self.wait_for_worker()
        self.assertEqual(self.window.status.text(), 'Ollama timed out.')
        self.assertTrue(self.window.go.isEnabled())
        self.assertFalse(self.window.save.isEnabled())
        self.assertEqual(self.window.output.toPlainText(), '')

    def test_close_during_inference_waits_for_worker(self):
        finish = threading.Event()

        def translate(**kwargs):
            finish.wait(timeout=5)
            return 'รอที่นี่'

        self.window.source.setPlainText('Wait here.')
        with patch('lorelens.app.LocalClient.translate', side_effect=translate):
            self.click(self.window.go)
            try:
                with patch.object(QMessageBox, 'information') as info:
                    self.assertFalse(self.window.close())
                info.assert_called_once()
            finally:
                finish.set()
                self.wait_for_worker()
        self.assertTrue(self.window.close())

    def test_journal_errors_allow_retry(self):
        self.window.source.setPlainText('Wait here.')
        with patch.object(self.window.journal, 'recent', side_effect=sqlite3.OperationalError('locked')):
            self.click(self.window.go)
        self.assertIn('Could not read session memory', self.window.status.text())
        self.assertIsNone(self.window.worker)

        with patch('lorelens.app.LocalClient.translate', return_value='รอที่นี่'):
            self.click(self.window.go)
            self.wait_for_worker()
        with patch.object(self.window.journal, 'add', side_effect=sqlite3.OperationalError('locked')):
            self.click(self.window.save)
        self.assertIn('Could not save', self.window.status.text())
        self.assertTrue(self.window.save.isEnabled())
        self.click(self.window.save)
        self.assertIn('Saved locally', self.window.status.text())

        with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes):
            with patch.object(self.window.journal, 'clear', side_effect=sqlite3.OperationalError('locked')):
                self.click(self.window.reset)
            self.assertIn('Could not clear', self.window.status.text())
            self.click(self.window.reset)
        self.assertEqual(self.window.journal.recent('aion2', 'aion2-first-play'), [])

    def test_translation_available_when_journal_cannot_open(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / 'LoreLens').touch()
            with patch.dict(os.environ, {'LOCALAPPDATA': directory}):
                window = Window()
            try:
                window.show()
                self.assertIn('Local journal is unavailable', window.status.text())
                self.assertFalse(window.memory.isEnabled())
                self.assertFalse(window.reset.isEnabled())
                window.source.setPlainText('Wait here.')
                with patch('lorelens.app.LocalClient.translate', return_value='รอที่นี่'):
                    self.click(window.go)
                    deadline = time.monotonic() + 5
                    while window.worker is not None and time.monotonic() < deadline:
                        QTest.qWait(10)
                    self.assertIsNone(window.worker)
                self.assertEqual(window.output.toPlainText(), 'รอที่นี่')
                self.assertFalse(window.save.isEnabled())
            finally:
                window.close()
