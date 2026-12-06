import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
RELEASE_FILES = (
    'AGENTS.md', 'README.md', 'requirements.txt', 'requirements-lock.txt', 'run.ps1', 'setup.ps1',
    'Open-LoreLens.cmd', 'Setup-LoreLens.cmd',
    'requirements-build.txt', 'packaging/build_exe.py', 'packaging/launch.py', 'packaging/Install-LoreLens.ps1',
    'packaging/Uninstall-LoreLens.ps1', 'packaging/Install-LoreLens.cmd',
    'profiles/aion2.json', 'docs/ARCHITECTURE.md', 'docs/CODEX_START.md', 'docs/PRD.md',
    'docs/QA.md', 'docs/ROADMAP.md', 'docs/STATUS.md', 'docs/benchmark.csv', 'docs/m1-synthetic.csv',
)


def build_archive(output):
    files = [ROOT / entry for entry in RELEASE_FILES]
    files += sorted((ROOT / 'lorelens').glob('*.py'))
    files += sorted((ROOT / 'tests').glob('test_*.py'))
    if any(not file.is_file() or not file.resolve().is_relative_to(ROOT) for file in files):
        raise ValueError('A release input is missing or outside the project.')
    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, 'x', ZIP_DEFLATED) as archive:
        for file in files:
            archive.write(file, Path('LoreLens') / file.relative_to(ROOT))


def main():
    parser = argparse.ArgumentParser(description='Build a Windows source distribution for LoreLens.')
    parser.add_argument('--output', type=Path, default=ROOT / 'dist' / 'LoreLens-portable.zip')
    args = parser.parse_args()
    try:
        build_archive(args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')
    print(args.output.resolve())


if __name__ == '__main__':
    main()
