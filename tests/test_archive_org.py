import pytest
from yarl import URL

from musicbot.errors import BotError
from musicbot.sources.archive_org import InternetArchiveAdapter, parse_item_url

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
    def __init__(self, response):
        self.response = response
        self.requested = []

    async def get_json(self, url, **_):
        self.requested.append(url)
        return self.response


async def resolve(link, response):
    http = StubHttp(response)
    info = await InternetArchiveAdapter().resolve(URL(link), http)
    return info, http


def test_parse_item_url():
    assert parse_item_url(URL("https://archive.org/details/abc")) == ("abc", None)
    assert parse_item_url(URL("https://archive.org/details/abc/")) == ("abc", None)
    assert parse_item_url(URL("https://archive.org/download/abc/sub/file%20name.mp3")) == ("abc", "sub/file name.mp3")
    assert parse_item_url(URL("https://archive.org/search?query=x")) is None


async def test_single_original_prefers_mp3_derivative():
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
    info, _ = await resolve("https://archive.org/download/song1/Song%20One.flac", SINGLE_FLAC)
    assert info.url.endswith("/Song%20One.flac")
    assert info.title == "Song One"
    assert info.artist == "The Band"


async def test_multiple_files_rejected():
    with pytest.raises(BotError) as err:
        await resolve("https://archive.org/details/album", MULTI)
    assert err.value.code == "E-SRC-MULTI"


async def test_collection_rejected():
    with pytest.raises(BotError) as err:
        await resolve("https://archive.org/details/coll", {"metadata": {"mediatype": "collection"}, "files": []})
    assert err.value.code == "E-SRC-MULTI"


async def test_missing_item():
    with pytest.raises(BotError) as err:
        await resolve("https://archive.org/details/nothing", {})
    assert err.value.code == "E-FMT"


async def test_non_audio_file_link():
    with pytest.raises(BotError) as err:
        await resolve("https://archive.org/download/song1/Song%20One.png", SINGLE_FLAC)
    assert err.value.code == "E-FMT"


async def test_opus_file_without_license():
    info, _ = await resolve("https://archive.org/download/soundtrack/Band%20-%20First.opus", NO_LICENSE_OPUS)
    assert info.url == "https://archive.org/download/soundtrack/Band%20-%20First.opus"
    assert info.license is None
    assert info.size == 3332730
    # В записи несколько треков без своих тегов — название берётся из имени файла, а не альбома.
    assert (info.artist, info.title) == ("Band", "First")
    assert InternetArchiveAdapter.mark_unknown_license


async def test_opus_item_page_with_several_tracks_is_multi():
    with pytest.raises(BotError) as err:
        await resolve("https://archive.org/details/soundtrack", NO_LICENSE_OPUS)
    assert err.value.code == "E-SRC-MULTI"


async def test_artist_prefix_removed_from_title():
    info, _ = await resolve("https://archive.org/details/badpanda074", PREFIXED_TITLE)
    assert (info.artist, info.title) == ("Ben Mason", "Easy")


async def test_public_domain_and_list_creator():
    info, _ = await resolve("https://archive.org/details/old", PUBLIC_DOMAIN)
    assert info.license == "Public Domain"
    assert info.artist == "A, B"
    assert info.url == "https://archive.org/download/old/dir/record.mp3"
