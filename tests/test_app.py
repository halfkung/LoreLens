import io
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialogButtonBox, QFileDialog, QMessageBox, QTableWidgetItem

from lorelens.app import GlossaryDialog, Window
from lorelens.core import LocalClient, NO_TEXT, TranslationResult
from lorelens.crop import CropDialog
from lorelens.discovery import InstalledGame
from lorelens.game_picker import GamePicker
from lorelens.settings_panel import SettingsDialog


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

    def test_startup_uses_installed_model_when_default_is_absent(self):
        with patch.object(LocalClient, 'models', return_value=['gemma4:e2b', 'other:latest']):
            self.window.check_local_models()
            deadline = time.monotonic() + 5
            while self.window.model_check is not None and time.monotonic() < deadline:
                QTest.qWait(10)
            self.assertIsNone(self.window.model_check)
        self.assertEqual(self.window.model.currentText(), 'gemma4:e2b')
        self.assertEqual(self.window.model.count(), 1)
        self.assertTrue(self.window.go.isEnabled())

    def test_settings_keeps_only_installed_models_after_check(self):
        dialog = SettingsDialog(self.window.journal, self.window.profiles,
                                {'game': 'aion2', 'model': 'gemma4:e2b', 'memory': '1'}, self.window)
        dialog.show_models(['gemma3:4b', 'gemma4:e2b'])
        self.assertEqual(dialog.model.currentText(), 'gemma4:e2b')
        dialog.show_models(['gemma3:4b'])
        self.assertEqual(dialog.model.currentText(), 'gemma3:4b')
        dialog.show_models([])
        dialog.update_save_button()
        self.assertFalse(dialog.buttons.button(QDialogButtonBox.StandardButton.Save).isEnabled())
        dialog.accept()
        self.assertEqual(self.window.journal.preferences(), {})

    def test_installed_game_picker_only_adds_the_selected_game_and_reuses_profiles(self):
        titles = [InstalledGame('AION 2', 'Steam'), InstalledGame('Ember Roads', 'Epic')]
        chosen_row = 1

        def pick(dialog):
            dialog.show()
            self.assertEqual(dialog.games.count(), 2)
            self.assertFalse(dialog.use_game.isEnabled())
            dialog.games.setCurrentRow(chosen_row)
            self.click(dialog.use_game)
            return dialog.result()

        with patch('lorelens.game_picker.find_installed_games', return_value=titles), patch.object(GamePicker, 'exec', pick):
            self.click(self.window.add_game)
            self.assertEqual(self.window.profile['name'], 'Ember Roads')
            custom_game = self.window.profile['id']
            chosen_row = 0
            self.click(self.window.add_game)
            self.assertEqual(self.window.profile['id'], 'aion2')
            chosen_row = 1
            self.click(self.window.add_game)
            self.assertEqual(self.window.profile['id'], custom_game)
        self.assertEqual(self.window.journal.library.games(), [(custom_game, 'Ember Roads')])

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

    def test_screenshot_crop_drag_cancel_and_restore_full_image(self):
        window = self.window
        self.assertFalse(window.crop_image.isEnabled())
        screenshot = Path(self.directory) / 'cutscene.png'
        Image.new('RGB', (2400, 1200), 'white').save(screenshot)
        saved_bytes = screenshot.read_bytes()
        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(screenshot), '')):
            self.click(window.choose)
        full_image = window.image

        def drag_and_apply(dialog):
            dialog.show()
            QTest.qWait(10)
            view = dialog.preview
            start = view.mapFromScene(QPointF(400, 400))
            end = view.mapFromScene(QPointF(1200, 600))
            QTest.mousePress(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, start)
            QTest.mouseMove(view.viewport(), end, 10)
            QTest.mouseRelease(view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, end)
            self.assertTrue(dialog.apply.isEnabled())
            self.click(dialog.apply)
            return dialog.result()

        with patch.object(CropDialog, 'exec', new=drag_and_apply):
            self.click(window.crop_image)
        with Image.open(io.BytesIO(window.image)) as image:
            self.assertAlmostEqual(image.width, 1200, delta=6)
            self.assertAlmostEqual(image.height, 300, delta=6)
        self.assertNotEqual(window.image, full_image)
        crop = window.image_crop
        cropped_image = window.image

        def cancel(dialog):
            self.assertEqual(dialog.crop, crop)
            dialog.set_crop((0, 0, 500, 500))
            dialog.reject()
            return dialog.result()

        with patch.object(CropDialog, 'exec', new=cancel):
            self.click(window.crop_image)
        self.assertEqual(window.image, cropped_image)
        self.assertEqual(window.image_crop, crop)

        def restore(dialog):
            dialog.use_full_image()
            return dialog.result()

        with patch.object(CropDialog, 'exec', new=restore):
            self.click(window.crop_image)
        self.assertEqual(window.image, full_image)
        self.assertIsNone(window.image_crop)
        self.assertEqual(screenshot.read_bytes(), saved_bytes)
        self.click(window.clear_image)
        self.assertIsNone(window.original_image)
        self.assertFalse(window.crop_image.isEnabled())

    def test_session_specific_memory_and_manually_edited_save(self):
        journal = self.window.journal
        journal.add('aion2', 'aion2-first-play', 'Private to this session', 'คำเดิม', True)
        journal.add('aion2', 'other-session', 'Other session', 'อื่น')
        journal.add('other-game', 'aion2-first-play', 'Other game', 'อื่น')
        self.window.source.setPlainText('Wait here.')
        with patch('lorelens.app.LocalClient.translate_result', return_value=TranslationResult('Wait here.', 'รอที่นี่')) as translate:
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
        with patch('lorelens.app.LocalClient.translate_result', side_effect=RuntimeError('Ollama timed out.')):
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
            return TranslationResult('Wait here.', 'รอที่นี่')

        self.window.source.setPlainText('Wait here.')
        with patch('lorelens.app.LocalClient.translate_result', side_effect=translate):
            self.click(self.window.go)
            try:
                self.assertFalse(self.window.choose.isEnabled())
                with patch.object(QMessageBox, 'information') as info:
                    self.assertFalse(self.window.close())
                info.assert_called_once()
            finally:
                finish.set()
                self.wait_for_worker()
        self.assertTrue(self.window.choose.isEnabled())
        self.assertTrue(self.window.close())

    def test_journal_errors_allow_retry(self):
        self.window.source.setPlainText('Wait here.')
        with patch.object(self.window.journal, 'recent', side_effect=sqlite3.OperationalError('locked')):
            self.click(self.window.go)
        self.assertIn('Could not read session memory', self.window.status.text())
        self.assertIsNone(self.window.worker)

        with patch('lorelens.app.LocalClient.translate_result', return_value=TranslationResult('Wait here.', 'รอที่นี่')):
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
                with patch('lorelens.app.LocalClient.translate_result', return_value=TranslationResult('Wait here.', 'รอที่นี่')):
                    self.click(window.go)
                    deadline = time.monotonic() + 5
                    while window.worker is not None and time.monotonic() < deadline:
                        QTest.qWait(10)
                    self.assertIsNone(window.worker)
                self.assertEqual(window.output.toPlainText(), 'รอที่นี่')
                self.assertFalse(window.save.isEnabled())
            finally:
                window.close()

    def test_glossary_edits_reach_next_translation(self):
        window = self.window
        dialog = GlossaryDialog(window, window.journal, window.profile, {'Daeva': 'Daeva'})
        self.addCleanup(dialog.close)
        dialog.table.setItem(0, 1, QTableWidgetItem('เดวา'))
        dialog.add_row()
        dialog.table.setItem(1, 0, QTableWidgetItem('daeva'))
        dialog.table.setItem(1, 1, QTableWidgetItem('อีกชื่อ'))
        dialog.accept()
        self.assertIn('repeats', dialog.message.text())
        dialog.remove_row()
        dialog.accept()
        window.source.setPlainText('Wait, Daeva.')
        with patch('lorelens.app.LocalClient.translate_result', return_value=TranslationResult('Wait, Daeva.', 'รอก่อน เดวา')) as translate:
            self.click(window.go)
            self.wait_for_worker()
        self.assertEqual(translate.call_args.kwargs['profile']['glossary'], {'Daeva': 'เดวา'})

    def test_reviewed_final_source_is_saved_and_edits_skip_cache(self):
        window = self.window
        window.image = b'image'
        original = TranslationResult('Wait, Dadeva.', 'รอก่อน Dadeva', cache_key='first')
        corrected = TranslationResult('Wait, Daeva.', 'รอก่อน Daeva', cache_key='corrected')
        with patch('lorelens.app.LocalClient.translate_result', side_effect=[original, corrected]) as translate:
            self.click(window.go)
            self.wait_for_worker()
            window.transcript.setPlainText('Wait, Daeva.')
            self.click(window.retranslate)
            self.wait_for_worker()
            self.assertEqual(translate.call_args.kwargs['text'], corrected.source)
            self.assertIsNone(translate.call_args.kwargs['image'])
        window.verified.setChecked(True)
        window.output.setPlainText('โปรดรอก่อน Daeva')
        self.assertFalse(window.verified.isChecked())
        window.verified.setChecked(True)
        self.click(window.save)
        recent = window.journal.recent('aion2', 'aion2-first-play')[0]
        self.assertEqual(recent, {'source': corrected.source, 'translation': 'โปรดรอก่อน Daeva', 'user_verified': True})
        self.assertIsNone(window.journal.cached('aion2', 'aion2-first-play', 'corrected'))

    def test_blank_image_result_is_not_saveable(self):
        self.window.image = b'image'
        result = TranslationResult('', NO_TEXT, 'no_text')
        with patch('lorelens.app.LocalClient.translate_result', return_value=result):
            self.click(self.window.go)
            self.wait_for_worker()
        self.assertEqual(self.window.output.toPlainText(), NO_TEXT)
        self.assertFalse(self.window.save.isEnabled())
