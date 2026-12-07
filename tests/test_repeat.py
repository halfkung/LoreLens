import io
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from lorelens.app import Window
from lorelens.core import LocalClient, TranslationResult, caption_fingerprint, load_profile, render_screenshot, same_caption
from lorelens.rehearsal import RehearsalDialog


def subtitle(text, *, size=22, width=1900, height=120, jpeg=None):
    image = Image.new('RGB', (width, height), '#2a3b4f')
    try:
        font = ImageFont.truetype('segoeui.ttf', size)
    except OSError:
        font = ImageFont.load_default(size=size)
    ImageDraw.Draw(image).text((40, height // 2), text, fill='white', font=font, anchor='lm')
    if jpeg:
        buffer = io.BytesIO()
        image.save(buffer, 'JPEG', quality=jpeg)
        image = Image.open(io.BytesIO(buffer.getvalue())).convert('RGB')
    return image


def sent(image):
    return caption_fingerprint(render_screenshot(image))


class TestSameCaption(unittest.TestCase):
    def test_compression_noise_is_same_but_a_changed_digit_is_not(self):
        line = 'Bring 3 Balaur fangs to the Bulwark gate.'
        self.assertTrue(same_caption(sent(subtitle(line)), sent(subtitle(line, jpeg=40))))
        self.assertTrue(same_caption(sent(subtitle(line, jpeg=80)), sent(subtitle(line, jpeg=60))))
        self.assertFalse(same_caption(sent(subtitle(line)), sent(subtitle(line.replace('3', '5')))))
        small = dict(size=18, width=2560, height=100)
        self.assertFalse(same_caption(sent(subtitle(line, **small)), sent(subtitle(line.replace('3', '8'), **small))))

    def test_unreadable_or_differently_sized_images_are_never_same(self):
        self.assertIsNone(caption_fingerprint(b'not an image'))
        self.assertFalse(same_caption(None, None))
        self.assertFalse(same_caption(sent(subtitle('Wait.')), sent(subtitle('Wait.', width=1800))))


class TestRepeatedSubtitles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {'LOCALAPPDATA': str(self.directory)}))
        self.first = self.directory / 'first.png'
        self.again = self.directory / 'again.jpg'
        self.other = self.directory / 'other.png'
        subtitle('Hold the Bulwark.').save(self.first)
        subtitle('Hold the Bulwark.').save(self.again, quality=70)
        subtitle('Hold the Bulwark!').save(self.other)

    def wait(self, condition):
        deadline = time.monotonic() + 5
        while not condition() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(condition())

    def test_translate_page_reuses_result_for_the_same_subtitle(self):
        from lorelens.discovery import InstalledGame
        with patch('lorelens.app.find_installed_games', return_value=[InstalledGame('AION 2', 'Steam')]):
            window = Window()
        self.addCleanup(window.close)
        window.show()
        window.game.setCurrentIndex(window.game.findData('aion2'))
        window.show_installed_models(['gemma4:e2b'])

        def open_and_translate(path):
            with patch.object(QFileDialog, 'getOpenFileName', return_value=(str(path), '')):
                window.choose.click()
            window.go.click()
            self.wait(lambda: window.worker is None)

        with patch('lorelens.app.LocalClient.translate_result',
                   return_value=TranslationResult('Hold the Bulwark.', 'ยึด Bulwark ไว้')) as translate:
            open_and_translate(self.first)
            open_and_translate(self.again)
            self.assertEqual(translate.call_count, 1)
            self.assertIn('ซับเหมือนภาพก่อนหน้า', window.status.text())
            self.assertEqual(window.output.toPlainText(), 'ยึด Bulwark ไว้')
            self.assertEqual(len(window.recent), 1)
            open_and_translate(self.other)
            self.assertEqual(translate.call_count, 2)
            window.journal.set_glossary('aion2', {'Bulwark': 'ปราการ'})
            open_and_translate(self.other)
            self.assertEqual(translate.call_count, 3)
            window.transcript.setPlainText('Hold the Bulwark!')
            window.retranslate.click()
            self.wait(lambda: window.worker is None)
            open_and_translate(self.other)
            self.assertEqual(translate.call_count, 5)

    def test_rehearsal_skips_the_model_for_a_repeated_frame(self):
        dialog = RehearsalDialog('gemma4:e2b', load_profile())
        dialog.show()
        self.addCleanup(dialog.deleteLater)
        self.addCleanup(dialog.reject)
        dialog.frames = [self.first, self.again, self.other]
        dialog.reading_ms = 1
        with patch.object(LocalClient, 'translate_result',
                          side_effect=[TranslationResult('Hold the Bulwark.', 'ยึดไว้'),
                                       TranslationResult('Hold the Bulwark!', 'ยึดไว้!')]) as translate:
            dialog.restart()
            self.wait(lambda: 'จบชุดภาพ' in dialog.status.text())
        self.assertEqual(translate.call_count, 2)
        self.assertIn('ซับขึ้นทัน 3/3 ภาพ', dialog.status.text())
        self.assertEqual([line['source'] for line in dialog.recent.snapshot()],
                         ['Hold the Bulwark.', 'Hold the Bulwark!'])

    def test_reused_frame_is_not_translated_again_when_an_older_request_finishes(self):
        dialog = RehearsalDialog('gemma4:e2b', load_profile())
        dialog.show()
        self.addCleanup(dialog.deleteLater)
        self.addCleanup(dialog.reject)
        dialog.frames = [self.first, self.other, self.again]
        dialog.scene_ms = 60000
        release = threading.Event()
        calls = []

        def translate(model, profile, image, **kwargs):
            calls.append(image)
            if len(calls) == 2:
                release.wait(2)
                return TranslationResult('Hold the Bulwark!', 'ยึดไว้!')
            return TranslationResult('Hold the Bulwark.', 'ยึดไว้')

        with patch.object(LocalClient, 'translate_result', side_effect=translate):
            dialog.pace.setCurrentIndex(1)  # changing the pace restarts the sequence
            self.wait(lambda: dialog.worker is None and dialog.caption.text() == 'ยึดไว้')
            dialog.advance()
            self.wait(lambda: len(calls) == 2)
            # The third frame repeats the first subtitle while the second request is still running.
            dialog.advance()
            self.assertIn('ใช้คำแปลเดิม', dialog.status.text())
            release.set()
            self.wait(lambda: dialog.worker is None)
            QTest.qWait(50)
        self.assertEqual(len(calls), 2)
        self.assertIsNone(dialog.worker)
        self.assertEqual(dialog.caption.text(), 'ยึดไว้')
        self.assertEqual([line['source'] for line in dialog.recent.snapshot()], ['Hold the Bulwark.'])


if __name__ == '__main__':
    unittest.main()
