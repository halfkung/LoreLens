import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .catalog import LibraryStore
from .story import StoryStore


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
        self.story = StoryStore(self._connect)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            connection.execute('''CREATE TABLE IF NOT EXISTS journal(
                id INTEGER PRIMARY KEY, game TEXT NOT NULL, session TEXT NOT NULL,
                source TEXT NOT NULL, translation TEXT NOT NULL, verified INTEGER NOT NULL DEFAULT 0,
                created TEXT DEFAULT CURRENT_TIMESTAMP, cache_key TEXT)''')
            columns = {row[1] for row in connection.execute('PRAGMA table_info(journal)')}
            if 'cache_key' not in columns:
                connection.execute('ALTER TABLE journal ADD COLUMN cache_key TEXT')
            connection.execute('''CREATE INDEX IF NOT EXISTS journal_scope
                                  ON journal(game, session, id)''')
            connection.execute('''CREATE INDEX IF NOT EXISTS journal_cache
                                  ON journal(game, session, cache_key, id) WHERE cache_key IS NOT NULL''')
            connection.execute('''CREATE TABLE IF NOT EXISTS glossary(
                game TEXT PRIMARY KEY, entries TEXT NOT NULL)''')
            self.library.migrate(connection)
            self.story.migrate(connection)
            connection.execute('CREATE TABLE IF NOT EXISTS preferences(name TEXT PRIMARY KEY, value TEXT NOT NULL)')

    def preferences(self):
        with self._connect() as connection:
            return dict(connection.execute('SELECT name, value FROM preferences'))

    def save_preferences(self, values):
        with self._connect() as connection:
            connection.executemany('''INSERT INTO preferences(name, value) VALUES (?, ?)
                ON CONFLICT(name) DO UPDATE SET value=excluded.value''', values.items())

    def add(self, game, session, source, translation, verified=False, *, cache_key=None):
        with self._connect() as connection:
            connection.execute('''INSERT INTO journal(game, session, source, translation, verified, cache_key)
                                  VALUES (?, ?, ?, ?, ?, ?)''',
                               (game, session, source, translation, int(verified), cache_key if verified else None))

    def recent(self, game, session, limit=6):
        with self._connect() as connection:
            rows = connection.execute('''SELECT source, translation, verified FROM journal
                WHERE game=? AND session=? ORDER BY id DESC LIMIT ?''', (game, session, limit)).fetchall()
        return [{'source': source[:500], 'translation': translation[:500], 'user_verified': bool(verified)}
                for source, translation, verified in reversed(rows)]

    def cached(self, game, session, cache_key):
        with self._connect() as connection:
            return connection.execute('''SELECT source, translation FROM journal
                WHERE game=? AND session=? AND cache_key=? AND verified=1 ORDER BY id DESC LIMIT 1''',
                                      (game, session, cache_key)).fetchone()

    def clear(self, game, session):
        with self._connect() as connection:
            connection.execute('DELETE FROM story_events WHERE game=? AND session=?', (game, session))
            connection.execute('DELETE FROM journal WHERE game=? AND session=?', (game, session))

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
