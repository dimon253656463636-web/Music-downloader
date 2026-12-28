"""Проверки уведомлений и стандартных эмодзи без отправки сообщений в Telegram."""

import asyncio
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import GetUpdates

from musicbot.alerts import Incidents, OwnerAlerts
from musicbot.i18n import I18n
from musicbot.keyboards import main_keyboard
from musicbot.storage import Storage
from tests.scenarios import case


@pytest.mark.integration
async def test_long_network_outage_alert_once_after_recovery():
    """Связи нет 301 с → после восстановления владелец получает одно уведомление с длительностью сбоя"""
    now = [0]
    incidents = Incidents(clock=lambda: now[0])
    storage = await Storage.open(":memory:")
    await storage.touch_user(42, "en")
    bot = AsyncMock()
    alerts = OwnerAlerts(incidents, 42, storage, I18n())
    worker = asyncio.create_task(alerts.deliver(bot))
    method = GetUpdates()
    request = AsyncMock(side_effect=TelegramNetworkError(method=method, message="test"))
    try:
        for now[0] in (0, 45, 301):
            with pytest.raises(TelegramNetworkError):
                await alerts(request, bot, method)
        bot.send_message.assert_not_called()
        request.side_effect = None
        request.return_value = []
        assert await alerts(request, bot, method) == []
        await alerts(request, bot, method)
        for _ in range(50):
            if not incidents.pending:
                break
            await asyncio.sleep(.01)
        bot.send_message.assert_awaited_once()
        recipient, text = bot.send_message.call_args.args
        assert recipient == 42 and "301 s" in text and "restored" in text
        assert not incidents.pending
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
        await storage.close()


@pytest.mark.unit
def test_short_disconnect_is_silent_and_crash_is_reported():
    """Обрыв связи на 299 с и аварийный перезапуск → оповещение только о перезапуске, без повторов"""
    now = [10]
    incidents = Incidents(clock=lambda: now[0])
    incidents.failure()
    now[0] += 299
    incidents.recovered()
    assert not incidents.pending
    incidents.failure(crash=True)
    now[0] += 5
    incidents.failure()
    incidents.recovered()
    assert incidents.pending == {"admin.restarted": {"seconds": 5}}
    incidents.pending.clear()
    incidents.last_sent["admin.job_failure"] = now[0]
    incidents.record("admin.job_failure")
    assert not incidents.pending
    now[0] += 300
    incidents.record("admin.job_failure")
    assert "admin.job_failure" in incidents.pending


@pytest.mark.unit
@pytest.mark.parametrize("lang", ["ru", "en"])
@pytest.mark.parametrize(
    "owner",
    [
        case("Меню пользователя, язык {lang} → 3 ряда по 2 кнопки, жалоба рядом с историей", False),
        case("Меню владельца, язык {lang} → 3 ряда по 2 кнопки, статистика рядом с историей", True),
    ],
)
def test_standard_menu_emoji(lang, owner):
    markup = main_keyboard(I18n(), lang, is_owner=owner)
    buttons = [button for row in markup.keyboard for button in row]
    expected = [["🕘", "📊" if owner else "🚩"], ["🎵", "❓"], ["🌐", "ℹ️"]]
    assert [[button.text.split()[0] for button in row] for row in markup.keyboard] == expected
    assert all(button.icon_custom_emoji_id is None for button in buttons)
    assert markup.is_persistent
    assert markup.resize_keyboard and not markup.one_time_keyboard


@pytest.mark.unit
async def test_storage_error_alert_works_even_if_database_cannot_be_read():
    """База недоступна → владелец получает одно уведомление без внутренних деталей"""
    storage = AsyncMock()
    storage.get_user.side_effect = RuntimeError("private details")
    bot = AsyncMock()
    alerts = OwnerAlerts(Incidents(), 42, storage, I18n())
    alerts.report("admin.storage_failure")
    worker = asyncio.create_task(alerts.deliver(bot))
    try:
        await asyncio.sleep(0)
        bot.send_message.assert_awaited_once_with(42, I18n().t("ru", "admin.storage_failure"))
    finally:
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
