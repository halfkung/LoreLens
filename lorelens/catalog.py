import re
from uuid import uuid4


class LibraryStore:
    def __init__(self, connect):
        self.connect = connect

    def migrate(self, connection):
        connection.execute('''CREATE TABLE IF NOT EXISTS games(
            id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE)''')
        connection.execute('''CREATE TABLE IF NOT EXISTS knowledge(
            id INTEGER PRIMARY KEY, game TEXT NOT NULL, note TEXT NOT NULL,
            url TEXT NOT NULL, retrieved TEXT NOT NULL, approved INTEGER NOT NULL DEFAULT 0)''')
        connection.execute('CREATE INDEX IF NOT EXISTS knowledge_scope ON knowledge(game, id)')
        connection.execute('CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(note)')
        connection.execute('''CREATE TABLE IF NOT EXISTS knowledge_revision(
            game TEXT PRIMARY KEY, revision INTEGER NOT NULL)''')
        for action, row, index_sql in (
            ('insert', 'new', 'INSERT INTO knowledge_fts(rowid, note) VALUES (new.id, new.note);'),
            ('delete', 'old', 'DELETE FROM knowledge_fts WHERE rowid=old.id;'),
            ('update', 'new', '''DELETE FROM knowledge_fts WHERE rowid=old.id;
                                 INSERT INTO knowledge_fts(rowid, note) VALUES (new.id, new.note);'''),
        ):
            connection.execute(f'''CREATE TRIGGER IF NOT EXISTS knowledge_{action} AFTER {action} ON knowledge BEGIN
                {index_sql}
                INSERT INTO knowledge_revision(game, revision) VALUES ({row}.game, 1)
                ON CONFLICT(game) DO UPDATE SET revision=revision+1;
                END''')

    def games(self):
        with self.connect() as connection:
            return connection.execute('SELECT id, name FROM games ORDER BY name').fetchall()

    def add_game(self, name):
        name = name.strip()
        if not 1 <= len(name) <= 80 or name.casefold() == 'aion 2':
            raise ValueError('Use a unique game name of up to 80 characters.')
        game = uuid4().hex
        with self.connect() as connection:
            connection.execute('INSERT INTO games(id, name) VALUES (?, ?)', (game, name))
        return game

    def add_notes(self, game, notes, url, retrieved):
        notes = [note.strip() for note in notes]
        if not notes or any(not 1 <= len(note) <= 300 for note in notes):
            raise ValueError('Keep each source note between 1 and 300 characters.')
        with self.connect() as connection:
            connection.executemany('INSERT INTO knowledge(game, note, url, retrieved) VALUES (?, ?, ?, ?)',
                                   ((game, note, url, retrieved) for note in notes))

    def notes(self, game):
        with self.connect() as connection:
            return connection.execute('''SELECT id, note, url, retrieved, approved FROM knowledge
                WHERE game=? ORDER BY id DESC''', (game,)).fetchall()

    def approve(self, game, note_id):
        with self.connect() as connection:
            connection.execute('UPDATE knowledge SET approved=1 WHERE game=? AND id=? AND approved=0', (game, note_id))

    def delete(self, game, note_id):
        with self.connect() as connection:
            connection.execute('DELETE FROM knowledge WHERE game=? AND id=?', (game, note_id))

    def revision(self, game):
        with self.connect() as connection:
            row = connection.execute('SELECT revision FROM knowledge_revision WHERE game=?', (game,)).fetchone()
        return row[0] if row else 0

    def relevant(self, game, text):
        common = {'the', 'and', 'that', 'have', 'your', 'with', 'they', 'will', 'this', 'there', 'from', 'about', 'you', 'are'}
        words = list(dict.fromkeys(word for word in re.findall(r'[^\W_]+', text.casefold())
                                   if 3 <= len(word) <= 80 and word not in common))[:16]
        if not words:
            return []
        query = ' OR '.join(f'"{word}"' for word in words)
        with self.connect() as connection:
            rows = connection.execute('''SELECT k.note, k.url, k.retrieved FROM knowledge_fts
                JOIN knowledge k ON k.id=knowledge_fts.rowid
                WHERE knowledge_fts MATCH ? AND k.game=? AND k.approved=1
                ORDER BY bm25(knowledge_fts), k.id LIMIT 3''', (query, game)).fetchall()
        return [{'note': note, 'url': url, 'retrieved': date} for note, url, date in rows]
