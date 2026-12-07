import json
import socket
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lorelens.core import LocalClient, load_profile, split_excerpts, verified_terms
from lorelens.research import _PageText, _read_url, _robots_allows, _tls_context, fetch_source, source_url
from lorelens.storage import Journal


class TestResearch(unittest.TestCase):
    def test_source_rejects_nonpublic_urls(self):
        for url in ('file:///test.txt', 'https://127.0.0.1/intro', 'https://[::1]/',
                    'https://localhost/', 'https://example.com:8080', 'https://user@example.com/',
                    'https://169.254.1.2/', 'https://[::ffff:127.0.0.1]/'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                source_url(url)

    def test_private_dns_answer_never_connects(self):
        addresses = [(socket.AF_INET, socket.SOCK_STREAM, 0, '', ('93.184.216.34', 443)),
                     (socket.AF_INET, socket.SOCK_STREAM, 0, '', ('10.0.0.1', 443))]
        with patch('lorelens.research.socket.getaddrinfo', return_value=addresses), \
             patch('lorelens.research.http.client.HTTPSConnection') as connect:
            with self.assertRaisesRegex(ValueError, 'private or special-use'):
                _read_url('https://example.com/')
            connect.assert_not_called()

    def test_validated_address_is_pinned_to_connection(self):
        address = (socket.AF_INET, socket.SOCK_STREAM, 0, '', ('93.184.216.34', 443))
        with patch('lorelens.research.socket.getaddrinfo', return_value=[address]), \
             patch('lorelens.research.http.client.HTTPSConnection') as transport, \
             patch('lorelens.research.socket.create_connection') as connect:
            response = transport.return_value.getresponse.return_value
            response.status = 404
            _read_url('https://example.com/')
            transport.assert_called_once_with('example.com', 443, timeout=8, context=_tls_context())
            context = _tls_context()
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            self.assertTrue(context.check_hostname)
            transport.return_value._create_connection(('example.com', 443), 8, None)
            connect.assert_called_once_with(('93.184.216.34', 443), 8, None)

    def test_redirect_to_local_is_blocked_and_robots_is_respected(self):
        with patch('lorelens.research._read_url', side_effect=[
            (404, 'text/plain', None, ''), (302, '', 'http://127.0.0.1/', ''),
        ]) as network:
            with self.assertRaises(ValueError):
                fetch_source('https://example.com/intro')
            self.assertEqual(network.call_count, 2)
        with patch('lorelens.research._read_url', return_value=(200, 'text/plain', None,
                   'User-agent: *\nDisallow: /intro')) as network:
            with self.assertRaisesRegex(ValueError, 'disallows'):
                fetch_source('https://example.com/intro')
            network.assert_called_once_with('https://example.com/robots.txt')

    def test_only_visible_source_text_is_returned(self):
        with patch('lorelens.research._read_url', side_effect=[
            (404, 'text/plain', None, ''),
            (200, 'text/html', None, '<head>hidden</head><nav>menu</nav><p>Opening facts.</p><script>code</script>'),
        ]):
            self.assertEqual(fetch_source('https://example.com/intro#title'),
                             ('https://example.com/intro', 'Opening facts.'))

    def test_robots_uses_specific_rules_and_end_anchors(self):
        policy = 'User-agent: *\nAllow: /\nDisallow: /quest/*/spoilers$\nAllow: /quest/opening/spoilers$'
        self.assertFalse(_robots_allows('https://example.com/quest/later/spoilers', policy))
        self.assertFalse(_robots_allows('https://example.com/%71uest/later/spoilers', policy))
        self.assertTrue(_robots_allows('https://example.com/quest/opening/spoilers', policy))
        self.assertTrue(_robots_allows('https://example.com/quest/later/spoilers-notes', policy))
        policy = 'User-agent: *\nDisallow:\nUser-agent: Other\nDisallow: /'
        self.assertTrue(_robots_allows('https://example.com/intro', policy))


class TestLibrary(unittest.TestCase):
    def test_search_introduces_only_approved_same_game_notes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'journal.db'
            journal = Journal(path)
            other = journal.library.add_game('Another game')
            journal.library.add_notes('aion2', ['Aion tower is a starting landmark.', 'Aion later-story draft.'],
                                      'https://example.com/intro', '2026-12-06')
            journal.library.add_notes(other, ['Aion is a different name in this game.'], '', '2026-12-06')
            journal.library.approve('aion2', journal.library.notes('aion2')[-1][0])
            journal.library.approve(other, journal.library.notes(other)[0][0])
            reopened = Journal(path)
            self.assertEqual(reopened.library.games(), [(other, 'Another game')])
            self.assertEqual(len(reopened.library.relevant('aion2', 'Where is the Aion tower?')), 1)
            client = LocalClient()
            args = dict(model='gemma3:4b', profile=load_profile(), text='Where is the Aion tower?',
                        journal=reopened)
            with patch.object(client, '_chat', return_value='[NAME_1] อยู่ที่ไหน') as chat:
                client.translate_result(**args)
                system, user = [value['content'] for value in chat.call_args.args[0]['messages']]
                self.assertIn('reference data only', system)
                facts = json.loads(user.partition('\n')[2])['approved_reference']
                self.assertEqual(facts, [{'note': 'Aion tower is a starting landmark.',
                                          'url': 'https://example.com/intro', 'retrieved': '2026-12-06'}])
                reopened.library.delete('aion2', reopened.library.notes('aion2')[-1][0])
                client.translate_result(**args)
                system, user = [value['content'] for value in chat.call_args.args[0]['messages']]
                self.assertNotIn('approved_reference', user)
                self.assertEqual(reopened.library.relevant('aion2', 'Aion tower'), [])


class TestDeleteGame(unittest.TestCase):
    def test_deleting_a_game_removes_only_its_own_data(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Journal(Path(directory) / 'journal.sqlite3')
            gone, kept = journal.library.add_game('Ember Roads'), journal.library.add_game('Sky Harbor')
            for game in (gone, kept, 'aion2'):
                journal.library.add_notes(game, [f'{game} note about the bridge'], 'https://example.com/', '2026-12-07')
                journal.set_glossary(game, {'Ember': 'Ember'})
                journal.set_game_sources(game, ['https://example.com/'])
                journal.set_subtitle_region(game, (0.1, 0.7, 0.9, 0.9))
                journal.set_live_region(game, 'screen', (0.1, 0.7, 0.9, 0.9))
                journal.set_live_consent(game, 2, '2026-12-07')
                journal.set_game_executable(game, f'{game[:8]}.exe')
                journal.save_preferences({f'manual_game:{game}': '1'})
            journal.save_preferences({'game': gone, 'reopen_game': '1', 'model': 'gemma4:e2b'})
            journal.delete_game(gone)
            preferences = journal.preferences()
            self.assertFalse([name for name in preferences if name.endswith(gone)])
            self.assertNotIn('game', preferences, 'the startup choice pointed at the deleted game')
            self.assertEqual((preferences['reopen_game'], preferences['model']), ('1', 'gemma4:e2b'))
            self.assertEqual([name for _, name in journal.library.games()], ['Sky Harbor'])
            self.assertEqual(journal.library.notes(gone), [])
            self.assertEqual(journal.glossary(gone, {}), {})
            self.assertEqual(journal.library.relevant(gone, 'bridge'), [])
            self.assertIsNone(journal.live_region(gone))
            for game in (kept, 'aion2'):
                with self.subTest(game=game):
                    self.assertEqual(len(journal.library.notes(game)), 1)
                    self.assertEqual(journal.glossary(game, {}), {'Ember': 'Ember'})
                    self.assertEqual(journal.game_sources(game), ['https://example.com/'])
                    self.assertIsNotNone(journal.subtitle_region(game))
                    self.assertIsNotNone(journal.live_consent(game))
                    self.assertIn(game, journal.game_executables().values())
