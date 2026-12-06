import importlib.util
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / 'packaging'


def load_build_exe():
    spec = importlib.util.spec_from_file_location('build_exe', PACKAGING / 'build_exe.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestInstallerScripts(unittest.TestCase):
    def test_scripts_are_written_with_bom_and_crlf_for_windows_powershell(self):
        build_exe = load_build_exe()
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'Uninstall-LoreLens.ps1'
            build_exe.write_with_bom(PACKAGING / 'Uninstall-LoreLens.ps1', target)
            data = target.read_bytes()
        self.assertTrue(data.startswith(b'\xef\xbb\xbf'))
        self.assertIn('ถอนการติดตั้ง'.encode('utf-8'), data)
        self.assertNotIn(b'\n', data.replace(b'\r\n', b''))

    def test_installer_never_touches_user_data_or_network(self):
        for name in ('Install-LoreLens.ps1', 'Uninstall-LoreLens.ps1'):
            script = (PACKAGING / name).read_text(encoding='utf-8')
            # Only the program folder, shortcut and uninstall key may be removed; never %LOCALAPPDATA%\LoreLens.
            targets = re.findall(r'Remove-Item -LiteralPath (\S+)', script)
            self.assertTrue(targets)
            self.assertTrue(set(targets) <= {'$InstallRoot', '$installRoot', '$settings.shortcut', '$key'}, targets)
            for forbidden in ('Invoke-WebRequest', 'Invoke-RestMethod', 'DownloadFile', 'Start-BitsTransfer', 'HKLM:'):
                self.assertNotIn(forbidden, script, f'{name} uses {forbidden}')
        install = (PACKAGING / 'Install-LoreLens.ps1').read_text(encoding='utf-8')
        self.assertIn("'Programs\\LoreLens'", install)
        self.assertIn('HKCU:', install)

    def test_uninstaller_does_not_spawn_hidden_self_delete(self):
        # A hidden cmd that deletes its own script was flagged by Windows Defender during testing.
        script = (PACKAGING / 'Uninstall-LoreLens.ps1').read_text(encoding='utf-8')
        self.assertNotIn('cmd.exe', script)
        self.assertNotIn('-WindowStyle Hidden', script)
        self.assertIn('install.json', script)


if __name__ == '__main__':
    unittest.main()
