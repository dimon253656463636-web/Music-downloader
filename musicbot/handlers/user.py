"""Команды пользователя (SRS 4.7) и приём ссылок (SR-IN-01 — SR-IN-06)."""

from __future__ import annotations

import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..context import AppContext
from ..errors import BotError
from ..jobs import Job
from ..storage import User
from ..tg import StatusMessage
from ..urlcheck import classify, extract_urls

log = logging.getLogger(__name__)


LANG_NAMES = {"ru": "Русский", "en": "English"}
VIOLATION_CODES = frozenset({"E-RATE", "E-BUSY", "E-QUEUE-FULL"})


def _kb(*rows: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=text, callback_data=data) for text, data in row] for row in rows]
    )


def cancel_keyboard(ctx: AppContext, lang: str, job_id: int) -> InlineKeyboardMarkup:
    return _kb([(ctx.i18n.t(lang, "status.cancel_button"), f"cancel:{job_id}")])


def terms_text(ctx: AppContext, lang: str) -> str:
    parts = [ctx.i18n.t(lang, "start.welcome"), ctx.i18n.t(lang, "start.terms")]
    links = []
    if ctx.settings.terms_url:
        links.append(ctx.i18n.t(lang, "start.terms_link", url=ctx.settings.terms_url))
    if ctx.settings.privacy_url:
        links.append(ctx.i18n.t(lang, "start.privacy_link", url=ctx.settings.privacy_url))
    if links:
        parts.append("\n".join(links))
    return "\n\n".join(parts)


async def send_terms(message: Message, ctx: AppContext, lang: str) -> None:
    await message.answer(
        terms_text(ctx, lang),
        reply_markup=_kb([(ctx.i18n.t(lang, "start.accept_button"), "terms:accept")]),
        disable_web_page_preview=True,
    )


async def cmd_start(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    if user.terms_accepted_at is None:
        await send_terms(message, ctx, lang)
    else:
        await message.answer(ctx.i18n.t(lang, "start.welcome"))


async def cb_accept_terms(callback: CallbackQuery, ctx: AppContext, user: User, lang: str) -> None:
    await ctx.storage.accept_terms(user.id)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(ctx.i18n.t(lang, "start.accepted"))


async def cmd_help(message: Message, ctx: AppContext, lang: str) -> None:
    s = ctx.settings
    await message.answer(
        ctx.i18n.t(
            lang,
            "help.text",
            max_mb=s.max_file_bytes // 1_000_000,
            max_min=s.max_duration_min,
            per_min=s.rate_per_min,
            per_day=s.rate_per_day,
            contact=s.owner_contact or ctx.i18n.t(lang, "help.contact_missing"),
        ),
        disable_web_page_preview=True,
    )


async def cmd_sources(message: Message, ctx: AppContext, lang: str) -> None:
    lines = [ctx.i18n.t(lang, "sources.header")]
    lines += [f"• {ctx.i18n.t(lang, a.title_key)}" for a in ctx.registry.adapters]
    lines += ["", ctx.i18n.t(lang, "sources.footer")]
    await message.answer("\n".join(lines))


async def cmd_cancel(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    if await ctx.jobs.cancel_user(user.id):
        await message.answer(ctx.i18n.t(lang, "cancel.requested"))
    else:
        await message.answer(ctx.i18n.t(lang, "cancel.none"))


async def cb_cancel(callback: CallbackQuery, ctx: AppContext, user: User, lang: str) -> None:
    try:
        job_id = int((callback.data or "").split(":", 1)[1])
    except ValueError:
        await callback.answer()
        return
    cancelled = await ctx.jobs.cancel_job(user.id, job_id)
    await callback.answer(ctx.i18n.t(lang, "cancel.requested" if cancelled else "cancel.none"))


async def cmd_lang(message: Message, ctx: AppContext, lang: str) -> None:
    buttons = [(LANG_NAMES.get(code, code), f"lang:{code}") for code in ctx.i18n.languages]
    await message.answer(ctx.i18n.t(lang, "lang.choose"), reply_markup=_kb(buttons))


async def cb_lang(callback: CallbackQuery, ctx: AppContext, user: User) -> None:
    code = (callback.data or "").split(":", 1)[1]
    if code not in ctx.i18n.languages:
        await callback.answer()
        return
    await ctx.storage.set_language(user.id, code)
    await callback.answer(ctx.i18n.t(code, "lang.set"))
    if isinstance(callback.message, Message):
        await callback.message.edit_text(ctx.i18n.t(code, "lang.set"))


async def cmd_delete(message: Message, ctx: AppContext, lang: str) -> None:
    await message.answer(
        ctx.i18n.t(lang, "delete.confirm"),
        reply_markup=_kb([(ctx.i18n.t(lang, "delete.confirm_button"), "delete:confirm")]),
    )


async def cb_delete(callback: CallbackQuery, ctx: AppContext, user: User, lang: str) -> None:
    await ctx.jobs.cancel_user(user.id)
    await ctx.storage.delete_user_data(user.id)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_text(ctx.i18n.t(lang, "delete.done"))


async def on_message(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    text = message.text or message.caption or ""
    urls = extract_urls(text)
    if not urls:
        key = "misc.unknown_command" if text.startswith("/") else "errors.E-URL-NONE"
        await message.answer(ctx.i18n.t(lang, key))
        return
    if user.terms_accepted_at is None:
        await message.answer(ctx.i18n.t(lang, "start.need_accept"))
        await send_terms(message, ctx, lang)
        return

    raw_url = urls[0]
    try:
        await ctx.limiter.check_and_count(user.id)
        url, adapter = classify(
            raw_url,
            registry=ctx.registry,
            banned=ctx.storage.banned_domains,
            streaming=ctx.settings.streaming_blocklist,
        )
        job = Job(user_id=user.id, chat_id=message.chat.id, url=url, adapter=adapter, lang=lang)
        position = ctx.jobs.reserve(job)
    except BotError as exc:
        await _reject(message, ctx, user, lang, raw_url, exc)
        return

    try:
        job.id = await ctx.storage.create_job(user.id, str(url), adapter.name)
        lines = [ctx.i18n.t(lang, "status.accepted")]
        if position > 0:
            lines.append(ctx.i18n.t(lang, "status.queue_position", position=position))
        if len(urls) > 1:
            lines.append(ctx.i18n.t(lang, "status.multiple_urls"))
        text = " ".join(lines)
        markup = cancel_keyboard(ctx, lang, job.id)
        ack = await message.answer(text, reply_markup=markup)
    except BaseException:
        ctx.jobs.release(job)
        if job.id:
            await ctx.storage.update_job(job.id, status="failed", error_code="E-INTERNAL", finished_at=ctx.storage.now())
        raise

    job.status = StatusMessage(message.bot, message.chat.id, ack.message_id, text, markup)
    ctx.jobs.activate(job)
    log.info("job %s: принята от %s (%s)", job.id, user.id, adapter.name)


async def _reject(message: Message, ctx: AppContext, user: User, lang: str, raw_url: str, exc: BotError) -> None:
    log.info("Отказ пользователю %s: %s", user.id, exc)
    await ctx.storage.create_job(user.id, raw_url[:2048], None, status="rejected", error_code=exc.code)
    if exc.code in VIOLATION_CODES:
        await ctx.limiter.register_violation(user.id)
    s = ctx.settings
    await message.answer(
        ctx.i18n.error(lang, exc.code, max_mb=s.max_source_mb, max_min=s.max_duration_min, **exc.params)
    )


def create_user_router() -> Router:
    """Новый роутер на каждый запуск: роутер aiogram можно подключить только к одному диспетчеру,
    а после аварийной остановки бот перезапускается в том же процессе."""
    router = Router(name="user")
    router.message.register(cmd_start, CommandStart())
    router.callback_query.register(cb_accept_terms, F.data == "terms:accept")
    router.message.register(cmd_help, Command("help"))
    router.message.register(cmd_sources, Command("sources"))
    router.message.register(cmd_cancel, Command("cancel"))
    router.callback_query.register(cb_cancel, F.data.startswith("cancel:"))
    router.message.register(cmd_lang, Command("lang"))
    router.callback_query.register(cb_lang, F.data.startswith("lang:"))
    router.message.register(cmd_delete, Command("delete_my_data"))
    router.callback_query.register(cb_delete, F.data == "delete:confirm")
    router.message.register(on_message)  # последним: всё, что не команда
    return router
