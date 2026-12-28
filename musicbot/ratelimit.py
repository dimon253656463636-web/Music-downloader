"""Лимиты частоты и автоблокировка (SR-LIM-02, SR-LIM-04)."""

from __future__ import annotations

import logging
import math

from .config import Settings
from .errors import BotError
from .storage import Storage

log = logging.getLogger(__name__)

MINUTE = 60.0
DAY = 24 * 60 * 60.0
HOUR = 60 * 60.0


class RateLimiter:
    """Считает запросы и нарушения пользователей по журналу событий в базе."""

    def __init__(self, storage: Storage, settings: Settings) -> None:
        """Запоминает хранилище и лимиты из настроек."""
        self._storage = storage
        self._settings = settings

    async def check_and_count(self, user_id: int) -> None:
        """Проверяет лимиты за минуту и за 24 часа и учитывает запрос (SR-LIM-02).

        Вызывает E-RATE с числом секунд ожидания, если лимит превышен.
        """
        now = self._storage.now()
        for window, limit in ((MINUTE, self._settings.rate_per_min), (DAY, self._settings.rate_per_day)):
            count, oldest = await self._storage.rate_window(user_id, "request", now - window)
            if count >= limit:
                wait = max(1, math.ceil((oldest if oldest is not None else now) + window - now))
                raise BotError("E-RATE", f"{count} requests in {window:.0f}s", seconds=wait)
        await self._storage.add_rate_event(user_id, "request")

    async def register_violation(self, user_id: int) -> bool:
        """Учитывает нарушение (E-RATE, E-BUSY, E-QUEUE-FULL); True — пользователь временно заблокирован (SR-LIM-04)."""
        await self._storage.add_rate_event(user_id, "violation")
        count, _ = await self._storage.rate_window(user_id, "violation", self._storage.now() - HOUR)
        if count < self._settings.violations_per_hour:
            return False
        until = self._storage.now() + self._settings.auto_ban_minutes * 60
        await self._storage.ban_user(user_id, until, "auto: rate limit violations")
        log.warning("Пользователь %s временно заблокирован за %s нарушений за час", user_id, count)
        return True
