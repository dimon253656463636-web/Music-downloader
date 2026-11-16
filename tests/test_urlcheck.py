import pytest
from yarl import URL

from musicbot.config import DEFAULT_STREAMING_BLOCKLIST
from musicbot.errors import BotError
from musicbot.sources.archive_org import InternetArchiveAdapter
from musicbot.sources.direct import DirectLinkAdapter
from musicbot.sources.registry import SourceRegistry
from musicbot.urlcheck import check_url_syntax, classify, extract_urls, host_matches, is_public_ip, normalize_domain

REGISTRY = SourceRegistry([DirectLinkAdapter(), InternetArchiveAdapter()])


def classify_url(raw, banned=()):
    return classify(raw, registry=REGISTRY, banned=banned, streaming=DEFAULT_STREAMING_BLOCKLIST)


def test_extract_urls_strips_punctuation_and_keeps_order():
    text = "смотри https://archive.org/details/abc, и ещё (http://example.com/a.mp3)."
    assert extract_urls(text) == ["https://archive.org/details/abc", "http://example.com/a.mp3"]


def test_extract_urls_none():
    assert extract_urls("привет, ссылки нет") == []
    assert extract_urls("ftp://example.com/file.mp3") == []


@pytest.mark.parametrize(
    "ip,expected",
    [
        ("8.8.8.8", True),
        ("2606:4700:4700::1111", True),
        ("127.0.0.1", False),
        ("10.1.2.3", False),
        ("172.16.0.1", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),
        ("224.0.0.1", False),
        ("240.0.0.1", False),
        ("::1", False),
        ("fe80::1", False),
        ("fc00::1", False),
        ("::ffff:127.0.0.1", False),
        ("2002:7f00:1::", False),  # 6to4 поверх 127.0.0.1
        ("not-an-ip", False),
    ],
)
def test_is_public_ip(ip, expected):
    assert is_public_ip(ip) is expected


@pytest.mark.parametrize(
    "url",
    [
        "ftp://archive.org/file.mp3",
        "javascript:alert(1)",
        "http://localhost/a.mp3",
        "http://api.localhost/a.mp3",
        "http://127.0.0.1/a.mp3",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/a.mp3",
        "http://10.0.0.1/a.mp3",
        "http://example.com:8080/a.mp3",
        "http://user:pass@example.com/a.mp3",
        "https://example.com/" + "a" * 2100 + ".mp3",
    ],
)
def test_check_url_syntax_rejects(url):
    with pytest.raises(BotError) as err:
        check_url_syntax(url)
    assert err.value.code == "E-URL-INVALID"


def test_check_url_syntax_accepts_standard_ports():
    assert check_url_syntax("https://example.com:443/a.mp3").raw_host == "example.com"
    assert check_url_syntax("http://example.com:80/a.mp3").raw_host == "example.com"
    assert check_url_syntax("HTTPS://Example.COM/a.mp3").raw_host == "example.com"


def test_host_matches_subdomains():
    assert host_matches("www.youtube.com", ["youtube.com"])
    assert host_matches("youtube.com.", ["youtube.com"])
    assert not host_matches("notyoutube.com", ["youtube.com"])


@pytest.mark.parametrize(
    "url",
    ["https://open.spotify.com/track/1", "https://www.youtube.com/watch?v=x", "https://music.yandex.ru/album/1/track/2", "https://youtu.be/x"],
)
def test_streaming_services_are_protected(url):
    with pytest.raises(BotError) as err:
        classify_url(url)
    assert err.value.code == "E-SRC-PROTECTED"


def test_banned_domain_wins():
    with pytest.raises(BotError) as err:
        classify_url("https://files.bad.example/a.mp3", banned={"bad.example"})
    assert err.value.code == "E-URL-BLOCKED"


def test_unsupported_source():
    with pytest.raises(BotError) as err:
        classify_url("https://example.com/page.html")
    assert err.value.code == "E-SRC-UNSUPPORTED"


def test_adapter_selection():
    assert classify_url("https://archive.org/details/item1")[1].name == "archive.org"
    assert classify_url("https://archive.org/download/item1/track.flac")[1].name == "archive.org"
    assert classify_url("https://example.com/music/Track.FLAC?x=1")[1].name == "direct"
    for ext in ("opus", "oga", "aac", "aiff", "wma", "shn", "ape", "wv"):
        assert classify_url(f"https://example.com/a.{ext}")[1].name == "direct", ext
    assert classify_url("https://archive.org/download/x/a.opus")[1].name == "archive.org"


def test_strip_artist_prefix():
    from musicbot.sources.base import strip_artist_prefix

    assert strip_artist_prefix("Ben Mason - Easy", "Ben Mason") == "Easy"
    assert strip_artist_prefix("ben mason – Easy", "Ben Mason") == "Easy"
    assert strip_artist_prefix("Easy", "Ben Mason") == "Easy"
    assert strip_artist_prefix("Ben Mason - ", "Ben Mason") == "Ben Mason - "
    assert strip_artist_prefix(None, "X") is None


def test_normalize_domain():
    assert normalize_domain("https://Sub.Example.com/path") == "sub.example.com"
    assert normalize_domain("example.com") == "example.com"
    assert normalize_domain("  ") is None


def test_url_object_type():
    url, _ = classify_url("https://example.com/a.mp3")
    assert isinstance(url, URL)
