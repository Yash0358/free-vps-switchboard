"""Durable counter updates with one committed effect per retained request ID."""
from contextlib import closing
import re
import sqlite3


def validate_request_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{8,128}', value):
        raise ValueError('A request_id of 8-128 letters, digits, underscores or hyphens is required.')
    return value


class CounterStore:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as database:
            with database:
                database.execute('CREATE TABLE IF NOT EXISTS counter (id INTEGER PRIMARY KEY CHECK(id=1), value INTEGER NOT NULL CHECK(value>=0))')
                database.execute('INSERT OR IGNORE INTO counter VALUES (1, 0)')
                database.execute('CREATE TABLE IF NOT EXISTS counter_requests (request_id TEXT PRIMARY KEY, value INTEGER NOT NULL, applied_node TEXT NOT NULL)')

    def connect(self):
        database = sqlite3.connect(self.path, timeout=5)
        database.execute('PRAGMA synchronous=FULL')
        return database

    def read(self):
        with closing(self.connect()) as database:
            return database.execute('SELECT value FROM counter WHERE id=1').fetchone()[0]

    def increment(self, request_id, node, before_commit=None, after_commit=None):
        validate_request_id(request_id)
        with closing(self.connect()) as database:
            with database:
                database.execute('BEGIN IMMEDIATE')
                existing = database.execute('SELECT value, applied_node FROM counter_requests WHERE request_id=?', (request_id,)).fetchone()
                if existing:
                    value, applied_node = existing
                    replayed = True
                else:
                    database.execute('UPDATE counter SET value=value+1 WHERE id=1')
                    value = database.execute('SELECT value FROM counter WHERE id=1').fetchone()[0]
                    database.execute('INSERT INTO counter_requests VALUES (?, ?, ?)', (request_id, value, node))
                    applied_node = node
                    replayed = False
                    if before_commit:
                        before_commit()
            # The transaction has committed before reporting a successful result.
            if after_commit:
                after_commit()
            return {'node': node, 'value': value, 'request_id': request_id,
                    'replayed': replayed, 'applied_node': applied_node}
