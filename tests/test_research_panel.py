import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from lorelens.core import LocalClient, load_profile, lore_excerpts, split_excerpts, verified_terms
from lorelens.library_panel import LibraryPanel, TermDialog
from lorelens.research import _PageText
from lorelens.storage import Journal


class TestResearchHelpers(unittest.TestCase):
    def test_tables_and_citations_are_not_page_text(self):
        parser = _PageText()
        parser.feed('<p>The Elyos live in Elysea.<sup>[1]</sup></p><table><tr><td>Publisher NC</td></tr></table>')
        text = ' '.join(' '.join(parser.parts).split())
        self.assertEqual(text, 'The Elyos live in Elysea.')

    def test_excerpts_split_on_words_within_size(self):
        excerpts = split_excerpts('word ' * 3000, 5000)
        self.assertEqual(len(excerpts), 3)
        self.assertTrue(all(len(excerpt.encode('utf-8')) <= 5000 for excerpt in excerpts))
        self.assertEqual(split_excerpts('', 100), [])

    def test_lore_excerpts_ignore_game_title_and_keep_page_order(self):
        release = 'Aion Aion Aion was released on Steam with sales charts and Aion reviews. ' * 20
        backstory = 'The god Aion created Atreia. The Balaur and the Tower of Eternity shaped the world. ' * 20
        setting = 'The Elyos and Asmodians are two races at war in an ancient realm. ' * 20
        text = ' '.join((release, backstory, release, setting))
        picked = lore_excerpts(text, len(release.encode()) + 5, 2, ('Aion', 'Balaur', 'Elyos'), 'AION 2')
        self.assertEqual(len(picked), 2)
        self.assertIn('Atreia', picked[0])
        self.assertIn('Asmodians', picked[1])
        self.assertTrue(all('Atreia' in excerpt or 'Asmodians' in excerpt for excerpt in picked))
        unfiltered = lore_excerpts(text, len(release.encode()) + 5, 1, ('Aion',), '')
        self.assertIn('released on Steam', unfiltered[0])

    def test_term_suggestions_must_appear_verbatim(self):
        notes = 'The Elyos live in Elysea. The Tower of Eternity stands at the center of Atreia.'
        answer = '- Elyos\n2. "Elysea"\nTower of Eternity\nAsmodae\nthe tower\nNONE\nElyos\nX'
        self.assertEqual(verified_terms(answer, notes), ['Elyos', 'Elysea', 'Tower of Eternity'])


class TestResearchPanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.journal = Journal(Path(directory) / 'j.db')
        self.profile = load_profile()
        self.panel = LibraryPanel(self.journal, lambda: 'gemma4:e2b', None)
        self.addCleanup(self.panel.deleteLater)
        self.panel.set_game('aion2', 'AION 2', self.profile)

    def wait(self):
        deadline = time.monotonic() + 5
        while self.panel.worker is not None and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertIsNone(self.panel.worker)

    def test_profile_lists_only_readable_sources_and_user_sources_persist(self):
        readable = [source['url'] for source in self.profile['sources'] if source.get('readable', True)]
        self.assertEqual(self.panel.checked_sources(), readable)
        self.panel.url.setText('https://example.com/lore')
        self.panel.add_source()
        self.panel.add_source()
        self.assertEqual(self.journal.game_sources('aion2'), ['https://example.com/lore'])
        self.assertIn('อยู่ในรายการแล้ว', self.panel.status.text())
        self.assertEqual(self.journal.game_sources('other'), [])
        self.panel.sources.setCurrentRow(0)
        self.panel.remove_selected_source()
        self.assertEqual(self.journal.game_sources('aion2'), ['https://example.com/lore'])
        self.panel.sources.setCurrentRow(self.panel.sources.count() - 1)
        self.panel.remove_selected_source()
        self.assertEqual(self.journal.game_sources('aion2'), [])

    def test_research_needs_permission_then_stores_drafts_and_reports_failures(self):
        with patch('lorelens.library_panel.fetch_source') as fetch:
            self.panel.research.click()
            fetch.assert_not_called()
        self.assertIn('ยืนยันสิทธิ์', self.panel.status.text())
        self.panel.permission.setChecked(True)
        urls = self.panel.checked_sources()

        def fetch_source(url):
            if url == urls[1]:
                raise ValueError('blocked by robots')
            return url, 'The Elyos live in Elysea.'

        with patch('lorelens.library_panel.fetch_source', side_effect=fetch_source), \
             patch.object(LocalClient, 'draft_source_notes', return_value=['The Elyos live in Elysea.']) as draft:
            self.panel.research.click()
            self.wait()
        self.assertIn('hints', draft.call_args.kwargs)
        notes = self.journal.library.notes('aion2')
        self.assertEqual([(note, url, approved) for _, note, url, _, approved in notes],
                         [('The Elyos live in Elysea.', urls[0], 0)])
        self.assertIn('blocked by robots', self.panel.status.text())
        self.assertEqual(self.journal.library.relevant('aion2', 'Elyos Elysea'), [])

    def test_multiple_notes_are_approved_or_deleted_together(self):
        self.journal.library.add_notes('aion2', ['Elysea is bright.', 'Asmodae is dark.', 'Atreia is split.'],
                                       '', '2026-12-06')
        self.panel.refresh()
        self.panel.table.selectRow(0)
        self.panel.table.selectionModel().select(
            self.panel.table.model().index(1, 0),
            self.panel.table.selectionModel().SelectionFlag.Select | self.panel.table.selectionModel().SelectionFlag.Rows)
        self.panel.approve_selected()
        self.assertEqual(sorted(approved for *_, approved in self.journal.library.notes('aion2')), [0, 1, 1])
        self.panel.table.selectAll()
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes):
            self.panel.delete_selected()
        self.assertEqual(self.journal.library.notes('aion2'), [])

    def test_suggested_terms_skip_known_entries_and_add_only_checked(self):
        self.journal.library.add_notes('aion2', ['The Elyos live in Elysea near Atreia.'], '', '2026-12-06')
        offered = []

        def choose(dialog):
            offered.extend(dialog.terms.item(row).text() for row in range(dialog.terms.count()))
            dialog.terms.item(1).setCheckState(Qt.CheckState.Unchecked)
            return QDialog.DialogCode.Accepted

        with patch.object(LocalClient, 'suggest_terms', return_value=['Elyos', 'Elysea', 'Atreia']), \
             patch.object(TermDialog, 'exec', choose):
            self.panel.suggest.click()
            self.wait()
        self.assertEqual(offered, ['Elysea', 'Atreia'])
        glossary = self.journal.glossary('aion2', self.profile['glossary'])
        self.assertEqual(glossary['Elysea'], 'Elysea')
        self.assertNotIn('Atreia', glossary)
        self.assertEqual(glossary['Bulwark'], 'Bulwark')
        self.assertEqual(self.journal.glossary('other', {}), {})


if __name__ == '__main__':
    unittest.main()
