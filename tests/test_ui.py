"""Интерфейс бота: кнопки, начало диалога, удаление /start.

Обновления проходят через настоящий диспетчер aiogram; вместо Telegram — сессия, которая записывает вызовы.
"""

import datetime
import itertools

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    AnswerCallbackQuery,
    DeleteMessage,
    DeleteMyCommands,
    EditMessageReplyMarkup,
    SendMessage,
)
from aiogram.types import Chat, InlineKeyboardMarkup, Message, ReplyKeyboardMarkup, Update

from musicbot import app
from musicbot.config import Settings
from musicbot.context import AppContext
from musicbot.i18n import I18n
from musicbot.jobs import JobManager
from musicbot.keyboards import TRACK_LABEL_MAX, track_keyboard
from musicbot.media import Media
from musicbot.menus import TrackMenu, TrackMenus
from musicbot.net import SafeHttp
from musicbot.ratelimit import RateLimiter
from musicbot.sources.base import TrackOption
from musicbot.sources.registry import SourceRegistry
from musicbot.storage import FOREVER, Storage

OWNER = 42
USER = 7
BOT_ID = 9014274189
_ids = itertools.count(1)


class FakeTelegram(BaseSession):
    """Записывает запросы бота к Telegram и отвечает так, как ответил бы сервер."""

    def __init__(self) -> None:
        """Создаёт пустой журнал запросов."""
        super().__init__()
        self.calls = []

    async def make_request(self, bot, method, timeout=None):
        """Записывает запрос; на отправку сообщения отвечает самим сообщением, на остальное — True."""
        self.calls.append(method)
        if isinstance(method, SendMessage):
            return Message(
                message_id=next(_ids),
                date=datetime.datetime.now(),
                chat=Chat(id=method.chat_id, type="private"),
                text=method.text,
            )
        return True

    async def stream_content(self, *args, **kwargs):  # pragma: no cover - не используется
        """Требуется базовым классом, в тестах не вызывается."""
        raise NotImplementedError
        yield b""

    async def close(self) -> None:
        """Ничего не делает: соединения нет."""

    def sent(self):
        """Возвращает все отправленные сообщения."""
        return [c for c in self.calls if isinstance(c, SendMessage)]

    def last_text(self):
        """Возвращает текст последнего сообщения."""
        return self.sent()[-1].text

    def last_keyboard(self):
        """Возвращает подписи кнопок панели у последнего сообщения."""
        markup = self.sent()[-1].reply_markup
        assert isinstance(markup, ReplyKeyboardMarkup), markup
        return [button.text for row in markup.keyboard for button in row]


@pytest.fixture
async def env(tmp_path):
    """Собирает бота целиком, но с Telegram-заглушкой и базой в памяти."""
    settings = Settings(bot_token="123456:TEST", owner_id=OWNER, data_dir=tmp_path / "data")
    storage = await Storage.open(":memory:")
    session = FakeTelegram()
    bot = Bot(settings.bot_token, session=session)
    i18n = I18n()
    http = SafeHttp(user_agent="test")
    media = Media()
    ctx = AppContext(
        settings=settings,
        storage=storage,
        i18n=i18n,
        registry=SourceRegistry.discover(settings),
        limiter=RateLimiter(storage, settings),
        jobs=JobManager(bot=bot, storage=storage, http=http, media=media, i18n=i18n, settings=settings),
        http=http,
        media=media,
    )
    dp = app.build_dispatcher(ctx)
    yield dp, bot, session, ctx
    await storage.close()


def _user(user_id, lang):
    """Возвращает описание пользователя в формате Telegram."""
    return {"id": user_id, "is_bot": False, "first_name": "User", "language_code": lang}


async def send(env, text, user_id=USER, lang="ru"):
    """Отправляет боту сообщение от имени пользователя; возвращает номер сообщения."""
    dp, bot, _, _ = env
    message = {
        "message_id": next(_ids),
        "date": 0,
        "chat": {"id": user_id, "type": "private"},
        "from": _user(user_id, lang),
        "text": text,
    }
    if text.startswith("/"):
        message["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
    update = Update.model_validate({"update_id": next(_ids), "message": message}, context={"bot": bot})
    await dp.feed_update(bot, update)
    return message["message_id"]


async def press(env, data, user_id=USER, lang="ru"):
    """Нажимает кнопку под сообщением бота."""
    dp, bot, _, _ = env
    callback = {
        "id": str(next(_ids)),
        "from": _user(user_id, lang),
        "chat_instance": "test",
        "data": data,
        "message": {
            "message_id": next(_ids),
            "date": 0,
            "chat": {"id": user_id, "type": "private"},
            "from": {"id": BOT_ID, "is_bot": True, "first_name": "Music"},
            "text": "…",
        },
    }
    update = Update.model_validate({"update_id": next(_ids), "callback_query": callback}, context={"bot": bot})
    await dp.feed_update(bot, update)


async def accepted(env, user_id=USER):
    """Создаёт пользователя, который уже принял условия."""
    _, _, _, ctx = env
    await ctx.storage.touch_user(user_id, "ru")
    await ctx.storage.accept_terms(user_id)


RU_BUTTONS = ["🎵 Источники", "❓ Справка", "⛔ Отменить задачу", "🌐 Язык", "ℹ️ О боте"]


async def test_start_message_is_removed_and_terms_shown(env):
    """Start button: /start message is removed, welcome and terms are shown."""
    _, _, session, _ = env
    start_id = await send(env, "/start")
    deletes = [c for c in session.calls if isinstance(c, DeleteMessage)]
    assert [(d.chat_id, d.message_id) for d in deletes] == [(USER, start_id)]
    terms = session.sent()[-1]
    assert "Условия использования" in terms.text
    assert isinstance(terms.reply_markup, InlineKeyboardMarkup)
    assert terms.reply_markup.inline_keyboard[0][0].callback_data == "terms:accept"


async def test_any_first_message_starts_dialog(env):
    """Any first message starts the dialog like the Start button."""
    _, _, session, _ = env
    await send(env, "привет")
    assert "Условия использования" in session.last_text()
    assert "Пришлите ссылку на аудиофайл" not in session.last_text()


async def test_accepting_terms_shows_buttons(env):
    """After accepting the terms the button panel appears."""
    _, _, session, _ = env
    await send(env, "/start")
    await press(env, "terms:accept")
    assert "Условия приняты" in session.last_text()
    assert session.last_keyboard() == RU_BUTTONS
    assert session.sent()[-1].reply_markup.is_persistent


async def test_start_for_returning_user_shows_buttons(env):
    """Returning user gets the welcome and the buttons."""
    _, _, session, _ = env
    await accepted(env)
    await send(env, "/start")
    assert any(isinstance(c, DeleteMessage) for c in session.calls)
    assert "Привет" in session.last_text()
    assert session.last_keyboard() == RU_BUTTONS


async def test_buttons_work_in_both_languages(env):
    """Buttons work, including labels from the other language."""
    _, _, session, _ = env
    await accepted(env)
    await send(env, "❓ Справка")
    assert "Как пользоваться" in session.last_text()
    assert "«🎵 Источники»" in session.last_text()  # ссылки на кнопки подставлены
    await send(env, "🎵 Sources")  # кнопка со старой английской клавиатуры
    # Jamendo в списке нет: в тестовых настройках не задан JAMENDO_CLIENT_ID, и источник выключен.
    assert session.last_text() == (
        "Поддерживаемые источники:\n• Internet Archive\n• Wikimedia Commons\n• Прямые ссылки на аудиофайлы"
    )
    await send(env, "⛔ Отменить задачу")
    assert session.last_text() == "Активных задач нет."


async def test_about_button_describes_the_bot(env):
    """About button explains what the bot does and shows its version."""
    from musicbot import __version__

    _, _, session, _ = env
    await accepted(env)
    await send(env, "ℹ️ О боте")
    text = session.last_text()
    assert text.startswith("ℹ️ О боте")
    assert "присылает её в чат в формате MP3" in text
    assert "«🎵 Источники»" in text
    assert text.endswith(f"Версия {__version__}")
    assert session.last_keyboard() == RU_BUTTONS
    await send(env, "ℹ️ About bot")  # кнопка со старой английской клавиатуры
    assert session.last_text().startswith("ℹ️ О боте")


async def test_data_deletion_is_not_offered(env):
    """There is no 'Delete my data' button or command any more."""
    _, _, session, ctx = env
    await accepted(env)
    await send(env, "🗑 Удалить мои данные")  # кнопка со старой клавиатуры
    assert session.last_text().startswith("Пришлите ссылку на аудиофайл")
    await send(env, "/delete_my_data")
    assert session.last_text().startswith("Неизвестная команда")
    assert (await ctx.storage.get_user(USER)).terms_accepted_at is not None  # данные на месте


async def test_language_button_switches_keyboard(env):
    """Language button switches texts and buttons to English."""
    _, _, session, _ = env
    await accepted(env)
    await send(env, "🌐 Язык")
    options = [b.callback_data for b in session.sent()[-1].reply_markup.inline_keyboard[0]]
    assert sorted(options) == ["lang:en", "lang:ru"]
    await press(env, "lang:en")
    assert session.last_text() == "Language: English."
    assert session.last_keyboard() == ["🎵 Sources", "❓ Help", "⛔ Cancel task", "🌐 Language", "ℹ️ About bot"]


async def test_owner_gets_statistics_button(env):
    """Owner has a working Statistics button."""
    _, _, session, _ = env
    await accepted(env, OWNER)
    await send(env, "❓ Справка", user_id=OWNER)
    assert session.last_keyboard() == RU_BUTTONS + ["📊 Статистика"]
    await send(env, "📊 Статистика", user_id=OWNER)
    assert session.last_text().startswith("📊 Статистика")


async def test_statistics_button_text_from_other_user_is_ignored(env):
    """Other users cannot open statistics."""
    _, _, session, _ = env
    await accepted(env)
    await send(env, "📊 Статистика")
    assert "Статистика" not in session.last_text()
    assert "Пришлите ссылку" in session.last_text()


async def test_banned_user_keeps_only_help(env):
    """Banned user can only open Help."""
    _, _, session, ctx = env
    await accepted(env)
    await ctx.storage.ban_user(USER, FOREVER, "test")
    await send(env, "❓ Справка")
    assert "Как пользоваться" in session.last_text()
    await send(env, "🎵 Источники")
    assert session.last_text() == "Доступ к боту ограничен"


async def test_link_rejection_keeps_buttons(env):
    """Refused link (Spotify) gets an explanation and the buttons."""
    _, _, session, _ = env
    await accepted(env)
    await send(env, "https://open.spotify.com/track/1")
    assert "защищает контент" in session.last_text()
    assert session.last_keyboard() == RU_BUTTONS


def show_album(ctx, count, user_id=USER, artists=("Band",)):
    """Запоминает показанный пользователю список из count треков и возвращает его номер."""
    options = [
        TrackOption(f"https://archive.org/download/album/{n}.mp3", f"Song {n}", artists[n % len(artists)], 60 + n)
        for n in range(1, count + 1)
    ]
    ctx.jobs.menus.add(500, TrackMenu(user_id, options))
    return 500


def alerts(session):
    """Возвращает тексты всплывающих предупреждений."""
    return [c.text for c in session.calls if isinstance(c, AnswerCallbackQuery) and c.show_alert]


async def test_choosing_album_track_starts_its_download(env):
    """Tapping a track in the album list queues that track and keeps the list."""
    _, _, session, ctx = env
    await accepted(env)
    menu = show_album(ctx, 3)
    await press(env, f"pick:{menu}:1")
    job = ctx.jobs.active_job(USER)
    assert str(job.url) == "https://archive.org/download/album/2.mp3"
    assert session.last_text() == "Трек «Song 2» принят."
    assert session.sent()[-1].reply_markup.inline_keyboard[0][0].callback_data == f"cancel:{job.id}"
    assert ctx.jobs.menus.get(menu, USER) is not None


async def test_album_pages_can_be_turned(env):
    """Long album is split into pages that can be turned in a circle."""
    _, _, session, ctx = env
    await accepted(env)
    menu = show_album(ctx, 20, artists=("A", "B"))
    await press(env, f"page:{menu}:2")
    rows = [c for c in session.calls if isinstance(c, EditMessageReplyMarkup)][-1].reply_markup.inline_keyboard
    assert [row[0].text for row in rows[:-1]] == [f"{n}. {'AB'[n % 2]} - Song {n} · 1:{n:02d}" for n in range(17, 21)]
    assert [(b.text, b.callback_data) for b in rows[-1]] == [
        ("◀️", f"page:{menu}:1"), ("3 / 3", f"page:{menu}:2"), ("▶️", f"page:{menu}:0"),
    ]


def test_track_button_shows_duration_format_and_size():
    """Track button shows duration, original format and size; only a long title is shortened."""
    def labels(lang, *options):
        """Возвращает подписи кнопок для треков."""
        return [row[0].text for row in track_keyboard(I18n(), lang, 1, list(options)).inline_keyboard]

    full = TrackOption("u", "Song", "Band", 245, "FLAC", 30_400_000)
    assert labels("ru", full) == ["1. Song · 4:05 · FLAC 30 МБ"]
    assert labels("en", full) == ["1. Song · 4:05 · FLAC 30 MB"]
    partial = [TrackOption("u", "A", format="MP3"), TrackOption("u", "B", size=400_000), TrackOption("u", "C")]
    assert labels("ru", *partial) == ["1. A · MP3", "2. B · <1 МБ", "3. C"]
    (long,) = labels("ru", TrackOption("u", "Very long title " * 10, "Band", 3725, "FLAC", 345_000_000))
    assert len(long) <= TRACK_LABEL_MAX and long.endswith("… · 62:05 · FLAC 345 МБ")


async def test_outdated_or_foreign_album_list_is_refused(env):
    """Old, foreign or damaged album button asks to send the link again."""
    _, _, session, ctx = env
    await accepted(env)
    menu = show_album(ctx, 3, user_id=OWNER)
    for data in (f"pick:{menu}:0", f"page:{menu}:0", "pick:1:0", "pick:x:y", "pick:1"):
        await press(env, data)
    show_album(ctx, 3)
    await press(env, f"pick:{menu}:99")
    assert alerts(session) == ["Этот список устарел. Пришлите ссылку на альбом ещё раз."] * 6
    assert ctx.jobs.active_job(USER) is None


async def test_choosing_several_tracks_at_once_is_not_punished(env):
    """Tapping more tracks while one is in progress gives a hint, not a ban."""
    _, _, session, ctx = env
    await accepted(env)
    menu = show_album(ctx, 3)
    for _ in range(15):
        await press(env, f"pick:{menu}:0")
    assert len(alerts(session)) == 14 and alerts(session)[0].startswith("Предыдущая задача ещё выполняется")
    assert not (await ctx.storage.get_user(USER)).is_banned(ctx.storage.now())


def test_only_recent_album_lists_are_kept():
    """Old album lists are forgotten so that memory does not grow."""
    menus = TrackMenus(limit=2)
    for number in (1, 2, 3):
        menus.add(number, TrackMenu(USER, []))
    assert menus.get(1, USER) is None and menus.get(3, USER) is not None


async def test_command_menu_is_removed(env):
    """Telegram command menu is removed."""
    _, bot, session, ctx = env
    await app._clear_commands(bot, ctx.i18n)
    removed = [(type(c.scope).__name__, c.language_code) for c in session.calls if isinstance(c, DeleteMyCommands)]
    assert ("BotCommandScopeAllPrivateChats", None) in removed
    assert ("BotCommandScopeAllPrivateChats", "ru") in removed
    assert ("BotCommandScopeDefault", None) in removed


async def test_callbacks_are_answered(env):
    """Inline button presses are confirmed to Telegram."""
    _, _, session, _ = env
    await accepted(env)
    await press(env, "lang:ru")
    assert any(isinstance(c, AnswerCallbackQuery) for c in session.calls)
