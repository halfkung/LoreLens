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
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox, QFileDialog, QMessageBox, QTableWidgetItem

from lorelens.app import GlossaryDialog, Window
from lorelens.core import LocalClient, NO_TEXT, OllamaConnectionError, TranslationResult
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
        self.scan = self.enterContext(patch('lorelens.app.find_installed_games',
                                            return_value=[InstalledGame('AION 2', 'Steam')]))
        self.window = Window()
        self.addCleanup(self.window.close)
        self.window.game.setCurrentIndex(self.window.game.findData('aion2'))
        self.window.show_installed_models(['gemma4:e2b'])
        self.window.show()

    def test_no_startup_game_shows_empty_workspace(self):
        window = Window()
        self.addCleanup(window.close)
        self.assertIsNone(window.profile)
        self.assertEqual(window.game.currentData(), '')
        window.show_page(2)
        self.assertEqual(window.pages.currentIndex(), window.empty_index)
        self.assertEqual(window.library_page.table.rowCount(), 0)

    def test_missing_startup_game_clears_selection_and_retains_saved_notes(self):
        journal = self.window.journal
        ember = journal.library.add_game('Ember Roads')
        journal.save_preferences({'game': ember, 'reopen_game': '1'})
        journal.library.add_notes(ember, ['Ember note'], '', '2026-12-07')
        self.scan.return_value = []
        window = Window()
        self.addCleanup(window.close)
        self.assertIsNone(window.profile)
        self.assertEqual(window.game.findData(ember), -1)
        self.assertIn('ไม่พบเกมที่เลือกไว้', window.empty_hint.text())
        self.assertEqual(window.library_page.sources.count(), 0)
        self.assertEqual(window.library_page.table.rowCount(), 0)
        self.assertEqual(len(journal.library.notes(ember)), 1)

    def test_built_in_aion2_stays_listed_when_no_launcher_finds_it(self):
        # AION 2 can come from NC's own launcher, which the Steam/Epic scan does not see. It stays listed, but its
        # library opens when explicitly chosen. Without the reopen setting nothing is selected on restart.
        self.window.journal.save_preferences({'game': 'aion2'})
        self.scan.return_value = []
        window = Window()
        self.addCleanup(window.close)
        index = window.game.findData('aion2')
        self.assertGreater(index, 0)
        self.assertIsNone(window.profile, 'listed is not opened')
        window.game.setCurrentIndex(index)
        window.game.activated.emit(index)
        self.assertEqual(window.profile['id'], 'aion2')
        self.assertEqual(window.journal.preferences()['manual_game:aion2'], '1')
        window.changeEvent(QEvent(QEvent.Type.ActivationChange))
        self.assertEqual(window.profile['id'], 'aion2', 'a picked game is not reset while the app is used')
        again = Window()
        self.addCleanup(again.close)
        self.assertIsNone(again.profile)
        self.assertIn('โปรไฟล์', again.game.itemText(again.game.findData('aion2')))

    def test_the_last_game_reopens_only_when_the_user_turns_it_on(self):
        journal = self.window.journal
        self.assertEqual(journal.preferences().get('game'), None, 'off by default: choosing a game is not saved')
        dialog = SettingsDialog(journal, self.window.profiles, {'game': 'aion2', 'model': 'gemma4:e2b'}, self.window)
        self.assertFalse(dialog.reopen_game.isChecked())
        self.assertIn('AION 2', dialog.reopen_game.text())
        dialog.reopen_game.setChecked(True)
        dialog.accept()
        dialog.deleteLater()
        self.assertEqual((journal.preferences()['game'], journal.preferences()['reopen_game']), ('aion2', '1'))
        ember = journal.library.add_game('Ember Roads')
        self.scan.return_value = [InstalledGame('Ember Roads', 'Epic')]
        window = Window()
        self.addCleanup(window.close)
        self.assertEqual(window.profile['id'], 'aion2')
        window.game.setCurrentIndex(window.game.findData(ember))
        self.assertEqual(journal.preferences()['game'], ember, 'the game used last is remembered')
        self.scan.return_value = []
        aion_only = Window()
        self.addCleanup(aion_only.close)
        self.assertIsNone(aion_only.profile, 'a game no longer listed is not opened')
        aion_only.game.setCurrentIndex(aion_only.game.findData('aion2'))
        again = Window()
        self.addCleanup(again.close)
        self.assertEqual(again.profile['id'], 'aion2', 'AION 2 is always listed, so it reopens when chosen last')
        dialog = SettingsDialog(journal, again.profiles, {'game': 'aion2', 'model': 'gemma4:e2b',
                                                          'reopen_game': '1'}, again)
        self.assertTrue(dialog.reopen_game.isChecked())
        dialog.reopen_game.setChecked(False)
        dialog.accept()
        dialog.deleteLater()
        self.assertEqual(journal.preferences()['game'], '')
        fresh = Window()
        self.addCleanup(fresh.close)
        self.assertIsNone(fresh.profile)

    def test_a_new_user_reaches_a_sample_caption_without_the_game_or_saved_frames(self):
        window = Window()
        self.addCleanup(window.close)
        window.show_installed_models(['gemma4:e2b'])
        window.show()
        window.game.setCurrentIndex(window.game.findData('aion2'))  # picked in “เลือกเกม…”
        window.show_page(0)
        self.assertTrue(window.live_page.rehearse.isVisible() and window.live_page.rehearse.isEnabled(),
                        'the sample is one click away, without opening the details')
        with patch.object(LocalClient, 'translate_result',
                          return_value=TranslationResult('The journey begins.', 'การเดินทางเริ่มต้นขึ้น')):
            window.live_page.rehearse.click()
            dialog = window.rehearsal_dialog
            self.assertIsNotNone(dialog)
            self.assertEqual(len(dialog.frames), 4, 'built-in sample subtitles, no saved screenshots needed')
            deadline = time.monotonic() + 5
            while dialog.caption.text() != 'การเดินทางเริ่มต้นขึ้น' and time.monotonic() < deadline:
                QTest.qWait(10)
            self.assertEqual(dialog.caption.text(), 'การเดินทางเริ่มต้นขึ้น')
            dialog.reject()
            QTest.qWait(20)

    def test_tab_follows_the_sidebar_then_the_page_and_every_stop_has_a_name(self):
        window = self.window
        for page in range(3):
            window.show_page(page)
            self.app.processEvents()
            stops, widget = [], window.add_game
            for _ in range(500):
                if (widget.isVisible() and widget.isEnabled()
                        and widget.focusPolicy() & Qt.FocusPolicy.TabFocus):
                    stops.append(widget)
                widget = widget.nextInFocusChain()
                if widget is window.add_game:
                    break
            with self.subTest(page=page):
                self.assertEqual(stops[:6], [window.add_game, *window.nav_buttons, window.model, window.settings])
                for stop in stops:
                    text = stop.text() if hasattr(stop, 'text') and callable(stop.text) else ''
                    self.assertTrue(text or stop.accessibleName() or stop.objectName(), type(stop).__name__)

    def test_a_profile_for_an_uninstalled_game_can_be_deleted_from_the_picker(self):
        journal = self.window.journal
        ember = journal.library.add_game('Ember Roads')
        journal.library.add_notes(ember, ['Ember note'], '', '2026-12-07')
        journal.save_preferences({f'manual_game:{ember}': '1'})
        journal.set_game_executable(ember, 'ember.exe')
        self.scan.return_value = []
        window = Window()
        self.addCleanup(window.close)
        window.game.setCurrentIndex(window.game.findData(ember))
        self.assertEqual(window.watcher.games, {'ember.exe': ember})

        def pick(name, *, remove):
            def run(dialog):
                rows = {dialog.games.item(row).data(Qt.ItemDataRole.UserRole): row for row in range(dialog.games.count())}
                dialog.games.setCurrentRow(rows[name])
                self.assertTrue(dialog.remove_profile.isEnabled())
                if remove:
                    dialog.remove_profile.click()
                return dialog.result()
            return run

        with patch('lorelens.game_picker.find_installed_games', return_value=[]),              patch.object(GamePicker, 'exec', pick('AION 2', remove=False)):
            window.create_game()
        with patch('lorelens.game_picker.find_installed_games', return_value=[]),              patch.object(GamePicker, 'exec', pick('Ember Roads', remove=True)),              patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.No):
            window.create_game()
        self.assertIn(ember, window.profiles, 'answering No keeps everything')
        with patch('lorelens.game_picker.find_installed_games', return_value=[]),              patch.object(GamePicker, 'exec', pick('Ember Roads', remove=True)),              patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes) as ask:
            window.create_game()
        self.assertIn('โน้ต 1 รายการ', ask.call_args.args[2])
        self.assertIsNone(window.profile)
        self.assertNotIn(ember, window.profiles)
        self.assertEqual(window.game.findData(ember), -1)
        self.assertEqual(window.watcher.games, {})
        self.assertEqual(journal.library.games(), [])
        self.assertEqual(journal.library.notes(ember), [])
        again = Window()
        self.addCleanup(again.close)
        self.assertNotIn(ember, again.profiles)

    def test_the_built_in_aion2_profile_can_be_cleared_hidden_and_added_back_by_name(self):
        journal = self.window.journal
        journal.library.add_notes('aion2', ['AION note'], '', '2026-12-07')
        journal.set_glossary('aion2', {'Daeva': 'เดวา'})
        journal.set_game_executable('aion2', 'aion2.exe')
        journal.set_live_consent('aion2', 2, '2026-12-07')
        journal.save_preferences({'manual_game:aion2': '1', 'game': 'aion2', 'reopen_game': '1'})
        self.scan.return_value = []
        window = Window()
        self.addCleanup(window.close)
        self.assertEqual(window.profile['id'], 'aion2')

        def remove_aion(dialog):
            rows = {dialog.games.item(row).data(Qt.ItemDataRole.UserRole): row for row in range(dialog.games.count())}
            dialog.games.setCurrentRow(rows['AION 2'])
            dialog.remove_profile.click()
            return dialog.result()

        with patch('lorelens.game_picker.find_installed_games', return_value=[]),              patch.object(GamePicker, 'exec', remove_aion),              patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes) as ask:
            window.create_game()
        self.assertIn('เพิ่มด้วยชื่อ', ask.call_args.args[2])
        self.assertIsNone(window.profile)
        self.assertEqual(window.game.findData('aion2'), -1, 'hidden from the list')
        self.assertEqual(journal.library.notes('aion2'), [])
        self.assertEqual(journal.glossary('aion2', {'Daeva': 'Daeva'}), {'Daeva': 'Daeva'}, 'back to the defaults')
        self.assertIsNone(journal.live_consent('aion2'))
        self.assertEqual(window.watcher.games, {})
        restarted = Window()
        self.addCleanup(restarted.close)
        self.assertIsNone(restarted.profile)
        self.assertEqual(restarted.game.findData('aion2'), -1)
        with patch('lorelens.game_picker.find_installed_games', return_value=[]),              patch.object(GamePicker, 'exec', lambda dialog: self.assertNotIn(
                 'AION 2', [dialog.games.item(row).data(Qt.ItemDataRole.UserRole)
                            for row in range(dialog.games.count())]) or 0):
            restarted.create_game()

        def add_by_name(dialog):
            with patch('lorelens.game_picker.QInputDialog.getText', return_value=('AION 2', True)):
                dialog.add_by_name.click()
            return dialog.result()

        with patch('lorelens.game_picker.find_installed_games', return_value=[]),              patch.object(GamePicker, 'exec', add_by_name):
            restarted.create_game()
        self.assertEqual(restarted.profile['id'], 'aion2')
        again = Window()
        self.addCleanup(again.close)
        self.assertGreater(again.game.findData('aion2'), 0, 'listed again after being added back')

    def test_refresh_clears_library_and_manual_profile_can_be_reopened(self):
        ember = self.window.journal.library.add_game('Ember Roads')
        self.scan.return_value = [InstalledGame('Ember Roads', 'Epic')]
        window = Window()
        self.addCleanup(window.close)
        window.game.setCurrentIndex(window.game.findData(ember))
        window.journal.library.add_notes(ember, ['Ember note'], '', '2026-12-07')
        window.library_page.refresh()
        window.library_page.excerpt.setPlainText('Earlier source text')
        window.show_page(2)
        self.assertEqual(window.library_page.table.rowCount(), 1)
        with patch('lorelens.game_picker.find_installed_games', return_value=[]), patch.object(GamePicker, 'exec', return_value=0):
            window.create_game()
        self.assertIsNone(window.profile)
        self.assertGreater(window.game.findData('aion2'), 0, 'the built-in profile stays listed')
        self.assertEqual(window.pages.currentIndex(), window.empty_index)
        self.assertEqual(window.library_page.table.rowCount(), 0)
        self.assertEqual(window.library_page.excerpt.toPlainText(), '')

        def select_manually(dialog):
            row = next(row for row in range(dialog.games.count())
                       if dialog.games.item(row).data(Qt.ItemDataRole.UserRole) == 'Ember Roads')
            self.assertIn('โปรไฟล์', dialog.games.item(row).text())
            dialog.games.setCurrentRow(row)
            dialog.use_game.click()
            return dialog.result()

        with patch('lorelens.game_picker.find_installed_games', return_value=[]), patch.object(GamePicker, 'exec', select_manually):
            window.create_game()
        self.assertEqual(window.profile['id'], ember)
        self.assertEqual(window.library_page.table.rowCount(), 1)
        self.assertEqual(window.journal.preferences()[f'manual_game:{ember}'], '1')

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

    def test_model_availability_reaches_live_and_translation_controls(self):
        window = self.window
        panel = window.live_page
        window.set_model_status('checking', 'กำลังตรวจ Ollama…')
        self.assertFalse(window.go.isEnabled())
        self.assertFalse(panel.start_button.isEnabled())
        self.assertEqual(panel.big_state.text(), window.model_state.text())
        window.show_installed_models([])
        self.assertFalse(window.go.isEnabled())
        self.assertEqual(panel.big_state.text(), 'ไม่พบโมเดล Gemma')
        window.show_installed_models(['gemma4:e2b'])
        window.source.setPlainText('Wait here.')
        with patch.object(LocalClient, 'translate_result', side_effect=OllamaConnectionError('offline')):
            window.go.click()
            self.wait_for_worker()
        self.assertEqual(panel.big_state.text(), 'เชื่อมต่อ Ollama ไม่ได้')
        self.assertEqual(panel.start_button.text(), 'ตรวจโมเดล')
        self.assertFalse(window.go.isEnabled())
        with patch.object(LocalClient, 'models', return_value=['gemma4:e2b']):
            window.check_local_models()
            self.wait_until(lambda: window.model_check is None)
        self.assertTrue(window.go.isEnabled())
        self.assertEqual(window.ready_model(), 'gemma4:e2b')

    def test_result_keeps_its_filename_when_a_new_image_is_opened(self):
        window = self.window
        first = Path(self.directory) / 'first.png'
        second = Path(self.directory) / 'second.png'
        Image.new('RGB', (80, 40)).save(first)
        Image.new('RGB', (80, 40), 'white').save(second)
        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(first), '')):
            window.choose.click()
        with patch.object(LocalClient, 'translate_result', return_value=TranslationResult('Wait.', 'รอก่อน')):
            window.go.click()
            self.wait_for_worker()
        self.assertEqual(window.result_input.text(), 'ภาพ first.png')
        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(second), '')):
            window.choose.click()
        self.assertEqual(window.result_input.text(), 'คำแปลก่อนเปลี่ยนภาพ · ภาพ first.png')
        self.assertEqual(window.output.toPlainText(), 'รอก่อน')

    def wait_until(self, condition):
        deadline = time.monotonic() + 5
        while not condition() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(condition())

    def test_startup_starts_ollama_and_preloads_the_model_unless_turned_off(self):
        window = self.window
        with patch.object(window.ollama, 'ensure', return_value='started') as ensure,                 patch.object(LocalClient, 'models', return_value=['gemma4:e2b']),                 patch.object(LocalClient, 'load') as load:
            window.check_local_models(startup=True)
            self.wait_until(lambda: window.model_check is None and window.model_warm is None)
        ensure.assert_called_once()
        load.assert_called_once_with('gemma4:e2b', keep_alive='10m', warm_up=True)
        self.assertEqual(window.model_state.text(), 'พร้อมใช้')
        self.assertIn('โหลดพร้อมแล้ว', window.status.text())

        with patch.object(window.ollama, 'ensure', return_value='running'),                 patch.object(LocalClient, 'models', return_value=['gemma4:e2b']),                 patch.object(LocalClient, 'load', side_effect=RuntimeError('Ollama ไม่พบโมเดล gemma4:e2b')):
            window.check_local_models(startup=True)
            self.wait_until(lambda: window.model_check is None and window.model_warm is None)
        self.assertEqual(window.model_state.text(), 'โหลดโมเดลไม่สำเร็จ')

        with patch.object(window.ollama, 'ensure', side_effect=RuntimeError('ยังไม่พบ Ollama ในเครื่อง')),                 patch.object(LocalClient, 'load') as load:
            window.check_local_models(startup=True)
            self.wait_until(lambda: window.model_check is None)
        load.assert_not_called()
        self.assertEqual(window.model_state.text(), 'เชื่อมต่อ Ollama ไม่ได้')
        self.assertIn('ยังไม่พบ Ollama', window.status.text())

        window.journal.save_preferences({'ollama_start': '0'})
        with patch.object(window.ollama, 'ensure') as ensure,                 patch.object(LocalClient, 'models', return_value=['gemma4:e2b']),                 patch.object(LocalClient, 'load') as load:
            window.check_local_models(startup=True)
            self.wait_until(lambda: window.model_check is None)
        ensure.assert_not_called()
        load.assert_not_called()

    def test_closing_while_ollama_starts_closes_without_waiting_for_it(self):
        window = self.window
        started = threading.Event()

        def slow_start(wait=30):
            started.set()
            while not window.ollama.cancelled.wait(0.01):
                pass
            raise RuntimeError('ยกเลิกการเปิด Ollama แล้ว')

        with patch.object(window.ollama, 'ensure', side_effect=slow_start),                 patch.object(window.ollama, 'stop') as stop, patch.object(LocalClient, 'load') as load,                 patch.object(QMessageBox, 'information') as info:
            window.check_local_models(startup=True)
            self.assertTrue(started.wait(5))
            self.assertTrue(window.close())
            QTest.qWait(20)
        info.assert_not_called()
        stop.assert_called_once()
        load.assert_not_called()
        self.assertFalse(window.model_check.isRunning() if window.model_check else False)

    def test_closing_while_live_mode_warms_the_model_up_does_not_ask_to_wait(self):
        # After a graphics driver update the warm-up can take minutes; it must not hold the window open.
        window = self.window
        release, waited = threading.Event(), []
        session = window.live_page.session
        session.running = True
        session.warm = lambda first=False: (lambda: release.wait(5))
        session.keep_warm(first=True)
        self.assertIsNotNone(window.live_page.warming())
        self.assertFalse(window.live_page.busy())
        threading.Timer(0.2, lambda: (waited.append(True), release.set())).start()
        with patch.object(window.ollama, 'stop'), patch.object(QMessageBox, 'information') as info:
            self.assertTrue(window.close())
        info.assert_not_called()
        self.assertEqual(waited, [True], 'closing waits for the warm-up out of sight')
        self.assertFalse(window.isVisible())

    def test_settings_saves_the_ollama_start_choice(self):
        dialog = SettingsDialog(self.window.journal, self.window.profiles,
                                {'game': 'aion2', 'model': 'gemma4:e2b', 'ollama_start': '0'}, self.window)
        self.assertFalse(dialog.auto_start.isChecked())
        dialog.auto_start.setChecked(True)
        dialog.accept()
        self.assertEqual(self.window.journal.preferences()['ollama_start'], '1')
        dialog.deleteLater()

    def test_live_diagnostics_are_off_by_default_and_follow_the_setting(self):
        from lorelens.live import DiagnosticsLog
        window = self.window
        self.assertIsNone(window.live_page.session.trace)

        def accept(dialog):
            self.assertFalse(dialog.diagnostics.isChecked())
            dialog.diagnostics.setChecked(True)
            dialog.accept()
            return QDialog.DialogCode.Accepted
        with patch.object(SettingsDialog, 'exec', accept):
            window.open_settings()
        self.assertEqual(window.journal.preferences()['live_diagnostics'], '1')
        self.assertIsInstance(window.live_page.session.trace, DiagnosticsLog)
        self.assertEqual(window.live_page.session.trace.path.name, 'live-diagnostics.jsonl')
        again = Window()
        self.addCleanup(again.close)
        self.assertIsInstance(again.live_page.session.trace, DiagnosticsLog, 'kept on restart')

        def turn_off(dialog):
            dialog.diagnostics.setChecked(False)
            dialog.accept()
            return QDialog.DialogCode.Accepted
        with patch.object(SettingsDialog, 'exec', turn_off):
            window.open_settings()
        self.assertIsNone(window.live_page.session.trace)

    def test_vram_saving_is_off_by_default_and_reloads_the_model_when_changed(self):
        from lorelens import core
        window = self.window
        self.addCleanup(core.set_low_vram, False)
        self.assertFalse(core.low_vram())
        window.model_phase = 'ready'

        def turn_on(dialog):
            self.assertFalse(dialog.low_vram.isChecked())
            dialog.low_vram.setChecked(True)
            dialog.accept()
            return QDialog.DialogCode.Accepted
        with patch.object(SettingsDialog, 'exec', turn_on), patch.object(window, 'preload_model') as preload:
            window.open_settings()
        self.assertEqual(window.journal.preferences()['low_vram'], '1')
        self.assertTrue(core.low_vram())
        preload.assert_called_once_with(window.model.currentText(), reload=True)
        core.set_low_vram(False)
        again = Window()
        self.addCleanup(again.close)
        self.assertTrue(core.low_vram(), 'kept on restart')

        def unchanged(dialog):
            dialog.accept()
            return QDialog.DialogCode.Accepted
        with patch.object(SettingsDialog, 'exec', unchanged), patch.object(window, 'preload_model') as preload:
            window.open_settings()
        preload.assert_not_called()
        # Turning it off must take the model out first: Ollama keeps serving the one loaded with the CPU reader.
        order = []
        with patch.object(LocalClient, 'unload', side_effect=lambda model: order.append('unload')), \
                patch.object(LocalClient, 'load', side_effect=lambda *a, **k: order.append('load')):
            window.preload_model('gemma4:e2b', reload=True)
            self.wait_until(lambda: window.model_warm is None)
        self.assertEqual(order, ['unload', 'load'])

    def test_settings_keeps_only_installed_models_after_check(self):
        dialog = SettingsDialog(self.window.journal, self.window.profiles,
                                {'game': 'aion2', 'model': 'gemma4:e2b'}, self.window)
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

        with patch('lorelens.game_picker.find_installed_games', return_value=titles), patch.object(GamePicker, 'exec', pick), \
                patch.object(QMessageBox, 'question') as question, \
                patch.object(self.window.library_page, 'discover_sources') as discover:
            self.click(self.window.add_game)
            self.assertEqual(self.window.profile['name'], 'Ember Roads')
            question.assert_not_called()  # adding a game never blocks translation with a research question
            discover.assert_not_called()
            self.assertIn('หน้าคลังข้อมูลเกม', self.window.status.text())
            self.assertFalse(self.window.library_page.permission.isChecked())
            custom_game = self.window.profile['id']
            chosen_row = 0
            self.click(self.window.add_game)
            self.assertEqual(self.window.profile['id'], 'aion2')
            chosen_row = 1
            self.click(self.window.add_game)
            self.assertEqual(self.window.profile['id'], custom_game)
            self.assertNotIn('หน้าคลังข้อมูลเกม', self.window.status.text(), 'only a newly added game gets the hint')
        self.assertEqual(self.window.journal.library.games(), [(custom_game, 'Ember Roads')])

    def test_library_invites_research_for_a_game_without_notes_and_opens_the_glossary(self):
        window = self.window
        ember = window.journal.library.add_game('Ember Roads')
        window.add_game_profile(ember, 'Ember Roads')
        with patch.object(window.library_page, 'discover_sources') as discover:
            window.library_page.set_game(ember, 'Ember Roads', window.profiles[ember])
        discover.assert_not_called()  # reading the web stays user-driven
        self.assertIn('ค้นหาข้อมูลเกมให้', window.library_page.status.text())
        window.journal.library.add_notes(ember, ['Ember note'], '', '2026-12-07')
        window.library_page.set_game(ember, 'Ember Roads', window.profiles[ember])
        self.assertNotIn('ค้นหาข้อมูลเกมให้', window.library_page.status.text())
        window.game.setCurrentIndex(window.game.findData(ember))
        with patch.object(GlossaryDialog, 'exec', return_value=QDialog.DialogCode.Rejected) as opened:
            window.library_page.glossary_button.click()
        opened.assert_called_once()  # the library opens the same glossary dialog as the translator page

    def test_default_model_is_gemma4_e2b_when_installed(self):
        from lorelens.settings_panel import set_model_choices
        from PySide6.QtWidgets import QComboBox
        combo = QComboBox()
        set_model_choices(combo, ['gemma3:4b', 'gemma4:e2b'], None)
        self.assertEqual(combo.currentText(), 'gemma4:e2b')
        set_model_choices(combo, ['gemma3:4b', 'gemma4:e2b'], 'gemma3:4b')
        self.assertEqual(combo.currentText(), 'gemma3:4b', 'a saved choice wins')
        set_model_choices(combo, ['gemma3:4b'], None)
        self.assertEqual(combo.currentText(), 'gemma3:4b')

    def test_a_known_game_in_front_selects_it_and_shows_the_quick_bar(self):
        window = self.window
        other = window.journal.library.add_game('Ember Roads')
        window.add_game_profile(other, 'Ember Roads')
        window.journal.set_game_executable(other, 'ember.exe')
        window.load_game_executables()
        self.assertEqual(window.watcher.games, {'ember.exe': other})
        window.journal.set_live_consent(other, 2, '2026-12-07')
        with patch('lorelens.live_panel.foreground_exe', return_value=('ember.exe', 42)):
            window.watcher.entered.emit(other)
        self.assertEqual(window.profile['id'], other)
        self.assertTrue(window.live_page.quick.isVisible())
        window.watcher.left.emit()
        self.assertFalse(window.live_page.quick.isVisible())

    def test_linked_game_in_front_opens_it_when_no_game_is_selected(self):
        # AION 2 is not reopened at startup when no launcher reports it, but its linked window still brings it up.
        journal = self.window.journal
        journal.save_preferences({'game': 'aion2'})
        journal.set_game_executable('aion2', 'aion2.exe')
        journal.set_live_consent('aion2', 2, '2026-12-07')
        self.scan.return_value = []
        window = Window()
        self.addCleanup(window.close)
        self.assertIsNone(window.profile)
        self.assertEqual(window.watcher.games, {'aion2.exe': 'aion2'})
        with patch('lorelens.live_panel.foreground_exe', return_value=('aion2.exe', 42)):
            window.watcher.entered.emit('aion2')
        self.assertEqual(window.profile['id'], 'aion2')
        self.assertTrue(window.live_page.quick.isVisible())
        window.live_page.shutdown()

    def test_foreground_game_cannot_switch_an_inflight_translation(self):
        window = self.window
        other = window.journal.library.add_game('Ember Roads')
        window.add_game_profile(other, 'Ember Roads')
        window.source.setPlainText('Wait at the gate.')
        with patch.object(LocalClient, 'translate_result', return_value=TranslationResult('Wait at the gate.', 'รอที่ประตู')):
            window.go.click()
            window.watcher.entered.emit(other)
            self.wait_for_worker()
        self.assertEqual(window.profile['id'], 'aion2')
        self.assertEqual(window.output.toPlainText(), 'รอที่ประตู')

    def test_empty_input_warning(self):
        with patch.object(QMessageBox, 'warning') as warning:
            self.click(self.window.go)
        warning.assert_called_once()
        self.assertIsNone(self.window.worker)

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

    def test_worker_failure_recovers_and_reports_error(self):
        self.window.source.setPlainText('Wait here.')
        with patch('lorelens.app.LocalClient.translate_result', side_effect=RuntimeError('Ollama timed out.')):
            self.click(self.window.go)
            self.wait_for_worker()
        self.assertEqual(self.window.status.text(), 'Ollama timed out.')
        self.assertTrue(self.window.go.isEnabled())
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

    def test_translation_available_when_journal_cannot_open(self):
        with tempfile.TemporaryDirectory() as directory:
            (Path(directory) / 'LoreLens').touch()
            with patch.dict(os.environ, {'LOCALAPPDATA': directory}):
                window = Window()
            try:
                window.show()
                self.assertIn('เปิดไฟล์ข้อมูลในเครื่องไม่ได้', window.status.text())
                window.game.setCurrentIndex(window.game.findData('aion2'))
                window.show_installed_models(['gemma4:e2b'])
                self.assertFalse(window.glossary.isEnabled())
                window.source.setPlainText('Wait here.')
                with patch('lorelens.app.LocalClient.translate_result', return_value=TranslationResult('Wait here.', 'รอที่นี่')):
                    self.click(window.go)
                    deadline = time.monotonic() + 5
                    while window.worker is not None and time.monotonic() < deadline:
                        QTest.qWait(10)
                    self.assertIsNone(window.worker)
                self.assertEqual(window.output.toPlainText(), 'รอที่นี่')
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
        self.assertIn('ซ้ำ', dialog.message.text())
        dialog.remove_row()
        dialog.accept()
        window.source.setPlainText('Wait, Daeva.')
        with patch('lorelens.app.LocalClient.translate_result', return_value=TranslationResult('Wait, Daeva.', 'รอก่อน เดวา')) as translate:
            self.click(window.go)
            self.wait_for_worker()
        self.assertEqual(translate.call_args.kwargs['profile']['glossary'], {'Daeva': 'เดวา'})

    def test_blank_image_reports_no_text(self):
        self.window.image = b'image'
        result = TranslationResult('', NO_TEXT, 'no_text')
        with patch('lorelens.app.LocalClient.translate_result', return_value=result):
            self.click(self.window.go)
            self.wait_for_worker()
        self.assertEqual(self.window.output.toPlainText(), NO_TEXT)
        self.assertIn('ไม่พบบทพูด', self.window.status.text())
        self.assertFalse(self.window.retranslate.isEnabled())

    def test_translation_sends_only_text_glossary_and_game_library(self):
        window = self.window
        window.source.setPlainText('Wait here.')
        with patch('lorelens.app.LocalClient.translate_result',
                   return_value=TranslationResult('Wait, Dadeva.', 'รอก่อน Dadeva')) as translate:
            self.click(window.go)
            self.wait_for_worker()
            self.assertEqual(set(translate.call_args.kwargs), {'model', 'profile', 'text', 'image', 'journal', 'recent'})
            self.assertIs(translate.call_args.kwargs['journal'], window.journal)
            window.transcript.setPlainText('Wait, Daeva.')
            self.click(window.retranslate)
            self.wait_for_worker()
            self.assertEqual(translate.call_args.kwargs['text'], 'Wait, Daeva.')
            self.assertIsNone(translate.call_args.kwargs['image'])
        self.assertFalse(hasattr(window, 'session'))
        self.assertEqual([button.text() for button in window.nav_buttons],
                         ['แปลสด', 'แปลภาพและข้อความ', 'คลังข้อมูลเกม'])

    def test_sidebar_switches_pages_and_columns_stack_on_a_narrow_window(self):
        from PySide6.QtWidgets import QBoxLayout
        window = self.window
        window.nav_buttons[2].click()
        self.assertIs(window.pages.currentWidget().widget(), window.library_page)
        self.assertTrue(window.nav_buttons[2].isChecked())
        window.resize(1160, 780)
        window.fit_columns()
        self.assertEqual(window.live_page.columns.direction(), QBoxLayout.Direction.LeftToRight)
        self.assertEqual(window.split.orientation(), Qt.Orientation.Horizontal)
        window.resize(740, 600)
        window.fit_columns()
        self.assertEqual(window.live_page.columns.direction(), QBoxLayout.Direction.TopToBottom)
        self.assertEqual(window.library_page.columns.direction(), QBoxLayout.Direction.TopToBottom)
        self.assertEqual(window.split.orientation(), Qt.Orientation.Vertical)
        library = window.library_page
        # Pixel widths are measured on native Windows (STATUS); offscreen fonts differ.
        self.assertEqual(library.extra_actions.indexOf(library.suggest), 0, 'narrow: table buttons on two lines')
        self.assertEqual(library.layout().contentsMargins().left(), 14)
        window.resize(1160, 780)
        window.fit_columns()
        self.assertEqual(library.note_actions.indexOf(library.suggest), 2)
        self.assertEqual(library.extra_actions.count(), 0)

    def test_subtitle_region_is_remembered_for_next_image_of_same_game_only(self):
        window = self.window
        first = Path(self.directory) / 'first.png'
        second = Path(self.directory) / 'second.png'
        Image.new('RGB', (2400, 1200), 'white').save(first)
        Image.new('RGB', (1200, 600), 'white').save(second)
        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(first), '')):
            self.click(window.choose)

        def select(dialog):
            dialog.set_crop((400, 900, 2000, 1100))
            dialog.accept()
            return dialog.result()

        with patch.object(CropDialog, 'exec', new=select):
            self.click(window.crop_image)
        self.assertIsNotNone(window.journal.subtitle_region('aion2'))
        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(second), '')):
            self.click(window.choose)
        self.assertEqual(window.image_crop, (200, 450, 1000, 550))
        with Image.open(io.BytesIO(window.image)) as image:
            self.assertEqual(image.size, (800, 100))
        self.assertIn('ที่จำไว้', window.status.text())

        def full(dialog):
            dialog.use_full_image()
            return dialog.result()

        with patch.object(CropDialog, 'exec', new=full):
            self.click(window.crop_image)
        self.assertIsNone(window.journal.subtitle_region('aion2'))
        window.journal.set_subtitle_region('aion2', (0.1, 0.7, 0.9, 0.9))
        other = window.journal.library.add_game('Ember Roads')
        window.add_game_profile(other, 'Ember Roads')
        window.game.setCurrentIndex(window.game.findData(other))
        self.assertIsNone(window.region)
        with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(second), '')):
            self.click(window.choose)
        self.assertIsNone(window.image_crop)

    def test_last_three_lines_are_context_until_new_scene_or_game_switch(self):
        window = self.window
        results = [TranslationResult(f'Line {index}.', f'บรรทัด {index}') for index in range(4)]
        with patch('lorelens.app.LocalClient.translate_result', side_effect=results) as translate:
            for index in range(4):
                window.source.setPlainText(f'Line {index}.')
                self.click(window.go)
                self.wait_for_worker()
            self.assertEqual([line['source'] for line in translate.call_args.kwargs['recent']],
                             ['Line 0.', 'Line 1.', 'Line 2.'])
        self.assertEqual(window.context_label.text(), 'จำบทก่อนหน้า 3/3 บรรทัด')

        with patch('lorelens.app.LocalClient.translate_result',
                   return_value=TranslationResult('Line 3 fixed.', 'บรรทัด 3 แก้แล้ว')) as translate:
            window.transcript.setPlainText('Line 3 fixed.')
            self.click(window.retranslate)
            self.wait_for_worker()
            self.assertEqual([line['source'] for line in translate.call_args.kwargs['recent']],
                             ['Line 1.', 'Line 2.'])
        self.assertEqual(window.recent.snapshot()[-1]['source'], 'Line 3 fixed.')

        with patch('lorelens.app.LocalClient.translate_result',
                   return_value=TranslationResult('', NO_TEXT, 'no_text')) as translate:
            window.image = b'image'
            self.click(window.go)
            self.wait_for_worker()
        self.assertEqual(len(window.recent), 3)
        self.click(window.new_scene)
        self.assertEqual(len(window.recent), 0)
        self.assertFalse(window.new_scene.isEnabled())
        with patch('lorelens.app.LocalClient.translate_result',
                   return_value=TranslationResult('Hello.', 'สวัสดี')) as translate:
            window.image = None
            window.source.setPlainText('Hello.')
            self.click(window.go)
            self.wait_for_worker()
            self.assertEqual(translate.call_args.kwargs['recent'], ())
        other = window.journal.library.add_game('Ember Roads')
        window.add_game_profile(other, 'Ember Roads')
        window.game.setCurrentIndex(window.game.findData(other))
        self.assertEqual(len(window.recent), 0)
