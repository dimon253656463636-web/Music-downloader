"""Internet Archive (SR-SRC-01): archive.org/details/ID[/файл] и archive.org/download/ID[/файл].

Используется публичный Metadata API (https://archive.org/metadata/ID).
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from yarl import URL

from ..errors import BotError
from .base import (
    SourceAdapter,
    TrackChoice,
    TrackInfo,
    TrackOption,
    extension,
    is_audio_name,
    license_from_url,
    split_artist_title,
    strip_artist_prefix,
)

if TYPE_CHECKING:
    from ..net import SafeHttp

HOSTS = frozenset({"archive.org", "www.archive.org"})
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def parse_item_url(url: URL) -> tuple[str, str | None] | None:
    """Возвращает (номер записи, имя файла или None) из ссылки или None, если это не запись."""
    parts = url.path.split("/")
    if len(parts) < 3 or parts[1] not in ("details", "download") or not _IDENTIFIER_RE.match(parts[2]):
        return None
    file_name = "/".join(p for p in parts[3:] if p) or None
    return parts[2], file_name


def _text(value: Any) -> str | None:
    """Приводит поле метаданных к строке: списки через запятую, пустое значение — None."""
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value if v)
    value = str(value).strip() if value is not None else ""
    return value or None


def _tracks(files: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Возвращает (все аудиофайлы, отдельные треки) записи.

    Производные копии одного трека (VBR MP3, Ogg) отдельными треками не считаются.
    """
    audio = [f for f in files if is_audio_name(str(f.get("name", "")))]
    originals = [f for f in audio if f.get("source") == "original"]
    return audio, originals or audio


def _with_mp3_copies(tracks: list[dict[str, Any]], audio: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Заменяет каждый трек его готовой MP3-копией, если она есть: её не придётся конвертировать."""
    copies: dict[str, dict[str, Any]] = {}
    for file in audio:
        if file.get("original") and extension(file["name"]) == "mp3":
            # VBR MP3 — лучшая из копий, остальные берутся, только если её нет.
            if file.get("format") == "VBR MP3" or file["original"] not in copies:
                copies[file["original"]] = file
    return [t if extension(t["name"]) == "mp3" else copies.get(t["name"], t) for t in tracks]


def _in_album_order(tracks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Сортирует треки по номеру в альбоме, а если номера есть не у всех или повторяются — по имени файла."""
    numbers = [re.match(r"\d+", str(t.get("track", ""))) for t in tracks]
    if all(numbers) and len({int(n.group()) for n in numbers}) == len(tracks):
        return sorted(tracks, key=lambda t: int(re.match(r"\d+", str(t["track"])).group()))
    # Числа в имени сравниваются как числа: «Track 2» раньше «Track 10».
    return sorted(
        tracks, key=lambda t: [int(p) if p.isdecimal() else p for p in re.split(r"([0-9]+)", str(t["name"]).lower())]
    )


def _seconds(value: Any) -> float | None:
    """Переводит длительность «215.47» или «3:35» в секунды; None — она не указана."""
    try:
        total = 0.0
        for part in str(value).split(":"):
            total = total * 60 + float(part)
    except ValueError:
        return None
    return total if 0 < total < 1_000_000 else None


def _size(entry: dict[str, Any]) -> int | None:
    """Возвращает размер файла в байтах; None — он не указан."""
    size = str(entry.get("size") or "")
    return int(size) if size.isdecimal() else None


def _names(entry: dict[str, Any], item: dict[str, Any], original: dict[str, Any] | None) -> tuple[str | None, str | None]:
    """Возвращает (исполнитель, название) трека.

    original — для трека альбома файл, из которого сделана копия (или сам трек); None — в записи один трек.
    """
    stem = PurePosixPath(str(entry["name"])).stem
    artist = _text(entry.get("artist")) or _text(entry.get("creator"))
    title = _text(entry.get("title"))
    if original is not None:
        # У копии своих тегов может не быть: тогда они берутся у оригинала.
        artist = artist or _text(original.get("artist")) or _text(original.get("creator"))
        title = title or _text(original.get("title"))
    if title or original is None:
        artist = artist or _text(item.get("creator"))
        title = title or _text(item.get("title")) or stem
    else:
        # Трек альбома без тегов: название записи относится к альбому, а не к нему.
        stem_artist, title = split_artist_title(stem)
        artist = artist or stem_artist or _text(item.get("creator"))
    return artist, strip_artist_prefix(title, artist)


class InternetArchiveAdapter(SourceAdapter):
    """Источник Internet Archive."""

    name = "archive.org"
    title_key = "sources.archive_org"
    priority = 10
    # Записи принимаются и без лицензии в метаданных; тогда это отмечается в подписи.
    mark_unknown_license = True

    def matches(self, url: URL) -> bool:
        """Проверяет, что ссылка ведёт на запись или файл archive.org."""
        return (url.raw_host or "").lower() in HOSTS and parse_item_url(url) is not None

    async def resolve(self, url: URL, http: SafeHttp) -> TrackInfo:
        """Находит аудиофайл записи и его данные через Metadata API.

        Вызывает TrackChoice, если в записи несколько треков, а ссылка ведёт на неё целиком.
        """
        parsed = parse_item_url(url)
        if parsed is None:
            raise BotError("E-SRC-UNSUPPORTED", "not an archive.org item url")
        identifier, file_name = parsed

        meta = await http.get_json(f"https://archive.org/metadata/{quote(identifier)}")
        if not isinstance(meta, dict):
            raise BotError("E-DL-FAIL", "unexpected metadata response")
        item = meta.get("metadata") or {}
        files = meta.get("files") or []
        if item.get("mediatype") == "collection":
            raise BotError("E-SRC-MULTI", "collection")
        if not files:
            raise BotError("E-FMT", "item not found or has no files")

        audio, tracks = _tracks(files)
        by_name = {f["name"]: f for f in audio}

        def original_of(entry: dict[str, Any]) -> dict[str, Any] | None:
            """Возвращает оригинал трека альбома; None — в записи только один трек."""
            return by_name.get(entry.get("original"), entry) if len(tracks) > 1 else None

        def file_url(entry: dict[str, Any]) -> str:
            """Возвращает ссылку на файл записи."""
            return f"https://archive.org/download/{quote(identifier)}/{quote(str(entry['name']), safe='/')}"

        if file_name:
            entry = by_name.get(file_name)
            if entry is None:
                raise BotError("E-FMT", f"file {file_name!r} is not an audio file of the item")
        elif not tracks:
            raise BotError("E-FMT", "no audio files in item")
        elif len(tracks) == 1:
            entry = _with_mp3_copies(tracks, audio)[0]
        else:
            options = []
            for entry in _with_mp3_copies(_in_album_order(tracks), audio):
                original = original_of(entry)
                artist, title = _names(entry, item, original)
                length = _seconds(entry.get("length")) or _seconds(original.get("length"))
                options.append(
                    TrackOption(
                        url=file_url(entry),
                        title=title or str(entry["name"]),
                        artist=artist,
                        duration=length,
                        format=extension(str(original["name"])).upper(),
                        size=_size(original),
                    )
                )
            raise TrackChoice(_text(item.get("title")) or identifier, options)

        artist, title = _names(entry, item, original_of(entry))
        return TrackInfo(
            url=file_url(entry),
            page_url=f"https://archive.org/details/{identifier}",
            title=title,
            artist=artist,
            license=license_from_url(_text(item.get("licenseurl"))),
            author=artist,
            size=_size(entry),
            thumbnail_url=f"https://archive.org/services/img/{quote(identifier)}",
        )


adapter = InternetArchiveAdapter()
