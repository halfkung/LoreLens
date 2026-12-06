import sqlite3
import tempfile
import unittest
from pathlib import Path

from lorelens.backup import backup_database
from lorelens.storage import Journal


class TestBackup(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = self.directory / 'journal.sqlite3'
        self.snapshot = self.directory / 'backup.sqlite3'
        self.journal = Journal(self.source)

    def test_full_snapshot_restores_all_local_data(self):
        game = self.journal.library.add_game('Ember Roads')
        self.journal.add(game, 'intro', 'Wait for Mira.', 'รอมิร่า', True)
        self.journal.add('aion2', 'intro', 'Wait for the guard.', 'รอยาม', True)
        self.journal.set_glossary(game, {'Mira': 'มิร่า'})
        self.journal.save_preferences({'game': game, 'model': 'gemma4:e2b'})
        self.journal.library.add_notes(game, ['Mira is a scout.'], '', '2026-12-06')
        note_id = self.journal.library.notes(game)[0][0]
        self.journal.library.approve(game, note_id)
        entry_id = self.journal.story.entries(game, 'intro')[0]['id']
        event_id = self.journal.story.save_event(game, 'intro', 'รอมิร่า', [entry_id])
        self.journal.story.approve(game, 'intro', event_id)

        backup_database(self.source, self.snapshot)
        self.journal.clear(game, 'intro')
        recovered = Journal(backup_database(self.snapshot, self.directory / 'recovered.sqlite3'))
        self.assertEqual(recovered.preferences(), {'game': game, 'model': 'gemma4:e2b'})
        self.assertEqual(recovered.library.games(), [(game, 'Ember Roads')])
        self.assertEqual(recovered.library.notes(game)[0][1], 'Mira is a scout.')
        self.assertEqual(recovered.glossary(game, {}), {'Mira': 'มิร่า'})
        self.assertEqual(recovered.story.approved_summaries(game, 'intro'), ['รอมิร่า'])
        self.assertEqual(recovered.story.events(game, 'intro')[0]['evidence'], [entry_id])
        self.assertEqual(recovered.recent('aion2', 'intro')[0]['source'], 'Wait for the guard.')
        self.assertEqual(recovered.recent(game, 'other'), [])

    def test_existing_destination_is_never_overwritten(self):
        self.snapshot.write_bytes(b'keep this file')
        with self.assertRaises(FileExistsError):
            backup_database(self.source, self.snapshot)
        self.assertEqual(self.snapshot.read_bytes(), b'keep this file')

    def test_invalid_database_does_not_create_destination(self):
        foreign = self.directory / 'other.sqlite3'
        foreign.write_bytes(b'Not SQLite')
        with self.assertRaises(sqlite3.DatabaseError):
            backup_database(foreign, self.snapshot)
        self.assertFalse(self.snapshot.exists())

    def test_existing_sidecar_is_never_overwritten(self):
        sidecar = self.snapshot.with_name(self.snapshot.name + '-journal')
        sidecar.write_bytes(b'keep this file')
        with self.assertRaises(FileExistsError):
            backup_database(self.source, self.snapshot)
        self.assertFalse(self.snapshot.exists())
        self.assertEqual(sidecar.read_bytes(), b'keep this file')
