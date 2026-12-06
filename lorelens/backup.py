import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from time import monotonic

from .storage import journal_path


def backup_database(source, destination):
    source = Path(source)
    destination = Path(destination)
    if not source.is_file():
        raise FileNotFoundError(f'LoreLens database not found: {source}')

    deadline = monotonic() + 15

    def check_progress(status, remaining, total):
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) and monotonic() > deadline:
            raise TimeoutError('The database stayed busy. Close other LoreLens windows and try again.')

    with closing(sqlite3.connect(f'{source.resolve().as_uri()}?mode=ro', uri=True)) as database:
        tables = {row[0] for row in database.execute('''SELECT name FROM sqlite_schema
            WHERE type='table' AND name IN ('glossary', 'preferences')''')}
        if tables != {'glossary', 'preferences'}:
            raise ValueError('ไฟล์นี้ไม่ใช่ฐานข้อมูลของ LoreLens')
        if any(destination.with_name(destination.name + suffix).exists() for suffix in ('-wal', '-shm', '-journal')):
            raise FileExistsError('SQLite files already exist beside the destination.')
        with destination.open('xb'):
            pass
        try:
            with closing(sqlite3.connect(destination)) as snapshot:
                database.backup(snapshot, pages=128, progress=check_progress)
                if snapshot.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                    raise ValueError('The database did not pass the SQLite integrity check.')
        except (OSError, sqlite3.Error, ValueError):
            destination.unlink(missing_ok=True)
            raise
    return destination.resolve()


def main():
    parser = argparse.ArgumentParser(description='Copy or recover the complete local LoreLens database.')
    parser.add_argument('action', choices=('backup', 'restore'))
    parser.add_argument('file', type=Path, help='Backup destination or saved database to restore')
    args = parser.parse_args()
    current = journal_path()
    paths = (current, args.file) if args.action == 'backup' else (args.file, current)
    try:
        if args.action == 'restore':
            current.parent.mkdir(parents=True, exist_ok=True)
        output = backup_database(*paths)
    except FileExistsError:
        message = ('Close LoreLens and rename the current LoreLens data folder before restoring.' if args.action == 'restore'
                   else 'A file already uses that backup name. Choose a new name.')
        parser.exit(1, f'{message}\n')
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f'{error}\n')
    print(output)


if __name__ == '__main__':
    main()
