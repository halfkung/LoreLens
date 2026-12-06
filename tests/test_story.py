import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from lorelens.core import LocalClient, load_profile
from lorelens.storage import Journal


class TestStory(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / 'journal.db'
        self.journal = Journal(self.path)
        self.store = self.journal.story
        self.journal.add('aion2', 'intro', 'The guard waits.', 'ยามกำลังรอ', True)
        self.journal.add('aion2', 'intro', 'Unverified line.', 'บทพูดที่ยังไม่ตรวจ')
        self.journal.add('aion2', 'other', 'Other session.', 'อีกเซสชัน', True)
        self.journal.add('another', 'intro', 'Other game.', 'อีกเกม', True)
        self.entry, self.draft = [row['id'] for row in self.store.entries('aion2', 'intro')]

    def test_only_reviewed_same_session_entries_can_be_linked(self):
        other_session = self.store.entries('aion2', 'other')[0]['id']
        other_game = self.store.entries('another', 'intro')[0]['id']
        for invalid in (self.draft, other_session, other_game):
            with self.assertRaisesRegex(ValueError, 'same game and session'):
                self.store.save_event('aion2', 'intro', 'The guard was waiting.', [self.entry, invalid])
        self.assertEqual(self.store.events('aion2', 'intro'), [])

    def test_approved_event_survives_reopen_and_entry_changes_clear_approval(self):
        event = self.store.save_event('aion2', 'intro', 'ยามกำลังรอ', [self.entry])
        self.assertEqual(self.store.approved_summaries('aion2', 'intro'), [])
        self.store.approve('aion2', 'intro', event)
        reopened = Journal(self.path).story
        self.assertEqual(reopened.approved_summaries('aion2', 'intro'), ['ยามกำลังรอ'])
        self.assertEqual(reopened.approved_summaries('aion2', 'other'), [])
        self.assertEqual(reopened.approved_summaries('another', 'intro'), [])
        self.assertEqual(reopened.export('aion2', 'intro')['events'][0]['evidence'], [self.entry])
        reopened.edit_entry('aion2', 'intro', self.entry, 'The guard waits.', 'ยามยังอยู่ที่เดิม', True)
        self.assertEqual(reopened.approved_summaries('aion2', 'intro'), [])
        reopened.approve('aion2', 'intro', event)
        reopened.delete_entry('aion2', 'intro', self.entry)
        self.assertEqual(reopened.events('aion2', 'intro')[0]['evidence'], [])
        with self.assertRaises(ValueError):
            reopened.approve('aion2', 'intro', event)
        self.journal.clear('aion2', 'intro')
        self.assertEqual(reopened.export('aion2', 'intro')['events'], [])
        self.assertEqual(len(reopened.entries('aion2', 'other')), 1)

    def test_legacy_writer_cannot_leave_approved_events_with_deleted_evidence(self):
        event = self.store.save_event('aion2', 'intro', 'ยามกำลังรอ', [self.entry])
        self.store.approve('aion2', 'intro', event)
        with closing(sqlite3.connect(self.path)) as legacy, legacy:
            legacy.execute('PRAGMA foreign_keys=OFF')
            legacy.execute('DELETE FROM journal WHERE game=? AND session=?', ('aion2', 'intro'))

        self.assertEqual(self.store.approved_summaries('aion2', 'intro'), [])
        self.assertEqual(self.store.events('aion2', 'intro')[0]['evidence'], [])
        self.assertEqual(len(self.store.entries('aion2', 'other')), 1)

    def test_story_context_is_opt_in_and_scoped(self):
        event = self.store.save_event('aion2', 'intro', 'The guard was waiting.', [self.entry])
        client = LocalClient()
        args = dict(model='gemma3:4b', profile=load_profile(), text='Wait here.', journal=self.journal, session='intro')
        with patch.object(client, '_model_digest', return_value=None), patch.object(client, '_chat', return_value='รอที่นี่') as chat:
            client.translate_result(**args, use_story=True)
            self.assertNotIn('observed_events', chat.call_args.args[0]['messages'][1]['content'])
            self.store.approve('aion2', 'intro', event)
            client.translate_result(**args, use_story=True)
            context = json.loads(chat.call_args.args[0]['messages'][1]['content'].partition('\n')[2])
            self.assertEqual(context['observed_events'], ['The guard was waiting.'])
            for changes in ({'use_story': False}, {'use_story': True, 'session': 'other'}):
                client.translate_result(**(args | changes))
                self.assertNotIn('observed_events', chat.call_args.args[0]['messages'][1]['content'])
