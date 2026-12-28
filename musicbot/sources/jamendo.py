"""Jamendo (SR-SRC-03): страница трека www.jamendo.com/track/ID или альбома /album/ID.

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
from .base import SourceAdapter, TrackChoice, TrackInfo, TrackOption, license_from_url

if TYPE_CHECKING:
    from ..config import Settings
    from ..net import SafeHttp

API_URL = URL("https://api.jamendo.com/v3.0/tracks/")
HOSTS = frozenset({"jamendo.com", "www.jamendo.com"})
_PATH_RE = re.compile(r"^/(?:[a-z]{2}/)?(track|album|playlist|list)/(\d+)", re.IGNORECASE)
_API_OK = frozenset({"success", "succeed"})
#: Сколько раз спросить API, прежде чем считать трек ненайденным.
EMPTY_RESULT_ATTEMPTS = 3
#: Сколько треков альбома запрашивать: наибольшее, что разрешает API.
ALBUM_LIMIT = 200


def parse_page_url(url: URL) -> tuple[str, str] | None:
    """Возвращает (тип страницы, номер) из ссылки на трек, альбом или плейлист, иначе None."""
    if (url.raw_host or "").lower() not in HOSTS:
        return None
    match = _PATH_RE.match(url.path)
    return (match.group(1).lower(), match.group(2)) if match else None


def _text(value: Any) -> str | None:
    """Приводит поле ответа к строке; пустое значение — None."""
    value = str(value).strip() if value is not None else ""
    return value or None


class JamendoAdapter(SourceAdapter):
    """Источник Jamendo."""

    name = "jamendo"
    title_key = "sources.jamendo"
    priority = 10
    retry_delay_s = 1.0

    def __init__(self) -> None:
        """Создаёт адаптер без ключа; ключ передаёт setup()."""
        self._client_id = ""

    def setup(self, settings: Settings) -> bool:
        """Запоминает ключ API; False — ключа нет, источник отключён."""
        self._client_id = settings.jamendo_client_id
        return bool(self._client_id)

    def matches(self, url: URL) -> bool:
        """Проверяет, что это страница трека, альбома или плейлиста Jamendo."""
        return parse_page_url(url) is not None

    async def _fetch_tracks(self, http: SafeHttp, **selection: str) -> list[dict[str, Any]]:
        """Запрашивает треки по условию (id или album_id).

        Вызывает E-FMT, если ничего не найдено, и E-DL-FAIL при ошибке API.
        """
        query = API_URL.with_query(
            client_id=self._client_id,
            format="json",
            audiodlformat="mp32",
            include="licenses",
            imagesize="300",
            **selection,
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
            if not isinstance(headers, dict):
                raise BotError("E-DL-FAIL", "invalid Jamendo headers")
            if headers.get("status") not in _API_OK:
                raise BotError("E-DL-FAIL", f"jamendo api error {headers.get('code')}: {headers.get('error_message')}")
            results = data.get("results") or []
            if not isinstance(results, list):
                raise BotError("E-DL-FAIL", "invalid Jamendo results")
            if results:
                return results
        raise BotError("E-FMT", f"jamendo {selection} not found")

    def _only_track(self, tracks: list[dict[str, Any]]) -> dict[str, Any]:
        """Возвращает трек сингла; для альбома вызывает TrackChoice с треками, которые разрешено скачивать."""
        if len(tracks) == 1:
            return tracks[0]
        allowed = [t for t in tracks if t.get("audiodownload_allowed")]
        if not allowed:
            raise BotError("E-SRC-NO-DOWNLOAD", "no downloadable tracks in the album")
        allowed.sort(key=lambda t: int(t.get("position") or 0))
        options = [
            TrackOption(
                url=f"https://www.jamendo.com/track/{t['id']}",
                title=_text(t.get("name")) or f"Track {t['id']}",
                artist=_text(t.get("artist_name")),
                duration=float(t.get("duration") or 0) or None,
                format="MP3",  # в этом формате Jamendo отдаёт файл; размер API не сообщает
            )
            for t in allowed
        ]
        raise TrackChoice(_text(allowed[0].get("album_name")) or "Jamendo", options)

    async def resolve(self, url: URL, http: SafeHttp) -> TrackInfo:
        """Возвращает данные трека из API.

        Вызывает TrackChoice для альбома, E-SRC-MULTI для плейлиста и E-SRC-NO-DOWNLOAD,
        если автор запретил скачивание.
        """
        parsed = parse_page_url(url)
        if parsed is None:
            raise BotError("E-SRC-UNSUPPORTED", "not a jamendo url")
        kind, item_id = parsed
        if kind == "track":
            track = (await self._fetch_tracks(http, id=item_id, type="single albumtrack"))[0]
        elif kind == "album":
            track = self._only_track(await self._fetch_tracks(http, album_id=item_id, limit=str(ALBUM_LIMIT)))
        else:
            raise BotError("E-SRC-MULTI", f"jamendo {kind}")

        download = _text(track.get("audiodownload"))
        if not track.get("audiodownload_allowed") or not download:
            raise BotError("E-SRC-NO-DOWNLOAD", f"jamendo track {item_id}: download not allowed")
        artist = _text(track.get("artist_name"))
        return TrackInfo(
            url=download,
            page_url=_text(track.get("shareurl")) or f"https://www.jamendo.com/track/{track.get('id', item_id)}",
            title=_text(track.get("name")),
            artist=artist,
            license=license_from_url(_text(track.get("license_ccurl"))),
            author=artist,
            thumbnail_url=_text(track.get("image")) or _text(track.get("album_image")),
            # Хранилище Jamendo отдаёт MP3 с Content-Type: text/html (проверено 11.11.2026).
            check_content_type=False,
        )


adapter = JamendoAdapter()
