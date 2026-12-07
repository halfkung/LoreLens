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
from lorelens.research import _PageText, find_game_sources, looks_like_game_article, wikipedia_candidates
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

    def test_game_lookup_tries_article_titles_only_on_english_wikipedia(self):
        self.assertEqual(wikipedia_candidates('Black Myth: Wukong'), [
            'https://en.wikipedia.org/wiki/Black_Myth:_Wukong_(video_game)',
            'https://en.wikipedia.org/wiki/Black_Myth:_Wukong'])
        self.assertEqual(wikipedia_candidates('AION 2')[2:], [
            'https://en.wikipedia.org/wiki/Aion_2_(video_game)', 'https://en.wikipedia.org/wiki/Aion_2'])
        self.assertEqual(len(wikipedia_candidates('Final Fantasy XVI')), 2, 'roman numerals are kept')
        self.assertEqual(wikipedia_candidates('  '), [])
        self.assertTrue(all(url.startswith('https://en.wikipedia.org/wiki/')
                            for url in wikipedia_candidates('a/../../w/api.php?x=1 #frag')))
        self.assertNotIn('/w/api.php', ''.join(wikipedia_candidates('a/../../w/api.php')).replace('%2F', ''))

    def test_game_lookup_skips_missing_unrelated_and_disambiguation_pages(self):
        pages = {
            'https://en.wikipedia.org/wiki/Mercury_(video_game)': ValueError('HTTP 404'),
            'https://en.wikipedia.org/wiki/Mercury': 'Mercury may refer to: a planet, an element, a video game',
            'https://en.wikipedia.org/wiki/Ember_Roads_(video_game)': 'Ember Roads is a 2026 video game set in Varn.',
        }

        def fetch(url):
            page = pages.get(url, ValueError('HTTP 404'))
            if isinstance(page, Exception):
                raise page
            return url, page
        self.assertEqual(find_game_sources('Mercury', fetch=fetch), [])
        self.assertEqual(find_game_sources('Ember Roads', fetch=fetch),
                         [('https://en.wikipedia.org/wiki/Ember_Roads_(video_game)', pages[
                             'https://en.wikipedia.org/wiki/Ember_Roads_(video_game)'])])
        self.assertFalse(looks_like_game_article('Ember Roads is a river in Varn.'))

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

    def test_discovery_needs_permission_keeps_the_page_as_a_source_and_drafts_notes(self):
        self.panel.set_game('ember', 'Ember Roads', {})
        found = [('https://en.wikipedia.org/wiki/Ember_Roads', 'Ember Roads is a video game set in Varn.')]
        with patch('lorelens.library_panel.find_game_sources', return_value=found) as find:
            self.panel.discover.click()
            find.assert_not_called()
        self.assertIn('ยืนยันสิทธิ์', self.panel.status.text())
        self.panel.permission.setChecked(True)
        with patch('lorelens.library_panel.find_game_sources', return_value=found) as find, \
                patch.object(LocalClient, 'draft_source_notes', return_value=['Varn is the setting.']):
            self.panel.discover.click()
            self.wait()
        find.assert_called_once_with('Ember Roads')
        self.assertEqual(self.journal.game_sources('ember'), ['https://en.wikipedia.org/wiki/Ember_Roads'])
        self.assertEqual([(note, approved) for _, note, _, _, approved in self.journal.library.notes('ember')],
                         [('Varn is the setting.', 0)])
        self.assertEqual(self.journal.library.notes('aion2'), [], 'notes stay with their game')
        self.assertIn('ได้โน้ตร่าง 1 ข้อ', self.panel.status.text())
        with patch('lorelens.library_panel.find_game_sources', return_value=[]):
            self.panel.discover.click()
            self.wait()
        self.assertIn('ไม่พบหน้า Wikipedia', self.panel.status.text())
        self.assertEqual(self.journal.game_sources('ember'), ['https://en.wikipedia.org/wiki/Ember_Roads'])

    def test_multiple_notes_are_approved_or_deleted_together(self):
        self.journal.library.add_notes('aion2', ['Elysea is bright.', 'Asmodae is dark.', 'Atreia is split.'],
                                       '', '2026-12-06')
        self.panel.refresh()
        self.panel.table.selectRow(0)
        self.panel.table.selectionModel().select(
            self.panel.table.model().index(1, 0),
            self.panel.table.selectionModel().SelectionFlag.Select | self.panel.table.selectionModel().SelectionFlag.Rows)
        self.assertEqual(self.panel.picked.text(), 'เลือก 2 จาก 3')
        self.panel.approve_selected()
        self.assertEqual(sorted(approved for *_, approved in self.journal.library.notes('aion2')), [0, 1, 1])
        self.panel.table.selectAll()
        self.assertEqual(self.panel.picked.text(), 'เลือก 3 จาก 3')
        with patch.object(QMessageBox, 'question', return_value=QMessageBox.StandardButton.Yes):
            self.panel.delete_selected()
        self.assertEqual(self.journal.library.notes('aion2'), [])

    def test_ticks_select_all_drafts_and_filter_drive_approval(self):
        wiki = 'https://en.wikipedia.org/wiki/Aion_(video_game)'
        self.journal.library.add_notes('aion2', ['Elysea is bright.', 'Asmodae is dark.'], wiki, '2026-12-06')
        self.journal.library.add_notes('aion2', ['Atreia is split.'], '', '2026-12-07')
        self.panel.refresh()
        table = self.panel.table

        def row(text):
            return next(r for r in range(table.rowCount()) if table.item(r, 0).text() == text)

        def approved():
            return {note: flag for _, note, _, _, flag in self.journal.library.notes('aion2')}
        bright, dark, split = row('Elysea is bright.'), row('Asmodae is dark.'), row('Atreia is split.')
        self.assertEqual(table.columnCount(), 3)
        self.assertEqual(table.item(bright, 1).text(), 'Aion (video game)')
        self.assertEqual(table.item(split, 1).text(), 'เขียนเอง')
        self.assertEqual(self.panel.picked.text(), 'เลือก 0 จาก 3')
        table.item(dark, 0).setCheckState(Qt.CheckState.Checked)
        self.assertEqual(self.panel.picked.text(), 'เลือก 1 จาก 3')
        table.selectRow(bright)
        self.assertEqual(self.panel.picked.text(), 'เลือก 1 จาก 3')
        self.panel.approve_selected()  # ticks win over the highlighted row
        self.assertEqual(approved(), {'Elysea is bright.': 0, 'Asmodae is dark.': 1, 'Atreia is split.': 0})
        bright, dark, split = row('Elysea is bright.'), row('Asmodae is dark.'), row('Atreia is split.')
        self.panel.check_drafts()
        self.assertEqual(self.panel.checked_rows(), sorted([bright, split]))
        self.panel.show_filter.setCurrentIndex(2)  # approved only: hidden ticked drafts are dropped
        self.assertEqual(self.panel.visible_rows(), [dark])
        self.assertEqual(self.panel.checked_rows(), [])
        self.assertEqual(self.panel.picked.text(), 'เลือก 0 จาก 1')
        self.panel.select_all.click()
        self.assertEqual(self.panel.checked_rows(), [dark])
        self.assertTrue(self.panel.select_all.isChecked())
        self.panel.show_filter.setCurrentIndex(0)
        self.panel.select_all.click()
        self.assertEqual(self.panel.checked_rows(), [0, 1, 2])
        self.panel.approve_selected()
        self.assertEqual(set(approved().values()), {1})
        table.setCurrentCell(row('Elysea is bright.'), 0)
        self.panel.copy_selected()
        self.assertEqual(self.panel.url.text(), wiki)
        self.assertEqual(self.panel.draft_date, '2026-12-06')
        self.assertEqual(self.panel.note.toPlainText(), 'Elysea is bright.')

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
