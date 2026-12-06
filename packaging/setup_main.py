"""LoreLens-Setup.exe: a single-file installer that carries the built app and runs Install-LoreLens.ps1.

Only the standard library is used, so the setup stays small. It installs for the current user, needs no
administrator rights and downloads nothing. Options for silent and test installs:
    LoreLens-Setup.exe --quiet [--install-root DIR] [--shortcut-dir DIR] [--registry-name NAME]
"""
import argparse
import ctypes
import os
import shutil
import subprocess
import sys
from pathlib import Path

TITLE = 'ติดตั้ง LoreLens'
MB_OK, MB_OKCANCEL, MB_YESNO = 0x0, 0x1, 0x4
MB_ICONINFORMATION, MB_ICONWARNING, MB_ICONERROR = 0x40, 0x30, 0x10
IDOK, IDYES = 1, 6
CREATE_NO_WINDOW = 0x08000000
EXIT_MESSAGES = {
    2: 'ไฟล์ติดตั้งไม่ครบ ดาวน์โหลดตัวติดตั้งใหม่แล้วลองอีกครั้ง',
    3: 'LoreLens เปิดอยู่ ปิดแอปก่อนแล้วเปิดตัวติดตั้งอีกครั้ง',
    4: 'โฟลเดอร์ปลายทางมีไฟล์อื่นอยู่ เลือกโฟลเดอร์ว่างหรือโฟลเดอร์ที่ติดตั้ง LoreLens ไว้',
}


def message(text, flags):
    return ctypes.windll.user32.MessageBoxW(None, text, TITLE, flags)


def payload_dir():
    return Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) / 'payload'


def ollama_installed():
    local = os.environ.get('LOCALAPPDATA', '')
    return bool(local and (Path(local) / 'Programs' / 'Ollama' / 'ollama.exe').is_file() or shutil.which('ollama'))


def main(argv=None):
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument('--quiet', action='store_true', help='install without dialogs and do not open the app')
    parser.add_argument('--install-root')
    parser.add_argument('--shortcut-dir')
    parser.add_argument('--registry-name')
    args = parser.parse_args(argv)
    payload = payload_dir()
    version = (payload / 'VERSION.txt').read_text(encoding='utf-8').strip()
    install_root = Path(args.install_root or Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'LoreLens')
    if not args.quiet and message(
            f'ติดตั้ง LoreLens {version} สำหรับผู้ใช้นี้\n\n'
            f'ที่ {install_root}\n\n'
            'ไม่ต้องใช้สิทธิ์ผู้ดูแลระบบ และไม่ดาวน์โหลดอะไรเพิ่ม ถ้ามีเวอร์ชันเก่าจะติดตั้งทับ '
            'คำศัพท์ คลังข้อมูลเกม และการตั้งค่าเดิมยังอยู่',
            MB_OKCANCEL | MB_ICONINFORMATION) != IDOK:
        return 1
    command = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
               '-File', str(payload / 'Install-LoreLens.ps1'), '-Quiet', '-InstallRoot', str(install_root)]
    if args.shortcut_dir:
        command += ['-ShortcutDir', args.shortcut_dir]
    if args.registry_name:
        command += ['-RegistryName', args.registry_name]
    result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, creationflags=CREATE_NO_WINDOW)
    if result.returncode != 0:
        if not args.quiet:
            detail = EXIT_MESSAGES.get(result.returncode) or result.stderr.decode('utf-8', 'replace').strip()[-600:]
            message(f'ติดตั้งไม่สำเร็จ\n\n{detail}', MB_OK | MB_ICONERROR)
        return result.returncode
    if args.quiet:
        return 0
    note = '' if ollama_installed() else (
        '\n\nยังไม่พบ Ollama ในเครื่อง ติดตั้งจาก https://ollama.com/download/windows '
        'แล้วสั่ง ollama pull gemma4:e2b ก่อนแปล')
    if message(f'ติดตั้ง LoreLens {version} แล้ว เปิดได้จาก Start menu{note}\n\nเปิด LoreLens เลยไหม',
               MB_YESNO | (MB_ICONINFORMATION if not note else MB_ICONWARNING)) == IDYES:
        os.startfile(install_root / 'LoreLens.exe')
    return 0


if __name__ == '__main__':
    sys.exit(main())
