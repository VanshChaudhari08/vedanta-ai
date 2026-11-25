"""Small persistent cache with atomic claims and counters across Django workers."""
import json
import sqlite3
import time
from contextlib import contextmanager, closing
from django.conf import settings


class YouTubeCache:
    @contextmanager
    def connection(self):
        path = settings.BASE_DIR / '.cache' / 'youtube.sqlite3'
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=10)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, value TEXT, expires REAL)')
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM cache WHERE expires <= ?', (time.time(),))
            yield db

    def get(self, key):
        with self.connection() as db:
            row = db.execute('SELECT value FROM cache WHERE key=?', (key,)).fetchone()
            return json.loads(row[0]) if row else None

    def set(self, key, value, timeout):
        with self.connection() as db:
            db.execute('INSERT OR REPLACE INTO cache VALUES (?,?,?)', (key, json.dumps(value), time.time()+timeout))

    def add(self, key, value, timeout):
        with self.connection() as db:
            return db.execute('INSERT OR IGNORE INTO cache VALUES (?,?,?)', (key,json.dumps(value),time.time()+timeout)).rowcount == 1

    def incr(self, key):
        with self.connection() as db:
            row = db.execute('SELECT value FROM cache WHERE key=?', (key,)).fetchone()
            value = int(json.loads(row[0])) + 1
            db.execute('UPDATE cache SET value=? WHERE key=?', (json.dumps(value),key))
            return value

    def delete(self, key):
        with self.connection() as db:
            db.execute('DELETE FROM cache WHERE key=?', (key,))
