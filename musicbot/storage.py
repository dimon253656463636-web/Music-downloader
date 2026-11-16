"""SQLite-хранилище (SRS, раздел 6; SR-DAT-01 — SR-DAT-04)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import aiosqlite

ACTIVE_STATUSES = ("queued", "resolving", "downloading", "converting", "sending")
FAILED_STATUSES = ("failed", "rejected", "cancelled")
FOREVER = 32503680000.0  # 3000-01-01: бессрочная блокировка

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    language TEXT,
    terms_accepted_at REAL,
    created_at REAL NOT NULL,
    last_seen_at REAL NOT NULL,
    banned_until REAL,
    ban_reason TEXT
);
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    url TEXT NOT NULL,
    source TEXT,
    status TEXT NOT NULL,
    error_code TEXT,
    created_at REAL NOT NULL,
    started_at REAL,
    finished_at REAL,
    size_bytes INTEGER,
    duration_s REAL
);
CREATE INDEX IF NOT EXISTS jobs_created_at ON jobs(created_at);
CREATE INDEX IF NOT EXISTS jobs_user ON jobs(user_id);
CREATE TABLE IF NOT EXISTS domain_bans (
    domain TEXT PRIMARY KEY,
    reason TEXT,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS rate_events (
    user_id INTEGER NOT NULL,
    ts REAL NOT NULL,
    kind TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS rate_events_user_ts ON rate_events(user_id, kind, ts);
"""

_JOB_FIELDS = frozenset({"status", "error_code", "started_at", "finished_at", "size_bytes", "duration_s", "source"})


@dataclass(frozen=True)
class User:
    id: int
    language: str | None
    terms_accepted_at: float | None
    banned_until: float | None
    ban_reason: str | None

    def is_banned(self, now: float) -> bool:
        return self.banned_until is not None and self.banned_until > now


@dataclass(frozen=True)
class InterruptedJob:
    id: int
    user_id: int
    language: str | None


class Storage:
    def __init__(self, db: aiosqlite.Connection, clock: Callable[[], float]) -> None:
        self._db = db
        self._clock = clock
        self.banned_domains: set[str] = set()

    @classmethod
    async def open(cls, path: Path | str, clock: Callable[[], float] = time.time) -> Storage:
        db = await aiosqlite.connect(str(path))
        db.row_factory = aiosqlite.Row
        await db.executescript(SCHEMA)
        await db.commit()
        storage = cls(db, clock)
        async with db.execute("SELECT domain FROM domain_bans") as cur:
            storage.banned_domains = {row[0] async for row in cur}
        return storage

    async def close(self) -> None:
        await self._db.close()

    def now(self) -> float:
        return self._clock()

    # --- пользователи ---

    async def touch_user(self, user_id: int, default_language: str) -> User:
        now = self.now()
        await self._db.execute(
            "INSERT INTO users(id, language, created_at, last_seen_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET last_seen_at = excluded.last_seen_at, "
            "language = COALESCE(users.language, excluded.language)",
            (user_id, default_language, now, now),
        )
        await self._db.commit()
        user = await self.get_user(user_id)
        assert user is not None
        return user

    async def get_user(self, user_id: int) -> User | None:
        async with self._db.execute(
            "SELECT id, language, terms_accepted_at, banned_until, ban_reason FROM users WHERE id = ?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
        return User(**dict(row)) if row else None

    async def set_language(self, user_id: int, language: str) -> None:
        await self._db.execute("UPDATE users SET language = ? WHERE id = ?", (language, user_id))
        await self._db.commit()

    async def accept_terms(self, user_id: int) -> None:
        await self._db.execute("UPDATE users SET terms_accepted_at = ? WHERE id = ?", (self.now(), user_id))
        await self._db.commit()

    async def ban_user(self, user_id: int, until: float, reason: str) -> None:
        now = self.now()
        await self._db.execute(
            "INSERT INTO users(id, created_at, last_seen_at, banned_until, ban_reason) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET banned_until = excluded.banned_until, ban_reason = excluded.ban_reason",
            (user_id, now, now, until, reason),
        )
        await self._db.commit()

    async def unban_user(self, user_id: int) -> bool:
        cur = await self._db.execute(
            "UPDATE users SET banned_until = NULL, ban_reason = NULL WHERE id = ? AND banned_until > ?",
            (user_id, self.now()),
        )
        await self._db.commit()
        return cur.rowcount > 0

    async def delete_user_data(self, user_id: int) -> None:
        """SR-DAT-04: для заблокированного остаются только идентификатор и статус блокировки."""
        await self._db.execute("DELETE FROM jobs WHERE user_id = ?", (user_id,))
        await self._db.execute("DELETE FROM rate_events WHERE user_id = ?", (user_id,))
        user = await self.get_user(user_id)
        if user is not None and user.is_banned(self.now()):
            await self._db.execute(
                "UPDATE users SET language = NULL, terms_accepted_at = NULL, created_at = 0, last_seen_at = 0 WHERE id = ?",
                (user_id,),
            )
        else:
            await self._db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        await self._db.commit()

    # --- блокировка доменов ---

    async def ban_domain(self, domain: str, reason: str = "") -> None:
        await self._db.execute(
            "INSERT OR REPLACE INTO domain_bans(domain, reason, created_at) VALUES (?, ?, ?)", (domain, reason, self.now())
        )
        await self._db.commit()
        self.banned_domains.add(domain)

    async def unban_domain(self, domain: str) -> bool:
        cur = await self._db.execute("DELETE FROM domain_bans WHERE domain = ?", (domain,))
        await self._db.commit()
        self.banned_domains.discard(domain)
        return cur.rowcount > 0

    # --- лимиты ---

    async def add_rate_event(self, user_id: int, kind: str) -> None:
        await self._db.execute("INSERT INTO rate_events(user_id, ts, kind) VALUES (?, ?, ?)", (user_id, self.now(), kind))
        await self._db.commit()

    async def rate_window(self, user_id: int, kind: str, since: float) -> tuple[int, float | None]:
        """Число событий с момента since и время самого раннего из них."""
        async with self._db.execute(
            "SELECT COUNT(*), MIN(ts) FROM rate_events WHERE user_id = ? AND kind = ? AND ts >= ?", (user_id, kind, since)
        ) as cur:
            count, oldest = await cur.fetchone()
        return int(count), oldest

    # --- задачи ---

    async def create_job(self, user_id: int, url: str, source: str | None, status: str = "queued", error_code: str | None = None) -> int:
        now = self.now()
        finished = now if status not in ACTIVE_STATUSES else None
        cur = await self._db.execute(
            "INSERT INTO jobs(user_id, url, source, status, error_code, created_at, finished_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (user_id, url, source, status, error_code, now, finished),
        )
        await self._db.commit()
        return int(cur.lastrowid)

    async def update_job(self, job_id: int, **fields: Any) -> None:
        unknown = fields.keys() - _JOB_FIELDS
        if unknown:
            raise ValueError(f"unknown job fields: {unknown}")
        if not fields:
            return
        assignments = ", ".join(f"{name} = ?" for name in fields)
        await self._db.execute(f"UPDATE jobs SET {assignments} WHERE id = ?", (*fields.values(), job_id))
        await self._db.commit()

    async def take_interrupted_jobs(self) -> list[InterruptedJob]:
        """SR-NF-05: незавершённые после перезапуска задачи помечаются как прерванные."""
        placeholders = ", ".join("?" for _ in ACTIVE_STATUSES)
        async with self._db.execute(
            f"SELECT j.id, j.user_id, u.language FROM jobs j LEFT JOIN users u ON u.id = j.user_id "
            f"WHERE j.status IN ({placeholders})",
            ACTIVE_STATUSES,
        ) as cur:
            rows = [InterruptedJob(row[0], row[1], row[2]) for row in await cur.fetchall()]
        await self._db.execute(
            f"UPDATE jobs SET status = 'failed', error_code = 'E-RESTART', finished_at = ? WHERE status IN ({placeholders})",
            (self.now(), *ACTIVE_STATUSES),
        )
        await self._db.commit()
        return rows

    async def purge(self, older_than: float) -> None:
        """SR-DAT-03: записи о задачах и события старше срока хранения удаляются."""
        await self._db.execute("DELETE FROM jobs WHERE created_at < ?", (older_than,))
        await self._db.execute("DELETE FROM rate_events WHERE ts < ?", (older_than,))
        await self._db.commit()

    async def stats(self, since: float) -> dict[str, Any]:
        async def scalar(sql: str, *args: Any) -> int:
            async with self._db.execute(sql, args) as cur:
                row = await cur.fetchone()
            return int(row[0] or 0)

        async def pairs(sql: str, *args: Any) -> list[tuple[str, int]]:
            async with self._db.execute(sql, args) as cur:
                return [(str(r[0]), int(r[1])) for r in await cur.fetchall()]

        return {
            "requests": await scalar("SELECT COUNT(*) FROM jobs WHERE created_at >= ?", since),
            "done": await scalar("SELECT COUNT(*) FROM jobs WHERE created_at >= ? AND status = 'done'", since),
            "users": await scalar("SELECT COUNT(DISTINCT user_id) FROM jobs WHERE created_at >= ?", since),
            "errors": await pairs(
                "SELECT error_code, COUNT(*) AS n FROM jobs WHERE created_at >= ? AND error_code IS NOT NULL "
                "GROUP BY error_code ORDER BY n DESC",
                since,
            ),
            "sources": await pairs(
                "SELECT source, COUNT(*) AS n FROM jobs WHERE created_at >= ? AND source IS NOT NULL "
                "GROUP BY source ORDER BY n DESC LIMIT 5",
                since,
            ),
        }
