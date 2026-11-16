from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from yarl import URL

if TYPE_CHECKING:
    from ..config import Settings
    from ..net import SafeHttp

#: Форматы, которые принимаются по ссылке; всё, кроме MP3, конвертируется через FFmpeg.
AUDIO_EXTENSIONS = frozenset(
    {"mp3", "ogg", "oga", "opus", "flac", "m4a", "aac", "wav", "aif", "aiff", "wma", "shn", "ape", "wv"}
)


@dataclass
class TrackInfo:
    """Единый набор данных от адаптера (SR-SRC-06)."""

    url: str
    page_url: str
    title: str | None = None
    artist: str | None = None
    license: str | None = None
    author: str | None = None
    size: int | None = None
    thumbnail_url: str | None = None
    #: Проверять заголовок Content-Type при загрузке. Отключается для источников, которые отдают
    #: аудио с неверным типом (Jamendo: text/html); содержимое всё равно проверяет ffprobe.
    check_content_type: bool = True


class SourceAdapter(ABC):
    #: Идентификатор источника в базе и статистике.
    name: str = ""
    #: Ключ описания источника в каталоге сообщений (раздел [sources]).
    title_key: str = ""
    #: Чем меньше, тем раньше адаптер проверяется в реестре.
    priority: int = 50
    #: Сообщать в подписи, что лицензия не указана (SR-SRC-09).
    mark_unknown_license: bool = False

    def setup(self, settings: Settings) -> bool:
        """Получает настройки при запуске; False — адаптер отключён (например, нет ключа API)."""
        return True

    @abstractmethod
    def matches(self, url: URL) -> bool: ...

    @abstractmethod
    async def resolve(self, url: URL, http: SafeHttp) -> TrackInfo: ...


def extension(name: str) -> str:
    return PurePosixPath(name).suffix.lower().lstrip(".")


def is_audio_name(name: str) -> bool:
    return extension(name) in AUDIO_EXTENSIONS


def split_artist_title(stem: str) -> tuple[str | None, str | None]:
    """Имя файла «Исполнитель - Название» → (исполнитель, название)."""
    stem = stem.replace("_", " ").strip()
    if " - " in stem:
        artist, title = (part.strip() or None for part in stem.split(" - ", 1))
        return artist, title
    return None, stem or None


def strip_artist_prefix(title: str | None, artist: str | None) -> str | None:
    """«Исполнитель - Трек» → «Трек», если исполнитель уже известен отдельно."""
    if not title or not artist:
        return title
    for separator in (" - ", " – ", " — "):
        prefix = artist + separator
        if title.lower().startswith(prefix.lower()) and len(title) > len(prefix):
            return title[len(prefix):].strip()
    return title


_CC_RE = re.compile(r"creativecommons\.org/(licenses|publicdomain)/([a-z\-+]+)(?:/([\d.]+))?", re.IGNORECASE)


def license_from_url(url: str | None) -> str | None:
    """Короткое название лицензии Creative Commons по её URL; иначе сам URL."""
    if not url:
        return None
    match = _CC_RE.search(url)
    if not match:
        return url.strip() or None
    kind, code, version = match.groups()
    if kind.lower() == "publicdomain":
        return "CC0 1.0" if code.lower() == "zero" else "Public Domain"
    return f"CC {code.upper()} {version}" if version else f"CC {code.upper()}"
