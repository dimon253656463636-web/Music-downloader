"""Работа с FFmpeg и ffprobe (SR-CV-01 — SR-CV-09).

Утилиты запускаются без оболочки, аргументы передаются списком, у каждого вызова есть таймаут;
при прерывании задачи процесс принудительно завершается.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from .errors import BotError

log = logging.getLogger(__name__)

# На ноутбуке Windows оставляем приоритет активным приложениям.
_PROCESS_FLAGS = (
    subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
)

#: Лимиты Telegram для миниатюры аудиофайла.
THUMBNAIL_MAX_BYTES = 200 * 1024
THUMBNAIL_MAX_SIDE = 320
FILENAME_MAX_LENGTH = 100
#: Символы, недопустимые в именах файлов Windows.
_FORBIDDEN_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')


@dataclass(frozen=True)
class ProbeResult:
    """Сведения об аудиофайле от ffprobe."""

    format_name: str
    codec: str
    duration: float | None

    @property
    def is_mp3(self) -> bool:
        """Проверяет, что файл уже в MP3 и перекодировать его не нужно (SR-CV-02)."""
        return self.codec == "mp3" and "mp3" in self.format_name.split(",")


async def run_tool(args: list[str], timeout_s: float) -> tuple[int, bytes, bytes]:
    """Запускает внешнюю программу и возвращает (код, stdout, stderr) (SR-CV-06).

    По таймауту или при прерывании задачи процесс принудительно завершается.
    """
    proc = await asyncio.create_subprocess_exec(
        *args,
        creationflags=_PROCESS_FLAGS,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout_s)
    except BaseException:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
        raise
    return proc.returncode or 0, out, err


def safe_filename(artist: str | None, title: str | None) -> str:
    """Возвращает имя «Исполнитель - Название.mp3» без недопустимых символов, до 100 символов (SR-CV-09)."""
    base = " - ".join(p.strip() for p in (artist, title) if p and p.strip()) or "audio"
    base = _FORBIDDEN_CHARS.sub("_", base)
    base = re.sub(r"\s+", " ", base).strip(" .")
    base = base[: FILENAME_MAX_LENGTH - len(".mp3")].rstrip(" .") or "audio"
    return base + ".mp3"


def _tag_args(tags: dict[str, str | None]) -> list[str]:
    """Возвращает аргументы FFmpeg для записи тегов; прежние теги файла удаляются."""
    args = ["-map_metadata", "-1", "-id3v2_version", "3"]
    for key, value in tags.items():
        if value:
            args += ["-metadata", f"{key}={' '.join(value.split())}"]
    return args


class Media:
    """Проверка и конвертация аудио через FFmpeg и ffprobe."""

    def __init__(self, ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe", timeout_s: float = 300) -> None:
        """Запоминает пути к программам и таймаут одного вызова."""
        self._ffmpeg = ffmpeg
        self._ffprobe = ffprobe
        self._timeout_s = timeout_s
        # Один экземпляр Media обслуживает всех работников очереди. Сеть этот замок не занимает.
        self._tool_lock = asyncio.Lock()

    def available(self) -> bool:
        """Проверяет, что FFmpeg и ffprobe установлены."""
        return shutil.which(self._ffmpeg) is not None and shutil.which(self._ffprobe) is not None

    async def probe(self, path: Path) -> ProbeResult:
        """Определяет формат, кодек и длительность файла. Вызывает E-FMT, если это не аудио (SR-CV-07)."""
        args = [
            self._ffprobe, "-v", "error", "-threads", "1", "-print_format", "json", "-select_streams", "a:0",
            "-show_entries", "format=format_name,duration:stream=codec_type,codec_name,duration", str(path),
        ]
        try:
            async with self._tool_lock:
                code, out, err = await run_tool(args, min(self._timeout_s, 60))
        except asyncio.TimeoutError as exc:
            raise BotError("E-FMT", "ffprobe timeout") from exc
        except OSError as exc:
            raise BotError("E-CV-FAIL", f"ffprobe not available: {exc}") from exc
        if code != 0:
            raise BotError("E-FMT", f"ffprobe failed: {err.decode(errors='replace')[:200]}")
        try:
            data = json.loads(out)
        except ValueError as exc:
            raise BotError("E-FMT", "ffprobe output") from exc
        audio = [s for s in data.get("streams", []) if s.get("codec_type") == "audio"]
        if not audio:
            raise BotError("E-FMT", "no audio stream")
        fmt = data.get("format", {})
        duration = None
        for raw in (fmt.get("duration"), audio[0].get("duration")):
            try:
                duration = float(raw)
                break
            except (TypeError, ValueError):
                continue
        return ProbeResult(format_name=str(fmt.get("format_name", "")), codec=str(audio[0].get("codec_name", "")), duration=duration)

    async def _ffmpeg_run(self, args: list[str]) -> None:
        """Запускает FFmpeg. Вызывает E-CV-FAIL при ошибке или таймауте."""
        full = [self._ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-filter_threads", "1", *args]
        try:
            async with self._tool_lock:
                code, _, err = await run_tool(full, self._timeout_s)
        except asyncio.TimeoutError as exc:
            raise BotError("E-CV-FAIL", "ffmpeg timeout") from exc
        except OSError as exc:
            raise BotError("E-CV-FAIL", f"ffmpeg not available: {exc}") from exc
        if code != 0:
            raise BotError("E-CV-FAIL", f"ffmpeg exit {code}: {err.decode(errors='replace')[-300:]}")

    async def _encode(self, src: Path, dst: Path, audio_codec: list[str], tags: dict[str, str | None], cover: Path | None) -> None:
        """Создаёт MP3 с тегами и обложкой; если обложку встроить не удалось, повторяет без неё."""

        def build(with_cover: bool) -> list[str]:
            """Собирает аргументы FFmpeg с обложкой или без неё."""
            # FFmpeg сбрасывает параметры кодека после каждого входа и выхода.
            args = ["-threads", "1", "-i", str(src)]
            if with_cover:
                args += ["-threads", "1", "-i", str(cover)]
            args += ["-map", "0:a:0"]
            if with_cover:
                args += ["-map", "1:v:0", "-c:v", "copy", "-disposition:v", "attached_pic"]
            return args + audio_codec + _tag_args(tags) + ["-threads", "1", "-f", "mp3", str(dst)]

        if cover is not None:
            try:
                await self._ffmpeg_run(build(True))
                return
            except BotError as exc:
                log.warning("Не удалось встроить обложку, продолжаю без неё: %s", exc)
        await self._ffmpeg_run(build(False))

    async def to_mp3(self, src: Path, dst: Path, bitrate: str, tags: dict[str, str | None], cover: Path | None = None) -> None:
        """Конвертирует аудио в MP3 с постоянным битрейтом (SR-CV-03)."""
        await self._encode(src, dst, ["-c:a", "libmp3lame", "-b:a", bitrate], tags, cover)

    async def retag_mp3(self, src: Path, dst: Path, tags: dict[str, str | None], cover: Path | None = None) -> None:
        """Записывает в MP3 теги и обложку без перекодирования (SR-CV-02, SR-CV-08)."""
        await self._encode(src, dst, ["-c:a", "copy"], tags, cover)

    async def make_thumbnail(self, src: Path, dst: Path) -> bool:
        """Уменьшает картинку до JPEG 320×320 и 200 КБ — лимит Telegram; False — не удалось (SR-CV-08)."""
        scale = f"scale=w={THUMBNAIL_MAX_SIDE}:h={THUMBNAIL_MAX_SIDE}:force_original_aspect_ratio=decrease"
        # Качество снижается (чем больше число, тем хуже), пока файл не уложится в лимит.
        for quality in ("3", "6", "10", "20"):
            try:
                await self._ffmpeg_run([
                    "-threads", "1", "-i", str(src), "-vf", scale, "-frames:v", "1",
                    "-q:v", quality, "-threads", "1", "-update", "1", "-f", "image2", str(dst),
                ])
            except BotError as exc:
                log.debug("Миниатюра не создана: %s", exc)
                return False
            if dst.stat().st_size <= THUMBNAIL_MAX_BYTES:
                return True
        dst.unlink(missing_ok=True)
        return False
