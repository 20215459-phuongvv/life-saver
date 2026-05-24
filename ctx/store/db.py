"""
SQLite store — cache entries + compression log + metadata.
Location: ~/.ctx/ctx.db
"""
from __future__ import annotations
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

_SCHEMA = """
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS cache_entries (
    hash        TEXT PRIMARY KEY,
    data        TEXT NOT NULL,
    accessed_at TEXT NOT NULL,
    original    BLOB
);

CREATE TABLE IF NOT EXISTS compression_log (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    tokens_original   INTEGER NOT NULL,
    tokens_compressed INTEGER NOT NULL,
    stages_applied    TEXT NOT NULL,
    mode              TEXT NOT NULL DEFAULT 'default',
    command           TEXT,
    project_dir       TEXT,
    created_at        TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS metadata (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

_MIGRATIONS = [
    "ALTER TABLE compression_log ADD COLUMN command TEXT",
    "ALTER TABLE compression_log ADD COLUMN project_dir TEXT",
    "ALTER TABLE cache_entries ADD COLUMN original BLOB",
]


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        if os.name != 'nt':
            path.parent.chmod(0o700)
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        for m in _MIGRATIONS:
            try:
                self._conn.execute(m); self._conn.commit()
            except sqlite3.OperationalError:
                pass

    # ── Cache ─────────────────────────────────────────────────────────────

    def cache_get(self, sha: str) -> Optional[str]:
        row = self._conn.execute(
            'SELECT data FROM cache_entries WHERE hash=?', (sha,)
        ).fetchone()
        if row:
            self._conn.execute(
                'UPDATE cache_entries SET accessed_at=? WHERE hash=?', (_now(), sha)
            )
            self._conn.commit()
            return row['data']
        return None

    def cache_set(self, sha: str, data: str, original: bytes | None = None) -> None:
        self._conn.execute(
            'INSERT OR REPLACE INTO cache_entries (hash,data,accessed_at,original) VALUES(?,?,?,?)',
            (sha, data, _now(), original)
        )
        self._conn.commit()

    def cache_accessed_at(self, sha: str) -> Optional[str]:
        row = self._conn.execute(
            'SELECT accessed_at FROM cache_entries WHERE hash=?', (sha,)
        ).fetchone()
        return row['accessed_at'] if row else None

    def cache_expand(self, prefix: str) -> Optional[tuple[str, bytes | str]]:
        rows = self._conn.execute(
            'SELECT hash,data,original FROM cache_entries WHERE hash LIKE ?',
            (prefix + '%',)
        ).fetchall()
        if not rows: return None
        if len(rows) > 1:
            raise ValueError(f"Ambiguous prefix '{prefix}' matches {len(rows)} entries.")
        r = rows[0]
        return (r['hash'], r['original'] if r['original'] else r['data'])

    # ── Log ───────────────────────────────────────────────────────────────

    def log(self, tokens_in: int, tokens_out: int, stages: list[str],
            mode: str = 'default', command: str | None = None,
            project: str | None = None) -> None:
        self._conn.execute(
            'INSERT INTO compression_log '
            '(tokens_original,tokens_compressed,stages_applied,mode,command,project_dir,created_at) '
            'VALUES(?,?,?,?,?,?,?)',
            (tokens_in, tokens_out, json.dumps(stages), mode, command, project, _now())
        )
        self._conn.commit()

    def stats(self, project: str | None = None) -> dict:
        q = ('SELECT COUNT(*) t, COALESCE(SUM(tokens_original),0) i, '
             'COALESCE(SUM(tokens_compressed),0) o FROM compression_log')
        args: tuple = ()
        if project:
            q += ' WHERE project_dir=?'; args = (project,)
        r = self._conn.execute(q, args).fetchone()
        i, o = r['i'] or 0, r['o'] or 0
        saved = i - o
        return {
            'total': r['t'], 'tokens_in': i, 'tokens_out': o,
            'tokens_saved': saved,
            'avg_reduction_pct': round(saved / i * 100, 1) if i > 0 else 0.0,
        }

    def daily_gains(self, days: int = 7, project: str | None = None) -> list[dict]:
        q = ("SELECT DATE(created_at) d, SUM(tokens_original-tokens_compressed) s "
             "FROM compression_log WHERE created_at>=DATE('now',?)")
        args: list = [f'-{days} days']
        if project:
            q += ' AND project_dir=?'; args.append(project)
        q += ' GROUP BY DATE(created_at) ORDER BY d'
        return [{'date': r['d'], 'saved': r['s'] or 0}
                for r in self._conn.execute(q, args).fetchall()]

    def command_breakdown(self, limit: int = 15) -> list[dict]:
        rows = self._conn.execute(
            'SELECT COALESCE(command,"unknown") cmd, COUNT(*) n, '
            'SUM(tokens_original) i, SUM(tokens_compressed) o '
            'FROM compression_log WHERE command IS NOT NULL '
            'GROUP BY command ORDER BY i DESC LIMIT ?', (limit,)
        ).fetchall()
        out = []
        for r in rows:
            i, o = r['i'] or 0, r['o'] or 0
            out.append({'command': r['cmd'], 'calls': r['n'], 'tokens_in': i,
                        'tokens_out': o, 'saved': i - o,
                        'pct': round((i-o)/i*100, 1) if i > 0 else 0.0})
        return out

    # ── Metadata ──────────────────────────────────────────────────────────

    def meta_get(self, key: str) -> Optional[str]:
        r = self._conn.execute('SELECT value FROM metadata WHERE key=?', (key,)).fetchone()
        return r['value'] if r else None

    def meta_set(self, key: str, value: str) -> None:
        self._conn.execute('INSERT OR REPLACE INTO metadata(key,value) VALUES(?,?)', (key, value))
        self._conn.commit()

    def notify_compaction(self) -> None:
        self.meta_set('last_compaction_at', _now())

    def close(self) -> None:
        self._conn.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def default_db_path() -> Path:
    home = Path.home()
    d = home / '.ctx'
    d.mkdir(parents=True, exist_ok=True)
    if os.name != 'nt':
        d.chmod(0o700)
    return d / 'ctx.db'
