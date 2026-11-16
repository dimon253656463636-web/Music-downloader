"""Общая обработка входящих событий: только личные чаты (SR-IN-04), учёт пользователя и блокировки."""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from ..context import AppContext
from ..i18n import pick_language

# Доступны заблокированным: справка с контактом для обращений и удаление своих данных.
ALLOWED_WHEN_BANNED = frozenset({"/help", "/delete_my_data"})
ALLOWED_CALLBACKS_WHEN_BANNED = ("delete:",)


def command_of(text: str | None) -> str | None:
    if not text or not text.startswith("/"):
        return None
    return text.split(maxsplit=1)[0].split("@", 1)[0].lower()


class UserContextMiddleware(BaseMiddleware):
    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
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
            if isinstance(event, Message) and command_of(event.text) not in ALLOWED_WHEN_BANNED:
                await event.answer(ctx.i18n.error(lang, "E-BANNED"))
                return None
            if isinstance(event, CallbackQuery) and not (event.data or "").startswith(ALLOWED_CALLBACKS_WHEN_BANNED):
                await event.answer(ctx.i18n.error(lang, "E-BANNED"), show_alert=True)
                return None
        data["user"] = user
        data["lang"] = lang
        return await handler(event, data)
