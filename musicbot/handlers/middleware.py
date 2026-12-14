"""Общая обработка входящих событий: только личные чаты (SR-IN-04), учёт пользователя и блокировки."""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from ..context import AppContext
from ..i18n import pick_language
from ..keyboards import button_texts

# Доступна заблокированным (командой или кнопкой): справка с контактом для обращений.
ALLOWED_WHEN_BANNED = frozenset({"/help"})


def command_of(text: str | None) -> str | None:
    """Возвращает команду из текста без аргументов и @имени бота или None, если это не команда."""
    if not text or not text.startswith("/"):
        return None
    return text.split(maxsplit=1)[0].split("@", 1)[0].lower()


def _allowed_when_banned(ctx: AppContext, text: str | None) -> bool:
    """Проверяет, доступно ли сообщение заблокированному пользователю: только справка."""
    if command_of(text) in ALLOWED_WHEN_BANNED:
        return True
    return text in button_texts(ctx.i18n, "help")


class UserContextMiddleware(BaseMiddleware):
    """Промежуточный слой: выполняется перед каждым обработчиком."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        """Отсеивает чужие чаты и заблокированных, остальным передаёт в обработчик user и lang."""
        ctx: AppContext = data["ctx"]
        if isinstance(event, Message):
            chat, user_tg = event.chat, event.from_user
        elif isinstance(event, CallbackQuery):
            chat = event.message.chat if event.message else None
            user_tg = event.from_user
        else:
            return await handler(event, data)
        if chat is None or chat.type != "private" or user_tg is None or user_tg.is_bot:
            return None

        user = await ctx.storage.touch_user(user_tg.id, pick_language(user_tg.language_code))
        lang = user.language or pick_language(user_tg.language_code)
        if user.is_banned(ctx.storage.now()):
            if isinstance(event, Message) and not _allowed_when_banned(ctx, event.text):
                await event.answer(ctx.i18n.error(lang, "E-BANNED"))
                return None
            if isinstance(event, CallbackQuery):
                await event.answer(ctx.i18n.error(lang, "E-BANNED"), show_alert=True)
                return None
        data["user"] = user
        data["lang"] = lang
        return await handler(event, data)
