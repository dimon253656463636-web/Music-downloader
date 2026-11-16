"""Конвейер задачи целиком: локальный «источник» → FFmpeg → «Telegram» (TC-03, TC-04, TC-09, TC-10, TC-12)."""

import asyncio
from dataclasses import replace
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from yarl import URL

from musicbot.config import Settings
from musicbot.errors import BotError
from musicbot.i18n import I18n
from musicbot.jobs import Job, JobManager
from musicbot.media import Media
from musicbot.net import GuardedResolver, SafeHttp
from musicbot.sources.direct import DirectLinkAdapter
from musicbot.storage import Storage
from musicbot.tg import StatusMessage

from .conftest import FakeResolver, allow_loopback, make_audio, needs_ffmpeg

pytestmark = needs_ffmpeg


class FakeBot:
    def __init__(self):
        self.edits = []
        self.audio = []

    async def edit_message_text(self, text, chat_id, message_id, reply_markup=None):
        self.edits.append(text)

    async def send_audio(self, **kwargs):
        path = Path(kwargs["audio"].path)
        self.audio.append({**kwargs, "filename": kwargs["audio"].filename, "size": path.stat().st_size})


@pytest.fixture
async def source(tmp_path_factory):
    files = tmp_path_factory.mktemp("files")
    wav = make_audio(files / "song.wav", seconds=3)

    async def song(request):
        return web.FileResponse(wav, headers={"Content-Type": "audio/wav"})

    async def slow(request):
        resp = web.StreamResponse(headers={"Content-Type": "audio/wav"})
        await resp.prepare(request)
        for _ in range(100):
            await resp.write(b"\0" * 1000)
            await asyncio.sleep(0.1)
        return resp

    app = web.Application()
    app.add_routes([web.get("/slow.wav", slow), web.get("/{name}.wav", song)])
    srv = TestServer(app, host="127.0.0.1")
    await srv.start_server()
    yield f"http://public.test:{srv.port}"
    await srv.close()


@pytest.fixture
async def env(tmp_path):
    settings = Settings(bot_token="x", data_dir=tmp_path / "data", workers=1)
    storage = await Storage.open(":memory:")
    http = SafeHttp(
        user_agent="test",
        allowed_ports=None,
        backoff_s=0,
        resolver=GuardedResolver(FakeResolver({"public.test": "127.0.0.1"}), ip_check=allow_loopback),
    )
    await http.start()
    bot = FakeBot()

    def make_manager(**overrides):
        s = replace(settings, **overrides)
        manager = JobManager(bot=bot, storage=storage, http=http, media=Media(timeout_s=60), i18n=I18n(), settings=s)
        manager.start()
        return manager

    managers = []

    def factory(**overrides):
        managers.append(make_manager(**overrides))
        return managers[-1]

    yield factory, storage, bot
    for manager in managers:
        await manager.stop()
    await http.close()
    await storage.close()


async def submit(manager, storage, bot, url, user_id=1):
    job = Job(user_id=user_id, chat_id=user_id, url=URL(url), adapter=DirectLinkAdapter(), lang="ru")
    manager.reserve(job)
    job.id = await storage.create_job(user_id, url, "direct")
    job.status = StatusMessage(bot, user_id, 1, "Ссылка принята.", interval_s=0)
    manager.activate(job)
    return job


async def wait_idle(manager, user_id=1, timeout=30):
    async def loop():
        while manager.is_busy(user_id):
            await asyncio.sleep(0.05)

    await asyncio.wait_for(loop(), timeout)


async def job_row(storage, job_id):
    async with storage._db.execute("SELECT status, error_code, size_bytes FROM jobs WHERE id = ?", (job_id,)) as cur:
        return tuple(await cur.fetchone())


async def test_wav_converted_and_sent(env, source):
    factory, storage, bot = env
    manager = factory()
    job = await submit(manager, storage, bot, f"{source}/The%20Band%20-%20Song.wav")
    await wait_idle(manager)

    assert len(bot.audio) == 1
    sent = bot.audio[0]
    assert sent["filename"] == "The Band - Song.mp3"
    assert sent["performer"] == "The Band" and sent["title"] == "Song"
    assert sent["duration"] == 3
    assert "Лицензия: не указана" in sent["caption"]
    assert bot.edits[-1] == "Готово ✅"
    assert "Конвертирую в MP3…" in bot.edits
    status, code, size = await job_row(storage, job.id)
    assert (status, code) == ("done", None) and size == sent["size"]
    assert not manager.job_dir(job).exists()


async def test_too_long_recording(env, source):
    factory, storage, bot = env
    manager = factory(max_duration_min=0)
    job = await submit(manager, storage, bot, f"{source}/The%20Band%20-%20Song.wav")
    await wait_idle(manager)
    assert bot.audio == []
    assert bot.edits[-1] == "Запись слишком длинная (максимум 0 мин.)"
    assert (await job_row(storage, job.id))[:2] == ("failed", "E-DUR-LONG")


async def test_result_too_large(env, source):
    factory, storage, bot = env
    manager = factory(max_file_bytes=1000)
    job = await submit(manager, storage, bot, f"{source}/The%20Band%20-%20Song.wav")
    await wait_idle(manager)
    assert bot.audio == []
    assert (await job_row(storage, job.id))[:2] == ("failed", "E-SIZE-FILE")
    assert not manager.job_dir(job).exists()


async def test_cancel_during_download(env, source):
    factory, storage, bot = env
    manager = factory()
    job = await submit(manager, storage, bot, f"{source}/slow.wav")
    for _ in range(100):
        if manager.job_dir(job).joinpath("source").exists():
            break
        await asyncio.sleep(0.05)
    assert await manager.cancel_user(1)
    await wait_idle(manager)
    assert bot.edits[-1] == "Задача отменена."
    assert (await job_row(storage, job.id))[:2] == ("cancelled", None)
    assert not manager.job_dir(job).exists()


async def test_ban_cancels_queued_job(env, source):
    factory, storage, bot = env
    manager = factory()
    first = await submit(manager, storage, bot, f"{source}/slow.wav", user_id=1)
    second = await submit(manager, storage, bot, f"{source}/The%20Band%20-%20Song.wav", user_id=2)
    assert manager.queued == 1
    assert await manager.cancel_user(2, "E-BANNED")
    assert manager.queued == 0 and not manager.is_busy(2)
    assert (await job_row(storage, second.id))[:2] == ("cancelled", "E-BANNED")
    await manager.cancel_user(1)
    await wait_idle(manager, 1)
    assert (await job_row(storage, first.id))[0] == "cancelled"


async def test_one_active_job_per_user_and_queue_limit(env, source):
    factory, storage, bot = env
    manager = factory(queue_max=1)
    await submit(manager, storage, bot, f"{source}/slow.wav", user_id=1)
    await asyncio.sleep(0.2)  # первая задача ушла в работу
    with pytest.raises(BotError) as err:
        manager.reserve(Job(user_id=1, chat_id=1, url=URL(source), adapter=DirectLinkAdapter(), lang="ru"))
    assert err.value.code == "E-BUSY"
    position = manager.reserve(Job(user_id=2, chat_id=2, url=URL(source), adapter=DirectLinkAdapter(), lang="ru"))
    assert position == 1
    with pytest.raises(BotError) as err:
        manager.reserve(Job(user_id=3, chat_id=3, url=URL(source), adapter=DirectLinkAdapter(), lang="ru"))
    assert err.value.code == "E-QUEUE-FULL"
    await manager.cancel_user(2)
    await manager.cancel_user(1)
    await wait_idle(manager, 1)
