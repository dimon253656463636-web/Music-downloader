"""Управление ботом кнопками (SRS 4.7) и приём ссылок (SR-IN-01 — SR-IN-06).

Меню команд не показывается: внизу чата постоянная клавиатура. Команды (/help и т. п.) по-прежнему
принимаются, если их набрать вручную, а /start присылает сам Telegram при нажатии «Запустить».
"""

from __future__ import annotations

import contextlib
import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message, ReplyKeyboardMarkup

from .. import __version__
from ..context import AppContext
from ..errors import BotError
from ..i18n import I18n
from ..jobs import Job
from ..keyboards import button_texts, main_keyboard, track_keyboard
from ..menus import TrackMenu
from ..storage import User
from ..tg import StatusMessage
from ..urlcheck import classify, extract_urls

log = logging.getLogger(__name__)


#: Названия языков для кнопок выбора.
LANG_NAMES = {"ru": "Русский", "en": "English"}
#: Отказы, которые считаются нарушением лимитов и ведут к временной блокировке (SR-LIM-04).
VIOLATION_CODES = frozenset({"E-RATE", "E-BUSY", "E-QUEUE-FULL"})


# --- кнопки и тексты ---


def _kb(*rows: list[tuple[str, str]]) -> InlineKeyboardMarkup:
    """Собирает кнопки под сообщением из строк вида [(подпись, callback_data), ...]."""
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=text, callback_data=data) for text, data in row] for row in rows]
    )


def keyboard(ctx: AppContext, user_id: int, lang: str) -> ReplyKeyboardMarkup:
    """Возвращает панель кнопок внизу чата; у владельца в ней есть «Статистика»."""
    is_owner = bool(ctx.settings.owner_id) and user_id == ctx.settings.owner_id
    return main_keyboard(ctx.i18n, lang, is_owner=is_owner)


def cancel_keyboard(ctx: AppContext, lang: str, job_id: int) -> InlineKeyboardMarkup:
    """Возвращает кнопку «Отменить» для статуса; номер задачи хранится в callback_data."""
    return _kb([(ctx.i18n.t(lang, "status.cancel_button"), f"cancel:{job_id}")])


def terms_text(ctx: AppContext, lang: str) -> str:
    """Собирает приветствие и условия использования со ссылками, если они заданы в настройках."""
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
    """Отправляет приветствие и условия с кнопкой «Принимаю условия» (SR-IN-05)."""
    await message.answer(
        terms_text(ctx, lang),
        reply_markup=_kb([(ctx.i18n.t(lang, "start.accept_button"), "terms:accept")]),
        disable_web_page_preview=True,
    )


# --- кнопки и команды ---


async def cmd_start(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    """Начинает диалог и убирает из чата /start, который Telegram присылает по кнопке «Запустить» (SR-UI-02)."""
    with contextlib.suppress(TelegramAPIError):
        await message.delete()
    if user.terms_accepted_at is None:
        await send_terms(message, ctx, lang)
    else:
        await message.answer(
            ctx.i18n.t(lang, "start.welcome") + "\n\n" + ctx.i18n.t(lang, "start.ready"),
            reply_markup=keyboard(ctx, user.id, lang),
        )


async def cb_accept_terms(callback: CallbackQuery, ctx: AppContext, user: User, lang: str) -> None:
    """Записывает согласие с условиями и показывает панель кнопок (LEG-3)."""
    await ctx.storage.accept_terms(user.id)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(ctx.i18n.t(lang, "start.accepted"), reply_markup=keyboard(ctx, user.id, lang))


def help_text(ctx: AppContext, lang: str) -> str:
    """Собирает справку с текущими лимитами; контакт добавляется, только если он задан."""
    s = ctx.settings
    text = ctx.i18n.t(
        lang,
        "help.text",
        max_mb=s.max_file_bytes // 1_000_000,
        max_min=s.max_duration_min,
        per_min=s.rate_per_min,
        per_day=s.rate_per_day,
    )
    if s.owner_contact:
        text += "\n\n" + ctx.i18n.t(lang, "help.contact", contact=s.owner_contact)
    return text


async def cmd_help(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    """Отвечает на кнопку «Справка»."""
    await message.answer(help_text(ctx, lang), reply_markup=keyboard(ctx, user.id, lang), disable_web_page_preview=True)


async def cmd_sources(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    """Отвечает на кнопку «Источники»: перечисляет подключённые источники."""
    lines = [ctx.i18n.t(lang, "sources.header")]
    lines += [f"• {ctx.i18n.t(lang, a.title_key)}" for a in ctx.registry.adapters]
    await message.answer("\n".join(lines), reply_markup=keyboard(ctx, user.id, lang))


async def cmd_about(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    """Отвечает на кнопку «О боте»: описание и версия."""
    await message.answer(ctx.i18n.t(lang, "about.text", version=__version__), reply_markup=keyboard(ctx, user.id, lang))


async def cmd_cancel(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    """Отвечает на кнопку «Отменить задачу»: отменяет текущую задачу пользователя (SR-LIM-06)."""
    key = "cancel.requested" if await ctx.jobs.cancel_user(user.id) else "cancel.none"
    await message.answer(ctx.i18n.t(lang, key), reply_markup=keyboard(ctx, user.id, lang))


async def cb_cancel(callback: CallbackQuery, ctx: AppContext, user: User, lang: str) -> None:
    """Отвечает на кнопку «Отменить» под статусом: отменяет именно ту задачу, к которой она относится."""
    try:
        job_id = int((callback.data or "").split(":", 1)[1])
    except ValueError:
        await callback.answer()
        return
    cancelled = await ctx.jobs.cancel_job(user.id, job_id)
    await callback.answer(ctx.i18n.t(lang, "cancel.requested" if cancelled else "cancel.none"))


async def cmd_lang(message: Message, ctx: AppContext, lang: str) -> None:
    """Отвечает на кнопку «Язык»: предлагает выбрать язык."""
    buttons = [(LANG_NAMES.get(code, code), f"lang:{code}") for code in ctx.i18n.languages]
    await message.answer(ctx.i18n.t(lang, "lang.choose"), reply_markup=_kb(buttons))


async def cb_lang(callback: CallbackQuery, ctx: AppContext, user: User) -> None:
    """Сохраняет выбранный язык и присылает панель кнопок на нём."""
    code = (callback.data or "").split(":", 1)[1]
    if code not in ctx.i18n.languages:
        await callback.answer()
        return
    await ctx.storage.set_language(user.id, code)
    await callback.answer()
    if isinstance(callback.message, Message):
        # Новое сообщение, а не правка: клавиатуру с подписями на новом языке можно приложить только к нему.
        with contextlib.suppress(TelegramAPIError):
            await callback.message.delete()
        await callback.message.answer(ctx.i18n.t(code, "lang.set"), reply_markup=keyboard(ctx, user.id, code))


# --- приём ссылок ---


async def on_message(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    """Принимает ссылку, а на сообщение без ссылки отвечает подсказкой (SR-IN-01, SR-IN-03).

    Сюда попадают все сообщения, кроме кнопок и команд.
    """
    # Любое первое сообщение начинает диалог так же, как «Запустить»: приветствие и условия.
    if user.terms_accepted_at is None:
        await send_terms(message, ctx, lang)
        return

    text = message.text or message.caption or ""
    urls = extract_urls(text)
    if not urls:
        key = "misc.unknown_command" if text.startswith("/") else "errors.E-URL-NONE"
        await message.answer(ctx.i18n.t(lang, key), reply_markup=keyboard(ctx, user.id, lang))
        return

    # Обрабатывается только первая ссылка (SR-IN-02).
    note = ctx.i18n.t(lang, "status.multiple_urls") if len(urls) > 1 else None
    await _submit(message, ctx, user, lang, urls[0], ctx.i18n.t(lang, "status.accepted"), note)


async def _submit(
    message: Message, ctx: AppContext, user: User, lang: str, raw_url: str, accepted: str, note: str | None = None
) -> None:
    """Ставит ссылку в очередь и подтверждает приём текстом accepted.

    message — любое сообщение чата, в который нужно ответить; note дописывается к подтверждению.
    """
    # Проверки, после которых ссылка получает место в очереди.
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

    # Записать задачу в базу и подтвердить приём; если не вышло — освободить место в очереди.
    try:
        job.id = await ctx.storage.create_job(user.id, str(url), adapter.name)
        lines = [accepted]
        if position > 0:
            lines.append(ctx.i18n.t(lang, "status.queue_position", position=position))
        if note:
            lines.append(note)
        text = " ".join(lines)
        markup = cancel_keyboard(ctx, lang, job.id)
        ack = await message.answer(text, reply_markup=markup)
    except BaseException:
        ctx.jobs.release(job)
        if job.id:
            await ctx.storage.update_job(job.id, status="failed", error_code="E-INTERNAL", finished_at=ctx.storage.now())
        raise

    # Подтверждение показано: задачу можно выполнять.
    job.status = StatusMessage(message.bot, message.chat.id, ack.message_id, text, markup)
    ctx.jobs.activate(job)
    log.info("job %s: принята от %s (%s)", job.id, user.id, adapter.name)


async def _reject(message: Message, ctx: AppContext, user: User, lang: str, raw_url: str, exc: BotError) -> None:
    """Сообщает причину отказа, записывает его для статистики и учитывает нарушение лимитов."""
    log.info("Отказ пользователю %s: %s", user.id, exc)
    await ctx.storage.create_job(user.id, raw_url[:2048], None, status="rejected", error_code=exc.code)
    if exc.code in VIOLATION_CODES:
        await ctx.limiter.register_violation(user.id)
    s = ctx.settings
    await message.answer(
        ctx.i18n.error(lang, exc.code, max_mb=s.max_source_mb, max_min=s.max_duration_min, **exc.params),
        reply_markup=keyboard(ctx, user.id, lang),
    )


# --- выбор трека из альбома ---


def _find_menu(callback: CallbackQuery, ctx: AppContext, user: User) -> tuple[int, int, TrackMenu] | None:
    """Разбирает «действие:номер списка:число»; None — список устарел или кнопка чужая."""
    try:
        menu_id, number = (int(part) for part in (callback.data or "").split(":")[1:])
    except ValueError:
        return None
    menu = ctx.jobs.menus.get(menu_id, user.id)
    if menu is None or not isinstance(callback.message, Message):
        return None
    return menu_id, number, menu


async def cb_page(callback: CallbackQuery, ctx: AppContext, user: User, lang: str) -> None:
    """Листает список треков."""
    found = _find_menu(callback, ctx, user)
    if found is None:
        await callback.answer(ctx.i18n.t(lang, "album.outdated"), show_alert=True)
        return
    menu_id, page, menu = found
    await callback.answer()
    # Telegram отвечает ошибкой, если страница не изменилась (нажали на её номер).
    with contextlib.suppress(TelegramAPIError):
        await callback.message.edit_reply_markup(
            reply_markup=track_keyboard(ctx.i18n, lang, menu_id, menu.options, page)
        )


async def cb_pick(callback: CallbackQuery, ctx: AppContext, user: User, lang: str) -> None:
    """Ставит выбранный трек в очередь как обычную ссылку; список остаётся, чтобы выбрать ещё."""
    found = _find_menu(callback, ctx, user)
    if found is None or not 0 <= found[1] < len(found[2].options):
        await callback.answer(ctx.i18n.t(lang, "album.outdated"), show_alert=True)
        return
    # Нажать несколько треков подряд — не злоупотребление: подсказка без учёта нарушения (SR-LIM-04).
    if ctx.jobs.is_busy(user.id):
        await callback.answer(ctx.i18n.error(lang, "E-BUSY"), show_alert=True)
        return
    option = found[2].options[found[1]]
    await callback.answer()
    accepted = ctx.i18n.t(lang, "album.picked", title=option.title)
    await _submit(callback.message, ctx, user, lang, option.url, accepted)


# --- подключение обработчиков ---


def create_user_router(i18n: I18n) -> Router:
    """Создаёт роутер кнопок, команд и ссылок.

    Новый на каждый запуск: роутер aiogram можно подключить только к одному диспетчеру,
    а после аварийной остановки бот перезапускается в том же процессе.
    """
    router = Router(name="user")
    router.message.register(cmd_start, CommandStart())
    router.callback_query.register(cb_accept_terms, F.data == "terms:accept")
    # Кнопки внизу чата (подписи на любом из языков) и те же действия командами, набранными вручную.
    router.message.register(cmd_help, F.text.in_(button_texts(i18n, "help")))
    router.message.register(cmd_help, Command("help"))
    router.message.register(cmd_sources, F.text.in_(button_texts(i18n, "sources")))
    router.message.register(cmd_sources, Command("sources"))
    router.message.register(cmd_about, F.text.in_(button_texts(i18n, "about")))
    router.message.register(cmd_about, Command("about"))
    router.message.register(cmd_cancel, F.text.in_(button_texts(i18n, "cancel")))
    router.message.register(cmd_cancel, Command("cancel"))
    router.callback_query.register(cb_cancel, F.data.startswith("cancel:"))
    router.message.register(cmd_lang, F.text.in_(button_texts(i18n, "lang")))
    router.message.register(cmd_lang, Command("lang"))
    router.callback_query.register(cb_lang, F.data.startswith("lang:"))
    router.callback_query.register(cb_page, F.data.startswith("page:"))
    router.callback_query.register(cb_pick, F.data.startswith("pick:"))
    router.message.register(on_message)  # последним: ссылки и всё остальное
    return router
