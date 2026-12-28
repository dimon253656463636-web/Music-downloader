"""Контракт Storage с драйвером SQLite. Запросы со значениями проверяются отдельно на настоящей SQLite."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call

import pytest

from musicbot import storage
from musicbot.config import Settings
from musicbot.errors import BotError
from musicbot.ratelimit import RateLimiter
from tests.scenarios import case

pytestmark = pytest.mark.unit


class Cursor:
    """Модель курсора aiosqlite для await, async with и чтения строк."""

    def __init__(self, rows=()):
        self.rows = rows
        self.lastrowid = 11
        self.rowcount = 1

    def __await__(self):
        return self.__aenter__().__await__()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def __aiter__(self):
        for row in self.rows:
            yield row

    async def fetchone(self):
        return self.rows[0] if self.rows else None

    async def fetchall(self):
        return self.rows


@pytest.fixture
def db():
    connection = Mock(
        execute=Mock(return_value=Cursor()), commit=AsyncMock(), close=AsyncMock(), executescript=AsyncMock()
    )
    return storage.Storage(connection, lambda: 100.0), connection


async def test_open_migrates_missing_column_then_loads_domains(db, monkeypatch):
    """В старой базе нет названия трека → поле добавлено и блокировки доменов загружены"""
    _, conn = db
    conn.execute.side_effect = [
        Cursor(),
        Cursor([{"name": "artist"}]),
        Cursor(),
        Cursor([("blocked.example",)]),
    ]
    monkeypatch.setattr(storage.aiosqlite, "connect", AsyncMock(return_value=conn))
    store = await storage.Storage.open("unused")
    assert store.banned_domains == {"blocked.example"}
    assert conn.execute.call_args_list[2] == call("ALTER TABLE jobs ADD COLUMN title TEXT")
    conn.executescript.assert_awaited_once_with(storage.SCHEMA)
    await store.close()
    conn.close.assert_awaited_once()


async def test_user_state_and_ban_expiry(db):
    """Окончание блокировки → за мгновение до срока запрет действует, в момент истечения доступ открыт"""
    store, conn = db
    assert await store.get_user(9) is None
    row = {"id": 9, "language": "en", "terms_accepted_at": 15, "banned_until": 100, "ban_reason": "test"}
    conn.execute.return_value = Cursor([row])
    user = await store.touch_user(9, "ru")
    assert user.language == "en" and user.is_banned(99.99) and not user.is_banned(100)
    await store.set_language(9, "ru")
    assert conn.execute.call_args.args[1] == ("ru", 9)
    await store.accept_terms(9)
    assert conn.execute.call_args.args[1] == (100, 9)
    await store.ban_user(9, 110, "auto")
    assert conn.execute.call_args.args[1][-2:] == (110, "auto")
    assert await store.unban_user(9)
    assert conn.commit.await_count == 5


async def test_domain_cache_changes_only_after_commit(db):
    """Ошибка записи разблокировки → домен остаётся заблокированным до успешного сохранения"""
    store, conn = db
    await store.ban_domain("abc.test")
    assert store.banned_domains == {"abc.test"}
    conn.commit.side_effect = OSError()
    with pytest.raises(OSError):
        await store.unban_domain("abc.test")
    assert "abc.test" in store.banned_domains
    conn.commit.side_effect = None
    assert await store.unban_domain("abc.test")
    assert not store.banned_domains


async def test_history_jobs_and_filters(db):
    """Запрос истории → учтены пользователь, время, номер записи и страница"""
    store, conn = db
    for state, end in [("queued", None), ("rejected", 100)]:
        assert await store.create_job(42, "test", "direct", state) == 11
        assert conn.execute.call_args.args[1][-1] == end
    writes = conn.execute.call_count
    await store.update_job(11)
    with pytest.raises(ValueError):
        await store.update_job(11, user_id=55)
    assert conn.execute.call_count == writes
    await store.update_job(11, status="done", size_bytes=15)
    assert conn.execute.call_args.args[1] == ("done", 15, 11)
    assert await store.download_url(42, 11, 10) is None
    assert await store.download_history(42, 10, 8) == ([], 0)
    conn.execute.return_value = Cursor([(11, "track", "title", "artist", 90, 12)])
    rows, total = await store.download_history(42, 10, 8, offset=8, max_id=12)
    assert rows == [storage.Download(11, "track", "title", "artist", 90)] and total == 12
    assert conn.execute.call_args.args[1] == (42, 10, 12, 8, 8)
    conn.execute.return_value = Cursor([("track",)])
    assert await store.download_url(42, 11, 10) == "track"
    assert conn.execute.call_args.args[1] == (42, 11, 10)


async def test_interrupted_jobs_purge_and_aggregate(db):
    """Обслуживание хранилища → прерывания отмечены, очистка учитывает срок, пустые дни заполнены нулями"""
    store, conn = db
    conn.execute.side_effect = [Cursor([(11, 42, "en")]), Cursor()]
    assert await store.take_interrupted_jobs() == [storage.InterruptedJob(11, 42, "en")]
    assert "E-RESTART" in conn.execute.call_args.args[0]
    conn.execute.side_effect = None
    await store.purge(19)
    assert [c.args[1] for c in conn.execute.call_args_list[-2:]] == [(19,), (19,)]
    conn.execute.side_effect = [Cursor([{"done": 2}]), Cursor([("E-FMT", 1)]), Cursor([("direct", 2)])]
    assert await store.stats(5) == {"done": 2, "errors": [("E-FMT", 1)], "sources": [("direct", 2)]}
    conn.execute.side_effect = [Cursor([(0, 3), (6, 2)])]
    assert await store.daily_downloads(7 * 86400) == [3, 0, 0, 0, 0, 0, 2]
    assert conn.execute.call_args.args[1] == (0, 0, 604800)


async def test_open_left_boundary_in_sql(db):
    """Событие ровно на нижней границе интервала → запрос к базе исключает его из подсчёта"""
    store, conn = db
    await store.add_rate_event(42, "request")
    assert conn.execute.call_args.args[1] == (42, 100, "request")
    conn.execute.return_value = Cursor([(1, 65.0)])
    assert await store.rate_window(42, "request", 40) == (1, 65.0)
    query, params = conn.execute.call_args.args
    assert "ts > ?" in query and params == (42, "request", 40)


@pytest.mark.parametrize(
    "now,oldest,expected",
    [
        case("Первый запрос в 0 с, повтор в 58 с → ждать 2 с, квота не расходуется", 58, 0, 2),
        case("Первый запрос в 0 с, повтор в 58,8 с → остаток 1,2 с округлён вверх до 2 с", 58.8, 0, 2),
        case("Первый запрос в 1 с, повтор в 60,8 с → остаток 0,2 с округлён вверх до 1 с", 60.8, 1, 1),
    ],
)
async def test_rate_rounds_up_even_at_zero_epoch(now, oldest, expected):
    store = SimpleNamespace(
        now=lambda: now, rate_window=AsyncMock(return_value=(5, oldest)), add_rate_event=AsyncMock()
    )
    with pytest.raises(BotError) as exc:
        await RateLimiter(store, Settings()).check_and_count(8)
    assert exc.value.code == "E-RATE" and exc.value.params["seconds"] == expected
    store.add_rate_event.assert_not_called()


async def test_two_windows_and_violation_boundary():
    """Проверка минутной и суточной квот → запрос учтён один раз, блокировка начинается с 10-го нарушения"""
    store = SimpleNamespace(
        now=lambda: 90000,
        rate_window=AsyncMock(side_effect=[(4, 89960), (49, 8000), (9, 89990), (10, 89990)]),
        add_rate_event=AsyncMock(),
        ban_user=AsyncMock(),
    )
    limits = RateLimiter(store, Settings())
    await limits.check_and_count(8)
    assert store.rate_window.await_args_list == [call(8, "request", 89940), call(8, "request", 3600)]
    store.add_rate_event.assert_awaited_once_with(8, "request")
    assert not await limits.register_violation(8)
    store.ban_user.assert_not_called()
    assert await limits.register_violation(8)
    store.ban_user.assert_awaited_once_with(8, 93600, "auto: rate limit violations")


async def test_contact_is_separate_from_download_limits(db):
    """Обращение владельцу → отдельное ограничение без расхода квоты загрузок"""
    store, conn = db
    assert await store.reserve_contact(7)
    sql, parameters = conn.execute.call_args.args
    assert "'contact'" in sql and parameters == (7, 100, 7, 40)
    conn.commit.assert_awaited_once()
