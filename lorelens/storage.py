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

    def delete_game(self, game):
        """Remove a game profile and everything LoreLens keeps for it: notes, glossary, sources, subtitle areas,
        live consent, caption position, linked program and the startup choice. The game's own files are untouched."""
        with self._connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            connection.execute('DELETE FROM knowledge WHERE game=?', (game,))
            connection.execute('DELETE FROM knowledge_revision WHERE game=?', (game,))
            connection.execute('DELETE FROM glossary WHERE game=?', (game,))
            connection.execute('''DELETE FROM preferences
                WHERE instr(name, ':') > 0 AND substr(name, instr(name, ':') + 1) = ?''', (game,))
            connection.execute("DELETE FROM preferences WHERE name='game' AND value=?", (game,))
            connection.execute('DELETE FROM games WHERE id=?', (game,))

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


    def _json_preference(self, name):
        with self._connect() as connection:
            row = connection.execute('SELECT value FROM preferences WHERE name=?', (name,)).fetchone()
        try:
            return json.loads(row[0]) if row else None
        except ValueError:
            return None

    def _set_json_preference(self, name, value):
        with self._connect() as connection:
            if value is None:
                connection.execute('DELETE FROM preferences WHERE name=?', (name,))
            else:
                connection.execute('''INSERT INTO preferences(name, value) VALUES (?, ?)
                    ON CONFLICT(name) DO UPDATE SET value=excluded.value''', (name, json.dumps(value)))

    def live_region(self, game):
        """The on-screen subtitle area for live mode: (screen name, fractions of that screen) or None."""
        value = self._json_preference(f'live_region:{game}')
        try:
            screen, region = value['screen'], tuple(float(part) for part in value['region'])
        except (TypeError, KeyError, ValueError):
            return None
        return (screen, region) if isinstance(screen, str) and valid_region(region) else None

    def set_live_region(self, game, screen, region):
        if region is not None and not (isinstance(screen, str) and valid_region(tuple(region))):
            raise ValueError('บริเวณซับไม่ถูกต้อง')
        self._set_json_preference(f'live_region:{game}', None if region is None else
                                  {'screen': screen, 'region': [round(part, 5) for part in region]})

    def live_consent(self, game):
        """The date and notice version the user accepted before enabling live mode for this game."""
        value = self._json_preference(f'live_consent:{game}')
        if (isinstance(value, dict) and isinstance(value.get('date'), str)
                and isinstance(value.get('version'), int)):
            return value
        return None

    def set_live_consent(self, game, version, date):
        self._set_json_preference(f'live_consent:{game}', {'version': int(version), 'date': str(date)})

    def clear_live_consent(self, game):
        self._set_json_preference(f'live_consent:{game}', None)

    def overlay_settings(self, game):
        value = self._json_preference(f'overlay:{game}')
        settings = {'position': None, 'size': 'medium'}
        if isinstance(value, dict):
            position = value.get('position')
            if (isinstance(position, list) and len(position) == 2
                    and all(isinstance(part, (int, float)) and 0 <= part <= 1 for part in position)):
                settings['position'] = tuple(position)
            if value.get('size') in ('small', 'medium', 'large'):
                settings['size'] = value['size']
        return settings

    def set_overlay_settings(self, game, settings):
        position = settings.get('position')
        self._set_json_preference(f'overlay:{game}', {
            'position': None if position is None else [round(float(part), 5) for part in position],
            'size': settings.get('size', 'medium')})

    def hotkeys(self):
        value = self._json_preference('hotkeys')
        return {name: key for name, key in value.items() if isinstance(name, str) and isinstance(key, str)} \
            if isinstance(value, dict) else {}

    def set_hotkeys(self, keys):
        self._set_json_preference('hotkeys', dict(keys))

    def game_executable(self, game):
        """The game's program file name, chosen once by the user, used to notice when the game is in front."""
        value = self._json_preference(f'game_exe:{game}')
        return value if isinstance(value, str) and valid_executable(value) else None

    def set_game_executable(self, game, exe):
        """Remember the game's program. A program belongs to one game: it is taken off any other game, whose
        ids are returned so the caller can say so."""
        if exe is not None and not valid_executable(exe):
            raise ValueError('ชื่อโปรแกรมเกมไม่ถูกต้อง')
        name = f'game_exe:{game}'
        with self._connect() as connection:
            if exe is None:
                connection.execute('DELETE FROM preferences WHERE name=?', (name,))
                return []
            value = json.dumps(exe.lower())
            rows = connection.execute("SELECT name FROM preferences WHERE name LIKE 'game_exe:%' AND name<>? AND value=?",
                                      (name, value)).fetchall()
            connection.executemany('DELETE FROM preferences WHERE name=?', rows)
            connection.execute('''INSERT INTO preferences(name, value) VALUES (?, ?)
                ON CONFLICT(name) DO UPDATE SET value=excluded.value''', (name, value))
        return [row[0].split(':', 1)[1] for row in rows]

    def game_executables(self):
        """Lower-case exe name -> game id for every game with a known program."""
        with self._connect() as connection:
            rows = connection.execute("SELECT name, value FROM preferences WHERE name LIKE 'game_exe:%'").fetchall()
        found = {}
        for name, value in rows:
            try:
                exe = json.loads(value)
            except ValueError:
                continue
            if isinstance(exe, str) and valid_executable(exe):
                found[exe.lower()] = name.split(':', 1)[1]
        return found

    def quick_bar(self):
        """Quick bar settings: shown when a game is in front, and its position as fractions of a screen."""
        value = self._json_preference('quick_bar')
        settings = {'enabled': True, 'position': None, 'screen': None}
        if isinstance(value, dict):
            settings['enabled'] = value.get('enabled', True) is not False
            position = value.get('position')
            if (isinstance(position, list) and len(position) == 2
                    and all(isinstance(part, (int, float)) and 0 <= part <= 1 for part in position)):
                settings['position'] = tuple(position)
            screen = value.get('screen')
            if settings['position'] and isinstance(screen, str) and 0 < len(screen) <= 200:
                settings['screen'] = screen
        return settings

    def set_quick_bar(self, settings):
        position = settings.get('position')
        screen = settings.get('screen')
        self._set_json_preference('quick_bar', {'enabled': bool(settings.get('enabled', True)),
                                                'position': list(position) if position else None,
                                                'screen': screen if position and isinstance(screen, str) else None})


def valid_executable(name):
    return (isinstance(name, str) and 5 <= len(name) <= 120 and name.lower().endswith('.exe')
            and not any(char in name for char in '\\/:*?"<>|'))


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
