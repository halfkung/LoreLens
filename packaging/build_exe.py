"""Build the Windows x64 LoreLens package: a PyInstaller folder app plus a per-user installer.

Run from the project root with the build tools installed:
    .\\.venv\\Scripts\\python.exe -m pip install -r requirements-build.txt
    .\\.venv\\Scripts\\python.exe packaging\\build_exe.py

Output: dist\\LoreLens-Windows-x64\\ and dist\\LoreLens-Windows-x64.zip. No model or Ollama is bundled.
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / 'packaging'
sys.path.insert(0, str(ROOT))
from lorelens import __version__  # noqa: E402

GUIDE = '''LoreLens {version} สำหรับ Windows x64

ติดตั้ง
1. แตก ZIP นี้ไปไว้ในโฟลเดอร์ใดก็ได้
2. ดับเบิลคลิก Install-LoreLens.cmd
3. เปิด LoreLens จาก Start menu

ต้องมีก่อนแปล
- Ollama สำหรับ Windows ที่เปิดอยู่ https://ollama.com/download/windows
- โมเดล Gemma ในเครื่อง เช่น ollama pull gemma4:e2b

ไม่ต้องติดตั้ง Python ตัวติดตั้งไม่ดาวน์โหลดอะไรและไม่ต้องใช้สิทธิ์ผู้ดูแลระบบ
โปรแกรมอยู่ที่ %LOCALAPPDATA%\\Programs\\LoreLens
ข้อมูลคำศัพท์ คลังข้อมูลเกม และการตั้งค่าอยู่ที่ %LOCALAPPDATA%\\LoreLens

อัปเกรด: ติดตั้งเวอร์ชันใหม่ทับได้เลย ข้อมูลเดิมยังอยู่
ถอนการติดตั้ง: Settings > Apps > LoreLens > Uninstall ข้อมูลใน %LOCALAPPDATA%\\LoreLens จะถูกเก็บไว้
'''


def write_with_bom(source, destination):
    # Windows PowerShell 5.1 reads a script without a BOM in the ANSI code page, which breaks Thai text.
    destination.write_text(source.read_text(encoding='utf-8'), encoding='utf-8-sig', newline='\r\n')


def build(output):
    work = ROOT / 'build' / 'pyinstaller'
    frozen = work / 'dist'
    subprocess.run([
        sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--windowed', '--name', 'LoreLens',
        '--distpath', str(frozen), '--workpath', str(work / 'work'), '--specpath', str(work),
        '--add-data', f'{ROOT / "profiles"};profiles', '--exclude-module', 'tkinter',
        str(PACKAGING / 'launch.py'),
    ], check=True, cwd=ROOT)
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    shutil.copytree(frozen / 'LoreLens', output / 'LoreLens')
    for script in ('Install-LoreLens.ps1', 'Uninstall-LoreLens.ps1'):
        write_with_bom(PACKAGING / script, output / script)
    shutil.copy2(PACKAGING / 'Install-LoreLens.cmd', output / 'Install-LoreLens.cmd')
    (output / 'VERSION.txt').write_text(__version__ + '\n', encoding='utf-8')
    (output / 'อ่านก่อนติดตั้ง.txt').write_text(GUIDE.format(version=__version__), encoding='utf-8-sig')
    archive = output.with_suffix('.zip')
    archive.unlink(missing_ok=True)
    with ZipFile(archive, 'x', ZIP_DEFLATED) as bundle:
        for file in sorted(output.rglob('*')):
            if file.is_file():
                bundle.write(file, Path(output.name) / file.relative_to(output))
    return archive


def main():
    parser = argparse.ArgumentParser(description='Build the LoreLens Windows executable and installer.')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist' / 'LoreLens-Windows-x64')
    args = parser.parse_args()
    print(build(args.output.resolve()))


if __name__ == '__main__':
    main()
