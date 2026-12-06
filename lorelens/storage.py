import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .catalog import LibraryStore


def journal_path():
    return Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'LoreLens' / 'journal.sqlite3'


class Journal:
    @contextmanager
    def _connect(self):
        connection = sqlite3.connect(self.path)
        try:
            connection.execute('PRAGMA foreign_keys=ON')
            with connection:
                yield connection
        finally:
            connection.close()

    def __init__(self, path):
        self.path = Path(path)
        self.library = LibraryStore(self._connect)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            connection.execute('''CREATE TABLE IF NOT EXISTS glossary(
                game TEXT PRIMARY KEY, entries TEXT NOT NULL)''')
            self.library.migrate(connection)
            connection.execute('CREATE TABLE IF NOT EXISTS preferences(name TEXT PRIMARY KEY, value TEXT NOT NULL)')

    def preferences(self):
        with self._connect() as connection:
            return dict(connection.execute('SELECT name, value FROM preferences'))

    def save_preferences(self, values):
        with self._connect() as connection:
            connection.executemany('''INSERT INTO preferences(name, value) VALUES (?, ?)
                ON CONFLICT(name) DO UPDATE SET value=excluded.value''', values.items())

    def glossary(self, game, defaults):
        with self._connect() as connection:
            row = connection.execute('SELECT entries FROM glossary WHERE game=?', (game,)).fetchone()
        if row is None:
            return defaults.copy()
        entries = json.loads(row[0])
        if not isinstance(entries, dict) or not all(
            isinstance(source, str) and isinstance(target, str) for source, target in entries.items()
        ):
            raise ValueError('The saved glossary is invalid.')
        return entries

    def set_glossary(self, game, entries):
        with self._connect() as connection:
            connection.execute('''INSERT INTO glossary(game, entries) VALUES (?, ?)
                                  ON CONFLICT(game) DO UPDATE SET entries=excluded.entries''',
                               (game, json.dumps(entries, ensure_ascii=False)))

    def game_sources(self, game):
        with self._connect() as connection:
            row = connection.execute('SELECT value FROM preferences WHERE name=?', (f'sources:{game}',)).fetchone()
        try:
            sources = json.loads(row[0]) if row else []
        except ValueError:
            return []
        return [url for url in sources if isinstance(url, str)] if isinstance(sources, list) else []

    def set_game_sources(self, game, urls):
        urls = list(dict.fromkeys(urls))[:30]
        with self._connect() as connection:
            connection.execute('''INSERT INTO preferences(name, value) VALUES (?, ?)
                ON CONFLICT(name) DO UPDATE SET value=excluded.value''', (f'sources:{game}', json.dumps(urls)))

    def subtitle_region(self, game):
        with self._connect() as connection:
            row = connection.execute('SELECT value FROM preferences WHERE name=?', (f'region:{game}',)).fetchone()
        if row is None:
            return None
        try:
            region = tuple(float(value) for value in row[0].split(','))
        except ValueError:
            return None
        return region if valid_region(region) else None

    def set_subtitle_region(self, game, region):
        with self._connect() as connection:
            if region is None:
                connection.execute('DELETE FROM preferences WHERE name=?', (f'region:{game}',))
                return
            if not valid_region(region):
                raise ValueError('บริเวณซับไม่ถูกต้อง')
            connection.execute('''INSERT INTO preferences(name, value) VALUES (?, ?)
                ON CONFLICT(name) DO UPDATE SET value=excluded.value''',
                               (f'region:{game}', ','.join(f'{value:.5f}' for value in region)))


def valid_region(region):
    return (len(region) == 4 and 0 <= region[0] < region[2] <= 1 and 0 <= region[1] < region[3] <= 1)


def region_from_crop(crop, size):
    width, height = size
    left, top, right, bottom = crop
    return (left / width, top / height, right / width, bottom / height)


def crop_from_region(region, size):
    width, height = size
    left, top, right, bottom = region
    crop = (max(0, round(left * width)), max(0, round(top * height)),
            min(width, round(right * width)), min(height, round(bottom * height)))
    return crop if crop[0] < crop[2] and crop[1] < crop[3] else None
