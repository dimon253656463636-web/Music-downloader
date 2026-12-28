"""Изолированные проверки сборки бота, журналов и фоновых работ."""

import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, call

import pytest
from aiogram.methods import GetMe, GetUpdates

from musicbot import __main__ as entry
from musicbot import app
from musicbot.alerts import Incidents, OwnerAlerts
from musicbot.config import ConfigError, Settings
from musicbot.i18n import I18n
from musicbot.storage import InterruptedJob
from tests.scenarios import case

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "scenario,exitcode",
    [
        case("Штатное завершение → блокировка снята, код выхода {exitcode}", "normal", 0),
        case("Неверные настройки → запуск остановлен с пояснением и кодом {exitcode}", "invalid", 2),
        case("Другой экземпляр уже работает → запуск остановлен с пояснением и кодом {exitcode}", "busy", 3),
        case("Аварийное завершение → блокировка снята, код выхода {exitcode}", "crash", 1),
    ],
)
def test_exit_releases_lock(monkeypatch, tmp_path, capsys, scenario, exitcode):
    loader = Mock(return_value=Settings(data_dir=tmp_path))
    if scenario == "invalid":
        loader.side_effect = ConfigError("unknown option")
    lock = Mock()
    lock.acquire.return_value = scenario != "busy"
    for key, obj in [
        ("load_settings", loader),
        ("SingleInstance", Mock(return_value=lock)),
        ("run_with_restarts", Mock(return_value=exitcode)),
        ("setup_logging", Mock()),
    ]:
        monkeypatch.setattr(entry, key, obj)
    assert entry.main() == exitcode
    if scenario in ("normal", "crash"):
        lock.release.assert_called_once()
    else:
        assert capsys.readouterr().err
        lock.release.assert_not_called()
        entry.run_with_restarts.assert_not_called()


def test_startup_and_runtime_logs(monkeypatch, tmp_path):
    # Отдельный менеджер не меняет обработчики и уровни самого pytest.
    """Журналы запуска и работы → сообщения не дублируются, секреты скрыты"""
    manager = logging.Manager(logging.getLogger())
    root = manager.getLogger("isolated")
    root.propagate = False
    monkeypatch.setattr(entry, "STARTUP_LOG", tmp_path / "early" / "log")
    with monkeypatch.context() as patch:
        patch.setattr(entry.sys, "stderr", None)
        entry._report("early")
    assert "early" in entry.STARTUP_LOG.read_text(encoding="utf8")
    settings = Settings(data_dir=tmp_path, bot_token="secret-A", jamendo_client_id="secret-B")
    with monkeypatch.context() as patch:
        patch.setattr(
            app.logging, "getLogger", lambda name=None: root if not name else manager.getLogger(name)
        )
        app.setup_logging(settings)
        app.setup_logging(settings)
        root.error("Job 41 %s %s", "secret-A", "secret-B")
    for handler in root.handlers:
        handler.close()
    text = (settings.log_dir / "bot.log").read_text(encoding="utf8")
    assert text.count("Job 41") == 1 and "secret" not in text and "*** ***" in text


@pytest.mark.parametrize(
    "owner",
    [
        case("Владелец не задан → подключены только пользовательские команды", 0),
        case("Владелец задан → подключены команды пользователя и администратора", 42),
    ],
)
def test_build_dispatch_routes(monkeypatch, owner):
    dp = Mock()
    monkeypatch.setattr(app, "Dispatcher", Mock(return_value=dp))
    monkeypatch.setattr(app, "create_admin_router", Mock(return_value="admin"))
    monkeypatch.setattr(app, "create_user_router", Mock(return_value="user"))
    ctx = SimpleNamespace(i18n=I18n(), settings=Settings(owner_id=owner))
    assert app.build_dispatcher(ctx) is dp
    assert dp.include_router.call_args_list == ([call("admin")] if owner else []) + [call("user")]
    dp.message.outer_middleware.assert_called_once()
    dp.callback_query.outer_middleware.assert_called_once()


@pytest.mark.parametrize(
    "owner,available",
    [
        case("Владелец задан, FFmpeg недоступен → сбой зарегистрирован, ресурсы освобождены", 42, False),
        case("Владелец задан, FFmpeg доступен → запуск без предупреждения, ресурсы освобождены", 42, True),
        case("Владелец не задан, FFmpeg недоступен → нет отправки оповещения, штатная остановка", 0, False),
        case("Владелец не задан, FFmpeg доступен → запуск и остановка без подключения уведомлений", 0, True),
    ],
)
async def test_startup_shutdown_contract(monkeypatch, tmp_path, owner, available):
    bot = AsyncMock()
    bot.me.return_value = SimpleNamespace(username="test")
    bot.session = Mock(close=AsyncMock())
    store = AsyncMock()
    store.now = Mock(return_value=100)
    store.take_interrupted_jobs.return_value = []
    jobs = Mock(stop=AsyncMock(), cleanup_tmp=Mock(return_value=int(not available)))
    http = AsyncMock()
    alerts = Mock(deliver=AsyncMock())
    media = Mock()
    media.available.return_value = available
    dispatcher = AsyncMock()
    for key, obj in {
        "Bot": bot,
        "SafeHttp": http,
        "JobManager": jobs,
        "Media": media,
        "OwnerAlerts": alerts,
        "build_dispatcher": dispatcher,
    }.items():
        monkeypatch.setattr(app, key, Mock(return_value=obj))
    monkeypatch.setattr(app.Storage, "open", AsyncMock(return_value=store))
    monkeypatch.setattr(app.SourceRegistry, "discover", Mock())
    s = Settings(bot_token="test", owner_id=owner, data_dir=tmp_path)
    await app.run(s)
    if owner and not available:
        alerts.report.assert_called_once_with("admin.ffmpeg_missing")
    else:
        alerts.report.assert_not_called()
    assert bot.session.middleware.call_args_list == ([call(alerts)] if owner else [])
    jobs.cleanup_tmp.assert_called_once_with(max_age_s=None)
    store.purge.assert_awaited_once_with(100 - 30 * 86400)
    dispatcher.start_polling.assert_awaited_once_with(bot, allowed_updates=["message", "callback_query"])
    for method in (jobs.stop, http.close, store.close, bot.session.close):
        method.assert_awaited_once()


@pytest.mark.parametrize(
    "notify",
    [
        case("Сбой очистки, уведомления включены → владелец предупреждён, следующий цикл выполняется", True),
        case("Сбой очистки, уведомления отключены → следующий цикл выполняется без оповещения", False),
    ],
)
async def test_maintenance_survives_error(monkeypatch, notify):
    store = AsyncMock()
    store.now = Mock(return_value=99)
    ctx = SimpleNamespace(storage=store, settings=Settings(), jobs=Mock())
    ctx.jobs.cleanup_tmp.side_effect = [OSError(), int(notify)]
    delay = AsyncMock(side_effect=[None, None, asyncio.CancelledError()])
    monkeypatch.setattr(app.asyncio, "sleep", delay)
    alerts = Mock()
    with pytest.raises(asyncio.CancelledError):
        await app._maintenance(ctx, alerts if notify else None)
    assert delay.await_args_list == [call(600)] * 3
    assert alerts.report.call_args_list == ([call("admin.storage_failure")] if notify else [])
    store.purge.assert_awaited_once_with(99 - 30 * 86400)


async def test_clear_and_notify_next_user_after_error():
    """Одному пользователю не удалось отправить уведомление → следующий получает сообщение о перезапуске"""
    bot = AsyncMock()
    store = AsyncMock()
    ctx = SimpleNamespace(i18n=I18n(), storage=store)
    await app._clear_commands(bot, ctx.i18n)
    assert bot.delete_my_commands.await_count == 6
    store.take_interrupted_jobs.return_value = [InterruptedJob(7, 1, "ru"), InterruptedJob(8, 2, "en")]
    bot.send_message.side_effect = [RuntimeError(), None]
    await app._notify_interrupted(ctx, bot)
    assert bot.send_message.await_args_list[-1] == call(2, ctx.i18n.error("en", "E-RESTART"))


@pytest.mark.parametrize(
    "duration",
    [
        case("Связь вернулась через {duration} с, порог 300 с → оповещения нет", 299),
        case("Связь вернулась ровно через {duration} с → подготовлено одно оповещение", 300),
        case("Связь вернулась через {duration} с, порог превышен → подготовлено одно оповещение", 301),
    ],
)
async def test_recovery_alert_boundary(duration):
    now = [1]
    incidents = Incidents(clock=lambda: now[0])
    alerts = OwnerAlerts(incidents, 42, AsyncMock(), I18n())
    send = AsyncMock(side_effect=[OSError(), [], [], 42])
    with pytest.raises(OSError):
        await alerts(send, None, GetUpdates())
    now[0] += duration
    await alerts(send, None, GetUpdates())
    await alerts(send, None, GetUpdates())
    assert await alerts(send, None, GetMe()) == 42
    assert incidents.pending == ({"admin.reconnected": {"seconds": duration}} if duration >= 300 else {})
