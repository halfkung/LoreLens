import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from lorelens.package import build_archive


class TestPackage(unittest.TestCase):
    def test_portable_archive_has_runtime_files_without_user_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'portable.zip'
            build_archive(path)
            with ZipFile(path) as archive:
                entries = set(archive.namelist())
                self.assertIsNone(archive.testzip())
            self.assertTrue({'LoreLens/run.ps1', 'LoreLens/requirements-lock.txt', 'LoreLens/profiles/aion2.json',
                             'LoreLens/lorelens/app.py', 'LoreLens/Open-LoreLens.cmd',
                             'LoreLens/Setup-LoreLens.cmd', 'LoreLens/packaging/build_exe.py',
                             'LoreLens/requirements-build.txt'}.issubset(entries))
            self.assertFalse(any(path.endswith(('.sqlite3', '.png', '.gguf', '.exe')) or '/.venv/' in path
                                 or '/.git/' in path for path in entries))
            with self.assertRaises(FileExistsError):
                build_archive(path)
