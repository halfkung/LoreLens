import sqlite3


class StoryStore:
    def __init__(self, connect):
        self.connect = connect

    def migrate(self, connection):
        connection.execute('''CREATE TABLE IF NOT EXISTS story_events(
            id INTEGER PRIMARY KEY, game TEXT NOT NULL, session TEXT NOT NULL, summary TEXT NOT NULL,
            approved INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        connection.execute('CREATE INDEX IF NOT EXISTS story_scope ON story_events(game, session, id)')
        connection.execute('''CREATE TABLE IF NOT EXISTS event_evidence(
            event_id INTEGER NOT NULL REFERENCES story_events(id) ON DELETE CASCADE,
            entry_id INTEGER NOT NULL REFERENCES journal(id) ON DELETE CASCADE, PRIMARY KEY(event_id, entry_id))''')
        connection.execute('CREATE INDEX IF NOT EXISTS evidence_entry ON event_evidence(entry_id)')
        connection.execute('''CREATE TRIGGER IF NOT EXISTS story_evidence_deleted BEFORE DELETE ON journal
            BEGIN
                UPDATE story_events SET approved=0 WHERE id IN (
                    SELECT event_id FROM event_evidence WHERE entry_id=OLD.id);
                DELETE FROM event_evidence WHERE entry_id=OLD.id;
            END''')
        connection.execute('''CREATE TRIGGER IF NOT EXISTS story_evidence_edited
            AFTER UPDATE OF source, translation, verified, game, session ON journal
            WHEN OLD.source<>NEW.source OR OLD.translation<>NEW.translation OR OLD.verified<>NEW.verified
                OR OLD.game<>NEW.game OR OLD.session<>NEW.session
            BEGIN
                UPDATE story_events SET approved=0 WHERE id IN (
                    SELECT event_id FROM event_evidence WHERE entry_id=OLD.id);
                DELETE FROM event_evidence WHERE entry_id=OLD.id AND (OLD.game<>NEW.game OR OLD.session<>NEW.session);
            END''')

    def sessions(self, game):
        with self.connect() as connection:
            return [row[0] for row in connection.execute('''SELECT session FROM journal WHERE game=?
                UNION SELECT session FROM story_events WHERE game=? ORDER BY session''', (game, game))]

    def entries(self, game, session):
        with self.connect() as connection:
            connection.row_factory = sqlite3.Row
            return [dict(row) for row in connection.execute('''SELECT id, source, translation, verified, created
                FROM journal WHERE game=? AND session=? ORDER BY id''', (game, session))]

    def events(self, game, session):
        with self.connect() as connection:
            connection.execute('BEGIN')
            return self._events(connection, game, session)

    def _events(self, connection, game, session):
        connection.row_factory = sqlite3.Row
        events = [dict(row) | {'evidence': []} for row in connection.execute('''SELECT id, summary, approved, created
            FROM story_events WHERE game=? AND session=? ORDER BY id''', (game, session))]
        evidence = {row['id']: row['evidence'] for row in events}
        for item in connection.execute('''SELECT e.event_id, e.entry_id FROM event_evidence e
            JOIN story_events s ON s.id=e.event_id WHERE s.game=? AND s.session=? ORDER BY e.entry_id''', (game, session)):
            evidence[item['event_id']].append(item['entry_id'])
        return events

    def edit_entry(self, game, session, entry_id, source, translation, verified):
        if not source.strip() or not translation.strip():
            raise ValueError('Both source and translation are required.')
        with self.connect() as connection:
            connection.execute('''UPDATE journal SET source=?, translation=?, verified=?, cache_key=NULL
                WHERE id=? AND game=? AND session=? AND (source<>? OR translation<>? OR verified<>?)''',
                (source, translation, int(verified), entry_id, game, session, source, translation, int(verified)))

    def delete_entry(self, game, session, entry_id):
        with self.connect() as connection:
            connection.execute('DELETE FROM journal WHERE id=? AND game=? AND session=?', (entry_id, game, session))

    def save_event(self, game, session, summary, evidence, event_id=None):
        summary = summary.strip()
        evidence = set(evidence)
        if not 1 <= len(summary) <= 1200 or not evidence:
            raise ValueError('Use a short summary and select at least one reviewed dialogue entry.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._check_evidence(connection, game, session, evidence)
            if event_id is None:
                event_id = connection.execute('INSERT INTO story_events(game, session, summary) VALUES (?, ?, ?)',
                                              (game, session, summary)).lastrowid
            else:
                saved = connection.execute('UPDATE story_events SET summary=?, approved=0 WHERE id=? AND game=? AND session=?',
                                           (summary, event_id, game, session))
                if saved.rowcount != 1:
                    raise ValueError('The event is unavailable in this session.')
                connection.execute('DELETE FROM event_evidence WHERE event_id=?', (event_id,))
            connection.executemany('INSERT INTO event_evidence(event_id, entry_id) VALUES (?, ?)',
                                   ((event_id, entry_id) for entry_id in evidence))
        return event_id

    def approve(self, game, session, event_id):
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            evidence = {row[0] for row in connection.execute('''SELECT e.entry_id FROM event_evidence e
                JOIN story_events s ON s.id=e.event_id WHERE s.id=? AND s.game=? AND s.session=?''',
                (event_id, game, session))}
            self._check_evidence(connection, game, session, evidence)
            connection.execute('UPDATE story_events SET approved=1 WHERE id=? AND game=? AND session=?',
                               (event_id, game, session))

    def _check_evidence(self, connection, game, session, evidence):
        available = {row[0] for row in connection.execute('SELECT id FROM journal WHERE game=? AND session=? AND verified=1',
                                                          (game, session))}
        if not evidence or not evidence.issubset(available):
            raise ValueError('An event needs reviewed evidence from the same game and session.')

    def delete_event(self, game, session, event_id):
        with self.connect() as connection:
            connection.execute('DELETE FROM story_events WHERE id=? AND game=? AND session=?', (event_id, game, session))

    def approved_summaries(self, game, session):
        with self.connect() as connection:
            return [row[0] for row in reversed(connection.execute('''SELECT summary FROM story_events
                WHERE game=? AND session=? AND approved=1 ORDER BY id DESC LIMIT 3''', (game, session)).fetchall())]

    def export(self, game, session):
        with self.connect() as connection:
            connection.execute('BEGIN')
            connection.row_factory = sqlite3.Row
            entries = [dict(row) for row in connection.execute('''SELECT id, source, translation, verified, created
                FROM journal WHERE game=? AND session=? ORDER BY id''', (game, session))]
            return {'game': game, 'session': session, 'dialogue': entries, 'events': self._events(connection, game, session)}
