import logging

from musicbot import __main__ as entry
from musicbot.config import Settings
from musicbot.instance import SingleInstance


def test_second_instance_is_refused(tmp_path):
    first = SingleInstance(tmp_path / "bot.lock")
    second = SingleInstance(tmp_path / "bot.lock")
    assert first.acquire()
    assert not second.acquire()
    first.release()
    assert second.acquire()
    second.release()


def test_restart_after_crash_then_clean_exit(monkeypatch, caplog):
    calls = []

    async def fake_run(settings):
        calls.append(1)
        if len(calls) < 3:
            raise OSError("network is not ready")

    sleeps = []
    monkeypatch.setattr(entry, "run", fake_run)
    monkeypatch.setattr(entry.time, "sleep", sleeps.append)
    with caplog.at_level(logging.INFO, logger="musicbot"):
        assert entry.run_with_restarts(Settings(bot_token="x")) == 0
    assert len(calls) == 3
    assert sleeps == [5, 15]
    assert "Бот аварийно остановлен" in caplog.text


def test_real_run_recovers_after_network_failure_at_start(monkeypatch, tmp_path):
    """Как при входе в Windows без сети: первый get_me падает, второй запуск в том же процессе должен подняться."""
    from aiogram.exceptions import TelegramNetworkError
    from aiogram.methods import GetMe
    from aiogram.types import User

    from musicbot import app

    calls = {"get_me": 0, "polling": 0}

    async def get_me(self, *args, **kwargs):
        calls["get_me"] += 1
        if calls["get_me"] == 1:
            raise TelegramNetworkError(method=GetMe(), message="WinError 1236")
        return User(id=1, is_bot=True, first_name="Music", username="TestBot")

    async def start_polling(self, *args, **kwargs):
        calls["polling"] += 1  # успешный запуск; сразу «останавливаемся», как по Ctrl+C

    async def no_op(*args, **kwargs):
        return None

    monkeypatch.setattr(app.Bot, "get_me", get_me)
    monkeypatch.setattr(app.Dispatcher, "start_polling", start_polling)
    monkeypatch.setattr(app, "_set_commands", no_op)
    monkeypatch.setattr(app, "_notify_interrupted", no_op)
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) > 2:  # иначе при регрессии тест зависнет в цикле перезапусков, как бот
            raise AssertionError("бот не восстановился после первого перезапуска")

    monkeypatch.setattr(entry.time, "sleep", sleep)
    settings = Settings(bot_token="123456:TEST", owner_id=42, data_dir=tmp_path / "data")

    assert entry.run_with_restarts(settings) == 0
    assert calls == {"get_me": 2, "polling": 1}
    assert sleeps == [5]


def test_dispatcher_can_be_built_repeatedly():
    from types import SimpleNamespace

    from musicbot.app import build_dispatcher

    ctx = SimpleNamespace(settings=Settings(bot_token="x", owner_id=42))
    first, second = build_dispatcher(ctx), build_dispatcher(ctx)
    assert first is not second
    assert len(second.sub_routers) == 2  # владелец + пользователь


def test_invalid_token_stops_restarts(monkeypatch):
    from aiogram.exceptions import TelegramUnauthorizedError
    from aiogram.methods import GetMe

    async def fake_run(settings):
        raise TelegramUnauthorizedError(method=GetMe(), message="Unauthorized")

    monkeypatch.setattr(entry, "run", fake_run)
    monkeypatch.setattr(entry.time, "sleep", lambda s: (_ for _ in ()).throw(AssertionError("no restart expected")))
    assert entry.run_with_restarts(Settings(bot_token="x")) == 2
