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
from musicbot.sources.base import TrackChoice, TrackOption
from musicbot.sources.direct import DirectLinkAdapter
from musicbot.storage import Storage
from musicbot.tg import StatusMessage

from .conftest import FakeResolver, allow_loopback, make_audio, make_image, needs_ffmpeg
from tests.scenarios import case

pytestmark = [needs_ffmpeg, pytest.mark.integration]


class FakeBot:
    """Подменяет Telegram: запоминает правки статуса и отправленные файлы."""

    def __init__(self):
        """Создаёт пустые списки правок и файлов."""
        self.edits = []
        self.markups = []
        self.audio = []

    async def edit_message_text(self, text, chat_id, message_id, reply_markup=None):
        """Запоминает новый текст статуса и кнопки под ним."""
        self.edits.append(text)
        self.markups.append(reply_markup)

    async def send_audio(self, **kwargs):
        """Запоминает файл и его размер: после отправки бот его удалит."""
        path = Path(kwargs["audio"].path)
        self.audio.append({**kwargs, "filename": kwargs["audio"].filename, "size": path.stat().st_size})


@pytest.fixture
async def source(tmp_path_factory):
    """Запускает локальный сервер-источник: обычный WAV и очень медленная загрузка."""
    files = tmp_path_factory.mktemp("files")
    wav = make_audio(files / "song.wav", seconds=3)

    async def song(request):
        """Отдаёт готовый WAV-файл."""
        return web.FileResponse(wav, headers={"Content-Type": "audio/wav"})

    async def slow(request):
        """Отдаёт файл около 10 секунд, чтобы проверить блокировку во время передачи."""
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
    """Готовит базу, HTTP-клиент и Telegram-заглушку; возвращает фабрику очередей, базу и заглушку."""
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
        """Создаёт и запускает очередь с изменёнными настройками."""
        s = replace(settings, **overrides)
        manager = JobManager(bot=bot, storage=storage, http=http, media=Media(timeout_s=60), i18n=I18n(), settings=s)
        manager.start()
        return manager

    managers = []

    def factory(**overrides):
        """Создаёт очередь и запоминает её, чтобы остановить после теста."""
        managers.append(make_manager(**overrides))
        return managers[-1]

    yield factory, storage, bot
    for manager in managers:
        await manager.stop()
    await http.close()
    await storage.close()


async def submit(manager, storage, bot, url, user_id=1, adapter=None):
    """Ставит ссылку в очередь так же, как это делает обработчик сообщений."""
    job = Job(user_id=user_id, chat_id=user_id, url=URL(url), adapter=adapter or DirectLinkAdapter(), lang="ru")
    manager.reserve(job)
    job.id = await storage.create_job(user_id, url, "direct")
    job.status = StatusMessage(bot, user_id, 1, "Ссылка принята.", interval_s=0)
    manager.activate(job)
    return job


async def wait_idle(manager, user_id=1, timeout=30):
    """Ждёт, пока у пользователя не останется активных задач."""

    async def loop():
        """Проверяет состояние очереди каждые 50 мс."""
        while manager.is_busy(user_id):
            await asyncio.sleep(0.05)

    await asyncio.wait_for(loop(), timeout)


async def job_row(storage, job_id):
    """Возвращает из базы (статус, код ошибки, размер) задачи."""
    async with storage._db.execute("SELECT status, error_code, size_bytes FROM jobs WHERE id = ?", (job_id,)) as cur:
        return tuple(await cur.fetchone())


async def test_wav_converted_and_sent(env, source):
    """Ссылка на WAV → отправлен MP3 с метаданными и подписью, временные файлы удалены"""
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
    history, total = await storage.download_history(job.user_id, 0, 8)
    assert total == 1 and history[0].id == job.id
    assert (history[0].artist, history[0].title) == ("The Band", "Song")
    assert not manager.job_dir(job).exists()


class AlbumAdapter(DirectLinkAdapter):
    """Источник, у которого любая ссылка — альбом из двух треков."""

    async def resolve(self, url, http):
        """Вызывает TrackChoice, как настоящие источники для альбома."""
        raise TrackChoice("Best {hits}", [TrackOption(f"{url}/Band%20-%20{n}.wav", n, "Band", 65, "WAV", 11_466_000) for n in ("One", "Two")])


@pytest.mark.parametrize(
    "fallback",
    [
        case("MP3 подготовлен → перед отправкой остались результат и обложка", False),
        case("Ошибка записи тегов → отправлен исходный MP3, незаконченная копия удалена", True),
    ],
)
async def test_only_needed_files_remain_for_upload(env, tmp_path, monkeypatch, fallback):
    """Upload keeps only the final audio and cover, including the original MP3 if retagging fails."""
    factory, storage, bot = env
    manager = factory()
    name = "song.mp3" if fallback else "song.wav"
    track = make_audio(tmp_path / name, seconds=1)
    art = make_image(tmp_path / "art.png")
    sent = []

    class WithCover(DirectLinkAdapter):
        """Добавляет к прямой ссылке тестовую обложку."""

        async def resolve(self, url, http):
            """Возвращает данные трека и адрес обложки."""
            info = await super().resolve(url, http)
            info.thumbnail_url = "https://public.test/art.png"
            return info

    async def download(url, dest, **kwargs):
        """Копирует в каталог задачи локальный тестовый файл."""
        return dest.write_bytes((art if str(url).endswith(".png") else track).read_bytes())

    async def failed_tags(src, dst, tags, cover):
        """Имитирует ошибку записи тегов в MP3."""
        dst.write_bytes(b"unfinished")
        raise BotError("E-CV-FAIL")

    async def send(**kwargs):
        """Запоминает файлы на диске в момент начала отправки."""
        path = Path(kwargs["audio"].path)
        sent.append((path.name, {p.name for p in path.parent.iterdir()}, path.read_bytes()))

    monkeypatch.setattr(manager._http, "download", download)
    monkeypatch.setattr(manager._media, "retag_mp3", failed_tags)
    monkeypatch.setattr(bot, "send_audio", send)
    job = await submit(manager, storage, bot, f"https://public.test/{name}", adapter=WithCover())
    await wait_idle(manager)
    assert (await job_row(storage, job.id))[0] == "done"
    expected = "source" if fallback else "out.mp3"
    assert sent[0][:2] == (expected, {expected, "cover.jpg"})
    if fallback:
        assert sent[0][2] == track.read_bytes()
    assert not manager.job_dir(job).exists()


async def test_album_is_offered_and_chosen_track_is_sent(env, source):
    """Ссылка на альбом и выбор трека → отправлен именно выбранный MP3"""
    factory, storage, bot = env
    manager = factory()
    job = await submit(manager, storage, bot, f"{source}/album", adapter=AlbumAdapter())
    await wait_idle(manager)
    assert bot.edits[-1].startswith("💿 Best {hits}\nТреков: 2.")
    assert bot.edits[-1].endswith("\nНа кнопках — формат и размер исходного файла.")
    buttons = [row[0] for row in bot.markups[-1].inline_keyboard]
    assert [b.text for b in buttons] == ["1. One · 1:05 · WAV 11 МБ", "2. Two · 1:05 · WAV 11 МБ"]
    assert [b.callback_data for b in buttons] == [f"pick:{job.id}:0", f"pick:{job.id}:1"]
    assert bot.audio == [] and not manager.job_dir(job).exists()
    assert (await job_row(storage, job.id))[:2] == ("choice", None)
    assert (await storage.stats(0))["errors"] == []  # список — не ошибка

    chosen = manager.menus.get(job.id, 1).options[1].url.replace("/album/", "/")
    await submit(manager, storage, bot, chosen)
    await wait_idle(manager)
    assert [a["filename"] for a in bot.audio] == ["Band - Two.mp3"]
    assert bot.markups[-1] is None  # под «Готово» кнопок нет


async def test_too_long_recording(env, source):
    """Запись длиннее допустимого времени конвертации → отказ по длительности (E-DUR-LONG)"""
    factory, storage, bot = env
    manager = factory(max_duration_min=0)
    job = await submit(manager, storage, bot, f"{source}/The%20Band%20-%20Song.wav")
    await wait_idle(manager)
    assert bot.audio == []
    assert bot.edits[-1] == "Запись слишком длинная (максимум 0 мин.)"
    assert (await job_row(storage, job.id))[:2] == ("failed", "E-DUR-LONG")


async def test_result_too_large(env, source):
    """Готовый MP3 превысил лимит → отказ по размеру (E-SIZE-FILE), временные файлы удалены"""
    factory, storage, bot = env
    manager = factory(max_file_bytes=1000)
    job = await submit(manager, storage, bot, f"{source}/The%20Band%20-%20Song.wav")
    await wait_idle(manager)
    assert bot.audio == []
    assert (await job_row(storage, job.id))[:2] == ("failed", "E-SIZE-FILE")
    assert not manager.job_dir(job).exists()


async def test_ban_during_download(env, source):
    """Блокировка пользователя во время скачивания → задание остановлено, файлы очищены"""
    factory, storage, bot = env
    manager = factory()
    job = await submit(manager, storage, bot, f"{source}/slow.wav")
    for _ in range(100):
        if manager.job_dir(job).joinpath("source").exists():
            break
        await asyncio.sleep(0.05)
    assert await manager.block_user_job(1)
    await wait_idle(manager)
    assert bot.edits[-1] == "Доступ к боту ограничен"
    assert (await job_row(storage, job.id))[:2] == ("cancelled", "E-BANNED")
    assert not manager.job_dir(job).exists()


async def test_cover_runs_concurrently_and_is_stopped_before_cleanup(env, source, monkeypatch):
    """Обложка загружается медленно → скачивание аудио идёт параллельно, при блокировке обе операции остановлены"""
    factory, storage, bot = env
    manager = factory()
    started = asyncio.Event()
    stopped = asyncio.Event()

    class WithCover(DirectLinkAdapter):
        async def resolve(self, url, http):
            info = await super().resolve(url, http)
            info.thumbnail_url = f"{source}/cover"
            return info

    async def slow_cover(job, info, tmp):
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            assert tmp.exists()
            stopped.set()

    monkeypatch.setattr(manager, "_fetch_cover", slow_cover)
    job = await submit(manager, storage, bot, f"{source}/slow.wav", adapter=WithCover())
    await asyncio.wait_for(started.wait(), 3)
    await manager.block_user_job(1)
    await wait_idle(manager)
    assert stopped.is_set() and not manager.job_dir(job).exists()
    assert (await job_row(storage, job.id))[0] == "cancelled"


async def test_ban_removes_queued_job(env, source):
    """Пользователя заблокировали во время ожидания → его задание снято с очереди"""
    factory, storage, bot = env
    manager = factory()
    first = await submit(manager, storage, bot, f"{source}/slow.wav", user_id=1)
    second = await submit(manager, storage, bot, f"{source}/The%20Band%20-%20Song.wav", user_id=2)
    assert manager.queued == 1
    assert await manager.block_user_job(2)
    assert manager.queued == 0 and not manager.is_busy(2)
    assert (await job_row(storage, second.id))[:2] == ("cancelled", "E-BANNED")
    await manager.block_user_job(1)
    await wait_idle(manager, 1)
    assert (await job_row(storage, first.id))[0] == "cancelled"


async def test_one_active_job_per_user_and_queue_limit(env, source):
    """Одно место в очереди → повтор от занятого пользователя отклонён, переполнение даёт E-QUEUE-FULL"""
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
    await manager.block_user_job(2)
    await manager.block_user_job(1)
    await wait_idle(manager, 1)

async def test_two_downloads_and_twenty_waiting(env, tmp_path, monkeypatch):
    """Две активные задачи и 20 ожидающих → 21-я отклонена, обе активные получают MP3, медиапроцессы идут по одному"""
    from musicbot import media

    # Синхронизация в обработчике HTTP подтверждает перекрытие запросов независимо от скорости компьютера.
    wav = make_audio(tmp_path / "test.wav", seconds=3, codec_args=("-ac", "2"))
    first_request = asyncio.Event()
    both = asyncio.Event()
    resume = asyncio.Event()

    async def pair(request):
        if first_request.is_set():
            both.set()
        first_request.set()
        await asyncio.wait_for(resume.wait(), 15)
        return web.FileResponse(wav, headers={"Content-Type": "audio/wav"})

    running = peak = calls = 0
    original = media.run_tool

    async def monitor(*args, **kwargs):
        nonlocal running, peak, calls
        running += 1
        peak = max(peak, running)
        calls += 1
        try:
            return await original(*args, **kwargs)
        finally:
            running -= 1

    monkeypatch.setattr(media, "run_tool", monitor)
    app = web.Application()
    app.router.add_get("/test.wav", pair)
    async with TestServer(app, host="127.0.0.1") as server:
        url = f"http://public.test:{server.port}/test.wav"
        factory, storage, bot = env
        q = factory(workers=2, queue_max=20)
        jobs = [await submit(q, storage, bot, url, user_id=uid) for uid in (1, 2)]
        await asyncio.wait_for(both.wait(), 10)
        pending = [Job(uid, uid, URL(url), DirectLinkAdapter(), "ru") for uid in range(3, 24)]
        try:
            assert [q.reserve(j) for j in pending[:20]] == list(range(1, 21))
            with pytest.raises(BotError) as rejected:
                q.reserve(pending[20])
            assert rejected.value.code == "E-QUEUE-FULL"
            assert q.running == 2 and q.queued == 20 and not q.is_busy(23)
        finally:
            for j in pending:
                q.release(j)
            resume.set()
        await asyncio.gather(wait_idle(q, 1), wait_idle(q, 2))
        assert peak == 1 and calls == 4
        assert len(bot.audio) == 2 and {m["chat_id"] for m in bot.audio} == {1, 2}
        for job in jobs:
            assert (await job_row(storage, job.id))[0] == "done"
            assert not q.job_dir(job).exists()
