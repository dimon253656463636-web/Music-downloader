"""Уведомления владельца без передачи URL, текстов запросов или содержимого исключений."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from aiogram import Bot
from aiogram.methods import GetUpdates

from .i18n import I18n
from .storage import Storage
from .tg import tg_call

log = logging.getLogger(__name__)
OUTAGE_S = 300
COOLDOWN_S = 300


@dataclass
class Incidents:
    """Переживает смену цикла asyncio при автоматическом перезапуске процесса."""

    clock: Callable[[], float] = time.monotonic
    offline_since: float | None = None
    crashed: bool = False
    pending: dict[str, dict[str, int]] = field(default_factory=dict)
    last_sent: dict[str, float] = field(default_factory=dict)

    def failure(self, *, crash: bool = False) -> None:
        if self.offline_since is None:
            self.offline_since = self.clock()
        self.crashed |= crash

    def recovered(self) -> None:
        if self.offline_since is None:
            return
        elapsed = max(0, int(self.clock() - self.offline_since))
        if self.crashed or elapsed >= OUTAGE_S:
            key = "admin.restarted" if self.crashed else "admin.reconnected"
            self.record(key, seconds=elapsed)
        self.offline_since = None
        self.crashed = False

    def record(self, key: str, **fields: int) -> None:
        previous = self.last_sent.get(key)
        if previous is None or self.clock() - previous >= COOLDOWN_S:
            self.pending.setdefault(key, fields)


class OwnerAlerts:
    """Наблюдает за реальными запросами getUpdates, даже когда aiogram повторяет их сам."""

    def __init__(self, incidents: Incidents, owner_id: int, storage: Storage, i18n: I18n) -> None:
        self.incidents = incidents
        self.owner_id = owner_id
        self.storage = storage
        self.i18n = i18n
        self._ready = asyncio.Event()

    def report(self, key: str) -> None:
        self.incidents.record(key)
        self._ready.set()

    async def __call__(self, make_request: Any, bot: Bot, method: Any) -> Any:
        if not isinstance(method, GetUpdates):
            return await make_request(bot, method)
        try:
            result = await make_request(bot, method)
        except Exception:
            self.incidents.failure()
            raise
        self.incidents.recovered()
        if self.incidents.pending:
            self._ready.set()
        return result

    async def deliver(self, bot: Bot) -> None:
        """Отправляет уведомления отдельно от обработки сообщений. Неуспешные остаются в очереди."""
        while True:
            await self._ready.wait()
            self._ready.clear()
            for key, fields in list(self.incidents.pending.items()):
                try:
                    owner = await self.storage.get_user(self.owner_id)
                except Exception:
                    # Сбой самой базы не должен лишить владельца предупреждения.
                    owner = None
                try:
                    lang = owner.language if owner and owner.language else "ru"
                    text = self.i18n.t(lang, key, **fields)
                    await tg_call(lambda: bot.send_message(self.owner_id, text))
                except Exception as exc:
                    log.warning("Ошибка уведомления %s (%s)", key, type(exc).__name__)
                    continue
                self.incidents.last_sent[key] = self.incidents.clock()
                self.incidents.pending.pop(key, None)
            if self.incidents.pending:
                await asyncio.sleep(60)
                self._ready.set()
