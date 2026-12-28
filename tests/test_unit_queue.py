"""JobManager с подменёнными хранилищем, HTTP, Telegram и кодерами."""

import asyncio
import os
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import GetMe
from yarl import URL

from musicbot.config import Settings
from musicbot.errors import BotError
from musicbot.i18n import I18n
from musicbot.jobs import Job, JobManager
from musicbot.media import ProbeResult
from musicbot.sources.base import TrackChoice, TrackInfo, TrackOption
from tests.scenarios import case

pytestmark = pytest.mark.unit
LINK = "https://a.example/sound.flac"


def make_job(uid=7):
    adapter = Mock(resolve=AsyncMock(), mark_unknown_license=True)
    adapter.resolve.return_value = TrackInfo(
        url=LINK, page_url=LINK, title="Wind", artist="Band", author="Band", license="CC0"
    )
    return Job(uid, uid, URL(LINK), adapter, "ru", id=uid, status=Mock(finish=AsyncMock()))


@pytest.fixture
def queue(tmp_path):
    async def fetch(url, path, **kwargs):
        return path.write_bytes(b"1234")

    async def encode(src, dst, *args):
        dst.write_bytes(b"converted")

    http = AsyncMock()
    http.download.side_effect = fetch
    media = AsyncMock()
    media.probe.return_value = ProbeResult("flac", "flac", 12.2)
    media.to_mp3.side_effect = encode
    media.retag_mp3.side_effect = encode
    storage = AsyncMock()
    storage.banned_domains = set()
    storage.now = Mock(return_value=100)
    bot = AsyncMock()
    notify = Mock()
    settings = Settings(owner_id=7, data_dir=tmp_path)
    manager = JobManager(
        bot=bot, storage=storage, http=http, media=media, i18n=I18n(), settings=settings, report=notify
    )
    return SimpleNamespace(
        jobs=manager, bot=bot, store=storage, http=http, media=media, settings=settings, report=notify
    )


async def test_queue_limit_and_admin_blocks(queue):
    """20 заданий в очереди → лишнее задание отклонено, блокировки освобождают места в очереди"""
    q = queue.jobs
    for uid in range(20):
        job = make_job(uid)
        assert q.reserve(job) == max(0, uid + 1 - 2)
        assert q.active_job(uid) is job
        assert q.is_full() == (uid == 19)
    assert q.queued == 20 and q.running == 0
    for uid, reason in [(1, "E-BUSY"), (21, "E-QUEUE-FULL")]:
        with pytest.raises(BotError) as exc:
            q.reserve(make_job(uid))
        assert exc.value.code == reason
    assert not await q.block_user_job(21)
    assert await q.block_user_job(10)
    assert not await q.block_user_job(10)
    assert await q.block_user_job(12)
    assert await q.block_domain_jobs("example") == 18
    assert q.queued == 0 and not q.is_busy(9)
    assert queue.store.update_job.await_args.kwargs["error_code"] == "E-URL-BLOCKED"


@pytest.mark.parametrize(
    "failure,expected",
    [
        case("Обычная загрузка → MP3 отправлен с названием, исполнителем и подписью", "ok", None),
        case("Трек длиннее 34 мин на 0,01 с → конвертация не запущена ({expected})", "long", "E-DUR-LONG"),
        case("Домен заблокирован → скачивание не началось ({expected})", "blocked", "E-URL-BLOCKED"),
        case(
            "Заявленный размер исходника на 1 байт больше лимита → отказ до скачивания ({expected})",
            "declared",
            "E-SIZE-SOURCE",
        ),
        case(
            "Исходный MP3 весит 50 000 001 байт → отправка запрещена ({expected})",
            "large_mp3",
            "E-SIZE-FILE",
        ),
        case(
            "После конвертации MP3 весит 50 000 001 байт → отправка запрещена ({expected})",
            "output",
            "E-SIZE-FILE",
        ),
        case("Telegram отклонил файл → зафиксирован сбой отправки ({expected})", "send", "E-SEND-FAIL"),
        case(
            "Неожиданный сбой анализа аудио → задание завершено с ошибкой, владелец предупреждён ({expected})",
            "unexpected",
            "E-INTERNAL",
        ),
        case("Не удалось записать теги MP3 → аудио всё равно отправлено", "retag", None),
        case("Не удалось подготовить обложку → MP3 отправлен без обложки", "cover", None),
    ],
)
async def test_pipeline_outcomes(queue, failure, expected):
    q = queue.jobs
    job = make_job()
    info = job.adapter.resolve.return_value
    if failure == "long":
        queue.media.probe.return_value = ProbeResult("flac", "flac", 2040.01)
    elif failure == "blocked":
        queue.store.banned_domains.add("a.example")
    elif failure == "declared":
        info.size = queue.settings.max_source_bytes + 1
    elif failure in ("large_mp3", "retag"):
        queue.media.probe.return_value = ProbeResult("mp3", "mp3", 3000)

        async def mp3(url, path, **kwargs):
            path.write_bytes(b"original")
            return 50_000_001 if failure == "large_mp3" else 8

        queue.http.download.side_effect = mp3
        queue.media.retag_mp3.side_effect = BotError("E-CV-FAIL")
    elif failure == "output":

        async def oversize(src, dst, *args):
            with dst.open("wb") as fh:
                fh.truncate(50_000_001)

        queue.media.to_mp3.side_effect = oversize
    elif failure == "send":
        queue.bot.send_audio.side_effect = TelegramBadRequest(method=GetMe(), message="failed")
    elif failure == "unexpected":
        queue.media.probe.side_effect = RuntimeError("unexpected")
    elif failure == "cover":
        info.thumbnail_url = "https://a.example/cover.jpg"
        queue.media.make_thumbnail.side_effect = BotError("E-DL-FAIL")
    q.reserve(job)
    await q._run(job)
    outcome = queue.store.update_job.await_args.kwargs
    assert outcome["status"] == ("failed" if expected else "done") and outcome["error_code"] == expected
    assert not q.is_busy(job.user_id) and not q.job_dir(job).exists()
    if failure in ("blocked", "declared"):
        queue.http.download.assert_not_awaited()
    if failure in ("long", "retag", "large_mp3"):
        queue.media.to_mp3.assert_not_awaited()
    if failure == "unexpected":
        queue.report.assert_called_once_with("admin.job_failure")
    if expected and failure != "send":
        queue.bot.send_audio.assert_not_awaited()
    if not expected:
        delivered = queue.bot.send_audio.await_args.kwargs
        assert delivered["chat_id"] == 7 and delivered["performer"] == "Band"
        assert "CC0" in delivered["caption"] and LINK in delivered["caption"]
        assert delivered["thumbnail"] is None
        assert delivered["audio"].filename == "Band - Wind.mp3"
        rows = delivered["reply_markup"].keyboard
        assert [len(row) for row in rows] == [2, 2, 2]
        assert [button.text for button in rows[0]] == ["🕘 История", "📊 Статистика"]


async def test_album_and_db_failure(queue):
    """Ошибка базы при показе альбома → список доступен, аудио не отправлено, сбой передан владельцу"""
    job = make_job()
    job.adapter.resolve.side_effect = TrackChoice(
        "Two", [TrackOption(LINK, "first", size=1000001), TrackOption(LINK, "second")]
    )
    queue.store.update_job.side_effect = [None, OSError()]
    await queue.jobs._run(job)
    assert queue.jobs.menus.get(job.id, 7).options[1].title == "second"
    assert "формат" in job.status.finish.await_args.args[0]
    queue.bot.send_audio.assert_not_awaited()
    queue.report.assert_called_once_with("admin.storage_failure")


@pytest.mark.parametrize(
    "shutdown",
    [
        case("Владелец заблокировал пользователя → зафиксирована причина E-BANNED, временная папка удалена", False),
        case("Остановка бота во время загрузки → папка удалена, запись сохранена для уведомления", True),
    ],
)
async def test_worker_interruption_and_cleanup(queue, shutdown):
    q = queue.jobs
    entered = asyncio.Event()

    async def stall(*args, **kwargs):
        entered.set()
        await asyncio.Event().wait()

    queue.http.download.side_effect = stall
    job = make_job()
    q.start()
    try:
        q.reserve(job)
        q.activate(job)
        await asyncio.wait_for(entered.wait(), 2)
        assert q.running == 1 and q.job_dir(job).exists()
        if not shutdown:
            assert await q.block_user_job(7)
            await asyncio.wait_for(job.task, 2)
            assert queue.store.update_job.await_args.kwargs["status"] == "cancelled"
            assert queue.store.update_job.await_args.kwargs["error_code"] == "E-BANNED"
    finally:
        await q.stop()
    assert q.running == 0 and not q.job_dir(job).exists()
    if shutdown:
        job.status.finish.assert_not_awaited()
        assert queue.store.update_job.await_args.kwargs["status"] == "downloading"


def test_cleanup_protects_active_and_recent_jobs(queue):
    """Удаление временных файлов → старые каталоги очищены, активные задания сохранены"""
    q = queue.jobs
    assert q.cleanup_tmp() == 0
    active = make_job()
    q.reserve(active)
    current, old, recent = [q.job_dir(j) for j in (active, make_job(9), make_job(10))]
    for directory in (current, old, recent):
        directory.mkdir(parents=True)
    for directory in (current, old):
        os.utime(directory, (1, 1))
    assert q.cleanup_tmp() == 1
    assert not old.exists() and recent.exists() and current.exists()
    assert q.cleanup_tmp(max_age_s=None) == 1 and current.exists()
