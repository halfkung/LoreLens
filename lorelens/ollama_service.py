"""Start the user's own installed Ollama when it is not running, so LoreLens is ready as soon as it opens.

LoreLens never downloads or installs Ollama or a model. It only looks for ollama.exe where the official Windows
installer puts it, or on PATH, starts `ollama serve` bound to localhost, and stops that process again on exit.
An Ollama that was already running (for example the Ollama tray app) is left alone.
"""
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from .core import LocalClient

LOCAL_HOST = '127.0.0.1:11434'
NOT_INSTALLED = ('ยังไม่พบ Ollama ในเครื่อง ติดตั้งจาก https://ollama.com/download/windows '
                 'แล้วเปิด LoreLens ใหม่')


def find_ollama(env=None, which=shutil.which):
    """Path to the installed ollama.exe, or None."""
    env = os.environ if env is None else env
    candidates = []
    if env.get('LOCALAPPDATA'):
        candidates.append(Path(env['LOCALAPPDATA']) / 'Programs' / 'Ollama' / 'ollama.exe')
    if env.get('ProgramFiles'):
        candidates.append(Path(env['ProgramFiles']) / 'Ollama' / 'ollama.exe')
    found = which('ollama')
    if found:
        candidates.append(Path(found))
    return next((path for path in candidates if path.is_file()), None)


class OllamaService:
    def __init__(self, client=None, find=find_ollama, popen=subprocess.Popen, sleep=time.sleep,
                 clock=time.monotonic):
        self.client = client or LocalClient()
        self.find = find
        self.popen = popen
        self.sleep = sleep
        self.clock = clock
        self.process = None
        self.cancelled = threading.Event()

    def cancel(self):
        """Stop waiting in ensure(), e.g. when the user closes LoreLens while Ollama is still starting."""
        self.cancelled.set()

    def responding(self):
        try:
            self.client.models()
            return True
        except RuntimeError:
            return False

    def ensure(self, wait=30):
        """Make sure Ollama answers on localhost. Returns 'running' or 'started'. Runs in a worker thread."""
        self.cancelled.clear()
        if self.responding():
            return 'running'
        path = self.find()
        if path is None:
            raise RuntimeError(NOT_INSTALLED)
        environment = dict(os.environ, OLLAMA_HOST=LOCAL_HOST)
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0
        try:
            self.process = self.popen([str(path), 'serve'], env=environment, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
        except OSError as error:
            raise RuntimeError(f'เปิด Ollama ไม่สำเร็จ · {error}') from error
        deadline = self.clock() + wait
        while self.clock() < deadline:
            if self.cancelled.is_set():
                raise RuntimeError('ยกเลิกการเปิด Ollama แล้ว')
            if self.responding():
                return 'started'
            if self.process.poll() is not None:
                # Another Ollama (such as the tray app starting at login) may have taken the port first.
                self.process = None
                if self.responding():
                    return 'running'
                raise RuntimeError('Ollama ปิดตัวทันทีหลังเปิด ลองเปิดแอป Ollama เองแล้วกดตรวจอีกครั้ง')
            self.sleep(0.25)
        raise RuntimeError('Ollama เปิดช้าเกินไป รอสักครู่แล้วกดตรวจอีกครั้งในหน้าตั้งค่า')

    def started_by_us(self):
        return self.process is not None and self.process.poll() is None

    def stop(self):
        """Stop the Ollama that LoreLens started. An Ollama started by the user is never stopped."""
        process, self.process = self.process, None
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
