"""Источник Wikimedia Commons: виды ссылок, автор и лицензия, отказ для видео."""

import pytest
from yarl import URL

from musicbot.errors import BotError
from musicbot.sources.wikimedia import WikimediaCommonsAdapter, file_name_from_url
from tests.scenarios import case

pytestmark = pytest.mark.unit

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
    """Заглушка HTTP-клиента: возвращает заранее заданный ответ API и запоминает запросы."""

    def __init__(self, response):
        """Запоминает ответ, который вернёт get_json()."""
        self.response = response
        self.requested = []

    async def get_json(self, url, **_):
        """Записывает адрес запроса и возвращает заданный ответ."""
        self.requested.append(URL(url))
        return self.response


@pytest.mark.parametrize(
    "link,name",
    [
        case(
            "Страница файла Commons → определено имя «{name}»",
            "https://commons.wikimedia.org/wiki/File:Gymnopedie_No._1..ogg",
            "Gymnopedie No. 1..ogg",
            id="commons-file-page",
        ),
        case(
            "Мобильная версия Commons → определено имя «{name}»",
            "https://commons.m.wikimedia.org/wiki/File:A_b.flac",
            "A b.flac",
            id="mobile-site",
        ),
        case(
            "Страница файла в русской Википедии → определено имя «{name}»",
            "https://ru.wikipedia.org/wiki/%D0%A4%D0%B0%D0%B9%D0%BB:Song.oga",
            "Song.oga",
            id="russian-wikipedia",
        ),
        case(
            "Старая версия страницы Commons → определено имя «{name}»",
            "https://commons.wikimedia.org/w/index.php?title=File:Song.wav&oldid=1",
            "Song.wav",
            id="old-page-version",
        ),
        case(
            "Прямая ссылка на файл Commons → определено имя «{name}»",
            "https://upload.wikimedia.org/wikipedia/commons/b/b7/Gymnopedie_No._1..ogg",
            "Gymnopedie No. 1..ogg",
            id="direct-file-link",
        ),
        case(
            "Ссылка на преобразованную копию → определено исходное имя «{name}»",
            "https://upload.wikimedia.org/wikipedia/commons/transcoded/b/b7/Song.flac/Song.flac.mp3",
            "Song.flac",
            id="converted-copy-link",
        ),
    ],
)
def test_file_name_from_url(link, name):
    """File name is extracted from a Wikimedia link."""
    assert file_name_from_url(URL(link)) == name


@pytest.mark.parametrize(
    "link",
    [
        case(
            "Картинка на Commons → исключена из аудиозаписей",
            "https://commons.wikimedia.org/wiki/File:Picture.jpg",
            id="picture",
        ),
        case(
            "Главная страница Commons → исключена из аудиозаписей",
            "https://commons.wikimedia.org/wiki/Main_Page",
            id="main-page",
        ),
        case(
            "Локальный файл Википедии → исключён из записей Commons",
            "https://upload.wikimedia.org/wikipedia/en/b/b7/Local_fair_use.ogg",
            id="local-wikipedia-file",
        ),
        case(
            "Статья Википедии → исключена из аудиозаписей",
            "https://en.wikipedia.org/wiki/Erik_Satie",
            id="article-not-file",
        ),
    ],
)
def test_not_commons_audio(link):
    """Non-audio and non-Commons links are not taken by this source."""
    assert file_name_from_url(URL(link)) is None


async def test_resolve_commons_file():
    """Ответ Wikimedia Commons → прочитаны адрес файла, название, автор и лицензия"""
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
    """Файл отсутствует на Commons → бот сообщает, что аудио не найдено"""
    with pytest.raises(BotError) as err:
        await WikimediaCommonsAdapter().resolve(URL("https://commons.wikimedia.org/wiki/File:Nope.ogg"), StubHttp(MISSING))
    assert err.value.code == "E-FMT"


async def test_video_rejected():
    """Ссылка Commons ведёт на видео → файл отклонён как неподходящий для аудио"""
    with pytest.raises(BotError) as err:
        await WikimediaCommonsAdapter().resolve(URL("https://commons.wikimedia.org/wiki/File:Clip.ogg"), StubHttp(VIDEO))
    assert err.value.code == "E-FMT"
