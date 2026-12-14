"""Прямая ссылка на аудиофайл (SR-SRC-05). Тип подтверждается заголовком Content-Type и ffprobe при загрузке."""

from __future__ import annotations

from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from yarl import URL

from .base import SourceAdapter, TrackInfo, is_audio_name, split_artist_title

if TYPE_CHECKING:
    from ..net import SafeHttp


class DirectLinkAdapter(SourceAdapter):
    """Источник «прямая ссылка на файл»."""

    name = "direct"
    title_key = "sources.direct"
    priority = 100  # проверяется последним: ссылки на файлы известных сервисов обрабатывают их адаптеры
    mark_unknown_license = True

    def matches(self, url: URL) -> bool:
        """Проверяет, что путь ссылки заканчивается расширением аудиофайла."""
        return is_audio_name(url.path)

    async def resolve(self, url: URL, http: SafeHttp) -> TrackInfo:
        """Возвращает саму ссылку; исполнителя и название берёт из имени файла."""
        artist, title = split_artist_title(PurePosixPath(url.path).stem)
        return TrackInfo(url=str(url), page_url=str(url), title=title, artist=artist, author=artist)


adapter = DirectLinkAdapter()
