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
from aiogram.types import Chat, ForceReply, InlineKeyboardMarkup, Message, ReplyKeyboardMarkup, Update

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
            ).as_(bot)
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

    def last_keyboard(self, index=-1):
        """Проверяет постоянную панель у сообщения и возвращает подписи её кнопок."""
        markup = self.sent()[index].reply_markup
        assert isinstance(markup, ReplyKeyboardMarkup), markup
        assert markup.is_persistent is True
        assert markup.one_time_keyboard is False
        return [[button.text for button in row] for row in markup.keyboard]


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


async def send(env, text, user_id=USER, lang="ru", *, reply_to=None, author=None):
    """Отправляет боту сообщение от имени пользователя; возвращает номер сообщения."""
    dp, bot, _, _ = env
    message = {
        "message_id": next(_ids),
        "date": 0,
        "chat": {"id": user_id, "type": "private"},
        "from": _user(user_id, lang),
        "text": text,
    }
    if reply_to is not None:
        message["reply_to_message"] = {
            "message_id": 8, "date": 0, "chat": message["chat"], "text": reply_to,
            "from": {"id": bot.id if author is None else author, "first_name": "Bot", "is_bot": True},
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


RU_BUTTONS = [["🕘 История", "🚩 Подать жалобу"], ["🎵 Источники", "❓ Справка"], ["🌐 Язык", "ℹ️ О боте"]]
OWNER_BUTTONS = [["🕘 История", "📊 Статистика"], ["🎵 Источники", "❓ Справка"], ["🌐 Язык", "ℹ️ О боте"]]


@pytest.mark.integration
async def test_start_message_is_removed_and_terms_shown(env):
    """Первое нажатие «Запустить» → команда скрыта, показаны приветствие и условия"""
    _, _, session, _ = env
    start_id = await send(env, "/start")
    deletes = [c for c in session.calls if isinstance(c, DeleteMessage)]
    assert [(d.chat_id, d.message_id) for d in deletes] == [(USER, start_id)]
    welcome, terms = session.sent()
    assert "Привет" in welcome.text
    assert session.last_keyboard(0) == RU_BUTTONS
    assert "Условия использования" in terms.text
    assert isinstance(terms.reply_markup, InlineKeyboardMarkup)
    assert terms.reply_markup.inline_keyboard[0][0].callback_data == "terms:accept"


@pytest.mark.integration
async def test_any_first_message_starts_dialog(env):
    """Первое сообщение без команды → бот начинает знакомство и показывает условия"""
    _, _, session, _ = env
    await send(env, "привет")
    assert session.last_keyboard(0) == RU_BUTTONS
    assert "Условия использования" in session.last_text()
    assert "Пришлите ссылку на аудиофайл" not in session.last_text()


@pytest.mark.integration
async def test_accepting_terms_shows_buttons(env):
    """Пользователь принял условия → доступно меню управления"""
    _, _, session, _ = env
    await send(env, "/start")
    await press(env, "terms:accept")
    assert "Условия приняты" in session.last_text()
    assert session.last_keyboard() == RU_BUTTONS


@pytest.mark.integration
async def test_start_for_returning_user_shows_buttons(env):
    """Повторный /start после согласия → приветствие и меню без повторного запроса согласия"""
    _, _, session, _ = env
    await accepted(env)
    await send(env, "/start")
    assert any(isinstance(c, DeleteMessage) for c in session.calls)
    assert "Привет" in session.last_text()
    assert session.last_keyboard() == RU_BUTTONS


@pytest.mark.integration
async def test_buttons_work_in_both_languages(env):
    """Подпись кнопки на другом языке → действие распознано"""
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
    assert session.last_keyboard() == RU_BUTTONS


@pytest.mark.integration
async def test_menu_during_active_download(env):
    """Неизвестная команда и справка во время загрузки → меню доступно, задание продолжается"""
    _, _, session, ctx = env
    await accepted(env)
    await send(env, "https://archive.org/download/album/song.mp3")
    job = ctx.jobs.active_job(USER)
    assert job is not None
    assert session.sent()[-1].reply_markup is None
    await send(env, "/unknown")
    assert session.last_text() == ctx.i18n.t("ru", "misc.unknown_command")
    assert session.last_keyboard() == RU_BUTTONS
    await send(env, "❓ Справка")
    assert "Как пользоваться" in session.last_text()
    assert session.last_keyboard() == RU_BUTTONS
    assert ctx.jobs.active_job(USER) is job


@pytest.mark.integration
async def test_about_button_describes_the_bot(env):
    """Нажатие «О боте» → показаны назначение и версия"""
    from musicbot import __version__

    _, _, session, _ = env
    await accepted(env)
    await send(env, "ℹ️ О боте")
    text = session.last_text()
    assert text.startswith("ℹ️ О боте")
    assert "присылает её в чат в формате MP3" in text
    assert "«🎵 Источники»" in text
    assert text.endswith(f"Версия {__version__}")
    assert not session.sent()[-1].entities
    assert "значки меню" not in text and "addemoji" not in text
    assert session.last_keyboard() == RU_BUTTONS
    await send(env, "ℹ️ About bot")  # кнопка со старой английской клавиатуры
    assert session.last_text().startswith("ℹ️ О боте")
    await press(env, "lang:en")
    await send(env, "About bot")
    assert session.last_text().endswith(f"Version {__version__}")
    assert not session.sent()[-1].entities
    assert "menu icons" not in session.last_text() and "addemoji" not in session.last_text()


@pytest.mark.integration
async def test_data_deletion_is_not_offered(env):
    """Старая команда или кнопка удаления данных → данные остаются, в меню такой кнопки нет"""
    _, _, session, ctx = env
    await accepted(env)
    await send(env, "🗑 Удалить мои данные")  # кнопка со старой клавиатуры
    assert session.last_text().startswith("Пришлите ссылку на аудиофайл")
    await send(env, "/delete_my_data")
    assert session.last_text().startswith("Неизвестная команда")
    assert (await ctx.storage.get_user(USER)).terms_accepted_at is not None  # данные на месте


@pytest.mark.integration
async def test_language_button_switches_keyboard(env):
    """Выбран английский язык → текст и кнопки переключились на английский"""
    _, _, session, _ = env
    await accepted(env)
    await send(env, "🌐 Язык")
    options = [b.callback_data for b in session.sent()[-1].reply_markup.inline_keyboard[0]]
    assert sorted(options) == ["lang:en", "lang:ru"]
    await press(env, "lang:en")
    assert session.last_text() == "Language: English."
    assert session.last_keyboard() == [["🕘 History", "🚩 Report an issue"], ["🎵 Sources", "❓ Help"], ["🌐 Language", "ℹ️ About bot"]]


@pytest.mark.integration
async def test_owner_gets_statistics_button(env):
    """Владелец открывает статистику и меняет язык → в обоих меню три ряда по две кнопки, статистика доступна"""
    _, _, session, _ = env
    await accepted(env, OWNER)
    await send(env, "❓ Справка", user_id=OWNER)
    assert session.last_keyboard() == OWNER_BUTTONS
    await send(env, "📊 Статистика", user_id=OWNER)
    assert session.last_text().startswith("📊 Статистика")
    assert session.last_keyboard() == OWNER_BUTTONS
    await send(env, "🌐 Язык", user_id=OWNER)
    await press(env, "lang:en", user_id=OWNER)
    english = [["🕘 History", "📊 Statistics"], ["🎵 Sources", "❓ Help"], ["🌐 Language", "ℹ️ About bot"]]
    assert session.last_keyboard() == english
    await send(env, "📊 Statistics", user_id=OWNER, lang="en")
    assert session.last_text().startswith("📊 Statistics")
    assert session.last_keyboard() == english


@pytest.mark.integration
async def test_statistics_button_text_from_other_user_is_ignored(env):
    """Обычный пользователь отправил «Статистика» → отчёт владельца скрыт"""
    _, _, session, _ = env
    await accepted(env)
    await send(env, "📊 Статистика")
    assert "Статистика" not in session.last_text()
    assert "Пришлите ссылку" in session.last_text()


@pytest.mark.integration
async def test_banned_user_keeps_help(env):
    """Заблокированный пользователь обращается к боту → справка доступна, список источников закрыт"""
    _, _, session, ctx = env
    await accepted(env)
    await ctx.storage.ban_user(USER, FOREVER, "test")
    await send(env, "❓ Справка")
    assert "Как пользоваться" in session.last_text()
    await send(env, "🎵 Источники")
    assert session.last_text() == "Доступ к боту ограничен"


@pytest.mark.integration
async def test_link_rejection_keeps_buttons(env):
    """Ссылка на неподдерживаемый сервис → объяснена причина отказа, меню доступно"""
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


@pytest.mark.integration
async def test_history_requires_terms_and_handles_empty_list(env):
    """Просмотр истории → до согласия показаны условия, без загрузок показано сообщение о пустой истории"""
    _, _, session, ctx = env
    await send(env, "🕘 История")
    assert "Условия использования" in session.last_text()
    await press(env, "terms:accept")
    await ctx.storage.create_job(OWNER, "https://example.org/other.mp3", "direct", status="done")
    for status in ("failed", "cancelled", "rejected", "choice", "queued"):
        await ctx.storage.create_job(USER, "https://example.org/song.mp3", "direct", status=status)
    await send(env, "🕘 История")
    assert "История пока пуста" in session.last_text()
    assert session.last_keyboard() == RU_BUTTONS
    await press(env, "lang:en")
    await send(env, "🕘 History")
    assert "Your history is empty" in session.last_text()


@pytest.mark.integration
async def test_history_pages_and_repeat_keep_original_track(env):
    """Листание и повтор из истории → используется исходная ссылка выбранной записи"""
    _, _, session, ctx = env
    await accepted(env)
    url = "https://example.org/First_Song.mp3?index=1"
    first = await ctx.storage.create_job(USER, url, "direct", status="done")
    for n in range(8):
        latest = await ctx.storage.create_job(USER, f"https://example.org/{n}.mp3", "direct", status="done")
        await ctx.storage.update_job(latest, artist="Band", title=f"Song {n}")
    await send(env, "🕘 История")
    assert "30 дней" in session.last_text()
    rows = session.sent()[-1].reply_markup.inline_keyboard
    assert len(rows) == 9 and rows[0][0].text.endswith("Band — Song 7")
    assert rows[-1][1].text == "1 / 2"
    await ctx.storage.create_job(USER, "https://example.org/new.mp3", "direct", status="done")
    await press(env, rows[-1][-1].callback_data)
    page = [c for c in session.calls if isinstance(c, EditMessageReplyMarkup)][-1].reply_markup.inline_keyboard
    assert len(page) == 2 and page[-1][1].text == "2 / 2"
    button = page[0][0]
    assert button.text.endswith("First Song") and "index" not in button.text
    assert button.callback_data == f"repeat:{first}"
    await press(env, button.callback_data)
    job = ctx.jobs.active_job(USER)
    assert str(job.url) == url and job.id != first
    assert session.sent()[-1].reply_markup is None
    await press(env, button.callback_data)
    assert alerts(session)[-1].startswith("Предыдущая задача")
    assert ctx.jobs.active_job(USER) is job
    assert (await ctx.storage.rate_window(USER, "request", 0))[0] == 1


@pytest.mark.integration
async def test_history_rejects_foreign_expired_and_invalid_buttons(env):
    """Чужая, устаревшая или повреждённая кнопка истории → повторная загрузка отклонена"""
    _, _, session, ctx = env
    await accepted(env)
    url = "https://example.org/private.mp3"
    old = await ctx.storage.create_job(USER, url, "direct", status="done")
    await ctx.storage.purge(ctx.storage.now() + 1)
    other = await ctx.storage.create_job(OWNER, url, "direct", status="done")
    failed = await ctx.storage.create_job(USER, url, "direct", status="failed")
    buttons = [
        f"repeat:{other}", f"repeat:{failed}", f"repeat:{old}", "repeat:x", f"repeat:{2**64}",
        f"history:{other}:0", "history:x:1", "history:1:-1", f"history:1:{2**63}",
    ]
    for data in buttons:
        await press(env, data)
    assert len(alerts(session)) == len(buttons)
    assert not session.sent()
    assert ctx.jobs.active_job(USER) is None


@pytest.mark.integration
async def test_history_checks_current_domain_ban_and_terms(env):
    """Повтор из истории → заново проверяются согласие и текущая блокировка домена"""
    _, _, session, ctx = env
    job_id = await ctx.storage.create_job(USER, "https://example.org/song.mp3", "direct", status="done")
    await press(env, f"repeat:{job_id}")
    assert len(alerts(session)) == 1
    await accepted(env)
    await ctx.storage.ban_domain("example.org")
    await send(env, "/history")
    await press(env, session.sent()[-1].reply_markup.inline_keyboard[0][0].callback_data)
    assert session.last_text() == ctx.i18n.error("ru", "E-URL-BLOCKED")
    assert ctx.jobs.active_job(USER) is None


@pytest.mark.integration
async def test_choosing_album_track_starts_its_download(env):
    """Выбран трек в альбоме → задание принято, список треков остаётся доступным"""
    _, _, session, ctx = env
    await accepted(env)
    menu = show_album(ctx, 3)
    await press(env, f"pick:{menu}:1")
    job = ctx.jobs.active_job(USER)
    assert str(job.url) == "https://archive.org/download/album/2.mp3"
    assert session.last_text() == "Трек «Song 2» принят."
    assert session.sent()[-1].reply_markup is None
    assert ctx.jobs.menus.get(menu, USER) is not None


@pytest.mark.integration
async def test_album_pages_can_be_turned(env):
    """Длинный альбом → страницы листаются по кругу в обе стороны"""
    _, _, session, ctx = env
    await accepted(env)
    menu = show_album(ctx, 20, artists=("A", "B"))
    await press(env, f"page:{menu}:2")
    rows = [c for c in session.calls if isinstance(c, EditMessageReplyMarkup)][-1].reply_markup.inline_keyboard
    assert [row[0].text for row in rows[:-1]] == [f"{n}. {'AB'[n % 2]} - Song {n} · 1:{n:02d}" for n in range(17, 21)]
    assert [(b.text, b.callback_data) for b in rows[-1]] == [
        ("◀️", f"page:{menu}:1"), ("3 / 3", f"page:{menu}:2"), ("▶️", f"page:{menu}:0"),
    ]


@pytest.mark.unit
def test_track_button_shows_duration_format_and_size():
    """Длинное название трека → сокращено только название, длительность, формат и размер видны"""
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


@pytest.mark.integration
async def test_outdated_or_foreign_album_list_is_refused(env):
    """Чужой или устаревший список → бот просит прислать ссылку заново, задание не создано"""
    _, _, session, ctx = env
    await accepted(env)
    menu = show_album(ctx, 3, user_id=OWNER)
    for data in (f"pick:{menu}:0", f"page:{menu}:0", "pick:1:0", "pick:x:y", "pick:1"):
        await press(env, data)
    show_album(ctx, 3)
    await press(env, f"pick:{menu}:99")
    assert alerts(session) == ["Этот список устарел. Пришлите ссылку на альбом ещё раз."] * 6
    assert ctx.jobs.active_job(USER) is None


@pytest.mark.integration
async def test_choosing_several_tracks_at_once_is_not_punished(env):
    """15 нажатий на трек подряд → одно задание и 14 подсказок без блокировки"""
    _, _, session, ctx = env
    await accepted(env)
    menu = show_album(ctx, 3)
    for _ in range(15):
        await press(env, f"pick:{menu}:0")
    assert len(alerts(session)) == 14 and alerts(session)[0].startswith("Предыдущая задача ещё выполняется")
    assert not (await ctx.storage.get_user(USER)).is_banned(ctx.storage.now())


@pytest.mark.unit
def test_only_recent_album_lists_are_kept():
    """Три альбома при лимите памяти в два списка → самый старый список удалён"""
    menus = TrackMenus(limit=2)
    for number in (1, 2, 3):
        menus.add(number, TrackMenu(USER, []))
    assert menus.get(1, USER) is None and menus.get(3, USER) is not None


@pytest.mark.integration
async def test_command_menu_is_removed(env):
    """При запуске бота → прежнее меню команд Telegram очищено"""
    _, bot, session, ctx = env
    await app._clear_commands(bot, ctx.i18n)
    removed = [(type(c.scope).__name__, c.language_code) for c in session.calls if isinstance(c, DeleteMyCommands)]
    assert ("BotCommandScopeAllPrivateChats", None) in removed
    assert ("BotCommandScopeAllPrivateChats", "ru") in removed
    assert ("BotCommandScopeDefault", None) in removed


@pytest.mark.integration
async def test_callbacks_are_answered(env):
    """Нажатие кнопки под сообщением → бот подтверждает нажатие в Telegram"""
    _, _, session, _ = env
    await accepted(env)
    await press(env, "lang:ru")
    assert any(isinstance(c, AnswerCallbackQuery) for c in session.calls)


@pytest.mark.integration
async def test_old_search_button_and_title_refresh_keyboard_without_network(env, monkeypatch):
    """Старая кнопка поиска или название трека → обновлено меню без сетевого поиска"""
    from unittest.mock import AsyncMock

    _, _, session, ctx = env
    await accepted(env)
    http = AsyncMock()
    monkeypatch.setattr(ctx.http, "get_json", http)
    for text in ("🔍 Поиск", "Search", "🔍 Search", "Поиск", "It's Going Down Now!"):
        await send(env, text)
        assert session.last_text() == ctx.i18n.t("ru", "errors.E-URL-NONE")
        assert session.last_keyboard() == RU_BUTTONS
    await send(env, "/search Sunrise")
    assert session.last_text() == ctx.i18n.t("ru", "misc.unknown_command")
    assert session.last_keyboard() == RU_BUTTONS
    http.assert_not_awaited()
    assert ctx.jobs.active_job(USER) is None
    assert (await ctx.storage.rate_window(USER, "request", 0))[0] == 0
    await send(env, "https://archive.org/download/album/song.mp3")
    assert str(ctx.jobs.active_job(USER).url) == "https://archive.org/download/album/song.mp3"


@pytest.mark.integration
async def test_expired_search_buttons_cannot_submit_jobs(env):
    """Старая кнопка результата поиска → загрузка не запускается"""
    _, _, session, ctx = env
    await accepted(env)
    for button in ("pick:-99:0", "page:-99:1"):
        await press(env, button)
        assert alerts(session)[-1] == ctx.i18n.t("ru", "album.outdated")
    assert ctx.jobs.active_job(USER) is None


@pytest.mark.integration
async def test_extended_statistics_only_for_owner(env):
    """Запрос подробной статистики → отчёт получает только владелец"""
    _, _, session, ctx = env
    await accepted(env, OWNER)
    await accepted(env)
    await ctx.storage.create_job(USER, "private", "direct", status="done")
    await ctx.storage.create_job(USER, "private", "direct", status="failed", error_code="E-FMT")
    await ctx.storage.create_job(USER, "private", "direct", status="rejected")
    await ctx.storage.create_job(USER, "private", "archive.org", status="choice")
    await send(env, "Статистика", user_id=OWNER)
    report = session.last_text()
    assert "Отправлено за 7 суток, от старых к новым\n0, 0, 0, 0, 0, 0, 1\n\n" in report
    assert "Списков альбомов 1" in report and "успех 50.0%" in report
    assert "Поисков" not in report
    assert "private" not in report and len(report) < 4096
    await send(env, "/stats")
    assert "Статистика" not in session.last_text()
    await send(env, "Статистика")
    assert "Статистика" not in session.last_text()


@pytest.mark.integration
async def test_weekly_downloads_are_plain_numbers_in_english(env, monkeypatch):
    """Статистика на английском → семь суточных значений показаны цифрами"""
    from unittest.mock import AsyncMock

    _, _, session, ctx = env
    await accepted(env, OWNER)
    await ctx.storage.set_language(OWNER, "en")
    monkeypatch.setattr(ctx.storage, "daily_downloads", AsyncMock(return_value=[1, 0, 0, 1, 1, 0, 1]))
    await send(env, "📊 Statistics", user_id=OWNER)
    assert "Downloads over 7 days, oldest first\n1, 0, 0, 1, 1, 0, 1\n\n" in session.last_text()
    assert "Searches" not in session.last_text()

@pytest.mark.integration
@pytest.mark.parametrize("lang", ["ru", "en"])
async def test_contact_links_are_not_downloaded(env, lang):
    """Жалоба со ссылкой до согласия, язык {lang} → владелец получает одно сообщение, загрузки нет"""
    _, _, session, ctx = env
    await ctx.storage.touch_user(USER, lang)
    await send(env, "/start contact", lang=lang)
    assert session.last_text() == ctx.i18n.t(lang, "contact.how")
    text = "Check https://files.example/demo.mp3"
    await send(env, "/contact " + text, lang=lang)
    assert session.last_text() == ctx.i18n.t(lang, "contact.sent")
    await send(env, "/contact " + text, lang=lang)
    assert session.last_text() == ctx.i18n.t(lang, "contact.wait")
    sent = [m for m in session.sent() if m.chat_id == OWNER]
    assert len(sent) == 1 and sent[0].text.endswith(text)
    assert (await ctx.storage.stats(0))["requests"] == 0
    assert (await ctx.storage.get_user(USER)).terms_accepted_at is None
    assert not ctx.jobs.is_busy(USER)


@pytest.mark.integration
async def test_contact_rate_window(env):
    """Блокировка и обращения через 59 и 60 секунд → связь доступна, повтор разрешён ровно через минуту"""
    _, _, session, ctx = env
    await accepted(env)
    await ctx.storage.ban_user(USER, FOREVER, "test")
    await send(env, "/start contact")
    assert session.last_text() == ctx.i18n.t("ru", "contact.how")
    for instant, expected in [(100, "sent"), (159, "wait"), (160, "sent")]:
        ctx.storage._clock = lambda: instant
        await send(env, "/contact Help")
        assert session.last_text() == ctx.i18n.t("ru", "contact." + expected)

@pytest.mark.integration
@pytest.mark.parametrize("lang,explanation", [("ru", "Локальные и внутренние"), ("en", "Local and internal")])
async def test_local_address_explained(env, lang, explanation):
    """Локальная ссылка, язык {lang} → бот объясняет запрет внутренних адресов до обращения к источнику"""
    _, _, session, ctx = env
    await accepted(env)
    await ctx.storage.set_language(USER, lang)
    await send(env, "http://127.0.0.1/a.mp3", lang=lang)
    assert explanation in session.last_text()
    assert not ctx.jobs.is_busy(USER)
    assert (await ctx.storage.stats(0))["errors"] == [("E-URL-INVALID", 1)]

@pytest.mark.integration
@pytest.mark.parametrize("lang,label", [("ru", "🚩 Подать жалобу"), ("en", "🚩 Report an issue")])
async def test_complaint_button_and_delivery(env, lang, label):
    """Кнопка жалобы, язык {lang} → ответ со ссылкой передан владельцу целиком, загрузки и повторной отправки нет"""
    _, _, session, ctx = env
    await ctx.storage.touch_user(USER, lang)
    await send(env, "/start", lang=lang)
    rows = session.last_keyboard(0)
    assert [len(row) for row in rows] == [2, 2, 2] and rows[0][1] == label
    await send(env, label, lang=lang)
    prompt = session.last_text()
    assert prompt == ctx.i18n.t(lang, "contact.prompt")
    markup = session.sent()[-1].reply_markup
    assert isinstance(markup, ForceReply) and markup.force_reply
    assert not any(m.chat_id == OWNER for m in session.sent())
    body = "Проблема с записью\nhttps://files.example/demo.mp3"
    await send(env, body, lang=lang, reply_to=prompt)
    assert session.last_text() == ctx.i18n.t(lang, "contact.sent")
    assert session.last_keyboard() == rows
    await send(env, "/contact again", lang=lang)
    assert session.last_text() == ctx.i18n.t(lang, "contact.wait")
    assert [m.text for m in session.sent() if m.chat_id == OWNER] == [
        ctx.i18n.t("ru", "contact.inbox", sender=USER, body=body)
    ]
    assert (await ctx.storage.stats(0))["requests"] == 0
    assert (await ctx.storage.get_user(USER)).terms_accepted_at is None


@pytest.mark.integration
async def test_complaint_does_not_capture_regular_messages(env):
    """Поле жалобы закрыто → справка и обычная ссылка работают, владельцу ничего не передано"""
    _, _, session, ctx = env
    await accepted(env)
    await send(env, "Report an issue")
    prompt = session.last_text()
    await send(env, "❓ Справка", reply_to=prompt)
    assert "🚩 Подать жалобу" in session.last_text()
    await send(env, "Текст", reply_to=prompt, author=USER)
    await send(env, "Текст", reply_to="Обычное сообщение бота")
    await send(env, "https://files.example/demo.mp3")
    assert ctx.jobs.active_job(USER) is not None
    assert not any(m.chat_id == OWNER for m in session.sent())


@pytest.mark.integration
async def test_banned_user_can_correct_complaint(env):
    """Пользователь заблокирован → можно исправить жалобу из 1501 символа и отправить 1500, загрузка закрыта"""
    _, _, session, ctx = env
    await accepted(env)
    await ctx.storage.ban_user(USER, FOREVER, "test")
    await send(env, "🚩 Подать жалобу")
    prompt = session.last_text()
    assert prompt == ctx.i18n.t("ru", "contact.prompt")
    await send(env, "a" * 1501, reply_to=prompt)
    assert session.sent()[-2].text == ctx.i18n.t("ru", "contact.too_long")
    assert isinstance(session.sent()[-1].reply_markup, ForceReply)
    await send(env, "b" * 1500, reply_to=session.last_text())
    assert session.last_text() == ctx.i18n.t("ru", "contact.sent")
    assert len([m for m in session.sent() if m.chat_id == OWNER]) == 1
    await send(env, "https://files.example/demo.mp3")
    assert session.last_text() == ctx.i18n.error("ru", "E-BANNED")
