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


    def test_installer_refuses_to_wipe_a_folder_that_is_not_a_lorelens_install(self):
        install = (PACKAGING / 'Install-LoreLens.ps1').read_text(encoding='utf-8')
        guard = install.index("exit 4")
        self.assertLess(guard, install.index('Remove-Item -LiteralPath $InstallRoot'))
        self.assertIn("Join-Path $InstallRoot 'LoreLens.exe'", install[:guard])

    def test_installer_writes_the_version_as_plain_text(self):
        # Windows PowerShell serialises Get-Content's note properties (PSPath, PSDrive...) into install.json.
        install = (PACKAGING / 'Install-LoreLens.ps1').read_text(encoding='utf-8')
        self.assertIn('$version = [string](Get-Content', install)

    def test_setup_exe_runs_the_bundled_install_script_quietly_and_reports_failures(self):
        from unittest.mock import MagicMock, patch
        spec = importlib.util.spec_from_file_location('setup_main', PACKAGING / 'setup_main.py')
        setup = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(setup)
        with tempfile.TemporaryDirectory() as directory:
            payload = Path(directory) / 'payload'
            payload.mkdir()
            (payload / 'VERSION.txt').write_text('9.9.9', encoding='utf-8')
            run = MagicMock(return_value=MagicMock(returncode=0, stderr=b''))
            with patch.object(setup, 'payload_dir', return_value=payload), patch.object(setup.subprocess, 'run', run),                     patch.object(setup, 'message') as message, patch.object(setup.os, 'startfile', create=True) as start:
                self.assertEqual(setup.main(['--quiet', '--install-root', str(Path(directory) / 'app'),
                                             '--registry-name', 'Test']), 0)
                command = run.call_args.args[0]
                self.assertEqual(command[:4], ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass'])
                self.assertEqual(command[5], str(payload / 'Install-LoreLens.ps1'))
                self.assertIn('-Quiet', command)
                self.assertEqual(command[command.index('-InstallRoot') + 1], str(Path(directory) / 'app'))
                self.assertEqual(command[command.index('-RegistryName') + 1], 'Test')
                message.assert_not_called()
                start.assert_not_called()
                message.return_value = 2  # IDCANCEL
                self.assertEqual(setup.main([]), 1)
                self.assertEqual(run.call_count, 1, 'cancel installs nothing')
                message.side_effect = [setup.IDOK, 0]
                run.return_value = MagicMock(returncode=3, stderr=b'')
                self.assertEqual(setup.main([]), 3)
                self.assertIn('ปิดแอปก่อน', message.call_args.args[0])
                start.assert_not_called()


if __name__ == '__main__':
    unittest.main()
