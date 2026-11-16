"""Очередь задач, обработчики и конвейер задачи (SRS 3.2; SR-LIM-01, -03, -05, -06; SR-ADM-05; SR-NF-04 — SR-NF-06)."""

from __future__ import annotations

import asyncio
import logging
import shutil
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aiogram.exceptions import TelegramAPIError
from aiogram.types import FSInputFile
from yarl import URL

from .config import Settings
from .errors import BotError
from .i18n import I18n
from .media import Media, safe_filename
from .net import SafeHttp
from .sources.base import SourceAdapter, TrackInfo
from .storage import Storage
from .tg import StatusMessage, tg_call
from .urlcheck import host_matches

log = logging.getLogger(__name__)

COVER_MAX_BYTES = 5 * 1024 * 1024
COVER_TIMEOUT_S = 30
CAPTION_MAX = 1024
SEND_TIMEOUT_S = 600
STALE_TMP_AGE_S = 3600


@dataclass(eq=False)
class Job:
    user_id: int
    chat_id: int
    url: URL
    adapter: SourceAdapter
    lang: str
    id: int = 0
    status: StatusMessage | None = None
    ready: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task[None] | None = None
    #: Код причины отмены: None — отмена пользователем, иначе код ошибки (E-BANNED, E-URL-BLOCKED).
    cancel_code: str | None = None
    cancelled: bool = False


class JobManager:
    def __init__(
        self,
        *,
        bot: Any,
        storage: Storage,
        http: SafeHttp,
        media: Media,
        i18n: I18n,
        settings: Settings,
    ) -> None:
        self._bot = bot
        self._storage = storage
        self._http = http
        self._media = media
        self._i18n = i18n
        self._settings = settings
        self._pending: deque[Job] = deque()
        self._active: dict[int, Job] = {}
        self._running = 0
        self._has_work = asyncio.Event()
        self._workers: list[asyncio.Task[None]] = []
        self._closing = False

    # --- состояние ---

    @property
    def queued(self) -> int:
        return len(self._pending)

    @property
    def running(self) -> int:
        return self._running

    def is_busy(self, user_id: int) -> bool:
        return user_id in self._active

    def active_job(self, user_id: int) -> Job | None:
        return self._active.get(user_id)

    def is_full(self) -> bool:
        return len(self._pending) >= self._settings.queue_max

    # --- постановка в очередь ---

    def reserve(self, job: Job) -> int:
        """Синхронно занимает место в очереди; возвращает позицию (0 — начнётся сразу)."""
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
        """Снимает задачу, которую не удалось подтвердить пользователю."""
        if job in self._pending:
            self._pending.remove(job)
        if self._active.get(job.user_id) is job:
            del self._active[job.user_id]

    def activate(self, job: Job) -> None:
        job.ready.set()

    # --- отмена ---

    async def cancel_user(self, user_id: int, code: str | None = None) -> bool:
        job = self._active.get(user_id)
        if job is None:
            return False
        await self._cancel(job, code)
        return True

    async def cancel_job(self, user_id: int, job_id: int) -> bool:
        job = self._active.get(user_id)
        if job is None or job.id != job_id:
            return False
        await self._cancel(job, None)
        return True

    async def cancel_domain(self, domain: str, code: str = "E-URL-BLOCKED") -> int:
        jobs = [j for j in self._active.values() if host_matches(j.url.raw_host or "", [domain])]
        for job in jobs:
            await self._cancel(job, code)
        return len(jobs)

    async def _cancel(self, job: Job, code: str | None) -> None:
        if job.cancelled:
            return
        job.cancelled = True
        job.cancel_code = code
        if job in self._pending:
            self._pending.remove(job)
            self.release(job)
            await self._finish(job, "cancelled", code)
        elif job.task is not None:
            job.task.cancel()

    # --- жизненный цикл ---

    def start(self) -> None:
        self._settings.tmp_dir.mkdir(parents=True, exist_ok=True)
        for number in range(self._settings.workers):
            self._workers.append(asyncio.create_task(self._worker(), name=f"worker-{number}"))

    async def stop(self) -> None:
        """SR-NF-06: прерывает задачи и удаляет временные файлы; в базе они остаются незавершёнными,
        поэтому при следующем запуске пользователи получат E-RESTART."""
        self._closing = True
        for worker in self._workers:
            worker.cancel()
        await asyncio.gather(*self._workers, return_exceptions=True)
        self._workers.clear()

    async def _worker(self) -> None:
        while True:
            while not self._pending:
                self._has_work.clear()
                await self._has_work.wait()
            job = self._pending.popleft()
            self._running += 1
            try:
                await job.ready.wait()
                if job.cancelled:
                    self.release(job)
                    await self._finish(job, "cancelled", job.cancel_code)
                    continue
                job.task = asyncio.create_task(self._run(job), name=f"job-{job.id}")
                await asyncio.wait({job.task})
            except asyncio.CancelledError:
                if job.task is not None and not job.task.done():
                    job.task.cancel()
                    await asyncio.wait({job.task})
                raise
            finally:
                self._running -= 1

    def job_dir(self, job: Job) -> Path:
        return self._settings.tmp_dir / f"job-{job.id}"

    async def _run(self, job: Job) -> None:
        tmp = self.job_dir(job)
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            await self._pipeline(job, tmp)
        except asyncio.CancelledError:
            if self._closing and not job.cancelled:
                log.info("job %s: прервана остановкой бота", job.id)
                raise
            log.info("job %s: отменена (%s)", job.id, job.cancel_code or "пользователем")
            await self._finish(job, "cancelled", job.cancel_code)
        except BotError as exc:
            log.info("job %s: %s", job.id, exc)
            await self._finish(job, "failed", exc.code, **exc.params)
        except Exception:
            log.exception("job %s: непредвиденная ошибка", job.id)
            await self._finish(job, "failed", "E-INTERNAL")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            if self._active.get(job.user_id) is job:
                del self._active[job.user_id]

    async def _set_stage(self, job: Job, status: str, text_key: str | None = None, **fields: Any) -> None:
        await self._storage.update_job(job.id, status=status, **fields)
        if text_key and job.status is not None:
            job.status.set(self._i18n.t(job.lang, text_key))

    def _error_params(self) -> dict[str, Any]:
        s = self._settings
        return {"max_mb": s.max_source_mb, "max_min": s.max_duration_min}

    async def _pipeline(self, job: Job, tmp: Path) -> None:
        s = self._settings
        log.info("job %s: старт, пользователь %s, %s", job.id, job.user_id, job.url)
        await self._set_stage(job, "resolving", started_at=self._storage.now())
        self._ensure_allowed(job)
        info = await job.adapter.resolve(job.url, self._http)
        if info.size is not None and info.size > s.max_source_bytes:
            raise BotError("E-SIZE-SOURCE", f"declared size {info.size}")

        await self._set_stage(job, "downloading", "status.downloading")
        source = tmp / "source"
        size = await self._http.download(
            info.url,
            source,
            max_bytes=s.max_source_bytes,
            timeout_s=s.download_timeout_s,
            audio_only=info.check_content_type,
        )
        log.info("job %s: скачано %s байт", job.id, size)
        probe = await self._media.probe(source)
        cover = await self._fetch_cover(job, info, tmp)

        out = tmp / "out.mp3"
        tags = {"title": info.title, "artist": info.artist}
        if probe.is_mp3:
            if size > s.max_file_bytes:
                raise BotError("E-SIZE-FILE", f"mp3 source {size} bytes")
            try:
                await self._media.retag_mp3(source, out, tags, cover)
            except BotError as exc:
                log.warning("job %s: теги не записаны, отправляю исходный MP3: %s", job.id, exc)
                out = source
        else:
            if probe.duration is not None and probe.duration > s.max_duration_min * 60:
                raise BotError("E-DUR-LONG", f"duration {probe.duration:.0f}s")
            await self._set_stage(job, "converting", "status.converting")
            await self._media.to_mp3(source, out, s.mp3_bitrate, tags, cover)

        final_size = out.stat().st_size
        if final_size > s.max_file_bytes:
            raise BotError("E-SIZE-FILE", f"result {final_size} bytes")

        await self._set_stage(job, "sending", "status.sending", size_bytes=final_size, duration_s=probe.duration)
        await self._send_audio(job, out, info, probe.duration, cover)
        await self._finish(job, "done", None)
        log.info("job %s: готово, %s байт", job.id, final_size)

    def _ensure_allowed(self, job: Job) -> None:
        if host_matches(job.url.raw_host or "", self._storage.banned_domains):
            raise BotError("E-URL-BLOCKED")

    async def _fetch_cover(self, job: Job, info: TrackInfo, tmp: Path) -> Path | None:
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

    def _caption(self, job: Job, info: TrackInfo) -> str:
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
        try:
            await tg_call(
                lambda: self._bot.send_audio(
                    chat_id=job.chat_id,
                    audio=FSInputFile(path, filename=safe_filename(info.artist, info.title)),
                    title=info.title,
                    performer=info.artist,
                    duration=int(duration) if duration else None,
                    thumbnail=FSInputFile(cover) if cover else None,
                    caption=self._caption(job, info),
                    request_timeout=SEND_TIMEOUT_S,
                )
            )
        except TelegramAPIError as exc:
            raise BotError("E-SEND-FAIL", str(exc)) from exc

    async def _finish(self, job: Job, status: str, code: str | None, **params: Any) -> None:
        try:
            await self._storage.update_job(job.id, status=status, error_code=code, finished_at=self._storage.now())
        except Exception:
            log.exception("job %s: не удалось записать результат", job.id)
        if status == "done":
            text = self._i18n.t(job.lang, "status.done")
        elif status == "cancelled" and code is None:
            text = self._i18n.t(job.lang, "status.cancelled")
        else:
            text = self._i18n.error(job.lang, code or "E-INTERNAL", **{**self._error_params(), **params})
        if job.status is not None:
            await job.status.finish(text)

    # --- обслуживание ---

    def cleanup_tmp(self, max_age_s: float | None = STALE_TMP_AGE_S) -> int:
        """SR-DL-04: удаляет каталоги задач старше max_age_s (None — все, кроме активных)."""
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
