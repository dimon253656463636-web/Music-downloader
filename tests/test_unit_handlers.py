"""Обработчики вызываются напрямую. Диспетчер, база, сеть и очередь не запускаются."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from aiogram.exceptions import TelegramNetworkError
from aiogram.methods import GetMe
from aiogram.types import CallbackQuery, Message

from musicbot.config import Settings
from musicbot.errors import BotError
from musicbot.handlers import admin, middleware, user
from musicbot.i18n import I18n
from musicbot.keyboards import TRACK_LABEL_MAX, history_keyboard
from musicbot.sources.base import TrackOption
from musicbot.storage import Download, User
from tests.scenarios import case

pytestmark = pytest.mark.unit
LINK = "https://audio.example/Track.flac"


@pytest.fixture
def chat():
    msg = Mock(spec=Message)
    msg.answer = AsyncMock(return_value=SimpleNamespace(message_id=51))
    msg.delete = AsyncMock()
    msg.edit_reply_markup = AsyncMock()
    msg.chat = SimpleNamespace(id=7, type="private")
    msg.from_user = SimpleNamespace(id=7, language_code="ru", is_bot=False)
    msg.text = LINK
    msg.reply_to_message = None
    msg.bot = AsyncMock()
    cb = Mock(spec=CallbackQuery, message=msg, from_user=msg.from_user, answer=AsyncMock())
    storage = AsyncMock()
    storage.banned_domains = set()
    storage.now = Mock(return_value=4000000)
    storage.create_job.return_value = 87
    jobs = Mock(
        queued=3,
        running=1,
        block_user_job=AsyncMock(return_value=True),
        block_domain_jobs=AsyncMock(),
    )
    jobs.reserve.return_value = 2
    jobs.is_busy.return_value = False
    registry = Mock(adapters=[SimpleNamespace(title_key="sources.direct")])
    registry.match.return_value = SimpleNamespace(name="direct")
    settings = Settings(
        owner_id=42,
        owner_contact="@contact",
        terms_url="https://terms.example",
        privacy_url="https://privacy.example",
    )
    ctx = SimpleNamespace(
        storage=storage, jobs=jobs, settings=settings, registry=registry, i18n=I18n(), limiter=AsyncMock()
    )
    return msg, cb, ctx, User(7, "ru", 12, None, None)


async def test_welcome_and_terms_gate(chat):
    """До принятия условий → показаны ссылки на документы, после согласия доступна «История»"""
    msg, cb, ctx, account = chat
    new = User(7, "ru", None, None, None)
    for handler in (user.cmd_start, user.on_message, user.cmd_history):
        msg.answer.reset_mock()
        await handler(msg, ctx, new, "ru")
        assert msg.answer.await_count == 2
        text = msg.answer.await_args.args[0]
        assert "https://terms.example" in text and "https://privacy.example" in text
        ctx.jobs.activate.assert_not_called()
    await user.cb_accept_terms(cb, ctx, account, "ru")
    ctx.storage.accept_terms.assert_awaited_once_with(7)
    msg.edit_reply_markup.assert_awaited_once_with(reply_markup=None)
    await user.cmd_start(msg, ctx, account, "ru")
    assert "История" in msg.answer.await_args.args[0]


@pytest.mark.parametrize("lang", ["ru", "en"])
async def test_missing_url_has_example(chat, lang):
    """Текст без ссылки, язык {lang} → в подсказке есть пример адреса аудиофайла"""
    msg, _, ctx, account = chat
    msg.text = "Just a title"
    await user.on_message(msg, ctx, account, lang)
    assert "https://audio.example/track.mp3" in msg.answer.await_args.args[0]
    ctx.limiter.check_and_count.assert_not_awaited()
    ctx.jobs.reserve.assert_not_called()


async def test_button_bindings_and_locale(chat):
    """Кнопки справки, источников и языка → действия распознаны, неизвестный язык проигнорирован"""
    msg, cb, ctx, account = chat
    router = user.create_user_router(ctx.i18n)
    assert {h.callback for h in router.callback_query.handlers} >= {
        user.cb_accept_terms,
        user.cb_repeat,
        user.cb_pick,
        user.cb_lang,
    }
    assert router.message.handlers[-1].callback == user.on_message
    for handler, expected in [
        (user.cmd_help, "@contact"),
        (user.cmd_sources, "Прямые"),
        (user.cmd_about, "Версия"),
    ]:
        await handler(msg, ctx, account, "ru")
        assert expected in msg.answer.await_args.args[0]
    await user.cmd_lang(msg, ctx, "ru")
    assert "Choose language" in msg.answer.await_args.args[0]
    cb.data = "lang:xx"
    await user.cb_lang(cb, ctx, account)
    ctx.storage.set_language.assert_not_awaited()
    cb.data = "lang:en"
    await user.cb_lang(cb, ctx, account)
    ctx.storage.set_language.assert_awaited_once_with(7, "en")
    assert "History" in msg.answer.await_args.kwargs["reply_markup"].keyboard[0][0].text


@pytest.mark.parametrize("lang", ["ru", "en"])
def test_terms_without_published_pages(chat, lang):
    """Адреса документов пусты, язык {lang} → показан текст условий без пустых ссылок"""
    _, _, ctx, _ = chat
    ctx.settings = Settings()
    assert user.terms_text(ctx, lang) == ctx.i18n.t(lang, "start.terms")


async def test_callback_message_was_removed(chat):
    """Исходное сообщение удалено → согласие и язык сохранены без попытки изменить сообщение"""
    msg, cb, ctx, account = chat
    cb.message = None
    await user.cb_accept_terms(cb, ctx, account, "ru")
    ctx.storage.accept_terms.assert_awaited_once_with(7)
    cb.data = "lang:en"
    await user.cb_lang(cb, ctx, account)
    ctx.storage.set_language.assert_awaited_once_with(7, "en")
    assert cb.answer.await_count == 2
    msg.answer.assert_not_awaited()


async def test_failed_insert_releases_unpersisted_job(chat):
    """Не удалось записать задание в базу → место освобождено, работа не запущена"""
    msg, _, ctx, account = chat
    ctx.storage.create_job.side_effect = OSError("disk full")
    with pytest.raises(OSError, match="disk full"):
        await user.on_message(msg, ctx, account, "ru")
    ctx.storage.update_job.assert_not_awaited()
    ctx.jobs.release.assert_called_once()
    ctx.jobs.activate.assert_not_called()
    msg.answer.assert_not_awaited()


async def test_immediate_download_and_invalid_input_do_not_penalize_user(chat):
    """Локальный адрес, затем корректная ссылка → отказ без штрафа, вторая ссылка принята без ожидания"""
    msg, _, ctx, account = chat
    msg.text = "http://127.0.0.1/test.mp3"
    await user.on_message(msg, ctx, account, "ru")
    assert ctx.storage.create_job.await_args.kwargs["error_code"] == "E-URL-INVALID"
    ctx.limiter.register_violation.assert_not_awaited()
    ctx.jobs.reserve.assert_not_called()
    msg.text = LINK
    ctx.jobs.reserve.return_value = 0
    await user.on_message(msg, ctx, account, "ru")
    assert msg.answer.await_args.args[0] == ctx.i18n.t("ru", "status.accepted")
    ctx.jobs.activate.assert_called_once()


async def test_history_page_expired_between_clicks(chat):
    """Страница истории исчезла при листании → предупреждение об устаревшем списке"""
    msg, cb, ctx, account = chat
    ctx.storage.download_history.return_value = ([], 0)
    cb.data = "history:87:1"
    await user.cb_history(cb, ctx, account, "ru")
    ctx.storage.download_history.assert_awaited_once()
    cb.answer.assert_awaited_once_with(ctx.i18n.t("ru", "history.outdated"), show_alert=True)
    msg.edit_reply_markup.assert_not_awaited()


def test_history_hides_query_and_preserves_identity_on_truncation():
    """Длинное имя в истории → подпись сокращена, параметры ссылки скрыты, номер записи сохранён"""
    url = "https://files.example/" + "x" * 100 + "?private=1"
    items = [Download(95, url, None, None, 1000)]
    rows = history_keyboard(items, 1, 95, 0).inline_keyboard
    assert len(rows) == 1
    button = rows[0][0]
    assert button.text.endswith("…") and len(button.text) == TRACK_LABEL_MAX
    assert "private" not in button.text and button.callback_data == "repeat:95"


@pytest.mark.parametrize(
    "fail",
    [
        case("Две ссылки в сообщении → принята первая, указано место 2 в очереди без кнопок под статусом", "none"),
        case("Пользователь уже занят → новый запрос отклонён, нарушение учтено", "busy"),
        case("Не удалось подтвердить приём → место освобождено, в базе отмечен сбой", "ack"),
    ],
)
async def test_reservation_rolls_back_or_activates(chat, fail):
    msg, _, ctx, account = chat
    msg.text = LINK + " https://ignored.example/2.mp3"
    if fail == "ack":
        msg.answer.side_effect = OSError()
        with pytest.raises(OSError):
            await user.on_message(msg, ctx, account, "ru")
        ctx.jobs.release.assert_called_once()
        ctx.jobs.activate.assert_not_called()
        assert ctx.storage.update_job.await_args.kwargs["error_code"] == "E-INTERNAL"
    elif fail == "busy":
        ctx.jobs.reserve.side_effect = BotError("E-BUSY")
        await user.on_message(msg, ctx, account, "ru")
        ctx.limiter.register_violation.assert_awaited_once_with(7)
        assert ctx.storage.create_job.await_args.kwargs["status"] == "rejected"
    else:
        await user.on_message(msg, ctx, account, "ru")
        job = ctx.jobs.activate.call_args.args[0]
        assert str(job.url) == LINK and job.id == 87 and job.status is not None
        assert "очереди: 2" in msg.answer.await_args.args[0] and "первую" in msg.answer.await_args.args[0]
        assert msg.answer.await_args.kwargs.get("reply_markup") is None


async def test_unknown_command_does_not_affect_active_job(chat):
    """Неизвестная команда во время загрузки → бот подсказывает, где меню, и не меняет задание"""
    msg, _, ctx, account = chat
    msg.text = "/unknown"
    ctx.jobs.is_busy.return_value = True
    await user.on_message(msg, ctx, account, "ru")
    assert msg.answer.await_args.args[0] == ctx.i18n.t("ru", "misc.unknown_command")
    ctx.jobs.block_user_job.assert_not_awaited()
    ctx.jobs.reserve.assert_not_called()
    ctx.jobs.release.assert_not_called()


async def test_history_page_and_repeat_revalidate_owner(chat):
    """Повтор из истории → проверяются владелец, срок хранения и занятость пользователя"""
    msg, cb, ctx, account = chat
    ctx.storage.download_history.return_value = ([], 0)
    await user.cmd_history(msg, ctx, account, "ru")
    assert "пуста" in msg.answer.await_args.args[0]
    items = [Download(12, LINK, None, None, 999), Download(10, LINK, "Song", "Group", 777)]
    ctx.storage.download_history.return_value = (items, 10)
    await user.cmd_history(msg, ctx, account, "ru")
    kb = msg.answer.await_args.kwargs["reply_markup"].inline_keyboard
    assert "Track" in kb[0][0].text and "Group" in kb[1][0].text
    cb.data = kb[-1][-1].callback_data
    await user.cb_history(cb, ctx, account, "ru")
    ctx.storage.download_history.assert_awaited_with(7, 4000000 - 30 * 86400, 8, offset=8, max_id=12)
    msg.edit_reply_markup.assert_awaited_once()
    cb.data = kb[0][0].callback_data
    ctx.storage.download_url.return_value = LINK
    await user.cb_repeat(cb, ctx, account, "ru")
    ctx.storage.download_url.assert_awaited_once_with(7, 12, 4000000 - 30 * 86400)
    ctx.jobs.activate.assert_called_once()
    ctx.jobs.is_busy.return_value = True
    await user.cb_repeat(cb, ctx, account, "ru")
    ctx.jobs.activate.assert_called_once()
    assert cb.answer.await_args.kwargs["show_alert"]


@pytest.mark.parametrize("raw", ["bad", "-1", "18446744073709551616"])
async def test_reject_invalid_buttons(chat, raw):
    """Кнопка с недопустимым номером «{raw}» → показано предупреждение, задание не запущено"""
    _, cb, ctx, account = chat
    for handler, data in [
        (user.cb_history, f"history:{raw}:0"),
        (user.cb_repeat, f"repeat:{raw}"),
        (user.cb_page, f"page:{raw}:0"),
        (user.cb_pick, f"pick:{raw}:0"),
    ]:
        cb.data = data
        ctx.jobs.menus.get.return_value = None
        await handler(cb, ctx, account, "ru")
        assert cb.answer.await_args.kwargs["show_alert"]
    ctx.storage.download_url.assert_not_awaited()
    ctx.jobs.activate.assert_not_called()


async def test_album_selection_keeps_own_link(chat):
    """Девятый трек альбома → запущена загрузка по ссылке выбранного трека"""
    msg, cb, ctx, account = chat
    ctx.jobs.menus.get.return_value = SimpleNamespace(options=[TrackOption(LINK, "Sun")] * 9)
    cb.data = "page:9:1"
    await user.cb_page(cb, ctx, account, "ru")
    kb = msg.edit_reply_markup.await_args.kwargs["reply_markup"].inline_keyboard
    cb.data = kb[0][0].callback_data
    assert cb.data == "pick:9:8"
    ctx.jobs.is_busy.return_value = True
    await user.cb_pick(cb, ctx, account, "ru")
    ctx.jobs.activate.assert_not_called()
    ctx.jobs.is_busy.return_value = False
    await user.cb_pick(cb, ctx, account, "ru")
    assert str(ctx.jobs.activate.call_args.args[0].url) == LINK
    ctx.jobs.menus.get.assert_called_with(9, 7)


@pytest.mark.parametrize(
    "role",
    [
        case("Сообщение из группы → команда проигнорирована, профиль не создан", "group"),
        case("Сообщение другого бота → команда проигнорирована, профиль не создан", "bot"),
        case("Сообщение заблокированного пользователя → получен отказ, команда не выполнена", "banned"),
        case(
            "Кнопку нажал заблокированный пользователь → получено уведомление, действие запрещено",
            "banned_cb",
        ),
        case("Заблокированный пользователь запросил справку → справка доступна", "help"),
        case("Личное сообщение обычного пользователя → обработчик получает профиль и язык", "ok"),
        case("Служебное событие без сообщения → передано дальше без обновления профиля", "other"),
    ],
)
async def test_middleware_access(chat, role):
    msg, cb, ctx, account = chat
    msg.chat.type = "group" if role == "group" else "private"
    msg.from_user.is_bot = role == "bot"
    msg.text = "/help@MyBot" if role == "help" else "stats"
    ctx.storage.touch_user.return_value = (
        User(7, "ru", 1, 9999999, None) if role.startswith("banned") or role == "help" else account
    )
    handler = AsyncMock()
    event = {"banned_cb": cb, "other": object()}.get(role, msg)
    data = {"ctx": ctx}
    await middleware.UserContextMiddleware()(handler, event, data)
    assert handler.await_count == int(role in ("ok", "help", "other"))
    assert msg.answer.await_count == int(role == "banned")
    assert cb.answer.await_count == int(role == "banned_cb")
    if role in ("group", "bot", "other"):
        ctx.storage.touch_user.assert_not_awaited()
    if role == "ok":
        assert data["user"] is account and data["lang"] == "ru"


@pytest.fixture
def handlers(chat):
    router = admin.create_admin_router(42, chat[2].i18n)
    return {h.callback.__name__[4:]: h.callback for h in router.message.handlers}


@pytest.mark.parametrize("command", ["ban", "unban", "ban_domain", "unban_domain"])
async def test_admin_invalid_input(chat, handlers, command):
    """Команда /{command} без аргументов → показана подсказка, база не изменена"""
    msg, _, ctx, _ = chat
    await handlers[command](msg, SimpleNamespace(args=None), ctx, "ru")
    assert "/" + command in msg.answer.await_args.args[0]
    assert not ctx.storage.method_calls


@pytest.mark.parametrize(
    "command,arg",
    [
        case("/ban 13 2 → пользователь 13 заблокирован на 2 часа, его задание прервано", "ban", "13 2"),
        case("/ban 13 → бессрочная блокировка пользователя 13 и прерывание его задания", "ban", "13"),
        case("/unban 13 → вызвано снятие блокировки пользователя 13", "unban", "13"),
        case(
            "/ban_domain FILES.EXAMPLE → домен приведён к нижнему регистру, его задания прерваны",
            "ban_domain",
            "FILES.EXAMPLE",
        ),
        case("/unban_domain files.example → вызвано снятие запрета домена", "unban_domain", "files.example"),
    ],
)
async def test_admin_target_and_duration(chat, handlers, command, arg, monkeypatch):
    msg, _, ctx, _ = chat
    monkeypatch.setattr(admin, "time", SimpleNamespace(time=lambda: 100))
    await handlers[command](msg, SimpleNamespace(args=arg), ctx, "ru")
    if command == "ban":
        expiry = 7300 if " " in arg else admin.FOREVER
        ctx.storage.ban_user.assert_awaited_once_with(13, expiry, "owner")
        ctx.jobs.block_user_job.assert_awaited_once_with(13)
    elif command == "unban":
        ctx.storage.unban_user.assert_awaited_once_with(13)
    elif command == "ban_domain":
        ctx.storage.ban_domain.assert_awaited_once_with("files.example", "owner")
        ctx.jobs.block_domain_jobs.assert_awaited_once_with("files.example")
    else:
        ctx.storage.unban_domain.assert_awaited_once_with("files.example")
    msg.answer.assert_awaited_once()


async def test_admin_report_excludes_rejections_from_success(chat, handlers):
    """2 отправки, 1 ошибка и 5 отказов → доля успеха 66,7%, отказы учтены отдельно"""
    msg, _, ctx, _ = chat
    ctx.storage.daily_downloads.return_value = [1, 0, 2, 0, 3, 1, 0]

    async def summary(since):
        return {
            "requests": 9,
            "users": 2,
            "done": 2,
            "failed": 1,
            "rejected": 5,
            "interrupted": 1,
            "albums": 0,
            "bytes_sent": 5000000,
            "audio_seconds": 240,
            "wait_s": 2.5,
            "processing_s": 12,
            "errors": [("E-FMT", 1)],
            "sources": [("direct", 5)],
        }

    ctx.storage.stats.side_effect = summary
    await handlers["stats"](msg, ctx, "ru")
    text = msg.answer.await_args.args[0]
    assert text.count("66.7%") == 3 and "1, 0, 2, 0, 3, 1, 0" in text
    assert "E-FMT 1" in text and "direct 5" in text and "5.0 МБ" in text

@pytest.mark.parametrize(
    "mode,expected",
    [
        case("Обращение без текста → инструкция, контакт и предупреждение о передаче ID", "empty", "how"),
        case("Владелец не задан → обращение не отправлено", "disabled", "unavailable"),
        case("Обращение из 1501 символа → просьба сократить текст, сообщение не передано", "long", "long"),
        case("Повторное обращение менее чем через минуту → владелец не получает дубль", "busy", "wait"),
        case("Ошибка Telegram → пользователь видит причину недоставки и может повторить", "error", "failed"),
        case("Ровно 1500 символов в обращении → владелец получает весь текст", "limit", "sent"),
    ],
)
async def test_contact_owner(chat, mode, expected):
    msg, _, ctx, account = chat
    body = "" if mode == "empty" else "x" * (1501 if mode == "long" else 1500)
    msg.text = "/contact " + body
    ctx.storage.reserve_contact.return_value = mode != "busy"
    if mode == "disabled":
        ctx.settings = Settings()
    if mode == "error":
        msg.bot.send_message.side_effect = TelegramNetworkError(method=GetMe(), message="test")
    await user.cmd_contact(msg, ctx, account, "ru")
    assert msg.answer.await_args.args[0] == ctx.i18n.t("ru", "contact." + expected)
    if mode in ("error", "limit"):
        args = msg.bot.send_message.await_args.kwargs
        assert args["chat_id"] == 42 and args["text"].endswith(body)
        assert args["disable_web_page_preview"] and args["parse_mode"] is None
    else:
        msg.bot.send_message.assert_not_awaited()
    ctx.jobs.reserve.assert_not_called()


async def test_contact_deep_link(chat):
    """Ссылка из документов → показана инструкция, владельцу ничего не отправлено"""
    msg, _, ctx, account = chat
    msg.text = "/start contact"
    assert middleware._allowed_when_banned(ctx, msg.text)
    assert not middleware._allowed_when_banned(ctx, "/start")
    await user.cmd_start(msg, ctx, account, "en")
    assert msg.answer.await_args.args[0] == ctx.i18n.t("en", "contact.how")
    msg.bot.send_message.assert_not_awaited()
    assert "https://terms.example" in user.help_text(ctx, "en")
    assert "https://privacy.example" in user.help_text(ctx, "en")

async def test_complaint_requires_an_explicit_reply(chat):
    """Подача жалобы → текст передаётся только при явном ответе на запрос этого бота"""
    msg, _, ctx, account = chat
    msg.text = "Ссылка не работает"
    msg.bot.id = 42
    assert not middleware.is_complaint_reply(msg, ctx)
    msg.reply_to_message = SimpleNamespace(from_user=SimpleNamespace(id=42), text=ctx.i18n.t("ru", "contact.prompt"))
    assert middleware.is_complaint_reply(msg, ctx)
    await user.complaint_reply(msg, ctx, account, "ru")
    assert msg.bot.send_message.await_args.kwargs["text"].endswith(msg.text)
    for text in ("/stats", "🎵 Sources", "Справка"):
        msg.text = text
        assert not middleware.is_complaint_reply(msg, ctx)


async def test_complaint_missing_text_or_owner(chat):
    """Нет текста → повторный запрос жалобы, нет владельца → понятное сообщение без пересылки"""
    msg, _, ctx, account = chat
    msg.text = None
    await user.complaint_reply(msg, ctx, account, "ru")
    assert msg.answer.await_args_list[-2].args[0] == ctx.i18n.t("ru", "contact.text_only")
    assert msg.answer.await_args.args[0] == ctx.i18n.t("ru", "contact.prompt")
    ctx.settings = Settings()
    await user.ask_complaint(msg, ctx, "ru")
    assert msg.answer.await_args.args[0] == ctx.i18n.t("ru", "contact.unavailable")
    msg.bot.send_message.assert_not_awaited()
