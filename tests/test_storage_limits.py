"""Хранилище и лимиты запросов (TC-08)."""

import sqlite3

import pytest

from musicbot.config import Settings
from musicbot.errors import BotError
from musicbot.ratelimit import RateLimiter
from musicbot.storage import Storage

pytestmark = pytest.mark.integration


class Clock:
    """Управляемые часы: тест сам сдвигает время."""

    def __init__(self, now=1_000_000.0):
        """Запоминает начальное время."""
        self.now = now

    def __call__(self):
        """Возвращает текущее время теста."""
        return self.now


@pytest.fixture
async def env():
    """Создаёт базу в памяти с управляемыми часами."""
    clock = Clock()
    storage = await Storage.open(":memory:", clock=clock)
    yield storage, clock
    await storage.close()


async def test_rate_limit_per_minute(env):
    """Пять запросов за первые 5 с, затем шестой → отказ с паузой 55 с, после паузы запрос принят"""
    storage, clock = env
    limiter = RateLimiter(storage, Settings(bot_token="x", rate_per_min=5, rate_per_day=50))
    for _ in range(5):
        await limiter.check_and_count(1)
        clock.now += 1
    with pytest.raises(BotError) as err:
        await limiter.check_and_count(1)
    assert err.value.code == "E-RATE"
    assert err.value.params["seconds"] == 55
    clock.now += err.value.params["seconds"]
    await limiter.check_and_count(1)


async def test_rate_limit_per_day(env):
    """Тестовый лимит 3 за сутки → четвёртый запрос отклонён, через 24 часа доступ восстановлен"""
    storage, clock = env
    limiter = RateLimiter(storage, Settings(bot_token="x", rate_per_min=100, rate_per_day=3))
    for _ in range(3):
        await limiter.check_and_count(1)
        clock.now += 120
    with pytest.raises(BotError):
        await limiter.check_and_count(1)
    clock.now += 24 * 3600
    await limiter.check_and_count(1)


async def test_auto_ban_after_violations(env):
    """Тестовый порог 3 нарушения → блокировка на час начинается с третьего нарушения"""
    storage, clock = env
    limiter = RateLimiter(storage, Settings(bot_token="x", violations_per_hour=3, auto_ban_minutes=60))
    await storage.touch_user(7, "ru")
    assert not await limiter.register_violation(7)
    assert not await limiter.register_violation(7)
    assert await limiter.register_violation(7)
    user = await storage.get_user(7)
    assert user.is_banned(clock.now)
    assert not user.is_banned(clock.now + 3601)


async def test_touch_user_keeps_language(env):
    """Повторный вход → сохранён выбранный язык"""
    storage, _ = env
    assert (await storage.touch_user(1, "ru")).language == "ru"
    await storage.set_language(1, "en")
    assert (await storage.touch_user(1, "ru")).language == "en"


async def test_interrupted_jobs(env):
    """Перезапуск при незавершённых заданиях → прерванные задания найдены и отмечены"""
    storage, _ = env
    await storage.touch_user(3, "en")
    running = await storage.create_job(3, "u", "direct")
    await storage.update_job(running, status="downloading")
    done = await storage.create_job(3, "u", "direct")
    await storage.update_job(done, status="done")
    interrupted = await storage.take_interrupted_jobs()
    assert [(j.id, j.user_id, j.language) for j in interrupted] == [(running, 3, "en")]
    assert await storage.take_interrupted_jobs() == []
    stats = await storage.stats(0)
    assert stats["errors"] == [("E-RESTART", 1)]


async def test_domain_bans_cached(env):
    """Домен заблокирован и разблокирован → список запретов обновляется в обоих случаях"""
    storage, _ = env
    await storage.ban_domain("bad.example")
    assert "bad.example" in storage.banned_domains
    assert await storage.unban_domain("bad.example")
    assert not await storage.unban_domain("bad.example")
    assert storage.banned_domains == set()


async def test_history_migrates_existing_database_and_survives_restart(tmp_path):
    """Обновление старой базы и перезапуск → история загрузок сохраняется"""
    path = tmp_path / "old.sqlite3"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, url TEXT, source TEXT, status TEXT,
            error_code TEXT, created_at REAL, started_at REAL, finished_at REAL, size_bytes INTEGER, duration_s REAL
        );
        INSERT INTO jobs(user_id, url, status, created_at, finished_at) VALUES (7, 'old', 'done', 100, 110);
    """)
    db.close()
    storage = await Storage.open(path)
    try:
        job = await storage.create_job(7, "new", "direct", status="done")
        await storage.update_job(job, title="Title", artist="Artist")
    finally:
        await storage.close()
    storage = await Storage.open(path)
    try:
        items, total = await storage.download_history(7, 100, 8)
        assert total == 2
        assert [(item.url, item.title, item.artist) for item in items] == [
            ("new", "Title", "Artist"), ("old", None, None)
        ]
        assert items[-1].downloaded_at == 110
        assert await storage.download_url(7, items[-1].id, 100) == "old"
        assert await storage.download_url(7, items[-1].id, 101) is None
        assert (await storage.download_history(7, 101, 8))[1] == 1
    finally:
        await storage.close()


async def test_purge(env):
    """Очистка базы → устаревшие записи удалены, свежие сохранены"""
    storage, clock = env
    await storage.create_job(1, "old", None, status="rejected", error_code="E-FMT")
    clock.now += 31 * 86400
    await storage.create_job(1, "new", None, status="rejected", error_code="E-FMT")
    await storage.purge(clock.now - 30 * 86400)
    assert (await storage.stats(0))["requests"] == 1


async def test_stats_exclude_unsent_audio_and_count_seven_days(env):
    """Недельная статистика → показаны семь суток, неотправленное аудио исключено из объёма"""
    storage, clock = env
    await storage.create_job(7, "older", "direct", status="done")
    clock.now += 8 * 86400
    job = await storage.create_job(8, "today", "direct")
    await storage.update_job(job, started_at=clock.now + 2, finished_at=clock.now + 5, status="done",
                             size_bytes=2_000_000, duration_s=120)
    clock.now += 5
    bad = await storage.create_job(8, "bad", "direct", status="failed")
    await storage.update_job(bad, size_bytes=10_000_000, duration_s=3600)
    for status in ("choice", "cancelled", "rejected"):
        await storage.create_job(8, "other", "archive.org", status=status)
    stats = await storage.stats(clock.now - 86400)
    assert stats["bytes_sent"] == 2_000_000 and stats["audio_seconds"] == 120
    assert stats["wait_s"] == 2 and stats["processing_s"] == 3
    assert stats["requests"] == 5 and stats["users"] == 1
    assert all(stats[k] == 1 for k in ("failed", "done", "albums", "interrupted", "rejected"))
    assert await storage.daily_downloads(clock.now) == [0, 0, 0, 0, 0, 0, 1]
