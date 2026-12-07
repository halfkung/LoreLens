import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from lorelens.ollama_service import LOCAL_HOST, OllamaService, find_ollama


class FakeClient:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = 0

    def models(self):
        self.calls += 1
        if (self.answers.pop(0) if self.answers else True):
            return ['gemma4:e2b']
        raise RuntimeError('เชื่อมต่อ Ollama ไม่ได้')


class FakeProcess:
    def __init__(self, exit_code=None):
        self.exit_code = exit_code
        self.terminated = False

    def poll(self):
        return self.exit_code

    def terminate(self):
        self.terminated = True
        self.exit_code = 0

    def wait(self, timeout=None):
        return self.exit_code

    def kill(self):
        self.exit_code = -9


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class TestFindOllama(unittest.TestCase):
    def test_finds_the_per_user_install_then_path_and_never_guesses(self):
        with tempfile.TemporaryDirectory() as directory:
            installed = Path(directory) / 'Programs' / 'Ollama' / 'ollama.exe'
            self.assertIsNone(find_ollama({'LOCALAPPDATA': directory}, which=lambda name: None))
            installed.parent.mkdir(parents=True)
            installed.write_bytes(b'')
            self.assertEqual(find_ollama({'LOCALAPPDATA': directory}, which=lambda name: None), installed)
            on_path = Path(directory) / 'bin' / 'ollama.exe'
            on_path.parent.mkdir()
            on_path.write_bytes(b'')
            self.assertEqual(find_ollama({}, which=lambda name: str(on_path)), on_path)
            self.assertIsNone(find_ollama({}, which=lambda name: str(Path(directory) / 'missing.exe')))


class TestOllamaService(unittest.TestCase):
    def service(self, answers, process=None, path=Path('C:/Ollama/ollama.exe')):
        clock = Clock()
        popen = MagicMock(return_value=process or FakeProcess())
        service = OllamaService(FakeClient(answers), find=lambda: path, popen=popen, sleep=clock.sleep, clock=clock)
        return service, popen

    def test_running_ollama_is_used_and_never_stopped(self):
        service, popen = self.service([True])
        self.assertEqual(service.ensure(), 'running')
        popen.assert_not_called()
        service.stop()
        self.assertFalse(service.started_by_us())

    def test_starts_installed_ollama_on_localhost_only_and_stops_it_on_exit(self):
        process = FakeProcess()
        service, popen = self.service([False, False, False, True], process)
        os.environ['OLLAMA_HOST'] = '0.0.0.0:11434'
        self.addCleanup(os.environ.pop, 'OLLAMA_HOST')
        self.assertEqual(service.ensure(), 'started')
        arguments, options = popen.call_args
        self.assertEqual(arguments[0], [str(Path('C:/Ollama/ollama.exe')), 'serve'])
        self.assertEqual(options['env']['OLLAMA_HOST'], LOCAL_HOST)
        self.assertEqual(LOCAL_HOST, '127.0.0.1:11434')
        self.assertIs(options['stdin'], subprocess.DEVNULL)
        self.assertTrue(service.started_by_us())
        service.stop()
        self.assertTrue(process.terminated)
        self.assertFalse(service.started_by_us())

    def test_missing_install_slow_start_and_early_exit_are_reported(self):
        service, popen = self.service([False], path=None)
        with self.assertRaisesRegex(RuntimeError, 'ollama.com/download'):
            service.ensure()
        popen.assert_not_called()
        service, _ = self.service([False] * 1000)
        with self.assertRaisesRegex(RuntimeError, 'ช้าเกินไป'):
            service.ensure(wait=2)
        service, _ = self.service([False, False, False], FakeProcess(exit_code=1))
        with self.assertRaisesRegex(RuntimeError, 'ปิดตัวทันที'):
            service.ensure()
        self.assertFalse(service.started_by_us())

    def test_ollama_started_elsewhere_meanwhile_is_accepted(self):
        # Our server exits because the Ollama tray app took the port first; that Ollama is then used.
        service, _ = self.service([False, False, True], FakeProcess(exit_code=1))
        self.assertEqual(service.ensure(), 'running')
        self.assertFalse(service.started_by_us())

    def test_start_error_is_a_readable_message(self):
        service, popen = self.service([False])
        popen.side_effect = PermissionError('access denied')
        with self.assertRaisesRegex(RuntimeError, 'เปิด Ollama ไม่สำเร็จ'):
            service.ensure()

    def test_cancel_stops_waiting_and_leaves_the_started_process_to_stop(self):
        process = FakeProcess()
        service, _ = self.service([False] * 1000, process)
        waits = []

        def sleep(seconds):
            waits.append(seconds)
            if len(waits) == 3:
                service.cancel()  # the user closed LoreLens while Ollama was still starting

        service.sleep = sleep
        with self.assertRaisesRegex(RuntimeError, 'ยกเลิก'):
            service.ensure(wait=30)
        self.assertEqual(len(waits), 3)
        self.assertTrue(service.started_by_us())
        service.stop()
        self.assertTrue(process.terminated)
        service, _ = self.service([True])
        self.assertEqual(service.ensure(), 'running', 'a later check is not cancelled')


if __name__ == '__main__':
    unittest.main()
