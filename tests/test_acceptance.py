"""Регрессионные проверки приёмки MusicBot по итогам аудита.
Временные файлы, тестовый диспетчер и SQLite в памяти. Внешних запросов нет.
"""

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, call

import pytest
from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter
from aiogram.methods import GetMe

from musicbot import app, tg
from musicbot.config import Settings
from musicbot.errors import BotError
from musicbot.media import ProbeResult
from musicbot.ratelimit import RateLimiter
from musicbot.urlcheck import check_url_syntax
from tests import test_jobs, test_storage_limits, test_ui
from tests.conftest import make_audio, needs_ffmpeg
from tests.test_jobs import job_row, submit, wait_idle
from tests.test_ui import OWNER, USER, accepted, press, send
from tests.scenarios import case

# Три одноимённые фикстуры env создают разные стенды.
db = test_storage_limits.env
worker = test_jobs.env
ui = test_ui.env

LINK = "https://files.example/Band%20-%20Sunrise.flac"


@pytest.mark.unit
@pytest.mark.parametrize(
    "size",
    [
        case("Ссылка из {size} символов, на один меньше лимита → длина допустима", 2047),
        case("Ссылка из {size} символов, ровно лимит → длина допустима", 2048),
        case("Ссылка из {size} символов, на один больше лимита → отказ из-за длины (E-URL-INVALID)", 2049),
    ],
)
def test_url_length(size):
    """SR-VAL-01. Проверяет лимит в символах до сетевых запросов."""
    prefix = "https://files.example/"
    link = prefix + "x" * (size - len(prefix))
    if size <= 2048:
        assert str(check_url_syntax(link)) == link
    else:
        with pytest.raises(BotError) as error:
            check_url_syntax(link)
        assert error.value.code == "E-URL-INVALID"


@pytest.mark.integration
@pytest.mark.parametrize("period,limit", [(60, 5), (86400, 50)])
@pytest.mark.parametrize(
    "delta",
    [
        case("Квота {limit} за {period}, до конца паузы 1 с → отказ с ожиданием 1 с (E-RATE)", -1),
        case("Квота {limit} за {period}, повтор ровно в конце паузы → запрос принят", 0),
        case("Квота {limit} за {period}, повтор через 1 с после паузы → запрос принят", 1),
    ],
)
async def test_promised_wait(db, period, limit, delta):
    """SR-LIM-02. Ожидаем, что по истечении ровно указанной паузы запрос будет принят."""
    storage, clock = db
    limiter = RateLimiter(storage, Settings())
    origin = clock.now
    for i in range(limit):
        clock.now = origin + i * (1 if period == 60 else 600)
        await limiter.check_and_count(USER)
    clock.now = origin + period - 2
    with pytest.raises(BotError) as error:
        await limiter.check_and_count(USER)
    assert error.value.code == "E-RATE"
    pause = error.value.params["seconds"]
    assert pause == 2
    clock.now += pause + delta
    if delta < 0:
        with pytest.raises(BotError) as retry:
            await limiter.check_and_count(USER)
        assert retry.value.code == "E-RATE"
        assert retry.value.params["seconds"] == 1
    else:
        await limiter.check_and_count(USER)


@pytest.mark.integration
@pytest.mark.parametrize(
    "days_offset",
    [
        case("До истечения 30 суток осталась 1 с → запись видна и доступна для повтора", -1),
        case("Записи ровно 30 суток → запись ещё видна и доступна для повтора", 0),
        case("Записи 30 суток и 1 с → запись скрыта, повтор недоступен", 1),
    ],
    ids=["minus-second", "exact", "plus-second"],
)
async def test_history_ttl(db, days_offset):
    """SR-UI-06. Список и ссылка должны одинаково применять срок, даже до уборки базы."""
    storage, clock = db
    job_id = await storage.create_job(USER, LINK, "direct", status="done")
    clock.now += 30 * 86400 + days_offset
    since = clock.now - 30 * 86400
    items, total = await storage.download_history(USER, since, 8)
    assert len(items) == total == int(days_offset <= 0)
    assert await storage.download_url(USER, job_id, since) == (LINK if days_offset <= 0 else None)


@pytest.mark.integration
@pytest.mark.parametrize(
    "duration,size,reason",
    [
        case(
            "FLAC длится 33 мин 59 с, лимит 34 мин → конвертация разрешена, MP3 отправлен", 2039, 1024, None
        ),
        case("FLAC длится ровно 34 мин → конвертация разрешена, MP3 отправлен", 2040, 1024, None),
        case(
            "FLAC длится 34 мин 1 с → отказ до конвертации ({reason}), файл не отправлен",
            2041,
            1024,
            "E-DUR-LONG",
        ),
        case("MP3 размером 49 999 999 байт, на байт меньше лимита → файл отправлен", 60, 49_999_999, None),
        case("MP3 размером ровно 50 000 000 байт → файл отправлен", 60, 50_000_000, None),
        case(
            "MP3 размером 50 000 001 байт → отказ по размеру ({reason}), файл не отправлен",
            60,
            50_000_001,
            "E-SIZE-FILE",
        ),
    ],
)
async def test_pipeline_limits(worker, monkeypatch, duration, size, reason):
    """SR-CV-04/05. Для точной границы подменены длительность и выход кодера, проверен реальный размер файла."""
    factory, storage, bot = worker
    manager = factory()

    async def local_file(url, dest, **kwargs):
        return dest.write_bytes(b"local-test-input")

    async def encode(src, dst, *args):
        with dst.open("wb") as out:
            out.truncate(size)

    probe = ProbeResult("flac", "flac", duration)
    monkeypatch.setattr(manager._http, "download", local_file)
    monkeypatch.setattr(manager._media, "probe", AsyncMock(return_value=probe))
    convert = AsyncMock(side_effect=encode)
    monkeypatch.setattr(manager._media, "to_mp3", convert)
    job = await submit(manager, storage, bot, LINK)
    await wait_idle(manager)
    status, code, _ = await job_row(storage, job.id)
    assert status == ("failed" if reason else "done") and code == reason
    assert convert.await_count == int(reason != "E-DUR-LONG")
    assert len(bot.audio) == int(not reason)
    assert not manager.job_dir(job).exists()


@pytest.mark.integration
@pytest.mark.parametrize(
    "domain",
    [
        case("Блокировка пользователя в очереди → задание прервано, снятие запрета возвращает доступ", False),
        case("Блокировка домена в очереди → задание прервано, снятие запрета возвращает доступ", True),
    ],
    ids=["user", "domain"],
)
async def test_admin_commands_and_queue(ui, domain):
    """AC-6. Команды владельца, чужая команда, блокировка в очереди, повтор и снятие блока."""
    _, _, session, ctx = ui
    await accepted(ui, OWNER)
    await accepted(ui, USER)
    target = "files.example" if domain else str(USER)
    action = "ban_domain" if domain else "ban"
    command = f"/{action} {target}"
    await send(ui, command, user_id=USER)
    assert "files.example" not in ctx.storage.banned_domains
    assert not (await ctx.storage.get_user(USER)).is_banned(ctx.storage.now())
    await send(ui, LINK)
    job = ctx.jobs.active_job(USER)
    assert job is not None
    await send(ui, command, user_id=OWNER)
    assert ctx.jobs.active_job(USER) is None
    expected = "E-URL-BLOCKED" if domain else "E-BANNED"
    assert (await job_row(ctx.storage, job.id))[:2] == ("cancelled", expected)
    await send(ui, LINK)
    assert ctx.jobs.active_job(USER) is None
    assert session.last_text() == ctx.i18n.error("ru", expected)
    await send(ui, f"/un{action} {target}", user_id=OWNER)
    await send(ui, LINK)
    assert ctx.jobs.active_job(USER) is not None


@pytest.mark.integration
@pytest.mark.parametrize("lang", ["ru", "en"])
async def test_second_link_during_download(ui, monkeypatch, lang):
    """Вторая ссылка во время загрузки, язык {lang} → бот просит подождать, отправляет и сохраняет только первый трек

    TC-09. Пока первая загрузка выполняется, вторая ссылка не занимает место в очереди.
    """
    _, bot, session, ctx = ui
    await accepted(ui)
    await ctx.storage.set_language(USER, lang)
    started = asyncio.Event()
    resume = asyncio.Event()

    async def downloading(url, path, **kwargs):
        started.set()
        await resume.wait()
        return path.write_bytes(b"test audio")

    async def retag(src, dst, tags, cover):
        dst.write_bytes(src.read_bytes())

    monkeypatch.setattr(ctx.http, "download", downloading)
    monkeypatch.setattr(ctx.media, "probe", AsyncMock(return_value=ProbeResult("mp3", "mp3", 2)))
    monkeypatch.setattr(ctx.media, "retag_mp3", retag)
    audio = AsyncMock()
    monkeypatch.setattr(bot, "send_audio", audio)
    ctx.jobs.start()
    try:
        await send(ui, LINK, lang=lang)
        await asyncio.wait_for(started.wait(), 5)
        job = ctx.jobs.active_job(USER)
        assert job is not None and session.sent()[-1].reply_markup is None
        await send(ui, "https://files.example/second.mp3", lang=lang)
        assert session.last_text() == ctx.i18n.error(lang, "E-BUSY")
        assert ctx.jobs.active_job(USER) is job and ctx.jobs.queued == 0
        resume.set()
        await wait_idle(ctx.jobs, USER)
        audio.assert_awaited_once()
        assert (await job_row(ctx.storage, job.id))[:2] == ("done", None)
        items, total = await ctx.storage.download_history(USER, 0, 8)
        assert total == 1 and items[0].id == job.id
        assert not ctx.jobs.job_dir(job).exists()
    finally:
        resume.set()
        await ctx.jobs.stop()


@pytest.mark.integration
async def test_restart_notice_once(ui):
    """Два перезапуска после прерывания → только автор прерванного задания получает одно уведомление

    TC-11. Подменён Telegram, после перезапуска сообщение приходит только затронутому пользователю.
    """
    _, _, session, ctx = ui
    await accepted(ui)
    await ctx.storage.create_job(USER, LINK, "direct", status="downloading")
    await ctx.storage.create_job(OWNER, LINK, "direct", status="done")
    bot = AsyncMock()
    await app._notify_interrupted(ctx, bot)
    await app._notify_interrupted(ctx, bot)
    bot.send_message.assert_awaited_once_with(USER, ctx.i18n.error("ru", "E-RESTART"))
    assert not session.sent()


@pytest.mark.unit
async def test_telegram_backoff(monkeypatch):
    """Telegram просит паузу 7 с, затем пропадает сеть → ожидание 7, 1, 2 и 4 с, затем остановка повторов

    SR-SND-05. После 429 выдерживается retry_after, после 3 сетевых повторов вызовы прекращаются.
    """
    sleep = AsyncMock()
    monkeypatch.setattr(tg.asyncio, "sleep", sleep)
    limit = TelegramRetryAfter(method=GetMe(), message="wait", retry_after=7)
    offline = TelegramNetworkError(method=GetMe(), message="offline")
    task = AsyncMock(side_effect=[limit, offline, offline, offline, offline])
    with pytest.raises(TelegramNetworkError):
        await tg.tg_call(task)
    assert sleep.await_args_list == [call(7), call(1), call(2), call(4)]
    assert task.await_count == 5


@pytest.mark.integration
@needs_ffmpeg
async def test_flac_delivery_and_repeat(ui, tmp_path, monkeypatch):
    """Ссылка на FLAC и повтор из истории → два одинаковых MP3 с верными тегами, временные файлы удалены

    TC-03 + STR-F-17. Сообщение, согласие, очередь, реальный FLAC, MP3, история и повтор.
    """
    _, bot, session, ctx = ui
    src = make_audio(tmp_path / "fixture.flac", seconds=2, codec_args=("-ac", "2"))
    sent = []
    fetched = []

    async def local_file(url, path, **kwargs):
        fetched.append(str(url))
        return path.write_bytes(src.read_bytes())

    async def observe(**kwargs):
        file = Path(kwargs["audio"].path)
        probe = await ctx.media.probe(file)
        assert probe.is_mp3 and abs(probe.duration - 2) < 0.1
        assert kwargs["title"] == "Sunrise" and kwargs["performer"] == "Band"
        assert kwargs["chat_id"] == USER
        sent.append((file, file.read_bytes()))

    monkeypatch.setattr(ctx.http, "download", local_file)
    monkeypatch.setattr(bot, "send_audio", observe)
    ctx.jobs.start()
    try:
        await send(ui, LINK)
        assert not fetched and not ctx.jobs.is_busy(USER)
        await press(ui, "terms:accept")
        await send(ui, LINK + " https://other.example/ignore.mp3")
        assert ctx.i18n.t("ru", "status.multiple_urls") in session.last_text()
        await wait_idle(ctx.jobs, USER)
        assert len(sent) == 1 and not sent[0][0].exists()
        await send(ui, "/history")
        button = session.sent()[-1].reply_markup.inline_keyboard[0][0]
        assert "Sunrise" in button.text
        await press(ui, button.callback_data)
        await wait_idle(ctx.jobs, USER)
        assert fetched == [LINK, LINK]
        assert len(sent) == 2 and sent[0][1] == sent[1][1]
        assert not sent[1][0].exists()
    finally:
        await ctx.jobs.stop()
