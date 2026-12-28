"""Запуск бота: защита от второй копии и перезапуск после сбоев."""

import pytest
import logging

from musicbot import __main__ as entry
from musicbot.config import Settings
from musicbot.instance import SingleInstance


@pytest.mark.unit
def test_second_instance_is_refused(tmp_path):
    """Второй запуск с тем же файлом блокировки → отказ до завершения первого экземпляра"""
    first = SingleInstance(tmp_path / "bot.lock")
    second = SingleInstance(tmp_path / "bot.lock")
    assert first.acquire()
    assert not second.acquire()
    first.release()
    assert second.acquire()
    second.release()


@pytest.mark.unit
def test_restart_after_crash_then_clean_exit(monkeypatch, caplog):
    """Два сбоя подряд → перезапуск через 5 и 15 с, после штатной остановки повторов нет"""
    calls = []

    async def fake_run(settings, incidents):
        """Падает дважды, на третий раз завершается нормально."""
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


@pytest.mark.integration
def test_real_run_recovers_after_network_failure_at_start(monkeypatch, tmp_path):
    """При запуске нет сети → после восстановления связи бот возобновляет работу

    Как при входе в Windows без сети: первый get_me падает, второй запуск в том же процессе должен подняться.
    """
    from aiogram.exceptions import TelegramNetworkError
    from aiogram.methods import GetMe
    from aiogram.types import User

    from musicbot import app

    calls = {"get_me": 0, "polling": 0}

    async def get_me(self, *args, **kwargs):
        """Первый запрос к Telegram падает, следующие проходят."""
        calls["get_me"] += 1
        if calls["get_me"] == 1:
            raise TelegramNetworkError(method=GetMe(), message="WinError 1236")
        return User(id=1, is_bot=True, first_name="Music", username="TestBot")

    async def start_polling(self, *args, **kwargs):
        """Считает успешные запуски вместо приёма сообщений."""
        calls["polling"] += 1  # успешный запуск; сразу «останавливаемся», как по Ctrl+C

    async def no_op(*args, **kwargs):
        """Заменяет вызовы Telegram, которые здесь не проверяются."""
        return None

    monkeypatch.setattr(app.Bot, "get_me", get_me)
    monkeypatch.setattr(app.Dispatcher, "start_polling", start_polling)
    monkeypatch.setattr(app, "_clear_commands", no_op)
    monkeypatch.setattr(app, "_notify_interrupted", no_op)
    sleeps = []

    def sleep(seconds):
        """Записывает паузы вместо ожидания и ограничивает их число."""
        sleeps.append(seconds)
        if len(sleeps) > 2:  # иначе при регрессии тест зависнет в цикле перезапусков, как бот
            raise AssertionError("бот не восстановился после первого перезапуска")

    monkeypatch.setattr(entry.time, "sleep", sleep)
    settings = Settings(bot_token="123456:TEST", owner_id=42, data_dir=tmp_path / "data")

    assert entry.run_with_restarts(settings) == 0
    assert calls == {"get_me": 2, "polling": 1}
    assert sleeps == [5]


@pytest.mark.integration
def test_dispatcher_can_be_built_repeatedly():
    """Повторный запуск → обработчики можно зарегистрировать заново"""
    from types import SimpleNamespace

    from musicbot.app import build_dispatcher
    from musicbot.i18n import I18n

    ctx = SimpleNamespace(settings=Settings(bot_token="x", owner_id=42), i18n=I18n())
    first, second = build_dispatcher(ctx), build_dispatcher(ctx)
    assert first is not second
    assert len(second.sub_routers) == 2  # владелец + пользователь


@pytest.mark.unit
def test_invalid_token_stops_restarts(monkeypatch):
    """Telegram отклоняет токен → автоматические перезапуски прекращаются"""
    from aiogram.exceptions import TelegramUnauthorizedError
    from aiogram.methods import GetMe

    async def fake_run(settings, incidents):
        """Имитирует отказ Telegram из-за неверного токена."""
        raise TelegramUnauthorizedError(method=GetMe(), message="Unauthorized")

    monkeypatch.setattr(entry, "run", fake_run)
    monkeypatch.setattr(entry.time, "sleep", lambda s: (_ for _ in ()).throw(AssertionError("no restart expected")))
    assert entry.run_with_restarts(Settings(bot_token="x")) == 2
