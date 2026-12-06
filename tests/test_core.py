import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

from lorelens.core import BASE, MAX_TEXT_LENGTH, Journal, LocalClient, load_profile, payload

class TestCore(unittest.TestCase):
    def test_text_payload(self):
        p=payload('gemma3:4b',load_profile(),text='We must return.')
        self.assertFalse(p['stream']); self.assertIn('We must return.',p['messages'][1]['content']); self.assertNotIn('images',p['messages'][1])
    def test_vision_payload(self):
        p = payload('gemma3:4b', load_profile(), image=b'abc')
        self.assertEqual(p['messages'][1]['images'], ['YWJj'])
        task, _, data = p['messages'][1]['content'].partition('\n')
        self.assertIn('คำบรรยาย', task)
        self.assertEqual(json.loads(data)['current_text'], '')
    def test_empty(self):
        with self.assertRaises(ValueError): payload('gemma3:4b',load_profile())
    def test_text_is_not_silently_truncated(self):
        text = 'x' * MAX_TEXT_LENGTH
        valid = payload('gemma3:4b', load_profile(), text=text)
        _, _, data = valid['messages'][1]['content'].partition('\n')
        self.assertEqual(json.loads(data)['current_text'], text)
        with self.assertRaisesRegex(ValueError, 'at most 6,000'):
            payload('gemma3:4b', load_profile(), text=text + 'x')
    def test_cloud_rejected(self):
        with self.assertRaises(ValueError): payload('gemma3:4b-cloud',load_profile(),text='hi')
    def test_local_endpoint(self): self.assertEqual(BASE,'http://127.0.0.1:11434')
    def test_memory_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'j.db'
            journal = Journal(path)
            journal.add('a', 'one', 'hello', 'สวัสดี', True)
            journal.add('a', 'two', 'other', 'อื่น')
            journal.add('b', 'one', 'different', 'ต่าง')

            reopened = Journal(path)
            self.assertEqual(reopened.recent('a', 'one'), [
                {'source': 'hello', 'translation': 'สวัสดี', 'user_verified': True},
            ])
            reopened.clear('a', 'one')
            self.assertEqual(journal.recent('a', 'one'), [])
            self.assertEqual(journal.recent('a', 'two')[0]['source'], 'other')
            self.assertEqual(journal.recent('b', 'one')[0]['source'], 'different')

    def test_recent_memory_limit_and_order(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Journal(Path(directory) / 'j.db')
            for index in range(8):
                journal.add('aion2', 'one', str(index), 'คำแปล')
            self.assertEqual([row['source'] for row in journal.recent('aion2', 'one')],
                             ['2', '3', '4', '5', '6', '7'])


class TestLocalClient(unittest.TestCase):
    def setUp(self):
        self.client = LocalClient()
        self.client.opener = Mock()

    def translate(self):
        return self.client.translate(model='gemma3:4b', profile=load_profile(), text='Wait here.')

    def test_successful_translation(self):
        self.client.opener.open.return_value = io.BytesIO(json.dumps({
            'done': True, 'done_reason': 'stop', 'message': {'content': ' รอที่นี่ '},
        }).encode())
        self.assertEqual(self.translate(), 'รอที่นี่')
        request = self.client.opener.open.call_args.args[0]
        self.assertEqual(request.full_url, f'{BASE}/api/chat')
        self.assertEqual(json.loads(request.data)['model'], 'gemma3:4b')

    def test_image_transcription_is_retried_as_local_text(self):
        caption = 'This is the story of a scout.'
        self.client.opener.open.side_effect = [
            io.BytesIO(json.dumps({'message': {'content': content}}).encode())
            for content in (caption, 'นี่คือเรื่องราวของหน่วยลาดตระเวน')
        ]
        self.assertEqual(self.client.translate(model='gemma3:4b', profile=load_profile(), image=b'abc'),
                         'นี่คือเรื่องราวของหน่วยลาดตระเวน')
        first, second = [json.loads(call.args[0].data)['messages'][1]
                         for call in self.client.opener.open.call_args_list]
        self.assertIn('images', first)
        self.assertNotIn('images', second)
        self.assertEqual(json.loads(second['content'].partition('\n')[2])['current_text'], caption)

    def test_english_sentence_after_vision_retry_is_an_error(self):
        response = b'{"message":{"content":"This is the story of a scout."}}'
        self.client.opener.open.side_effect = [io.BytesIO(response), io.BytesIO(response)]
        with self.assertRaisesRegex(RuntimeError, 'English instead of Thai'):
            self.client.translate(model='gemma3:4b', profile=load_profile(), image=b'abc')
        self.assertEqual(self.client.opener.open.call_count, 2)

    def test_proper_noun_only_remains_valid(self):
        self.client.opener.open.return_value = io.BytesIO(b'{"message":{"content":"Daeva"}}')
        self.assertEqual(self.client.translate(model='gemma3:4b', profile=load_profile(), image=b'abc'), 'Daeva')
        self.client.opener.open.assert_called_once()

    def test_missing_model(self):
        body = io.BytesIO(b'{"error":"model not found"}')
        self.client.opener.open.side_effect = HTTPError(f'{BASE}/api/chat', 404, '', {}, body)
        with self.assertRaisesRegex(RuntimeError, 'could not find gemma3:4b'):
            self.translate()
        self.assertTrue(body.closed)

    def test_connection_errors(self):
        for error, message in [
            (URLError(ConnectionRefusedError()), 'Cannot connect'),
            (TimeoutError(), 'timed out'),
            (URLError(TimeoutError()), 'timed out'),
            (HTTPError(f'{BASE}/api/chat', 500, '', {}, None), 'HTTP 500'),
        ]:
            with self.subTest(error=error):
                self.client.opener.open.side_effect = error
                with self.assertRaisesRegex(RuntimeError, message):
                    self.translate()

    def test_unusable_translation_responses(self):
        responses = [
            (b'not JSON', 'malformed JSON'),
            (b'[]', 'unexpected response'),
            (b'{"error":"runner failed"}', 'reported an error'),
            (b'{"message":null}', 'invalid translation response'),
            (b'{"message":{"content":42}}', 'invalid translation response'),
            (b'{"message":{"content":"  "}}', 'Empty translation'),
            (b'{"done":false,"message":{"content":"partial"}}', 'incomplete translation'),
            (b'{"done_reason":"length","message":{"content":"partial"}}', 'incomplete translation'),
        ]
        for body, message in responses:
            with self.subTest(body=body):
                self.client.opener.open.return_value = io.BytesIO(body)
                with self.assertRaisesRegex(RuntimeError, message):
                    self.translate()

    def test_model_list_validation(self):
        self.client.opener.open.return_value = io.BytesIO(b'{"models":[{"name":"gemma3:4b"}]}')
        self.assertEqual(self.client.models(), ['gemma3:4b'])
        self.client.opener.open.return_value = io.BytesIO(b'{"models":[null]}')
        with self.assertRaisesRegex(RuntimeError, 'invalid model list'):
            self.client.models()


if __name__=='__main__': unittest.main()
