"""Вызовы Telegram с учётом лимитов (SR-SND-04, SR-SND-05)."""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable, TypeVar

from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError, TelegramRetryAfter
from aiogram.types import InlineKeyboardMarkup

log = logging.getLogger(__name__)

T = TypeVar("T")

#: Наименьшая пауза между правками статуса (SR-SND-04).
STATUS_EDIT_INTERVAL_S = 3.0
#: Сколько раз подряд ждать по просьбе Telegram, прежде чем сдаться.
MAX_RETRY_AFTER_WAITS = 5


async def tg_call(factory: Callable[[], Awaitable[T]], network_retries: int = 3) -> T:
    """Выполняет вызов Telegram с повторами: после 429 ждёт retry_after, сбои сети повторяет (SR-SND-05)."""
    network_failures = 0
    waits = 0
    while True:
        try:
            return await factory()
        except TelegramRetryAfter as exc:
            waits += 1
            if waits > MAX_RETRY_AFTER_WAITS:
                raise
            log.warning("Telegram просит подождать %s с", exc.retry_after)
            await asyncio.sleep(exc.retry_after)
        except TelegramNetworkError as exc:
            network_failures += 1
            if network_failures > network_retries:
                raise
            log.warning("Сетевая ошибка Telegram (%s), повтор %s/%s", exc, network_failures, network_retries)
            await asyncio.sleep(2 ** (network_failures - 1))


class StatusMessage:
    """Одно редактируемое сообщение со статусом задачи; правки не чаще раза в 3 секунды (SR-SND-03, SR-SND-04)."""

    def __init__(
        self,
        bot: Any,
        chat_id: int,
        message_id: int,
        text: str,
        markup: InlineKeyboardMarkup | None = None,
        interval_s: float = STATUS_EDIT_INTERVAL_S,
    ) -> None:
        """Запоминает уже отправленное сообщение, которое дальше будет редактироваться."""
        self._bot = bot
        self._chat_id = chat_id
        self._message_id = message_id
        self._markup = markup
        self._interval_s = interval_s
        self._shown = text
        self._wanted = text
        self._final = False
        self._last_edit = asyncio.get_running_loop().time()
        self._task: asyncio.Task[None] | None = None

    def set(self, text: str) -> None:
        """Меняет статус, не задерживая задачу: правка отправляется в фоне."""
        if self._final:
            return
        self._wanted = text
        self._kick()

    async def finish(self, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
        """Показывает последний статус и ждёт, пока правка отправится.

        Кнопка отмены убирается; markup — кнопки, которые нужно показать вместо неё.
        """
        self._wanted = text
        self._markup = markup
        self._final = True
        self._kick()
        if self._task is not None:
            await asyncio.shield(self._task)

    def _kick(self) -> None:
        """Запускает отправку правок, если она ещё не идёт."""
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._flush())

    async def _flush(self) -> None:
        """Отправляет последний нужный текст, выдерживая паузу; промежуточные статусы могут быть пропущены."""
        loop = asyncio.get_running_loop()
        while True:
            final = self._final
            if self._wanted == self._shown and not final:
                return
            delay = self._last_edit + self._interval_s - loop.time()
            if delay > 0:
                await asyncio.sleep(delay)
            text, markup, final = self._wanted, self._markup, self._final
            try:
                await tg_call(
                    lambda: self._bot.edit_message_text(
                        text=text,
                        chat_id=self._chat_id,
                        message_id=self._message_id,
                        reply_markup=markup,
                    )
                )
            except TelegramBadRequest as exc:
                if "not modified" not in str(exc):
                    log.debug("Статус не обновлён: %s", exc)
            except Exception as exc:  # статус не должен ронять задачу
                log.warning("Статус не обновлён: %s", exc)
            self._shown = text
            self._last_edit = loop.time()
            if final and self._wanted == text:
                return
