"""Jamendo (SR-SRC-03): страница трека www.jamendo.com/track/ID.

Jamendo API v3.0 (https://developer.jamendo.com/v3.0/tracks) с ключом JAMENDO_CLIENT_ID; без ключа адаптер отключён.
Условия API: только некоммерческое использование, скачивание — лишь для треков с audiodownload_allowed,
в подписи — автор и ссылка на страницу трека на Jamendo.
"""

from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING, Any

from yarl import URL

from ..errors import BotError
from .base import SourceAdapter, TrackInfo, license_from_url

if TYPE_CHECKING:
    from ..config import Settings
    from ..net import SafeHttp

API_URL = URL("https://api.jamendo.com/v3.0/tracks/")
HOSTS = frozenset({"jamendo.com", "www.jamendo.com"})
_PATH_RE = re.compile(r"^/(?:[a-z]{2}/)?(track|album|playlist|list)/(\d+)", re.IGNORECASE)
_API_OK = frozenset({"success", "succeed"})
EMPTY_RESULT_ATTEMPTS = 3


def parse_page_url(url: URL) -> tuple[str, str] | None:
    """(тип страницы, id) для ссылок на трек, альбом или плейлист."""
    if (url.raw_host or "").lower() not in HOSTS:
        return None
    match = _PATH_RE.match(url.path)
    return (match.group(1).lower(), match.group(2)) if match else None


def _text(value: Any) -> str | None:
    value = str(value).strip() if value is not None else ""
    return value or None


class JamendoAdapter(SourceAdapter):
    name = "jamendo"
    title_key = "sources.jamendo"
    priority = 10
    retry_delay_s = 1.0

    def __init__(self) -> None:
        self._client_id = ""

    def setup(self, settings: Settings) -> bool:
        self._client_id = settings.jamendo_client_id
        return bool(self._client_id)

    def matches(self, url: URL) -> bool:
        return parse_page_url(url) is not None

    async def _fetch_track(self, item_id: str, http: SafeHttp) -> dict[str, Any]:
        query = API_URL.with_query(
            client_id=self._client_id,
            format="json",
            id=item_id,
            audiodlformat="mp32",
            include="licenses",
            imagesize="300",
        )
        # API иногда отвечает «success» без результатов для существующего трека (наблюдалось 11.11.2026),
        # поэтому пустой ответ повторяется, прежде чем считать трек ненайденным.
        for attempt in range(EMPTY_RESULT_ATTEMPTS):
            if attempt:
                await asyncio.sleep(self.retry_delay_s)
            data = await http.get_json(query)
            if not isinstance(data, dict):
                raise BotError("E-DL-FAIL", "unexpected jamendo response")
            headers = data.get("headers") or {}
            if headers.get("status") not in _API_OK:
                raise BotError("E-DL-FAIL", f"jamendo api error {headers.get('code')}: {headers.get('error_message')}")
            results = data.get("results") or []
            if results:
                return results[0]
        raise BotError("E-FMT", f"jamendo track {item_id} not found")

    async def resolve(self, url: URL, http: SafeHttp) -> TrackInfo:
        parsed = parse_page_url(url)
        if parsed is None:
            raise BotError("E-SRC-UNSUPPORTED", "not a jamendo url")
        kind, item_id = parsed
        if kind != "track":
            raise BotError("E-SRC-MULTI", f"jamendo {kind}")

        track = await self._fetch_track(item_id, http)
        download = _text(track.get("audiodownload"))
        if not track.get("audiodownload_allowed") or not download:
            raise BotError("E-SRC-NO-DOWNLOAD", f"jamendo track {item_id}: download not allowed")
        artist = _text(track.get("artist_name"))
        return TrackInfo(
            url=download,
            page_url=_text(track.get("shareurl")) or f"https://www.jamendo.com/track/{item_id}",
            title=_text(track.get("name")),
            artist=artist,
            license=license_from_url(_text(track.get("license_ccurl"))),
            author=artist,
            thumbnail_url=_text(track.get("image")) or _text(track.get("album_image")),
            # Хранилище Jamendo отдаёт MP3 с Content-Type: text/html (проверено 11.11.2026).
            check_content_type=False,
        )


adapter = JamendoAdapter()
