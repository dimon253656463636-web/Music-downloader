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
from aiogram.types import CallbackQuery, ForceReply, InlineKeyboardButton, InlineKeyboardMarkup, Message, ReplyKeyboardMarkup

from .. import __version__
from ..context import AppContext
from ..errors import BotError
from ..i18n import I18n
from ..jobs import Job
from ..keyboards import TRACKS_PER_PAGE, button_texts, history_keyboard, main_keyboard, track_keyboard
from ..menus import TrackMenu
from ..storage import User
from ..tg import StatusMessage
from ..urlcheck import classify, extract_urls
from .middleware import is_complaint_reply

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


def _document_links(ctx: AppContext, lang: str) -> str:
    """Адреса опубликованных документов доступны и после подтверждения условий."""
    links = []
    for key, url in (("start.terms_link", ctx.settings.terms_url), ("start.privacy_link", ctx.settings.privacy_url)):
        if url:
            links.append(ctx.i18n.t(lang, key, url=url))
    return "\n".join(links)


def terms_text(ctx: AppContext, lang: str) -> str:
    """Краткие условия, документы и способ задать вопрос до первого запроса."""
    text = ctx.i18n.t(lang, "start.terms")
    if links := _document_links(ctx, lang):
        text += "\n\n" + links
    if ctx.settings.owner_contact:
        text += "\n\n" + ctx.i18n.t(lang, "help.contact", contact=ctx.settings.owner_contact)
    return text


async def send_terms(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    """Показывает меню с приветствием и отдельно условия с кнопкой согласия (SR-IN-05)."""
    # К одному сообщению Telegram позволяет прикрепить только один тип клавиатуры.
    await message.answer(ctx.i18n.t(lang, "start.welcome"), reply_markup=keyboard(ctx, user.id, lang))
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
    if (message.text or "").split()[1:] == ["contact"]:
        await message.answer(ctx.i18n.t(lang, "contact.how"))
    elif user.terms_accepted_at is None:
        await send_terms(message, ctx, user, lang)
    else:
        text = ctx.i18n.t(lang, "start.welcome") + "\n\n" + ctx.i18n.t(lang, "start.ready")
        if links := _document_links(ctx, lang):
            text += "\n\n" + links
        await message.answer(
            text,
            reply_markup=keyboard(ctx, user.id, lang),
        )


async def cb_accept_terms(callback: CallbackQuery, ctx: AppContext, user: User, lang: str) -> None:
    """Записывает согласие с условиями и показывает панель кнопок (LEG-3)."""
    await ctx.storage.accept_terms(user.id)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(ctx.i18n.t(lang, "start.accepted"), reply_markup=keyboard(ctx, user.id, lang))


def help_text(ctx: AppContext, lang: str, *, is_owner: bool = False) -> str:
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
    if not is_owner and s.owner_id:
        text += "\n\n" + ctx.i18n.t(lang, "help.complaint")
    if links := _document_links(ctx, lang):
        text += "\n\n" + links
    if s.owner_contact:
        text += "\n\n" + ctx.i18n.t(lang, "help.contact", contact=s.owner_contact)
    return text


async def cmd_help(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    """Отвечает на кнопку «Справка»."""
    await message.answer(
        help_text(ctx, lang, is_owner=user.id == ctx.settings.owner_id),
        reply_markup=keyboard(ctx, user.id, lang),
        disable_web_page_preview=True,
    )


async def ask_complaint(message: Message, ctx: AppContext, lang: str) -> None:
    """Открывает обычный ответ Telegram без перехвата следующих сообщений чата."""
    if not ctx.settings.owner_id:
        await message.answer(ctx.i18n.t(lang, "contact.unavailable"))
        return
    await message.answer(
        ctx.i18n.t(lang, "contact.prompt"),
        reply_markup=ForceReply(input_field_placeholder=ctx.i18n.t(lang, "contact.placeholder")),
    )


async def complaint_reply(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    """Текст жалобы передаётся целиком, включая первую строку и ссылки."""
    body = (message.text or "").strip()
    if not body or len(body) > 1500:
        key = "contact.too_long" if body else "contact.text_only"
        await message.answer(ctx.i18n.t(lang, key))
        await ask_complaint(message, ctx, lang)
        return
    await _deliver_contact(message, ctx, user, lang, body)


async def cmd_contact(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    """Поддерживает отправку обращения вручную через /contact."""
    parts = (message.text or "").split(maxsplit=1)
    await _deliver_contact(message, ctx, user, lang, parts[1].strip() if len(parts) == 2 else "")


async def _deliver_contact(message: Message, ctx: AppContext, user: User, lang: str, body: str) -> None:
    """У кнопки и команды общий лимит и один получатель. Ссылки не попадают в очередь."""
    owner = ctx.settings.owner_id
    if not owner:
        result = "unavailable"
    elif not body:
        result = "how"
    elif len(body) > 1500:
        result = "long"
    elif not await ctx.storage.reserve_contact(user.id):
        result = "wait"
    else:
        try:
            await message.bot.send_message(
                chat_id=owner,
                text=ctx.i18n.t("ru", "contact.inbox", sender=user.id, body=body),
                parse_mode=None,
                disable_web_page_preview=True,
            )
        except TelegramAPIError:
            log.warning("Не удалось доставить обращение владельцу")
            result = "failed"
        else:
            result = "sent"
    await message.answer(ctx.i18n.t(lang, "contact." + result), reply_markup=keyboard(ctx, user.id, lang))


async def cmd_sources(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    """Отвечает на кнопку «Источники»: перечисляет подключённые источники."""
    lines = [ctx.i18n.t(lang, "sources.header")]
    lines += [f"• {ctx.i18n.t(lang, a.title_key)}" for a in ctx.registry.adapters]
    await message.answer("\n".join(lines), reply_markup=keyboard(ctx, user.id, lang))


async def cmd_about(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    """Показывает описание и версию бота."""
    t = ctx.i18n.t
    text = t(lang, "about.text") + "\n\n" + t(lang, "about.version", version=__version__)
    await message.answer(text, reply_markup=keyboard(ctx, user.id, lang))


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
        await send_terms(message, ctx, user, lang)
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
        ack = await message.answer(text)
    except BaseException:
        ctx.jobs.release(job)
        if job.id:
            await ctx.storage.update_job(job.id, status="failed", error_code="E-INTERNAL", finished_at=ctx.storage.now())
        raise

    # Подтверждение показано: задачу можно выполнять.
    job.status = StatusMessage(message.bot, message.chat.id, ack.message_id, text)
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


# --- история загрузок ---


def _history_since(ctx: AppContext) -> float:
    """Скрывает истёкшие записи, даже если фоновая очистка ещё не запускалась."""
    return ctx.storage.now() - ctx.settings.log_retention_days * 86400


async def cmd_history(message: Message, ctx: AppContext, user: User, lang: str) -> None:
    """Показывает только успешно отправленные этому пользователю треки."""
    if user.terms_accepted_at is None:
        await send_terms(message, ctx, user, lang)
        return
    items, total = await ctx.storage.download_history(user.id, _history_since(ctx), TRACKS_PER_PAGE)
    if not items:
        await message.answer(ctx.i18n.t(lang, "history.empty"), reply_markup=keyboard(ctx, user.id, lang))
        return
    await message.answer(
        ctx.i18n.t(lang, "history.header", days=ctx.settings.log_retention_days),
        reply_markup=history_keyboard(items, total, items[0].id, 0),
    )


async def cb_history(callback: CallbackQuery, ctx: AppContext, user: User, lang: str) -> None:
    """Листает историю без смещения страниц при появлении новых загрузок."""
    try:
        max_id, page = map(int, (callback.data or "").split(":")[1:])
    except ValueError:
        max_id, page = 0, 0
    if (
        user.terms_accepted_at is None or not isinstance(callback.message, Message)
        or not 0 < max_id < 2**63 or not 0 <= page * TRACKS_PER_PAGE < 2**63
    ):
        await callback.answer(ctx.i18n.t(lang, "history.outdated"), show_alert=True)
        return
    items, total = await ctx.storage.download_history(
        user.id, _history_since(ctx), TRACKS_PER_PAGE, offset=page * TRACKS_PER_PAGE, max_id=max_id
    )
    if not items:
        await callback.answer(ctx.i18n.t(lang, "history.outdated"), show_alert=True)
        return
    await callback.answer()
    with contextlib.suppress(TelegramAPIError):
        await callback.message.edit_reply_markup(reply_markup=history_keyboard(items, total, max_id, page))


async def cb_repeat(callback: CallbackQuery, ctx: AppContext, user: User, lang: str) -> None:
    """Повторно ставит исходную ссылку в очередь с обычными проверками и лимитами."""
    try:
        job_id = int((callback.data or "").partition(":")[2])
    except ValueError:
        job_id = 0
    url = None
    if user.terms_accepted_at is not None and 0 < job_id < 2**63:
        url = await ctx.storage.download_url(user.id, job_id, _history_since(ctx))
    if not url or not isinstance(callback.message, Message):
        await callback.answer(ctx.i18n.t(lang, "history.outdated"), show_alert=True)
        return
    if ctx.jobs.is_busy(user.id):
        await callback.answer(ctx.i18n.error(lang, "E-BUSY"), show_alert=True)
        return
    await callback.answer()
    await _submit(callback.message, ctx, user, lang, url, ctx.i18n.t(lang, "history.accepted"))


# --- выбор трека из альбома ---


def _find_menu(callback: CallbackQuery, ctx: AppContext, user: User) -> tuple[int, int, TrackMenu] | None:
    """Разбирает «действие:номер списка:число»; None — список устарел или кнопка чужая."""
    try:
        menu_id, number = (int(part) for part in (callback.data or "").split(":")[1:])
    except ValueError:
        return None
    menu = ctx.jobs.menus.get(menu_id, user.id)
    if menu is None or user.terms_accepted_at is None or not isinstance(callback.message, Message):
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
    await callback.answer()
    option = found[2].options[found[1]]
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
    router.message.register(cmd_contact, Command("contact", ignore_case=True))
    router.message.register(ask_complaint, F.text.in_(button_texts(i18n, "complaint")))
    router.message.register(complaint_reply, is_complaint_reply)
    router.callback_query.register(cb_accept_terms, F.data == "terms:accept")
    # Кнопки внизу чата (подписи на любом из языков) и те же действия командами, набранными вручную.
    router.message.register(cmd_help, F.text.in_(button_texts(i18n, "help")))
    router.message.register(cmd_help, Command("help"))
    router.message.register(cmd_sources, F.text.in_(button_texts(i18n, "sources")))
    router.message.register(cmd_sources, Command("sources"))
    router.message.register(cmd_about, F.text.in_(button_texts(i18n, "about")))
    router.message.register(cmd_about, Command("about"))
    router.message.register(cmd_history, F.text.in_(button_texts(i18n, "history")))
    router.message.register(cmd_history, Command("history"))
    router.callback_query.register(cb_history, F.data.startswith("history:"))
    router.callback_query.register(cb_repeat, F.data.startswith("repeat:"))
    router.message.register(cmd_lang, F.text.in_(button_texts(i18n, "lang")))
    router.message.register(cmd_lang, Command("lang"))
    router.callback_query.register(cb_lang, F.data.startswith("lang:"))
    router.callback_query.register(cb_page, F.data.startswith("page:"))
    router.callback_query.register(cb_pick, F.data.startswith("pick:"))
    router.message.register(on_message)  # последним: ссылки и всё остальное
    return router
