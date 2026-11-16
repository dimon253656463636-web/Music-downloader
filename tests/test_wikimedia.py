import pytest
from yarl import URL

from musicbot.errors import BotError
from musicbot.sources.wikimedia import WikimediaCommonsAdapter, file_name_from_url

# Сокращённый ответ MediaWiki API (formatversion=2) для File:Gymnopedie No. 1..ogg.
GYMNOPEDIE = {
    "query": {
        "pages": [
            {
                "title": "File:Gymnopedie No. 1..ogg",
                "imageinfo": [
                    {
                        "size": 6502597,
                        "url": "https://upload.wikimedia.org/wikipedia/commons/b/b7/Gymnopedie_No._1..ogg?utm_source=commons.wikimedia.org",
                        "descriptionurl": "https://commons.wikimedia.org/wiki/File:Gymnopedie_No._1..ogg",
                        "mime": "application/ogg",
                        "extmetadata": {
                            "ObjectName": {"value": "Gymnopedie No. 1."},
                            "Artist": {"value": '<a href="//commons.wikimedia.org/wiki/User:T" title="User:T">Teknopazzo</a> &amp; co'},
                            "LicenseShortName": {"value": "CC0"},
                        },
                    }
                ],
            }
        ]
    }
}

MISSING = {"query": {"pages": [{"title": "File:Nope.ogg", "missing": True}]}}

VIDEO = {
    "query": {"pages": [{"imageinfo": [{"url": "https://upload.wikimedia.org/x.ogg", "mime": "video/ogg", "extmetadata": {}}]}]}
}


class StubHttp:
    def __init__(self, response):
        self.response = response
        self.requested = []

    async def get_json(self, url, **_):
        self.requested.append(URL(url))
        return self.response


@pytest.mark.parametrize(
    "link,name",
    [
        ("https://commons.wikimedia.org/wiki/File:Gymnopedie_No._1..ogg", "Gymnopedie No. 1..ogg"),
        ("https://commons.m.wikimedia.org/wiki/File:A_b.flac", "A b.flac"),
        ("https://ru.wikipedia.org/wiki/%D0%A4%D0%B0%D0%B9%D0%BB:Song.oga", "Song.oga"),
        ("https://commons.wikimedia.org/w/index.php?title=File:Song.wav&oldid=1", "Song.wav"),
        ("https://upload.wikimedia.org/wikipedia/commons/b/b7/Gymnopedie_No._1..ogg", "Gymnopedie No. 1..ogg"),
        ("https://upload.wikimedia.org/wikipedia/commons/transcoded/b/b7/Song.flac/Song.flac.mp3", "Song.flac"),
    ],
)
def test_file_name_from_url(link, name):
    assert file_name_from_url(URL(link)) == name


@pytest.mark.parametrize(
    "link",
    [
        "https://commons.wikimedia.org/wiki/File:Picture.jpg",
        "https://commons.wikimedia.org/wiki/Main_Page",
        "https://upload.wikimedia.org/wikipedia/en/b/b7/Local_fair_use.ogg",  # локальные файлы Википедии — не Commons
        "https://en.wikipedia.org/wiki/Erik_Satie",
    ],
)
def test_not_commons_audio(link):
    assert file_name_from_url(URL(link)) is None


async def test_resolve_commons_file():
    http = StubHttp(GYMNOPEDIE)
    info = await WikimediaCommonsAdapter().resolve(URL("https://commons.wikimedia.org/wiki/File:Gymnopedie_No._1..ogg"), http)
    assert http.requested[0].host == "commons.wikimedia.org"
    assert http.requested[0].query["titles"] == "File:Gymnopedie No. 1..ogg"
    assert info.url == "https://upload.wikimedia.org/wikipedia/commons/b/b7/Gymnopedie_No._1..ogg"
    assert info.page_url == "https://commons.wikimedia.org/wiki/File:Gymnopedie_No._1..ogg"
    assert info.title == "Gymnopedie No. 1."
    assert info.artist == "Teknopazzo & co"
    assert info.license == "CC0"
    assert info.size == 6502597


async def test_missing_file():
    with pytest.raises(BotError) as err:
        await WikimediaCommonsAdapter().resolve(URL("https://commons.wikimedia.org/wiki/File:Nope.ogg"), StubHttp(MISSING))
    assert err.value.code == "E-FMT"


async def test_video_rejected():
    with pytest.raises(BotError) as err:
        await WikimediaCommonsAdapter().resolve(URL("https://commons.wikimedia.org/wiki/File:Clip.ogg"), StubHttp(VIDEO))
    assert err.value.code == "E-FMT"
