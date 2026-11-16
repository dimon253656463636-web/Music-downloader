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
    TrackInfo,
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
    """(identifier, имя файла или None) для ссылок на запись или файл."""
    parts = url.path.split("/")
    if len(parts) < 3 or parts[1] not in ("details", "download") or not _IDENTIFIER_RE.match(parts[2]):
        return None
    file_name = "/".join(p for p in parts[3:] if p) or None
    return parts[2], file_name


def _text(value: Any) -> str | None:
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value if v)
    value = str(value).strip() if value is not None else ""
    return value or None


def _tracks(files: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(все аудиофайлы, треки): производные копии (VBR MP3, Ogg) одного трека отдельными треками не считаются."""
    audio = [f for f in files if is_audio_name(str(f.get("name", "")))]
    originals = [f for f in audio if f.get("source") == "original"]
    return audio, originals or audio


def _pick_single_audio(files: list[dict[str, Any]]) -> dict[str, Any]:
    """Ровно один трек в записи; при наличии берётся его MP3-копия."""
    audio, candidates = _tracks(files)
    if not candidates:
        raise BotError("E-FMT", "no audio files in item")
    if len(candidates) > 1:
        raise BotError("E-SRC-MULTI", f"{len(candidates)} audio files in item")
    original = candidates[0]
    if extension(original["name"]) == "mp3":
        return original
    mp3_derivatives = [
        f for f in audio if f.get("original") == original["name"] and extension(f["name"]) == "mp3"
    ]
    mp3_derivatives.sort(key=lambda f: f.get("format") != "VBR MP3")
    return mp3_derivatives[0] if mp3_derivatives else original


class InternetArchiveAdapter(SourceAdapter):
    name = "archive.org"
    title_key = "sources.archive_org"
    priority = 10
    # Записи принимаются и без лицензии в метаданных; тогда это отмечается в подписи.
    mark_unknown_license = True

    def matches(self, url: URL) -> bool:
        return (url.raw_host or "").lower() in HOSTS and parse_item_url(url) is not None

    async def resolve(self, url: URL, http: SafeHttp) -> TrackInfo:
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

        if file_name:
            entry = next((f for f in files if f.get("name") == file_name), None)
            if entry is None or not is_audio_name(file_name):
                raise BotError("E-FMT", f"file {file_name!r} is not an audio file of the item")
        else:
            entry = _pick_single_audio(files)

        name = str(entry["name"])
        entry_artist = _text(entry.get("artist")) or _text(entry.get("creator"))
        entry_title = _text(entry.get("title"))
        if entry_title or len(_tracks(files)[1]) <= 1:
            artist = entry_artist or _text(item.get("creator"))
            title = entry_title or _text(item.get("title")) or PurePosixPath(name).stem
        else:
            # Файл из альбома без собственных тегов: название записи относится к альбому, а не к треку.
            stem_artist, stem_title = split_artist_title(PurePosixPath(name).stem)
            artist = entry_artist or stem_artist or _text(item.get("creator"))
            title = stem_title
        title = strip_artist_prefix(title, artist)
        size = entry.get("size")
        return TrackInfo(
            url=f"https://archive.org/download/{quote(identifier)}/{quote(name, safe='/')}",
            page_url=f"https://archive.org/details/{identifier}",
            title=title,
            artist=artist,
            license=license_from_url(_text(item.get("licenseurl"))),
            author=artist,
            size=int(size) if str(size or "").isdigit() else None,
            thumbnail_url=f"https://archive.org/services/img/{quote(identifier)}",
        )


adapter = InternetArchiveAdapter()
