"""Wikimedia Commons (SR-SRC-04): страницы файлов и прямые ссылки upload.wikimedia.org.

Используется MediaWiki API (https://commons.wikimedia.org/w/api.php). Файлы ищутся только на Commons,
где весь контент под свободными лицензиями; ссылки на страницы файлов в Википедии тоже ведут на Commons.
"""

from __future__ import annotations

import html
import re
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any

from yarl import URL

from ..errors import BotError
from .base import SourceAdapter, TrackInfo, is_audio_name, license_from_url

if TYPE_CHECKING:
    from ..net import SafeHttp

API_URL = URL("https://commons.wikimedia.org/w/api.php")
COMMONS_HOSTS = frozenset({"commons.wikimedia.org", "commons.m.wikimedia.org"})
UPLOAD_HOST = "upload.wikimedia.org"
_TAG_RE = re.compile(r"<[^>]+>")
AUTHOR_MAX = 200


def file_name_from_url(url: URL) -> str | None:
    """Возвращает имя аудиофайла Commons из ссылки или None, если ссылка не на аудиофайл."""
    host = (url.raw_host or "").lower()
    parts = [p for p in url.path.split("/") if p]
    name: str | None = None
    if host in COMMONS_HOSTS or host.endswith(".wikipedia.org"):
        title = None
        if len(parts) >= 2 and parts[0] == "wiki":
            title = "/".join(parts[1:])
        elif url.path.endswith("/index.php"):
            title = url.query.get("title")
        if title and ":" in title:
            name = title.split(":", 1)[1]
    elif host == UPLOAD_HOST and len(parts) >= 5 and parts[:2] == ["wikipedia", "commons"]:
        # /wikipedia/commons/b/b7/Имя.ogg и /wikipedia/commons/transcoded/b/b7/Имя.ogg/Имя.ogg.mp3
        name = parts[5] if parts[2] == "transcoded" and len(parts) >= 6 else parts[4]
    if not name:
        return None
    name = name.replace("_", " ").strip()
    return name if is_audio_name(name) else None


def _plain(value: Any) -> str | None:
    """Возвращает значение extmetadata без HTML-разметки."""
    if isinstance(value, dict):
        value = value.get("value")
    if not value:
        return None
    text = " ".join(html.unescape(_TAG_RE.sub(" ", str(value))).split())
    return text[:AUTHOR_MAX] or None


class WikimediaCommonsAdapter(SourceAdapter):
    """Источник Wikimedia Commons."""

    name = "wikimedia"
    title_key = "sources.wikimedia"
    priority = 10
    mark_unknown_license = True

    def matches(self, url: URL) -> bool:
        """Проверяет, что ссылка ведёт на аудиофайл Commons."""
        return file_name_from_url(url) is not None

    async def resolve(self, url: URL, http: SafeHttp) -> TrackInfo:
        """Находит файл и его данные через MediaWiki API. Вызывает E-FMT, если файла нет или это не аудио."""
        name = file_name_from_url(url)
        if name is None:
            raise BotError("E-SRC-UNSUPPORTED", "not a Commons audio file url")
        query = API_URL.with_query(
            action="query",
            format="json",
            formatversion="2",
            prop="imageinfo",
            iiprop="url|size|mime|extmetadata",
            iiextmetadatafilter="ObjectName|Artist|LicenseShortName|LicenseUrl",
            titles=f"File:{name}",
        )
        data = await http.get_json(query)
        pages = (data.get("query") or {}).get("pages") if isinstance(data, dict) else None
        page = pages[0] if pages else None
        info = (page or {}).get("imageinfo") or []
        if not page or page.get("missing") or not info:
            raise BotError("E-FMT", f"file {name!r} not found on Commons")
        info = info[0]
        mime = str(info.get("mime", "")).lower()
        if not (mime.startswith("audio/") or mime == "application/ogg"):
            raise BotError("E-FMT", f"mime {mime}")
        meta = info.get("extmetadata") or {}
        author = _plain(meta.get("Artist"))
        license_name = _plain(meta.get("LicenseShortName")) or license_from_url(_plain(meta.get("LicenseUrl")))
        size = info.get("size")
        return TrackInfo(
            url=str(URL(info["url"]).with_query(None)),
            page_url=info.get("descriptionurl") or f"https://commons.wikimedia.org/wiki/File:{name.replace(' ', '_')}",
            title=_plain(meta.get("ObjectName")) or PurePosixPath(name).stem,
            artist=author,
            license=license_name,
            author=author,
            size=size if isinstance(size, int) else None,
        )


adapter = WikimediaCommonsAdapter()
