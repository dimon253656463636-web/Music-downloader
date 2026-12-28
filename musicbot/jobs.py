"""Очередь задач, обработчики и конвейер задачи (SRS 3.2; SR-LIM-01, -03, -05, -06; SR-ADM-05; SR-NF-04 — SR-NF-06)."""

from __future__ import annotations

import asyncio
import logging
import shutil
import time
from collections import deque
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from aiogram.exceptions import TelegramAPIError
from aiogram.types import FSInputFile, InlineKeyboardMarkup
from yarl import URL

from .config import Settings
from .errors import BotError
from .i18n import I18n
from .keyboards import main_keyboard, track_keyboard
from .media import Media, safe_filename
from .menus import TrackMenu, TrackMenus
from .net import SafeHttp
from .sources.base import SourceAdapter, TrackChoice, TrackInfo
from .storage import Storage
from .tg import StatusMessage, tg_call
from .urlcheck import host_matches

log = logging.getLogger(__name__)

#: Лимиты обложки: она не обязательна, поэтому долго ждать её незачем.
COVER_MAX_BYTES = 5 * 1024 * 1024
COVER_TIMEOUT_S = 30
#: Наибольшая длина подписи к файлу в Telegram.
CAPTION_MAX = 1024
#: Время на отправку файла: 50 МБ на медленном канале уходят несколько минут.
SEND_TIMEOUT_S = 600
#: Возраст, после которого временный каталог считается забытым (SR-DL-04).
STALE_TMP_AGE_S = 3600


@dataclass(eq=False)
class Job:
    """Одна задача: ссылка пользователя от приёма до отправки файла или отказа."""

    user_id: int
    chat_id: int
    url: URL
    adapter: SourceAdapter
    lang: str
    id: int = 0
    #: Сообщение со статусом, которое видит пользователь.
    status: StatusMessage | None = None
    #: Срабатывает, когда пользователь получил подтверждение приёма.
    ready: asyncio.Event = field(default_factory=asyncio.Event)
    #: Выполняющаяся asyncio-задача; None, пока ссылка ждёт в очереди.
    task: asyncio.Task[None] | None = None
    #: Если запрос заблокирован, содержит E-BANNED или E-URL-BLOCKED.
    block_code: str | None = None


class JobManager:
    """Очередь задач: принимает ссылки, распределяет их между WORKERS обработчиками."""

    def __init__(
        self,
        *,
        bot: Any,
        storage: Storage,
        http: SafeHttp,
        media: Media,
        i18n: I18n,
        settings: Settings,
        report: Callable[[str], None] | None = None,
    ) -> None:
        """Запоминает зависимости и создаёт пустую очередь; обработчики запускает start()."""
        self._bot = bot
        self._storage = storage
        self._http = http
        self._media = media
        self._i18n = i18n
        self._settings = settings
        self._report = report
        #: Показанные пользователям списки треков.
        self.menus = TrackMenus()
        self._pending: deque[Job] = deque()  # ждут в очереди
        self._active: dict[int, Job] = {}  # все незавершённые: id пользователя → задача
        self._running = 0
        self._has_work = asyncio.Event()
        self._workers: list[asyncio.Task[None]] = []

    # --- состояние ---

    @property
    def queued(self) -> int:
        """Возвращает число задач, ожидающих в очереди."""
        return len(self._pending)

    @property
    def running(self) -> int:
        """Возвращает число задач, которые выполняются сейчас."""
        return self._running

    def is_busy(self, user_id: int) -> bool:
        """Проверяет, есть ли у пользователя активная задача (SR-LIM-01)."""
        return user_id in self._active

    def active_job(self, user_id: int) -> Job | None:
        """Возвращает активную задачу пользователя или None."""
        return self._active.get(user_id)

    def is_full(self) -> bool:
        """Проверяет, заполнена ли очередь (SR-LIM-03)."""
        return len(self._pending) >= self._settings.queue_max

    # --- постановка в очередь ---

    def reserve(self, job: Job) -> int:
        """Занимает место в очереди и возвращает позицию (0 — задача начнётся сразу).

        Вызывает E-BUSY, если у пользователя уже есть задача, и E-QUEUE-FULL, если очередь заполнена.
        """
        if self.is_busy(job.user_id):
            raise BotError("E-BUSY")
        if self.is_full():
            raise BotError("E-QUEUE-FULL")
        position = max(0, self._running + len(self._pending) + 1 - self._settings.workers)
        self._pending.append(job)
        self._active[job.user_id] = job
        self._has_work.set()
        return position

    def release(self, job: Job) -> None:
        """Убирает задачу из очереди и освобождает пользователя для новой ссылки."""
        if job in self._pending:
            self._pending.remove(job)
        if self._active.get(job.user_id) is job:
            del self._active[job.user_id]

    def activate(self, job: Job) -> None:
        """Разрешает выполнять задачу: пользователь уже получил подтверждение приёма."""
        job.ready.set()

    # --- применение блокировок владельца ---

    async def block_user_job(self, user_id: int) -> bool:
        """При блокировке пользователя снимает его задание с обработки (SR-ADM-05)."""
        job = self._active.get(user_id)
        if job is None:
            return False
        await self._block(job, "E-BANNED")
        return True

    async def block_domain_jobs(self, domain: str) -> int:
        """Применяет блокировку домена ко всем его заданиям, включая очередь."""
        jobs = [j for j in self._active.values() if host_matches(j.url.raw_host or "", [domain])]
        for job in jobs:
            await self._block(job, "E-URL-BLOCKED")
        return len(jobs)

    async def _block(self, job: Job, code: str) -> None:
        """Убирает задание из очереди или прерывает его обработку по причине блокировки."""
        if job.block_code is not None:
            return
        job.block_code = code
        if job in self._pending:
            self.release(job)
            await self._finish(job, "cancelled", code)
        elif job.task is not None:
            job.task.cancel()

    # --- жизненный цикл ---

    def start(self) -> None:
        """Создаёт каталог временных файлов и запускает обработчики очереди."""
        self._settings.tmp_dir.mkdir(parents=True, exist_ok=True)
        for number in range(self._settings.workers):
            self._workers.append(asyncio.create_task(self._worker(), name=f"worker-{number}"))

    async def stop(self) -> None:
        """Прерывает задачи и удаляет временные файлы при остановке бота (SR-NF-06).

        В базе задачи остаются незавершёнными, поэтому при следующем запуске пользователи получат E-RESTART.
        """
        for worker in self._workers:
            worker.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()

    async def _worker(self) -> None:
        """Обработчик очереди: берёт задачи по одной и ждёт завершения каждой.

        Задача выполняется отдельно, поэтому её блокировка или сбой не останавливает обработчик (SR-NF-04).
        """
        while True:
            while not self._pending:
                self._has_work.clear()
                await self._has_work.wait()
            job = self._pending.popleft()
            self._running += 1
            try:
                await job.ready.wait()
                # Заблокировали, пока обработчик ждал подтверждения приёма.
                if job.block_code is not None:
                    self.release(job)
                    await self._finish(job, "cancelled", job.block_code)
                    continue
                job.task = asyncio.create_task(self._run(job), name=f"job-{job.id}")
                await asyncio.wait({job.task})
            except asyncio.CancelledError:
                # Останавливается сам бот: сначала завершить задачу, чтобы она удалила свои файлы.
                if job.task is not None and not job.task.done():
                    job.task.cancel()
                    await asyncio.wait({job.task})
                raise
            finally:
                self._running -= 1

    def job_dir(self, job: Job) -> Path:
        """Возвращает временный каталог задачи."""
        return self._settings.tmp_dir / f"job-{job.id}"

    async def _run(self, job: Job) -> None:
        """Выполняет задачу и обрабатывает любой её исход: успех, ошибку или блокировку.

        Временные файлы удаляются всегда (SR-DL-04).
        """
        tmp = self.job_dir(job)
        try:
            tmp.mkdir(parents=True, exist_ok=True)
            await self._pipeline(job, tmp)
        except asyncio.CancelledError:
            # При остановке процесса задание останется для уведомления после запуска.
            if job.block_code is None:
                log.info("job %s: обработка прервана", job.id)
                raise
            log.info("job %s: блокировка (%s)", job.id, job.block_code)
            await self._finish(job, "cancelled", job.block_code)
        except TrackChoice as choice:
            log.info("job %s: альбом, %s треков на выбор", job.id, len(choice.options))
            await self._offer_tracks(job, choice)
        except BotError as exc:
            log.info("job %s: %s", job.id, exc)
            await self._finish(job, "failed", exc.code, **exc.params)
        except Exception:
            log.exception("job %s: непредвиденная ошибка", job.id)
            if self._report:
                self._report("admin.job_failure")
            await self._finish(job, "failed", "E-INTERNAL")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            if self._active.get(job.user_id) is job:
                del self._active[job.user_id]

    async def _set_stage(self, job: Job, status: str, text_key: str | None = None, **fields: Any) -> None:
        """Записывает этап задачи в базу и, если задан text_key, показывает его пользователю."""
        await self._storage.update_job(job.id, status=status, **fields)
        if text_key and job.status is not None:
            job.status.set(self._i18n.t(job.lang, text_key))

    def _error_params(self) -> dict[str, Any]:
        """Возвращает лимиты, которые подставляются в тексты ошибок."""
        s = self._settings
        return {"max_mb": s.max_source_mb, "max_min": s.max_duration_min}

    async def _pipeline(self, job: Job, tmp: Path) -> None:
        """Проводит трек по всем этапам: найти, скачать, проверить, конвертировать, отправить (SRS 3.2)."""
        s = self._settings
        log.info("job %s: старт, пользователь %s, %s", job.id, job.user_id, job.url)

        # 1. Узнать у источника прямую ссылку и данные о треке.
        await self._set_stage(job, "resolving", started_at=self._storage.now())
        self._ensure_allowed(job)
        info = await job.adapter.resolve(job.url, self._http)
        if info.size is not None and info.size > s.max_source_bytes:
            raise BotError("E-SIZE-SOURCE", f"declared size {info.size}")

        # 2–3. Обложка не зависит от аудио. Обе операции должны закончиться до очистки tmp.
        await self._set_stage(job, "downloading", "status.downloading")
        source = tmp / "source"
        cover_task = asyncio.create_task(self._fetch_cover(job, info, tmp)) if info.thumbnail_url else None
        try:
            size = await self._http.download(
                info.url,
                source,
                max_bytes=s.max_source_bytes,
                timeout_s=s.download_timeout_s,
                audio_only=info.check_content_type,
            )
            log.info("job %s: скачано %s байт", job.id, size)
            probe = await self._media.probe(source)
            if probe.is_mp3 and size > s.max_file_bytes:
                raise BotError("E-SIZE-FILE", f"mp3 source {size} bytes")
            if not probe.is_mp3 and probe.duration is not None and probe.duration > s.max_duration_min * 60:
                raise BotError("E-DUR-LONG", f"duration {probe.duration:.0f}s")
            cover = await cover_task if cover_task else None
        finally:
            if cover_task is not None:
                cover_task.cancel()
                await asyncio.gather(cover_task, return_exceptions=True)

        # 4. Подготовить MP3: готовому записать теги, остальные форматы конвертировать.
        out = tmp / "out.mp3"
        tags = {"title": info.title, "artist": info.artist}
        if probe.is_mp3:
            try:
                await self._media.retag_mp3(source, out, tags, cover)
            except BotError as exc:
                log.warning("job %s: теги не записаны, отправляю исходный MP3: %s", job.id, exc)
                with suppress(OSError):
                    out.unlink(missing_ok=True)
                out = source
        else:
            await self._set_stage(job, "converting", "status.converting")
            await self._media.to_mp3(source, out, s.mp3_bitrate, tags, cover)

        # 5. Проверить лимит Telegram уже по готовому файлу.
        final_size = out.stat().st_size
        if final_size > s.max_file_bytes:
            raise BotError("E-SIZE-FILE", f"result {final_size} bytes")

        # Исходник больше не нужен даже при повторной отправке. При сбое записи тегов
        # отправляем сам исходный MP3, поэтому он должен остаться на диске.
        if out != source:
            with suppress(OSError):
                source.unlink()

        # 6. Отправить файл и завершить задачу.
        await self._set_stage(
            job, "sending", "status.sending", size_bytes=final_size, duration_s=probe.duration,
            title=info.title, artist=info.artist,
        )
        await self._send_audio(job, out, info, probe.duration, cover)
        await self._finish(job, "done", None)
        log.info("job %s: готово, %s байт", job.id, final_size)

    def _ensure_allowed(self, job: Job) -> None:
        """Вызывает E-URL-BLOCKED, если домен заблокировали, пока задача ждала в очереди."""
        if host_matches(job.url.raw_host or "", self._storage.banned_domains):
            raise BotError("E-URL-BLOCKED")

    async def _fetch_cover(self, job: Job, info: TrackInfo, tmp: Path) -> Path | None:
        """Скачивает и уменьшает обложку; None — обложки нет или она недоступна (трек отправится без неё)."""
        if not info.thumbnail_url:
            return None
        raw = tmp / "cover_source"
        cover = tmp / "cover.jpg"
        try:
            await self._http.download(
                info.thumbnail_url, raw, max_bytes=COVER_MAX_BYTES, timeout_s=COVER_TIMEOUT_S, audio_only=False, retries=0
            )
            return cover if await self._media.make_thumbnail(raw, cover) else None
        except BotError as exc:
            log.info("job %s: обложка недоступна: %s", job.id, exc)
            return None
        finally:
            # В MP3 и в Telegram передаётся только готовая миниатюра.
            with suppress(OSError):
                raw.unlink(missing_ok=True)

    def _caption(self, job: Job, info: TrackInfo) -> str:
        """Собирает подпись к файлу: источник, лицензия и автор (SR-SND-02)."""
        t = self._i18n.t
        lines = [t(job.lang, "caption.source", url=info.page_url)]
        if info.license:
            lines.append(t(job.lang, "caption.license", license=info.license))
        elif job.adapter.mark_unknown_license:
            lines.append(t(job.lang, "caption.license_unknown"))
        if info.author:
            lines.append(t(job.lang, "caption.author", author=info.author))
        return "\n".join(lines)[:CAPTION_MAX]

    async def _send_audio(self, job: Job, path: Path, info: TrackInfo, duration: float | None, cover: Path | None) -> None:
        """Отправляет MP3 в чат вместе с панелью кнопок. Вызывает E-SEND-FAIL, если не удалось (SR-SND-01)."""
        # Кнопки управления — и к файлу: так их получают и те, кто начал диалог до появления кнопок.
        is_owner = bool(self._settings.owner_id) and job.user_id == self._settings.owner_id
        buttons = main_keyboard(self._i18n, job.lang, is_owner=is_owner)
        try:
            await tg_call(
                lambda: self._bot.send_audio(
                    chat_id=job.chat_id,
                    audio=FSInputFile(path, filename=safe_filename(info.artist, info.title), chunk_size=256 * 1024),
                    title=info.title,
                    performer=info.artist,
                    duration=int(duration) if duration else None,
                    thumbnail=FSInputFile(cover) if cover else None,
                    caption=self._caption(job, info),
                    reply_markup=buttons,
                    request_timeout=SEND_TIMEOUT_S,
                )
            )
        except TelegramAPIError as exc:
            raise BotError("E-SEND-FAIL", str(exc)) from exc

    async def _finish(self, job: Job, status: str, code: str | None, **params: Any) -> None:
        """Завершает задачу и показывает пользователю итог обработки."""
        if status == "done":
            text = self._i18n.t(job.lang, "status.done")
        else:
            text = self._i18n.error(job.lang, code or "E-INTERNAL", **{**self._error_params(), **params})
        await self._close(job, status, code, text)

    async def _offer_tracks(self, job: Job, choice: TrackChoice) -> None:
        """Завершает задачу списком треков: выбранный придёт отдельной ссылкой (SR-UI-05)."""
        self.menus.add(job.id, TrackMenu(job.user_id, choice.options))
        text = self._i18n.t(job.lang, "album.choose", title=choice.title[:200], count=len(choice.options))
        if any(option.size for option in choice.options):
            text += "\n" + self._i18n.t(job.lang, "album.original")
        buttons = track_keyboard(self._i18n, job.lang, job.id, choice.options)
        await self._close(job, "choice", None, text, buttons)

    async def _close(
        self, job: Job, status: str, code: str | None, text: str, markup: InlineKeyboardMarkup | None = None
    ) -> None:
        """Записывает итог задачи в базу и показывает последний статус."""
        try:
            await self._storage.update_job(job.id, status=status, error_code=code, finished_at=self._storage.now())
        except Exception:
            log.exception("job %s: не удалось записать результат", job.id)
            if self._report:
                self._report("admin.storage_failure")
        if job.status is not None:
            await job.status.finish(text, markup)

    # --- обслуживание ---

    def cleanup_tmp(self, max_age_s: float | None = STALE_TMP_AGE_S) -> int:
        """Удаляет каталоги задач старше max_age_s (None — все, кроме активных) и возвращает их число (SR-DL-04)."""
        root = self._settings.tmp_dir
        if not root.is_dir():
            return 0
        active = {self.job_dir(j).name for j in self._active.values()}
        now = time.time()
        removed = 0
        for path in root.iterdir():
            if not path.is_dir() or path.name in active:
                continue
            if max_age_s is None or now - path.stat().st_mtime > max_age_s:
                shutil.rmtree(path, ignore_errors=True)
                removed += 1
        return removed
