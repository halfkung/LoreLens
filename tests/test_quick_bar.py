import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from PySide6.QtCore import QRect, QSize
from PySide6.QtWidgets import QApplication, QDialog

from lorelens.core import load_profile
from lorelens.game_watch import GameWatcher
from lorelens.hotkeys import GlobalHotkeys
from lorelens.quick_bar import bar_position
from lorelens.storage import Journal


class TestGameWatcher(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QApplication.instance() or QApplication([])

    def test_reports_known_game_in_front_pauses_for_own_windows_and_notices_exit(self):
        front = ['code.exe']
        running = {'aion2.exe'}
        watcher = GameWatcher(probe=lambda: (front[0], 7), running=lambda: running)
        watcher.set_games({'AION2.exe': 'aion2'})
        events = []
        watcher.entered.connect(lambda game: events.append(('in', game)))
        watcher.left.connect(lambda: events.append(('out',)))
        watcher.closed.connect(lambda game: events.append(('closed', game)))
        watcher.tick()
        self.assertEqual(events, [], 'an unknown program changes nothing')
        front[0] = 'aion2.exe'
        watcher.tick()
        watcher.tick()
        self.assertEqual(events, [('in', 'aion2')], 'entering is reported once')
        self.assertEqual(watcher.game_window, 7)
        front[0] = None  # LoreLens itself (e.g. the subtitle picker) is in front
        watcher.tick()
        self.assertEqual(events, [('in', 'aion2'), ('out',)])
        front[0] = 'chrome.exe'
        for _ in range(4):
            watcher.tick()
        self.assertEqual(events, [('in', 'aion2'), ('out',)], 'still running: not closed')
        running.clear()
        for _ in range(4):
            watcher.tick()
        self.assertEqual(events[-1], ('closed', 'aion2'))
        self.assertEqual(events.count(('closed', 'aion2')), 1)


class TestQuickBarPlacement(unittest.TestCase):
    def test_default_is_top_centre_and_saved_position_stays_on_screen(self):
        screen = QRect(-1536, 0, 1536, 960)
        size = QSize(300, 40)
        self.assertEqual(bar_position(screen, size).toTuple(), (-1536 + 618, 16))
        self.assertEqual(bar_position(screen, size, (0.5, 0.5)).toTuple(), (-768, 480))
        self.assertEqual(bar_position(screen, size, (0.99, 0.99)).toTuple(), (-300, 920))


class TestGameStorage(unittest.TestCase):
    def test_game_programs_are_validated_isolated_and_listed(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Journal(Path(directory) / 'j.db')
            journal.set_game_executable('aion2', 'AION2.exe')
            journal.set_game_executable('ember', 'Ember.exe')
            self.assertEqual(journal.game_executable('aion2'), 'aion2.exe')
            self.assertEqual(journal.game_executables(), {'aion2.exe': 'aion2', 'ember.exe': 'ember'})
            for bad in ('aion2', 'C:\\Games\\aion2.exe', '../x.exe', 'a' * 200 + '.exe'):
                with self.assertRaises(ValueError):
                    journal.set_game_executable('aion2', bad)
            self.assertEqual(journal.set_game_executable('ember', 'aion2.EXE'), ['aion2'],
                             'one program belongs to one game')
            self.assertEqual(journal.game_executables(), {'aion2.exe': 'ember'})
            self.assertIsNone(journal.game_executable('aion2'))
            self.assertEqual(journal.set_game_executable('aion2', 'AION2.exe'), ['ember'])
            journal.set_game_executable('ember', 'Ember.exe')
            journal.set_game_executable('ember', None)
            self.assertEqual(journal.game_executables(), {'aion2.exe': 'aion2'})
            self.assertEqual(journal.quick_bar(), {'enabled': True, 'position': None, 'screen': None})
            journal.set_quick_bar({'enabled': False, 'position': (0.2, 0.1), 'screen': 'DISPLAY2'})
            self.assertEqual(journal.quick_bar(), {'enabled': False, 'position': (0.2, 0.1), 'screen': 'DISPLAY2'})
            journal.set_quick_bar({'enabled': True, 'position': (0.2, 0.1)})
            self.assertIsNone(journal.quick_bar()['screen'], 'older saves without a screen still load')
            journal.save_preferences({'quick_bar': '{"enabled": "no", "position": [5, -1], "screen": 7}',
                                      'game_exe:bad': '"not a program"'})
            self.assertEqual(journal.quick_bar(), {'enabled': True, 'position': None, 'screen': None})
            self.assertEqual(journal.game_executables(), {'aion2.exe': 'aion2'})


class TestQuickBarPanel(unittest.TestCase):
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
        self.addCleanup(self.panel.shutdown)
        self.journal.set_live_region('aion2', QApplication.primaryScreen().name(), (0.1, 0.7, 0.9, 0.9))
        self.journal.set_game_executable('aion2', 'sample.exe')
        self.front = self.enterContext(patch('lorelens.live_panel.foreground_exe', return_value=('sample.exe', 42)))
        self.panel.session.warm = None
        self.panel.set_game('aion2', 'AION 2', self.profile)

    def test_bar_follows_the_game_and_close_lasts_until_the_game_exits(self):
        self.panel.set_game_in_front(True)
        self.assertFalse(self.panel.quick.isVisible(), 'the game bar requires consent')
        self.journal.set_live_consent('aion2', 2, '2026-12-07')
        self.panel.refresh()
        self.panel.set_game_in_front(True)
        self.assertTrue(self.panel.quick.isVisible())
        self.panel.set_game_in_front(False)
        self.assertFalse(self.panel.quick.isVisible())
        self.panel.set_game_in_front(True)
        self.panel.quick.dismiss()
        self.panel.set_game_in_front(True)
        self.assertFalse(self.panel.quick.isVisible(), 'closed stays closed while the game runs')
        self.panel.game_closed('aion2')
        self.panel.set_game_in_front(True)
        self.assertTrue(self.panel.quick.isVisible())
        self.panel.quick_enabled.setChecked(False)
        self.assertFalse(self.panel.quick.isVisible())
        self.assertFalse(self.journal.quick_bar()['enabled'])
        self.panel.set_game_in_front(True)
        self.assertFalse(self.panel.quick.isVisible())
        self.panel.show_quick.click()
        self.assertTrue(self.panel.quick.isVisible(), 'the page button always shows it')

    def test_bar_returns_to_the_monitor_it_was_dragged_to(self):
        self.journal.set_live_consent('aion2', 2, '2026-12-07')
        self.panel.refresh()
        primary = QApplication.primaryScreen()
        self.panel.quick.moved.emit('DISPLAY2', 0.25, 0.5)
        self.assertEqual(self.journal.quick_bar()['screen'], 'DISPLAY2')
        other = MagicMock(**{'geometry.return_value': QRect(5000, 0, 1000, 800)})
        with patch('lorelens.live_panel.screen_named',
                   side_effect=lambda name: other if name == 'DISPLAY2' else None):
            self.panel.set_game_in_front(True)
        self.assertEqual(self.panel.quick.pos().toTuple(), bar_position(QRect(5000, 0, 1000, 800),
                                                                         self.panel.quick.size(), (0.25, 0.5)).toTuple())
        self.panel.quick.hide()
        self.journal.set_live_region('aion2', 'gone-screen', (0.1, 0.7, 0.9, 0.9))
        with patch('lorelens.live_panel.screen_named', return_value=None):
            self.panel.set_game_in_front(True)  # saved monitor unplugged: fall back to the primary screen
        self.assertTrue(primary.geometry().contains(self.panel.quick.pos()))

    def test_finished_setup_gives_the_caption_the_whole_width_until_details_open(self):
        panel = self.panel
        self.assertEqual(panel.columns.stretch(0), 11, 'setup still needs consent')
        self.journal.set_live_consent('aion2', 2, '2026-12-07')
        panel.refresh()
        self.assertTrue(panel.setup_card.isHidden())
        self.assertEqual(panel.columns.stretch(0), 0)
        panel.details_toggle.setChecked(True)
        self.assertFalse(panel.looks_card.isHidden())
        self.assertEqual(panel.columns.stretch(0), 11)
        panel.details_toggle.setChecked(False)
        self.assertEqual(panel.columns.stretch(0), 0)

    def test_bar_buttons_need_consent_and_drive_live_mode(self):
        self.panel.consent_dialog = MagicMock(return_value=MagicMock(**{
            'exec.return_value': QDialog.DialogCode.Rejected}))
        with patch.object(self.panel.session, 'translate_now') as translate:
            self.panel.quick.translate.emit()
        translate.assert_not_called()
        self.assertFalse(self.panel.session.running)
        self.assertIn('ยืนยันความเสี่ยง', self.panel.quick.title.text())
        self.journal.set_live_consent('aion2', 2, '2026-12-07')
        with patch.object(self.panel.session, 'translate_now') as translate:
            self.panel.quick.translate.emit()
        translate.assert_called_once()
        self.assertTrue(self.panel.session.running)
        self.panel.quick.auto_button.click()
        self.assertTrue(self.panel.session.auto)
        self.assertTrue(self.panel.auto.isChecked())
        self.panel.auto.click()
        self.assertFalse(self.panel.quick.auto_button.isChecked(), 'the bar follows the page button')
        self.panel.stop()

    def test_drag_translate_saves_area_returns_focus_and_translates(self):
        self.journal.set_live_consent('aion2', 2, '2026-12-07')
        with patch('lorelens.live_panel.pick_screen_region', return_value=('screen-x', (0.2, 0.1, 0.6, 0.2))), \
                patch('lorelens.live_panel.restore_foreground') as restore, \
                patch('lorelens.live_panel.screen_named', return_value=QApplication.primaryScreen()), \
                patch.object(self.panel.session, 'translate_now') as translate:
            self.panel.quick.pick.emit()
        restore.assert_called_once_with(42)
        translate.assert_called_once()
        self.assertEqual(self.journal.live_region('aion2'), ('screen-x', (0.2, 0.1, 0.6, 0.2)))
        with patch('lorelens.live_panel.pick_screen_region', return_value=None), \
                patch('lorelens.live_panel.restore_foreground') as restore, \
                patch.object(self.panel.session, 'translate_now') as translate:
            self.panel.quick.pick.emit()
        restore.assert_called_once()
        translate.assert_not_called()
        self.panel.stop()

    def test_wait_pause_resume_and_stop_on_game_exit(self):
        self.journal.set_live_consent('aion2', 2, '2026-12-07')
        self.front.return_value = ('browser.exe', 7)
        self.panel.start_button.click()
        session = self.panel.session
        self.assertTrue(session.auto)
        self.assertTrue(session.paused)
        self.assertFalse(session.timer.isActive())
        self.front.return_value = ('sample.exe', 42)
        self.panel.set_game_in_front(True)
        self.assertTrue(session.timer.isActive())
        self.panel.quick.pause_button.click()
        self.assertTrue(session.paused)
        self.assertFalse(self.panel.hotkeys.ids)
        self.panel.quick.pause_button.click()
        self.assertFalse(session.paused)
        self.front.return_value = ('browser.exe', 7)
        with patch.object(session, 'grab') as grab:
            session.tick()  # The foreground guard also works before the watcher polls.
            session.translate_now()
        grab.assert_not_called()
        self.panel.set_game_in_front(False)
        self.assertTrue(session.paused)
        self.panel.game_closed('aion2')
        self.assertFalse(session.running)

    def test_drag_translate_waits_when_focus_cannot_be_restored(self):
        self.journal.set_live_consent('aion2', 2, '2026-12-07')

        def choose_region():
            self.front.return_value = (None, 12)
            return QApplication.primaryScreen().name(), (0.2, 0.1, 0.6, 0.2)

        with patch('lorelens.live_panel.pick_screen_region', side_effect=choose_region), \
                patch('lorelens.live_panel.restore_foreground') as restore, \
                patch.object(self.panel.session, 'translate_now') as translate:
            self.panel.quick.pick.emit()
        restore.assert_called_once_with(42)
        translate.assert_not_called()

    def test_picker_refreshes_and_requires_a_real_window(self):
        from lorelens.live_panel import GameWindowDialog
        windows = []
        dialog = GameWindowDialog(self.panel, lambda: windows)
        self.addCleanup(dialog.deleteLater)
        self.assertFalse(dialog.use.isEnabled())
        dialog.accept_selection()
        self.assertEqual(dialog.result(), QDialog.DialogCode.Rejected)
        windows.append(('Sample', 'sample.exe'))
        dialog.reload(None)
        dialog.list.setCurrentRow(0)
        self.assertTrue(dialog.use.isEnabled())
        self.assertEqual(dialog.chosen(), 'sample.exe')

    def test_choosing_the_game_window_remembers_its_program(self):
        class Dialog:
            choice, forget = 'AION2.exe', False

            def __init__(dialog, parent, windows, current):
                dialog.forget_chosen = Dialog.forget

            def exec(dialog):
                return QDialog.DialogCode.Accepted

            def chosen(dialog):
                return Dialog.choice

            def deleteLater(dialog):
                pass
        changed = []
        self.panel.executables_changed.connect(lambda: changed.append(True))
        self.panel.window_dialog = Dialog
        with patch('lorelens.live_panel.visible_windows', return_value=[('AION2', 'AION2.exe')]):
            self.panel.choose_window.click()
            self.assertEqual(self.journal.game_executable('aion2'), 'aion2.exe')
            self.assertIn('aion2.exe', self.panel.window_label.text())
            Dialog.forget = True
            self.panel.choose_window.click()
        self.assertIsNone(self.journal.game_executable('aion2'))
        self.assertEqual(changed, [True, True])


if __name__ == '__main__':
    unittest.main()
