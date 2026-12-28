"""Источник Internet Archive: выбор файла, метаданные и лицензии (TC-01, TC-02)."""

import pytest
from yarl import URL

from musicbot.errors import BotError
from musicbot.sources.archive_org import InternetArchiveAdapter, parse_item_url
from musicbot.sources.base import TrackChoice

pytestmark = pytest.mark.unit

# Сокращённые ответы Metadata API archive.org.
SINGLE_FLAC = {
    "metadata": {
        "identifier": "song1",
        "title": "Item Title",
        "creator": "Item Artist",
        "licenseurl": "https://creativecommons.org/licenses/by-nc/3.0/",
        "mediatype": "audio",
    },
    "files": [
        {"name": "Song One.flac", "source": "original", "format": "Flac", "size": "30000000", "title": "Song One", "creator": "The Band"},
        {"name": "Song One.mp3", "source": "derivative", "format": "VBR MP3", "original": "Song One.flac", "size": "5000000"},
        {"name": "Song One.ogg", "source": "derivative", "format": "Ogg Vorbis", "original": "Song One.flac"},
        {"name": "Song One.png", "source": "derivative", "format": "PNG", "original": "Song One.flac"},
        {"name": "song1_meta.xml", "source": "original", "format": "Metadata"},
    ],
}

MULTI = {
    "metadata": {"title": "Album", "mediatype": "audio"},
    "files": [
        {"name": "01.mp3", "source": "original"},
        {"name": "02.mp3", "source": "original"},
    ],
}

FLAC_ALBUM = {
    # Номера треков есть у всех, порядок файлов другой; у первого трека есть две MP3-копии.
    "metadata": {"title": "Live Show", "creator": "The Band", "mediatype": "audio"},
    "files": [
        {"name": "b.flac", "source": "original", "title": "Second", "track": "2/3", "length": "3:35", "size": "30400000"},
        {"name": "a.flac", "source": "original", "title": "First", "track": "01", "length": "215.47", "size": "24000000"},
        {"name": "c.flac", "source": "original", "title": "Third", "track": "3"},
        {"name": "a_64kb.mp3", "source": "derivative", "original": "a.flac", "format": "64Kbps MP3"},
        {"name": "a.mp3", "source": "derivative", "original": "a.flac", "format": "VBR MP3", "size": "5000000"},
    ],
}

NO_LICENSE_OPUS = {
    # archive.org помечает opus-файлы со встроенной обложкой форматом «Motion JPEG».
    "metadata": {"title": "VA - Soundtrack", "mediatype": "audio"},
    "files": [
        {"name": "Band - First.opus", "source": "original", "format": "Motion JPEG", "size": "3332730"},
        {"name": "Band - Second.opus", "source": "original", "format": "Motion JPEG", "size": "3000000"},
        {"name": "Band - First.jpg", "source": "derivative", "format": "Thumbnail", "original": "Band - First.opus"},
    ],
}

PREFIXED_TITLE = {
    "metadata": {"title": "Ben Mason - Easy", "creator": "Ben Mason", "licenseurl": "http://creativecommons.org/licenses/by-nc-sa/3.0/"},
    "files": [{"name": "BenMason-Easy.mp3", "source": "original", "size": "4194642"}],
}

PUBLIC_DOMAIN = {
    "metadata": {"title": "Old Record", "creator": ["A", "B"], "licenseurl": "http://creativecommons.org/publicdomain/mark/1.0/"},
    "files": [{"name": "dir/record.mp3", "source": "original", "size": "1000"}],
}


class StubHttp:
    """Заглушка HTTP-клиента: возвращает заранее заданный ответ API и запоминает запросы."""

    def __init__(self, response):
        """Запоминает ответ, который вернёт get_json()."""
        self.response = response
        self.requested = []

    async def get_json(self, url, **_):
        """Записывает адрес запроса и возвращает заданный ответ."""
        self.requested.append(url)
        return self.response


async def resolve(link, response):
    """Прогоняет ссылку через адаптер с заданным ответом API; возвращает данные трека и заглушку."""
    http = StubHttp(response)
    info = await InternetArchiveAdapter().resolve(URL(link), http)
    return info, http


def test_parse_item_url():
    """Ссылки Internet Archive → страницы записей и файлов распознаны, страница поиска исключена"""
    assert parse_item_url(URL("https://archive.org/details/abc")) == ("abc", None)
    assert parse_item_url(URL("https://archive.org/details/abc/")) == ("abc", None)
    assert parse_item_url(URL("https://archive.org/download/abc/sub/file%20name.mp3")) == ("abc", "sub/file name.mp3")
    assert parse_item_url(URL("https://archive.org/search?query=x")) is None


async def test_single_original_prefers_mp3_derivative():
    """Один трек с готовой MP3-копией → выбрана копия, сохранены название, исполнитель и лицензия"""
    info, http = await resolve("https://archive.org/details/song1", SINGLE_FLAC)
    assert http.requested == ["https://archive.org/metadata/song1"]
    assert info.url == "https://archive.org/download/song1/Song%20One.mp3"
    assert info.page_url == "https://archive.org/details/song1"
    assert info.title == "Item Title"  # у производного файла нет своего title
    assert info.artist == "Item Artist"
    assert info.license == "CC BY-NC 3.0"
    assert info.size == 5000000
    assert info.thumbnail_url == "https://archive.org/services/img/song1"


async def test_link_to_specific_file_is_used_as_is():
    """Ссылка на конкретный файл → выбран именно этот файл"""
    info, _ = await resolve("https://archive.org/download/song1/Song%20One.flac", SINGLE_FLAC)
    assert info.url.endswith("/Song%20One.flac")
    assert info.title == "Song One"
    assert info.artist == "The Band"


async def choose(link, response):
    """Возвращает список треков, который адаптер предлагает для альбома."""
    with pytest.raises(TrackChoice) as choice:
        await resolve(link, response)
    return choice.value


async def test_album_offers_its_tracks():
    """В записи несколько треков → предложен список для выбора"""
    choice = await choose("https://archive.org/details/album", MULTI)
    assert choice.title == "Album"
    assert [(o.title, o.url) for o in choice.options] == [
        ("01", "https://archive.org/download/album/01.mp3"),
        ("02", "https://archive.org/download/album/02.mp3"),
    ]
    assert choice.code == "E-SRC-MULTI"


async def test_album_tracks_are_ordered_and_use_mp3_copies():
    """Альбом с номерами треков → список по порядку с длительностью и ссылками на MP3"""
    options = (await choose("https://archive.org/details/show", FLAC_ALBUM)).options
    assert [o.title for o in options] == ["First", "Second", "Third"]
    assert [o.artist for o in options] == ["The Band"] * 3
    assert [o.url.rsplit("/", 1)[1] for o in options] == ["a.mp3", "b.flac", "c.flac"]
    assert [o.duration for o in options] == [215.47, 215.0, None]


async def test_album_shows_format_and_size_of_originals():
    """Для оригинала есть MP3-копия → в списке видны формат и размер оригинала"""
    options = (await choose("https://archive.org/details/show", FLAC_ALBUM)).options
    assert options[0].url.endswith("/a.mp3")
    assert [(o.format, o.size) for o in options] == [("FLAC", 24_000_000), ("FLAC", 30_400_000), ("FLAC", None)]
    opus = (await choose("https://archive.org/details/soundtrack", NO_LICENSE_OPUS)).options
    assert [(o.format, o.size) for o in opus] == [("OPUS", 3332730), ("OPUS", 3000000)]


async def test_album_without_track_numbers_is_sorted_naturally():
    """У файлов нет номеров треков → при сортировке «Part 2» идёт раньше «Part 10»"""
    files = [{"name": f"Part {n}.mp3", "source": "original"} for n in (10, 2, 1)]
    options = (await choose("https://archive.org/details/book", {"metadata": {}, "files": files})).options
    assert [o.title for o in options] == ["Part 1", "Part 2", "Part 10"]


async def test_chosen_album_track_keeps_its_name():
    """У MP3-копии нет тегов → сохранено название выбранного трека"""
    url = (await choose("https://archive.org/details/show", FLAC_ALBUM)).options[0].url
    info, _ = await resolve(url, FLAC_ALBUM)
    assert info.url == "https://archive.org/download/show/a.mp3"
    assert (info.artist, info.title) == ("The Band", "First")


async def test_collection_rejected():
    """Ссылка на коллекцию → отказ с пояснением, что целая подборка не поддерживается"""
    with pytest.raises(BotError) as err:
        await resolve("https://archive.org/details/coll", {"metadata": {"mediatype": "collection"}, "files": []})
    assert err.value.code == "E-SRC-MULTI"


async def test_missing_item():
    """Записи нет в архиве → бот сообщает, что аудио не найдено"""
    with pytest.raises(BotError) as err:
        await resolve("https://archive.org/details/nothing", {})
    assert err.value.code == "E-FMT"


async def test_non_audio_file_link():
    """Ссылка на картинку → файл отклонён как неподходящий для аудио"""
    with pytest.raises(BotError) as err:
        await resolve("https://archive.org/download/song1/Song%20One.png", SINGLE_FLAC)
    assert err.value.code == "E-FMT"


async def test_opus_file_without_license():
    """У Opus нет сведений о лицензии → название и исполнитель взяты из имени файла"""
    info, _ = await resolve("https://archive.org/download/soundtrack/Band%20-%20First.opus", NO_LICENSE_OPUS)
    assert info.url == "https://archive.org/download/soundtrack/Band%20-%20First.opus"
    assert info.license is None
    assert info.size == 3332730
    # В записи несколько треков без своих тегов — название берётся из имени файла, а не альбома.
    assert (info.artist, info.title) == ("Band", "First")
    assert InternetArchiveAdapter.mark_unknown_license


async def test_opus_soundtrack_offers_tracks_with_artists():
    """Сборник Opus → в списке треков показаны исполнители из имён файлов"""
    choice = await choose("https://archive.org/details/soundtrack", NO_LICENSE_OPUS)
    assert [(o.artist, o.title) for o in choice.options] == [("Band", "First"), ("Band", "Second")]


async def test_artist_prefix_removed_from_title():
    """Название начинается с имени исполнителя → дубликат имени убран"""
    info, _ = await resolve("https://archive.org/details/badpanda074", PREFIXED_TITLE)
    assert (info.artist, info.title) == ("Ben Mason", "Easy")


async def test_public_domain_and_list_creator():
    """Несколько авторов и общественное достояние → авторы и лицензия указаны корректно"""
    info, _ = await resolve("https://archive.org/details/old", PUBLIC_DOMAIN)
    assert info.license == "Public Domain"
    assert info.artist == "A, B"
    assert info.url == "https://archive.org/download/old/dir/record.mp3"
