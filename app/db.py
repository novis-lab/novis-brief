from __future__ import annotations
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS feeds(
 id TEXT PRIMARY KEY, url TEXT NOT NULL UNIQUE, title TEXT NOT NULL,
 category TEXT NOT NULL DEFAULT 'general', folder TEXT NOT NULL DEFAULT '',
 enabled INTEGER NOT NULL DEFAULT 1, last_checked REAL, last_success REAL,
 etag TEXT, modified TEXT, error TEXT, status TEXT NOT NULL DEFAULT 'pending',
 item_count INTEGER NOT NULL DEFAULT 0, resolved_url TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS events(
 id TEXT PRIMARY KEY, title TEXT NOT NULL, category TEXT NOT NULL,
 created_at REAL NOT NULL, last_change REAL NOT NULL, followed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS articles(
 id TEXT PRIMARY KEY, feed_id TEXT REFERENCES feeds(id) ON DELETE SET NULL,
 url TEXT NOT NULL UNIQUE, title TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '',
 content TEXT NOT NULL DEFAULT '', content_origin TEXT NOT NULL DEFAULT 'rss',
 publisher TEXT NOT NULL, domain TEXT NOT NULL, published_at REAL NOT NULL,
 date_inferred INTEGER NOT NULL DEFAULT 0, image_url TEXT NOT NULL DEFAULT '',
 ingested_at REAL NOT NULL, changed_at REAL NOT NULL, content_hash TEXT NOT NULL,
 event_id TEXT REFERENCES events(id), category TEXT NOT NULL DEFAULT 'general',
 kind TEXT NOT NULL DEFAULT 'incertain', analysis TEXT NOT NULL DEFAULT '{}',
 saved INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_articles_time ON articles(changed_at);
CREATE INDEX IF NOT EXISTS idx_articles_event ON articles(event_id);
CREATE INDEX IF NOT EXISTS idx_events_change ON events(last_change);
CREATE TABLE IF NOT EXISTS event_reads(
 event_id TEXT PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
 revision TEXT NOT NULL, read_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS topics(
 id TEXT PRIMARY KEY, title TEXT NOT NULL, keywords TEXT NOT NULL,
 created_at REAL NOT NULL, last_seen REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS editions(
 id TEXT PRIMARY KEY, day TEXT NOT NULL, slot TEXT NOT NULL,
 version INTEGER NOT NULL DEFAULT 1, cutoff_start REAL NOT NULL, cutoff_end REAL NOT NULL,
 created_at REAL NOT NULL, payload TEXT NOT NULL, read_at REAL,
 UNIQUE(day, slot, version)
);
CREATE INDEX IF NOT EXISTS idx_editions_day ON editions(day, slot, version);
CREATE TABLE IF NOT EXISTS summary_cache(cache_key TEXT PRIMARY KEY, value TEXT NOT NULL, created_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS jobs(
 id TEXT PRIMARY KEY, kind TEXT NOT NULL, status TEXT NOT NULL,
 progress INTEGER NOT NULL DEFAULT 0, message TEXT NOT NULL,
 created_at REAL NOT NULL, finished_at REAL, result TEXT
);
CREATE TABLE IF NOT EXISTS logs(
 id INTEGER PRIMARY KEY AUTOINCREMENT, created_at REAL NOT NULL,
 level TEXT NOT NULL, action TEXT NOT NULL, message TEXT NOT NULL
);
PRAGMA user_version=2;
"""

class Database:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            # Lightweight migrations for databases created by Novis Brief 1.0.x.
            feed_cols={r['name'] for r in conn.execute('PRAGMA table_info(feeds)').fetchall()}
            if 'resolved_url' not in feed_cols:
                conn.execute("ALTER TABLE feeds ADD COLUMN resolved_url TEXT NOT NULL DEFAULT ''")
            article_cols={r['name'] for r in conn.execute('PRAGMA table_info(articles)').fetchall()}
            if 'image_url' not in article_cols:
                conn.execute("ALTER TABLE articles ADD COLUMN image_url TEXT NOT NULL DEFAULT ''")
            conn.execute('PRAGMA user_version=2')

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=20)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=20000")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally: conn.close()

    def all(self, sql: str, args=()) -> list[dict]:
        with self.connect() as c: return [dict(r) for r in c.execute(sql, args).fetchall()]

    def one(self, sql: str, args=()) -> dict | None:
        with self.connect() as c:
            r = c.execute(sql, args).fetchone()
            return dict(r) if r else None

    def execute(self, sql: str, args=()):
        with self.connect() as c: return c.execute(sql, args).lastrowid

    def setting(self, key: str, value):
        self.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (key, json.dumps(value, ensure_ascii=False)))

    def log(self, action: str, message: str, level: str = "info"):
        self.execute("INSERT INTO logs(created_at,level,action,message) VALUES(?,?,?,?)", (time.time(), level, action, message[:1200]))
        self.execute("DELETE FROM logs WHERE id NOT IN (SELECT id FROM logs ORDER BY id DESC LIMIT 2000)")
