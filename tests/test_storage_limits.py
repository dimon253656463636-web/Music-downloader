"""Хранилище и лимиты запросов (TC-08)."""

import pytest

from musicbot.config import Settings
from musicbot.errors import BotError
from musicbot.ratelimit import RateLimiter
from musicbot.storage import Storage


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
    """6th request within a minute is refused with 'try again in N s'."""
    storage, clock = env
    limiter = RateLimiter(storage, Settings(bot_token="x", rate_per_min=5, rate_per_day=50))
    for _ in range(5):
        await limiter.check_and_count(1)
        clock.now += 1
    with pytest.raises(BotError) as err:
        await limiter.check_and_count(1)
    assert err.value.code == "E-RATE"
    assert err.value.params["seconds"] == 55
    clock.now += 56
    await limiter.check_and_count(1)


async def test_rate_limit_per_day(env):
    """Daily limit works and resets after 24 hours."""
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
    """Repeated limit violations block the user for an hour."""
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
    """Chosen language is remembered."""
    storage, _ = env
    assert (await storage.touch_user(1, "ru")).language == "ru"
    await storage.set_language(1, "en")
    assert (await storage.touch_user(1, "ru")).language == "en"


async def test_interrupted_jobs(env):
    """Tasks interrupted by a restart are found and marked."""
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
    """Domain bans can be added and removed."""
    storage, _ = env
    await storage.ban_domain("bad.example")
    assert "bad.example" in storage.banned_domains
    assert await storage.unban_domain("bad.example")
    assert not await storage.unban_domain("bad.example")
    assert storage.banned_domains == set()


async def test_purge(env):
    """Records older than 30 days are deleted."""
    storage, clock = env
    await storage.create_job(1, "old", None, status="rejected", error_code="E-FMT")
    clock.now += 31 * 86400
    await storage.create_job(1, "new", None, status="rejected", error_code="E-FMT")
    await storage.purge(clock.now - 30 * 86400)
    assert (await storage.stats(0))["requests"] == 1
