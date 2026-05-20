"""
TokenGuard v2 — SQLite Persistent State Layer

Stores daily usage counters, request logs, and cache index.
Survives crashes, restarts, OOM kills.
"""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path.home() / ".tokenguard" / "usage.db"


class StateStore:
    def __init__(self, db_path: str | Path | None = None):
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), timeout=10)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._create_tables()

    def _create_tables(self):
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS daily_usage (
                date TEXT PRIMARY KEY,
                requests_used INTEGER DEFAULT 0,
                tokens_used INTEGER DEFAULT 0,
                updated_at REAL
            );

            CREATE TABLE IF NOT EXISTS request_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp REAL NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                prompt_tokens INTEGER DEFAULT 0,
                completion_tokens INTEGER DEFAULT 0,
                total_tokens INTEGER DEFAULT 0,
                cached INTEGER DEFAULT 0,
                status TEXT DEFAULT 'ok'
            );

            CREATE TABLE IF NOT EXISTS cache_index (
                cache_key TEXT PRIMARY KEY,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                prompt_hash TEXT NOT NULL,
                response TEXT NOT NULL,
                tokens_saved INTEGER DEFAULT 0,
                created_at REAL NOT NULL,
                expires_at REAL NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_cache_expires ON cache_index(expires_at);
            CREATE INDEX IF NOT EXISTS idx_request_log_ts ON request_log(timestamp);
        """)
        self._conn.commit()

    # --- Daily Usage ---

    def get_daily_usage(self, date: str | None = None) -> dict[str, int]:
        date = date or time.strftime("%Y-%m-%d", time.gmtime())
        row = self._conn.execute(
            "SELECT requests_used, tokens_used FROM daily_usage WHERE date = ?", (date,)
        ).fetchone()
        if row:
            return {"requests_used": row[0], "tokens_used": row[1]}
        return {"requests_used": 0, "tokens_used": 0}

    def increment_usage(self, date: str | None = None, requests: int = 0, tokens: int = 0):
        date = date or time.strftime("%Y-%m-%d", time.gmtime())
        now = time.time()
        self._conn.execute("""
            INSERT INTO daily_usage (date, requests_used, tokens_used, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
                requests_used = requests_used + ?,
                tokens_used = tokens_used + ?,
                updated_at = ?
        """, (date, requests, tokens, now, requests, tokens, now))
        self._conn.commit()

    def set_usage(self, date: str | None = None, requests: int | None = None, tokens: int | None = None):
        date = date or time.strftime("%Y-%m-%d", time.gmtime())
        now = time.time()
        if requests is not None:
            self._conn.execute(
                "UPDATE daily_usage SET requests_used = ?, updated_at = ? WHERE date = ?",
                (requests, now, date)
            )
        if tokens is not None:
            self._conn.execute(
                "UPDATE daily_usage SET tokens_used = ?, updated_at = ? WHERE date = ?",
                (tokens, now, date)
            )
        self._conn.commit()

    # --- Request Log ---

    def log_request(self, provider: str, model: str, prompt_tokens: int,
                    completion_tokens: int, total_tokens: int,
                    cached: bool = False, status: str = "ok"):
        self._conn.execute("""
            INSERT INTO request_log (timestamp, provider, model, prompt_tokens,
                                     completion_tokens, total_tokens, cached, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (time.time(), provider, model, prompt_tokens, completion_tokens,
              total_tokens, int(cached), status))
        self._conn.commit()

    def get_request_log(self, limit: int = 100, offset: int = 0) -> list[dict]:
        rows = self._conn.execute(
            "SELECT * FROM request_log ORDER BY timestamp DESC LIMIT ? OFFSET ?",
            (limit, offset)
        ).fetchall()
        cols = ["id", "timestamp", "provider", "model", "prompt_tokens",
                "completion_tokens", "total_tokens", "cached", "status"]
        return [dict(zip(cols, r)) for r in rows]

    def get_usage_report(self, days: int = 7) -> list[dict]:
        rows = self._conn.execute("""
            SELECT date,
                   SUM(requests_used) as total_requests,
                   SUM(tokens_used) as total_tokens
            FROM daily_usage
            WHERE date >= date('now', ?)
            GROUP BY date
            ORDER BY date DESC
        """, (f"-{days} days",)).fetchall()
        return [{"date": r[0], "requests": r[1], "tokens": r[2]} for r in rows]

    # --- Cache Index ---

    def cache_get(self, cache_key: str) -> str | None:
        now = time.time()
        row = self._conn.execute(
            "SELECT response FROM cache_index WHERE cache_key = ? AND expires_at > ?",
            (cache_key, now)
        ).fetchone()
        return row[0] if row else None

    def cache_put(self, cache_key: str, provider: str, model: str,
                  prompt_hash: str, response: str, tokens_saved: int,
                  ttl: int = 86400):
        now = time.time()
        self._conn.execute("""
            INSERT OR REPLACE INTO cache_index
                (cache_key, provider, model, prompt_hash, response, tokens_saved, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (cache_key, provider, model, prompt_hash, response, tokens_saved, now, now + ttl))
        self._conn.commit()

    def cache_expire(self):
        self._conn.execute("DELETE FROM cache_index WHERE expires_at <= ?", (time.time(),))
        self._conn.commit()

    def cache_stats(self) -> dict:
        total = self._conn.execute("SELECT COUNT(*) FROM cache_index").fetchone()[0]
        expired = self._conn.execute(
            "SELECT COUNT(*) FROM cache_index WHERE expires_at <= ?", (time.time(),)
        ).fetchone()[0]
        saved = self._conn.execute("SELECT COALESCE(SUM(tokens_saved), 0) FROM cache_index").fetchone()[0]
        return {"total_entries": total, "expired_entries": expired, "tokens_saved": saved}

    def cache_clear(self):
        self._conn.execute("DELETE FROM cache_index")
        self._conn.commit()

    # --- Cleanup ---

    def cleanup_old_logs(self, keep_days: int = 30):
        cutoff = time.time() - (keep_days * 86400)
        self._conn.execute("DELETE FROM request_log WHERE timestamp < ?", (cutoff,))
        self._conn.execute("DELETE FROM daily_usage WHERE date < date('now', ?)", (f"-{keep_days} days",))
        self._conn.commit()

    def close(self):
        self._conn.close()
