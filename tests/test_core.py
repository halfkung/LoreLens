import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError, URLError

from PIL import Image

from lorelens.core import (
    BASE, NO_TEXT, PROMPT_BYTES, UNCLEAR, RecentLines, TranslationResult, Journal, LocalClient, load_profile, payload, protect_glossary,
    read_screenshot, render_screenshot, snap_to_glossary,
)
from lorelens.storage import crop_from_region, region_from_crop

class TestCore(unittest.TestCase):
    def test_screenshot_crop_uses_original_pixels_and_validates_bounds(self):
        image = Image.new('RGB', (2560, 1440), 'black')
        crop = (700, 1080, 2100, 1280)
        image.paste('white', crop)
        with Image.open(io.BytesIO(render_screenshot(image))) as full:
            self.assertEqual(full.size, (1600, 900))
        with Image.open(io.BytesIO(render_screenshot(image, crop))) as selected:
            self.assertEqual(selected.size, (1400, 200))
            self.assertEqual(selected.getpixel((0, 0)), (255, 255, 255))
        with self.assertRaisesRegex(ValueError, 'บริเวณที่อยู่ในภาพ'):
            render_screenshot(image, (-1, 0, 90, 90))
        self.assertEqual(image.size, (2560, 1440))

    def test_screenshot_orientation_is_applied_before_cropping(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'portrait.jpg'
            exif = Image.Exif()
            exif[274] = 6
            Image.new('RGB', (100, 60)).save(path, exif=exif)
            screenshot = read_screenshot(path)
            self.assertEqual(screenshot.size, (60, 100))
            with Image.open(io.BytesIO(render_screenshot(screenshot, (10, 50, 60, 100)))) as selected:
                self.assertEqual(selected.size, (50, 50))

    def test_text_payload(self):
        p=payload('gemma3:4b',load_profile(),text='We must return.')
        self.assertFalse(p['stream']); self.assertIn('We must return.',p['messages'][1]['content']); self.assertNotIn('images',p['messages'][1])
    def test_vision_payload(self):
        p = payload('gemma3:4b', load_profile(), image=b'abc', text='Private source context')
        self.assertEqual(p['messages'][1]['images'], ['YWJj'])
        self.assertIn('Do not translate', p['messages'][0]['content'])
        self.assertNotIn('Private source context', p['messages'][1]['content'])
    def test_empty(self):
        with self.assertRaises(ValueError): payload('gemma3:4b',load_profile())
    def test_text_is_not_silently_truncated(self):
        text = 'x' * 1000
        valid = payload('gemma3:4b', load_profile(), text=text)
        self.assertEqual(json.loads(valid['messages'][1]['content'].partition('\n')[2])['current_text'], text)
        with self.assertRaisesRegex(ValueError, 'context limit'):
            payload('gemma3:4b', load_profile(), text='ก' * PROMPT_BYTES)

    def test_prompt_has_no_dialogue_memory_and_keeps_relevant_glossary(self):
        profile = load_profile()
        profile['glossary'] = {'Daeva': 'ผู้พิทักษ์', 'Aion': 'Aion', 'Elyos': 'Elyos'}
        protected, markers = protect_glossary('Meet the Daeva from Aionic.', profile['glossary'])
        request = payload('gemma3:4b', profile, text=protected)
        system, user = [message['content'] for message in request['messages']]
        self.assertLessEqual(len((system + user).encode('utf-8')), PROMPT_BYTES)
        data = json.loads(user.partition('\n')[2])
        self.assertEqual(data['current_text'], 'Meet the [NAME_1] from Aionic.')
        self.assertEqual(markers, {'[NAME_1]': ('Daeva', 'ผู้พิทักษ์')})
        self.assertNotIn('reviewed_dialogue', data)
        self.assertNotIn('observed_events', data)

    def test_recent_lines_keep_last_three_successful_results_only(self):
        recent = RecentLines()
        for index in range(4):
            self.assertTrue(recent.add(TranslationResult(f'line {index}', f'บรรทัด {index}')))
        self.assertFalse(recent.add(TranslationResult('', NO_TEXT, 'no_text')))
        self.assertFalse(recent.add(TranslationResult('Wait [อ่านไม่ชัด]', 'รอ', 'unclear')))
        self.assertEqual([line['source'] for line in recent.snapshot()], ['line 1', 'line 2', 'line 3'])
        recent.drop_last()
        self.assertEqual(len(recent), 2)
        recent.clear()
        self.assertEqual(recent.snapshot(), ())

    def test_previous_lines_reach_prompt_within_budget(self):
        recent = [{'source': 'Mira lost her compass.', 'translation': 'มิราทำเข็มทิศหาย'},
                  {'source': 'x' * 500, 'translation': 'ก' * 500},
                  {'source': 'Who took it?', 'translation': 'ใครเอาไป'},
                  {'source': 'The scout.', 'translation': 'หน่วยสอดแนม'}]
        request = payload('gemma3:4b', load_profile(), text='Give it back to her.', recent=recent)
        system, user = [message['content'] for message in request['messages']]
        self.assertIn('previous_lines', system)
        self.assertLessEqual(len((system + user).encode('utf-8')), PROMPT_BYTES)
        lines = json.loads(user.partition('\n')[2])['previous_lines']
        self.assertEqual([line['source'] for line in lines][-2:], ['Who took it?', 'The scout.'])
        self.assertNotIn('Mira lost her compass.', [line['source'] for line in lines])
        plain = payload('gemma3:4b', load_profile(), text='Give it back to her.')
        self.assertNotIn('previous_lines', plain['messages'][0]['content'])

    def test_glossary_prefers_longer_terms_and_avoids_marker_collisions(self):
        source = 'Captain Mira and MIRA see [NAME_1]. Mira waits.'
        protected, markers = protect_glossary(source, {'Mira': 'มิรา', 'Captain Mira': 'กัปตันมิรา'})
        self.assertEqual(protected, '[NAME_2] and [NAME_3] see [NAME_1]. [NAME_3] waits.')
        self.assertEqual(markers, {'[NAME_2]': ('Captain Mira', 'กัปตันมิรา'), '[NAME_3]': ('Mira', 'มิรา')})

    def test_gemma4_quest_examples_only_guide_matching_text(self):
        profile = load_profile()
        for source in ('Give Mira two torches.', 'Recover a ring from the vault.', 'Mira lent Oren her key.'):
            with self.subTest(source=source):
                system, user = payload('gemma4:e2b', profile, text=source)['messages']
                self.assertIn('Quest action examples', system['content'])
                self.assertEqual(json.loads(user['content'].partition('\n')[2])['current_text'], source)
        for source in ('Give up the hunt.', 'Recover from the illness.', 'Wait here.'):
            with self.subTest(source=source):
                system = payload('gemma4:e2b', profile, text=source)['messages'][0]
                self.assertNotIn('Quest action examples', system['content'])
        system = payload('gemma3:4b', profile, text='Give Mira two torches.')['messages'][0]
        self.assertNotIn('Quest action examples', system['content'])

    def test_examples_yield_to_context_budget(self):
        profile = load_profile()
        source = 'Give Mira the note. ' + 'x' * 1700
        system, user = payload('gemma4:e2b', profile, text=source)['messages']
        self.assertNotIn('Quest action examples', system['content'])
        self.assertEqual(json.loads(user['content'].partition('\n')[2])['current_text'], source)
        self.assertLessEqual(len((system['content'] + user['content']).encode('utf-8')), PROMPT_BYTES)

    def test_spatial_examples_apply_to_matching_gemma4_requests(self):
        profile = load_profile()
        source = 'We will split into separate areas beyond the gate.'
        messages = payload('gemma4:e2b', profile, text=source)['messages']
        self.assertIn('Spatial examples', messages[0]['content'])
        self.assertEqual(json.loads(messages[1]['content'].partition('\n')[2])['current_text'], source)
        messages = payload('gemma4:e2b', profile, text='Divide the grain into three parts.')['messages']
        self.assertNotIn('Spatial examples', messages[0]['content'])
        messages = payload('gemma3:4b', profile, text=source)['messages']
        self.assertNotIn('Spatial examples', messages[0]['content'])

    def test_opening_caption_glossary_keeps_full_names_and_title(self):
        source = 'Luteros and Hithanya saw Balaur past the Bulwark and the AION Tower.'
        protected, markers = protect_glossary(source, load_profile()['glossary'])
        self.assertEqual(protected, '[NAME_1] and [NAME_2] saw [NAME_3] past the [NAME_4] and the [NAME_5].')
        self.assertEqual(list(markers.values()), [
            ('Luteros', 'Luteros'), ('Hithanya', 'Hithanya'), ('Balaur', 'Balaur'),
            ('Bulwark', 'Bulwark'), ('AION Tower', 'หอคอย AION'),
        ])
    def test_cloud_rejected(self):
        with self.assertRaises(ValueError): payload('gemma3:4b-cloud',load_profile(),text='hi')
    def test_local_endpoint(self): self.assertEqual(BASE,'http://127.0.0.1:11434')
    def test_legacy_journal_migrates_and_glossary_stays_per_game(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'old.db'
            connection = sqlite3.connect(path)
            with connection:
                connection.execute('''CREATE TABLE journal(id INTEGER PRIMARY KEY, game TEXT NOT NULL,
                    session TEXT NOT NULL, source TEXT NOT NULL, translation TEXT NOT NULL,
                    verified INTEGER NOT NULL DEFAULT 0, created TEXT DEFAULT CURRENT_TIMESTAMP)''')
                connection.execute("INSERT INTO journal(game, session, source, translation) VALUES ('a','one','old','เก่า')")
            connection.close()
            journal = Journal(path)
            journal.set_glossary('a', {'Daeva': 'เดวา'})
            reopened = Journal(path)
            self.assertEqual(reopened.glossary('a', {'Aion': 'Aion'}), {'Daeva': 'เดวา'})
            self.assertEqual(reopened.glossary('b', {'Aion': 'Aion'}), {'Aion': 'Aion'})
            connection = sqlite3.connect(path)
            with connection:
                rows = connection.execute('SELECT source FROM journal').fetchall()
            connection.close()
            self.assertEqual(rows, [('old',)])

    def test_subtitle_region_is_saved_per_game_and_scales_with_resolution(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'j.db'
            journal = Journal(path)
            region = region_from_crop((480, 900, 1440, 1040), (1920, 1080))
            journal.set_subtitle_region('aion2', region)
            reopened = Journal(path)
            self.assertIsNone(reopened.subtitle_region('other'))
            saved = reopened.subtitle_region('aion2')
            self.assertEqual(crop_from_region(saved, (1920, 1080)), (480, 900, 1440, 1040))
            self.assertEqual(crop_from_region(saved, (3840, 2160)), (960, 1800, 2880, 2080))
            with self.assertRaises(ValueError):
                reopened.set_subtitle_region('aion2', (0.5, 0.2, 0.4, 0.9))
            reopened.set_subtitle_region('aion2', None)
            self.assertIsNone(reopened.subtitle_region('aion2'))
            reopened.save_preferences({'region:aion2': 'not,a,region'})
            self.assertIsNone(reopened.subtitle_region('aion2'))


class TestLocalClient(unittest.TestCase):
    def setUp(self):
        self.client = LocalClient()
        self.client.opener = Mock()

    def translate(self):
        return self.client.translate(model='gemma3:4b', profile=load_profile(), text='Wait here.')

    def response(self, content):
        return io.BytesIO(json.dumps({'message': {'content': content}}).encode())

    def test_successful_translation(self):
        self.client.opener.open.return_value = io.BytesIO(json.dumps({
            'done': True, 'done_reason': 'stop', 'message': {'content': ' รอที่นี่ '},
        }).encode())
        self.assertEqual(self.translate(), 'รอที่นี่')
        request = self.client.opener.open.call_args.args[0]
        self.assertEqual(request.full_url, f'{BASE}/api/chat')
        self.assertEqual(json.loads(request.data)['model'], 'gemma3:4b')

    def test_image_transcription_and_pasted_text_reach_local_translation(self):
        caption = 'This is the story of a scout.'
        self.client.opener.open.side_effect = [
            self.response(caption),
            self.response('นี่คือเรื่องราวของหน่วยลาดตระเวน รอที่นี่'),
        ]
        result = self.client.translate_result('gemma3:4b', load_profile(), image=b'abc', text='Wait here.')
        self.assertEqual(result.source, caption + '\n\nWait here.')
        self.assertEqual(result.translation, 'นี่คือเรื่องราวของหน่วยลาดตระเวน รอที่นี่')
        first, second = [json.loads(call.args[0].data)['messages'][1]
                         for call in self.client.opener.open.call_args_list]
        self.assertIn('images', first)
        self.assertNotIn('images', second)
        self.assertEqual(json.loads(second['content'].partition('\n')[2])['current_text'], result.source)

    def test_a_line_read_again_reuses_its_translation_without_a_second_request(self):
        caption = 'Hold the gate.'
        self.client.opener.open.side_effect = [
            self.response(caption), self.response('รักษาประตูไว้'),
            self.response(f' {caption}  '),  # the same line read again over moving scenery
            self.response('Hold the gate!'), self.response('รักษาประตูไว้!'),
        ]
        reuse = {}
        first = self.client.translate_result('gemma3:4b', load_profile(), image=b'abc', reuse=reuse)
        again = self.client.translate_result('gemma3:4b', load_profile(), image=b'abd', reuse=reuse)
        self.assertIs(again, first)
        self.assertEqual(self.client.opener.open.call_count, 3, 'only the image is read again')
        other = self.client.translate_result('gemma3:4b', load_profile(), image=b'abe', reuse=reuse)
        self.assertEqual(other.translation, 'รักษาประตูไว้!')
        self.assertEqual(len(reuse), 2)
        profile = load_profile()
        profile['glossary'] = {**profile['glossary'], 'gate': 'ประตูเมือง'}
        self.client.opener.open.side_effect = [self.response(caption), self.response('รักษาประตูเมืองไว้')]
        changed = self.client.translate_result('gemma3:4b', profile, image=b'abc', reuse=reuse)
        self.assertEqual(changed.translation, 'รักษาประตูเมืองไว้', 'a glossary edit is not answered from the old translation')

    def test_a_name_misread_by_one_letter_takes_the_glossary_spelling(self):
        glossary = load_profile()['glossary']
        self.assertEqual(snap_to_glossary('Lutheros\nHithanja waits for the Elyas.', glossary),
                         'Luteros\nHithanya waits for the Elyos.')
        for kept in ('Daevas and an Asmodian scout.', 'the lutheros', 'Lutheros-born', 'Power and Towel', 'Lutherans'):
            with self.subTest(kept=kept):
                self.assertEqual(snap_to_glossary(kept, glossary), kept)
        self.assertEqual(snap_to_glossary('Towel', {'Tower': 'หอคอย'}), 'Towel', 'only names kept as they are')
        self.assertEqual(snap_to_glossary('Darin', {'Karin': 'Karin', 'Davin': 'Davin'}), 'Darin', 'ambiguous')
        self.client.opener.open.side_effect = [self.response('Lutheros\nHold the gate.'),
                                               self.response('[NAME_1]\nรักษาประตูไว้')]
        result = self.client.translate_result('gemma3:4b', load_profile(), image=b'abc')
        self.assertEqual(result.source, 'Luteros\nHold the gate.')
        self.assertEqual(result.translation, 'Luteros\nรักษาประตูไว้')
        self.assertEqual(result.missing_terms, ())

    def test_english_translation_is_an_error(self):
        self.client.opener.open.return_value = self.response('This is the story of a scout.')
        with self.assertRaisesRegex(RuntimeError, 'ภาษาอังกฤษแทนภาษาไทย'):
            self.translate()
        self.client.opener.open.assert_called_once()

    def test_translation_preserves_line_breaks_without_rewriting_literal_escapes(self):
        for source, expected in [('Wait.\nGo.', 'รอ\nไป'), (r'Type \n.' + '\nGo.', r'รอ\nไป')]:
            with self.subTest(source=source):
                self.client.opener.open.return_value = self.response(r'รอ\nไป')
                self.assertEqual(self.client.translate(model='gemma4:e2b', profile=load_profile(), text=source), expected)

    def test_blank_and_irrecoverably_unclear_images_skip_translation(self):
        for status, marker in (('no_text', NO_TEXT), ('unclear', UNCLEAR)):
            with self.subTest(status=status):
                self.client.opener.open.reset_mock()
                self.client.opener.open.return_value = self.response(marker)
                result = self.client.translate_result('gemma3:4b', load_profile(), image=b'abc')
                self.assertEqual((result.status, result.translation), (status, marker))
                self.client.opener.open.assert_called_once()

    def test_uniform_image_needs_no_model_inference(self):
        image = io.BytesIO()
        Image.new('RGB', (16, 16)).save(image, format='PNG')
        result = self.client.translate_result('gemma3:4b', load_profile(), image=image.getvalue())
        self.assertEqual((result.status, result.source, result.translation), ('no_text', '', NO_TEXT))
        self.client.opener.open.assert_not_called()

    def test_proper_noun_only_remains_valid(self):
        self.client.opener.open.return_value = self.response('[NAME_1]')
        self.assertEqual(self.client.translate(model='gemma3:4b', profile=load_profile(), text='Daeva'), 'Daeva')
        self.client.opener.open.assert_called_once()

    def test_image_translation_uses_previous_lines_only_in_text_stage(self):
        recent = ({'source': 'Mira lost her compass.', 'translation': 'มิราทำเข็มทิศหาย'},)
        with patch.object(self.client, '_chat', side_effect=['Give it back to her.', 'คืนให้เธอ']) as chat:
            self.client.translate_result('gemma3:4b', load_profile(), image=b'abc', recent=recent)
        vision, text = [call.args[0] for call in chat.call_args_list]
        self.assertNotIn('previous_lines', json.dumps(vision, ensure_ascii=False))
        data = json.loads(text['messages'][1]['content'].partition('\n')[2])
        self.assertEqual(data['previous_lines'], [{'source': 'Mira lost her compass.', 'thai': 'มิราทำเข็มทิศหาย'}])
        self.assertEqual(data['current_text'], 'Give it back to her.')

    def test_missing_glossary_terms_and_unclear_text_are_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            journal = Journal(Path(directory) / 'j.db')
            with patch.object(self.client, '_chat', return_value='เดวา โปรดรอ'):
                result = self.client.translate_result('gemma3:4b', load_profile(), text='Daeva, wait.', journal=journal)
                self.assertEqual(result.missing_terms, ('Daeva',))
            with patch.object(self.client, '_chat', side_effect=['Wait [อ่านไม่ชัด]', 'รอ']):
                result = self.client.translate_result('gemma3:4b', load_profile(), image=b'abc', journal=journal)
                self.assertIn(UNCLEAR, result.translation)
                self.assertEqual(result.status, 'unclear')

    def test_missing_model(self):
        body = io.BytesIO(b'{"error":"model not found"}')
        self.client.opener.open.side_effect = HTTPError(f'{BASE}/api/chat', 404, '', {}, body)
        with self.assertRaisesRegex(RuntimeError, 'ไม่พบโมเดล gemma3:4b'):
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
