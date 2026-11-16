import pytest
from yarl import URL

from musicbot.config import Settings
from musicbot.errors import BotError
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
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requested = []

    async def get_json(self, url, **_):
        self.requested.append(URL(url))
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]


def adapter(client_id="secret-id"):
    a = JamendoAdapter()
    a.retry_delay_s = 0
    a.setup(Settings(bot_token="x", jamendo_client_id=client_id))
    return a


EMPTY = {"headers": {"status": "success", "code": 0, "results_count": 0}, "results": []}


def test_parse_page_url():
    assert parse_page_url(URL("https://www.jamendo.com/track/1886257/sunny-day")) == ("track", "1886257")
    assert parse_page_url(URL("https://jamendo.com/en/track/12")) == ("track", "12")
    assert parse_page_url(URL("https://www.jamendo.com/album/55/name")) == ("album", "55")
    assert parse_page_url(URL("https://www.jamendo.com/artist/7/name")) is None
    assert parse_page_url(URL("https://example.com/track/1")) is None


def test_disabled_without_client_id():
    assert not JamendoAdapter().setup(Settings(bot_token="x"))
    names = [a.name for a in SourceRegistry.discover(Settings(bot_token="x")).adapters]
    assert "jamendo" not in names
    assert names[-1] == "direct"
    names = [a.name for a in SourceRegistry.discover(Settings(bot_token="x", jamendo_client_id="id")).adapters]
    assert {"archive.org", "jamendo", "wikimedia", "direct"} == set(names)


async def test_resolve_track():
    http = StubHttp(TRACK)
    info = await adapter().resolve(URL("https://www.jamendo.com/track/1886257/sunny-day"), http)
    query = http.requested[0].query
    assert query["client_id"] == "secret-id" and query["id"] == "1886257" and query["audiodlformat"] == "mp32"
    assert info.url == "https://prod-1.storage.jamendo.com/download/track/1886257/mp32/"
    assert info.page_url == "https://www.jamendo.com/track/1886257"
    assert (info.artist, info.title, info.license) == ("Some Artist", "Sunny Day", "CC BY-SA 3.0")
    assert info.thumbnail_url.startswith("https://usercontent.jamendo.com/")
    assert info.check_content_type is False


async def test_album_is_multi():
    with pytest.raises(BotError) as err:
        await adapter().resolve(URL("https://www.jamendo.com/album/55/name"), StubHttp(TRACK))
    assert err.value.code == "E-SRC-MULTI"


async def test_download_not_allowed():
    track = {**TRACK, "results": [{**TRACK["results"][0], "audiodownload_allowed": False, "audiodownload": ""}]}
    with pytest.raises(BotError) as err:
        await adapter().resolve(URL("https://www.jamendo.com/track/1886257"), StubHttp(track))
    assert err.value.code == "E-SRC-NO-DOWNLOAD"


async def test_api_error():
    failed = {"headers": {"status": "failed", "code": 5, "error_message": "Invalid Client Id"}, "results": []}
    with pytest.raises(BotError) as err:
        await adapter().resolve(URL("https://www.jamendo.com/track/1"), StubHttp(failed))
    assert err.value.code == "E-DL-FAIL"
    assert "secret-id" not in str(err.value)


async def test_track_not_found_after_retries():
    http = StubHttp(EMPTY)
    with pytest.raises(BotError) as err:
        await adapter().resolve(URL("https://www.jamendo.com/track/1"), http)
    assert err.value.code == "E-FMT"
    assert len(http.requested) == 3


async def test_spurious_empty_answer_is_retried():
    http = StubHttp(EMPTY, TRACK)
    info = await adapter().resolve(URL("https://www.jamendo.com/track/1886257"), http)
    assert info.title == "Sunny Day"
    assert len(http.requested) == 2
