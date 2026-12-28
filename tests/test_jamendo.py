"""Источник Jamendo: ключ API, данные трека, запрет скачивания и ошибки API."""

import pytest
from yarl import URL

from musicbot.config import Settings
from musicbot.errors import BotError
from musicbot.sources.base import TrackChoice
from musicbot.sources.jamendo import JamendoAdapter, parse_page_url
from musicbot.sources.registry import SourceRegistry

# Ответ Jamendo API v3.0 /tracks (поля сверены с живым API 11.11.2026).
TRACK = {
    "headers": {"status": "success", "code": 0, "error_message": "", "warnings": "", "results_count": 1},
    "results": [
        {
            "id": "1886257",
            "name": "Sunny Day",
            "artist_name": "Some Artist",
            "duration": 180,
            "license_ccurl": "http://creativecommons.org/licenses/by-sa/3.0/",
            "image": "https://usercontent.jamendo.com/?type=album&id=1&width=300",
            "audiodownload": "https://prod-1.storage.jamendo.com/download/track/1886257/mp32/",
            "audiodownload_allowed": True,
            "shareurl": "https://www.jamendo.com/track/1886257",
        }
    ],
}


class StubHttp:
    """Заглушка HTTP-клиента: возвращает заранее заданный ответ API и запоминает запросы."""

    def __init__(self, *responses):
        """Запоминает ответы: они выдаются по очереди, последний повторяется."""
        self.responses = list(responses)
        self.requested = []

    async def get_json(self, url, **_):
        """Записывает адрес запроса и возвращает следующий ответ."""
        self.requested.append(URL(url))
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]


def adapter(client_id="secret-id"):
    """Создаёт адаптер с тестовым ключом и без пауз между повторами."""
    a = JamendoAdapter()
    a.retry_delay_s = 0
    a.setup(Settings(bot_token="x", jamendo_client_id=client_id))
    return a


EMPTY = {"headers": {"status": "success", "code": 0, "results_count": 0}, "results": []}


@pytest.mark.unit
def test_parse_page_url():
    """Ссылки Jamendo → различаются отдельный трек, альбом и плейлист"""
    assert parse_page_url(URL("https://www.jamendo.com/track/1886257/sunny-day")) == ("track", "1886257")
    assert parse_page_url(URL("https://jamendo.com/en/track/12")) == ("track", "12")
    assert parse_page_url(URL("https://www.jamendo.com/album/55/name")) == ("album", "55")
    assert parse_page_url(URL("https://www.jamendo.com/artist/7/name")) is None
    assert parse_page_url(URL("https://example.com/track/1")) is None


@pytest.mark.integration
def test_disabled_without_client_id():
    """Нет ключа Jamendo → источник отключён"""
    assert not JamendoAdapter().setup(Settings(bot_token="x"))
    names = [a.name for a in SourceRegistry.discover(Settings(bot_token="x")).adapters]
    assert "jamendo" not in names
    assert names[-1] == "direct"
    names = [a.name for a in SourceRegistry.discover(Settings(bot_token="x", jamendo_client_id="id")).adapters]
    assert {"archive.org", "jamendo", "wikimedia", "direct"} == set(names)


@pytest.mark.unit
async def test_resolve_track():
    """Ответ Jamendo о треке → получены ссылка, название, исполнитель, лицензия и обложка"""
    http = StubHttp(TRACK)
    info = await adapter().resolve(URL("https://www.jamendo.com/track/1886257/sunny-day"), http)
    query = http.requested[0].query
    assert query["client_id"] == "secret-id" and query["id"] == "1886257" and query["audiodlformat"] == "mp32"
    assert info.url == "https://prod-1.storage.jamendo.com/download/track/1886257/mp32/"
    assert info.page_url == "https://www.jamendo.com/track/1886257"
    assert (info.artist, info.title, info.license) == ("Some Artist", "Sunny Day", "CC BY-SA 3.0")
    assert info.thumbnail_url.startswith("https://usercontent.jamendo.com/")
    assert info.check_content_type is False


def album(*allowed):
    """Собирает ответ API об альбоме в обратном порядке треков; allowed — можно ли скачивать каждый."""
    tracks = [
        {**TRACK["results"][0], "id": str(n), "name": f"Song {n}", "position": n, "album_name": "Best", "audiodownload_allowed": ok}
        for n, ok in enumerate(allowed, 1)
    ]
    return {**TRACK, "results": tracks[::-1]}


@pytest.mark.unit
async def test_album_offers_its_tracks():
    """В альбоме есть запрет на скачивание части треков → показаны только разрешённые треки в правильном порядке"""
    http = StubHttp(album(True, False, True))
    with pytest.raises(TrackChoice) as choice:
        await adapter().resolve(URL("https://www.jamendo.com/album/55/name"), http)
    assert http.requested[0].query["album_id"] == "55" and "id" not in http.requested[0].query
    assert choice.value.title == "Best"
    assert [(o.title, o.url, o.duration) for o in choice.value.options] == [
        ("Song 1", "https://www.jamendo.com/track/1", 180.0),
        ("Song 3", "https://www.jamendo.com/track/3", 180.0),
    ]
    assert {(o.format, o.size) for o in choice.value.options} == {("MP3", None)}  # размер API не сообщает


@pytest.mark.unit
async def test_single_track_album_is_downloaded_at_once():
    """Альбом из одного трека → сразу выбран единственный трек"""
    info = await adapter().resolve(URL("https://www.jamendo.com/album/55/name"), StubHttp(TRACK))
    assert info.title == "Sunny Day"


@pytest.mark.unit
async def test_album_without_downloads_is_refused():
    """Весь альбом закрыт для скачивания → отказ по ограничению автора"""
    with pytest.raises(BotError) as err:
        await adapter().resolve(URL("https://www.jamendo.com/album/55/name"), StubHttp(album(False, False)))
    assert err.value.code == "E-SRC-NO-DOWNLOAD"


@pytest.mark.unit
async def test_playlist_is_refused():
    """Ссылка на плейлист → бот отклоняет загрузку подборки"""
    with pytest.raises(BotError) as err:
        await adapter().resolve(URL("https://www.jamendo.com/playlist/55/name"), StubHttp(TRACK))
    assert err.value.code == "E-SRC-MULTI"


@pytest.mark.unit
async def test_download_not_allowed():
    """Автор запретил скачивание трека → загрузка отклонена"""
    track = {**TRACK, "results": [{**TRACK["results"][0], "audiodownload_allowed": False, "audiodownload": ""}]}
    with pytest.raises(BotError) as err:
        await adapter().resolve(URL("https://www.jamendo.com/track/1886257"), StubHttp(track))
    assert err.value.code == "E-SRC-NO-DOWNLOAD"


@pytest.mark.unit
async def test_api_error():
    """Jamendo вернул ошибку → сообщение о сбое без раскрытия ключа доступа"""
    failed = {"headers": {"status": "failed", "code": 5, "error_message": "Invalid Client Id"}, "results": []}
    with pytest.raises(BotError) as err:
        await adapter().resolve(URL("https://www.jamendo.com/track/1"), StubHttp(failed))
    assert err.value.code == "E-DL-FAIL"
    assert "secret-id" not in str(err.value)


@pytest.mark.unit
async def test_track_not_found_after_retries():
    """Три пустых ответа Jamendo → поиск завершён, аудио не найдено"""
    http = StubHttp(EMPTY)
    with pytest.raises(BotError) as err:
        await adapter().resolve(URL("https://www.jamendo.com/track/1"), http)
    assert err.value.code == "E-FMT"
    assert len(http.requested) == 3


@pytest.mark.unit
async def test_spurious_empty_answer_is_retried():
    """Первый ответ пуст → после повтора трек найден"""
    http = StubHttp(EMPTY, TRACK)
    info = await adapter().resolve(URL("https://www.jamendo.com/track/1886257"), http)
    assert info.title == "Sunny Day"
    assert len(http.requested) == 2
