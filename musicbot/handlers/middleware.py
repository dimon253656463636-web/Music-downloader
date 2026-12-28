"""Общая обработка входящих событий: только личные чаты (SR-IN-04), учёт пользователя и блокировки."""

from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from ..context import AppContext
from ..i18n import pick_language
from ..keyboards import OWNER_ROWS, USER_ROWS, button_texts

# Справка и связь с владельцем доступны и при блокировке.
ALLOWED_WHEN_BANNED = frozenset({"/help", "/contact"})


def command_of(text: str | None) -> str | None:
    """Возвращает команду из текста без аргументов и @имени бота или None, если это не команда."""
    if not text or not text.startswith("/"):
        return None
    return text.split(maxsplit=1)[0].split("@", 1)[0].lower()


def _allowed_when_banned(ctx: AppContext, text: str | None) -> bool:
    """Проверяет, доступно ли сообщение заблокированному пользователю: справка и связь с владельцем."""
    if command_of(text) == "/start" and text and text.split()[1:] == ["contact"]:
        return True
    if command_of(text) in ALLOWED_WHEN_BANNED:
        return True
    return text in button_texts(ctx.i18n, "help") or text in button_texts(ctx.i18n, "complaint")


def is_complaint_reply(message: Message, ctx: AppContext) -> bool:
    """Владелец получит только ответ на запрос этого бота, даже после смены языка."""
    prompt = message.reply_to_message
    return bool(
        prompt
        and prompt.from_user
        and prompt.from_user.id == message.bot.id
        and prompt.text in ctx.i18n.variants("contact.prompt")
        and not command_of(message.text)
        and not any(message.text in button_texts(ctx.i18n, key) for row in USER_ROWS + OWNER_ROWS[:1] for key in row)
    )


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
            if (
                isinstance(event, Message)
                and not _allowed_when_banned(ctx, event.text)
                and not is_complaint_reply(event, ctx)
            ):
                await event.answer(ctx.i18n.error(lang, "E-BANNED"))
                return None
            if isinstance(event, CallbackQuery):
                await event.answer(ctx.i18n.error(lang, "E-BANNED"), show_alert=True)
                return None
        data["user"] = user
        data["lang"] = lang
        return await handler(event, data)
