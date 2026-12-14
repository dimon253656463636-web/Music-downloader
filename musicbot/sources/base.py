"""Общее для всех источников: данные о треке, шаблон адаптера и разбор имён и лицензий."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from yarl import URL

from ..errors import BotError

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


@dataclass(frozen=True)
class TrackOption:
    """Трек альбома, который можно выбрать. Его ссылка обрабатывается как присланная пользователем."""

    url: str
    title: str
    artist: str | None = None
    duration: float | None = None
    #: Формат и размер исходного файла на площадке, даже если скачиваться будет его готовая MP3-копия.
    format: str | None = None
    size: int | None = None


class TrackChoice(BotError):
    """Ссылка ведёт на альбом: пользователь выбирает из него один трек (SR-SRC-10)."""

    def __init__(self, title: str, options: list[TrackOption]) -> None:
        """Запоминает название альбома и треки в том порядке, в котором их увидит пользователь."""
        super().__init__("E-SRC-MULTI", f"{len(options)} tracks to choose from")
        self.title = title
        self.options = options


class SourceAdapter(ABC):
    """Шаблон источника: новый источник наследует его и реализует matches() и resolve() (SR-SRC-07)."""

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
    def matches(self, url: URL) -> bool:
        """Проверяет, относится ли ссылка к этому источнику."""

    @abstractmethod
    async def resolve(self, url: URL, http: SafeHttp) -> TrackInfo:
        """Возвращает прямую ссылку на аудиофайл и данные о треке.

        Вызывает TrackChoice со списком треков, если ссылка ведёт на альбом.
        """


def extension(name: str) -> str:
    """Возвращает расширение файла в нижнем регистре без точки."""
    return PurePosixPath(name).suffix.lower().lstrip(".")


def is_audio_name(name: str) -> bool:
    """Проверяет по расширению, что это аудиофайл поддерживаемого формата."""
    return extension(name) in AUDIO_EXTENSIONS


def split_artist_title(stem: str) -> tuple[str | None, str | None]:
    """Делит имя файла «Исполнитель - Название» на (исполнитель, название)."""
    stem = stem.replace("_", " ").strip()
    if " - " in stem:
        artist, title = (part.strip() or None for part in stem.split(" - ", 1))
        return artist, title
    return None, stem or None


def strip_artist_prefix(title: str | None, artist: str | None) -> str | None:
    """Убирает из названия повтор исполнителя: «Исполнитель - Трек» → «Трек»."""
    if not title or not artist:
        return title
    for separator in (" - ", " – ", " — "):
        prefix = artist + separator
        if title.lower().startswith(prefix.lower()) and len(title) > len(prefix):
            return title[len(prefix):].strip()
    return title


_CC_RE = re.compile(r"creativecommons\.org/(licenses|publicdomain)/([a-z\-+]+)(?:/([\d.]+))?", re.IGNORECASE)


def license_from_url(url: str | None) -> str | None:
    """Возвращает короткое имя лицензии Creative Commons по её ссылке; для других лицензий — саму ссылку."""
    if not url:
        return None
    match = _CC_RE.search(url)
    if not match:
        return url.strip() or None
    kind, code, version = match.groups()
    if kind.lower() == "publicdomain":
        return "CC0 1.0" if code.lower() == "zero" else "Public Domain"
    return f"CC {code.upper()} {version}" if version else f"CC {code.upper()}"
