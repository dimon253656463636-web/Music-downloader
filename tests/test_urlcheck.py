"""Проверка ссылок без сети: формат, внутренние адреса, запрещённые сервисы, выбор источника (TC-05, TC-06)."""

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
    """Проверяет ссылку с тестовым списком источников."""
    return classify(raw, registry=REGISTRY, banned=banned, streaming=DEFAULT_STREAMING_BLOCKLIST)


def test_extract_urls_strips_punctuation_and_keeps_order():
    """Links are found in text without trailing punctuation."""
    text = "смотри https://archive.org/details/abc, и ещё (http://example.com/a.mp3)."
    assert extract_urls(text) == ["https://archive.org/details/abc", "http://example.com/a.mp3"]


def test_extract_urls_none():
    """Text without http(s) links gives no links."""
    assert extract_urls("привет, ссылки нет") == []
    assert extract_urls("ftp://example.com/file.mp3") == []


@pytest.mark.parametrize(
    "ip,expected",
    [
        pytest.param("8.8.8.8", True, id="public-ipv4 -> allowed"),
        pytest.param("2606:4700:4700::1111", True, id="public-ipv6 -> allowed"),
        pytest.param("127.0.0.1", False, id="this-computer -> blocked"),
        pytest.param("10.1.2.3", False, id="private-network-10 -> blocked"),
        pytest.param("172.16.0.1", False, id="private-network-172 -> blocked"),
        pytest.param("192.168.1.1", False, id="home-router -> blocked"),
        pytest.param("169.254.169.254", False, id="cloud-metadata -> blocked"),
        pytest.param("100.64.0.1", False, id="provider-network -> blocked"),
        pytest.param("0.0.0.0", False, id="zero-address -> blocked"),
        pytest.param("224.0.0.1", False, id="multicast -> blocked"),
        pytest.param("240.0.0.1", False, id="reserved -> blocked"),
        pytest.param("::1", False, id="this-computer-ipv6 -> blocked"),
        pytest.param("fe80::1", False, id="link-local-ipv6 -> blocked"),
        pytest.param("fc00::1", False, id="private-ipv6 -> blocked"),
        pytest.param("::ffff:127.0.0.1", False, id="ipv4-inside-ipv6 -> blocked"),
        pytest.param("2002:7f00:1::", False, id="6to4-to-this-computer -> blocked"),
        pytest.param("not-an-ip", False, id="not-an-address -> blocked"),
    ],
)
def test_is_public_ip(ip, expected):
    """Public and internal IP addresses are told apart."""
    assert is_public_ip(ip) is expected


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("ftp://archive.org/file.mp3", id="ftp-link"),
        pytest.param("javascript:alert(1)", id="javascript-link"),
        pytest.param("http://localhost/a.mp3", id="localhost"),
        pytest.param("http://api.localhost/a.mp3", id="localhost-subdomain"),
        pytest.param("http://127.0.0.1/a.mp3", id="this-computer-ip"),
        pytest.param("http://169.254.169.254/latest/meta-data", id="cloud-metadata-ip"),
        pytest.param("http://[::1]/a.mp3", id="this-computer-ipv6"),
        pytest.param("http://10.0.0.1/a.mp3", id="private-network-ip"),
        pytest.param("http://example.com:8080/a.mp3", id="unusual-port"),
        pytest.param("http://user:pass@example.com/a.mp3", id="password-in-link"),
        pytest.param("https://example.com/" + "a" * 2100 + ".mp3", id="too-long-link"),
    ],
)
def test_check_url_syntax_rejects(url):
    """Unsafe or malformed link is refused."""
    with pytest.raises(BotError) as err:
        check_url_syntax(url)
    assert err.value.code == "E-URL-INVALID"


def test_check_url_syntax_accepts_standard_ports():
    """Normal links on ports 80/443 are accepted."""
    assert check_url_syntax("https://example.com:443/a.mp3").raw_host == "example.com"
    assert check_url_syntax("http://example.com:80/a.mp3").raw_host == "example.com"
    assert check_url_syntax("HTTPS://Example.COM/a.mp3").raw_host == "example.com"


def test_host_matches_subdomains():
    """A domain block also covers its subdomains."""
    assert host_matches("www.youtube.com", ["youtube.com"])
    assert host_matches("youtube.com.", ["youtube.com"])
    assert not host_matches("notyoutube.com", ["youtube.com"])


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("https://open.spotify.com/track/1", id="spotify"),
        pytest.param("https://www.youtube.com/watch?v=x", id="youtube"),
        pytest.param("https://music.yandex.ru/album/1/track/2", id="yandex-music"),
        pytest.param("https://youtu.be/x", id="youtube-short-link"),
    ],
)
def test_streaming_services_are_protected(url):
    """Streaming service link is refused as protected."""
    with pytest.raises(BotError) as err:
        classify_url(url)
    assert err.value.code == "E-SRC-PROTECTED"


def test_banned_domain_wins():
    """Banned domain is refused even for a valid audio link."""
    with pytest.raises(BotError) as err:
        classify_url("https://files.bad.example/a.mp3", banned={"bad.example"})
    assert err.value.code == "E-URL-BLOCKED"


def test_unsupported_source():
    """Unknown website is reported as unsupported."""
    with pytest.raises(BotError) as err:
        classify_url("https://example.com/page.html")
    assert err.value.code == "E-SRC-UNSUPPORTED"


def test_adapter_selection():
    """Each link goes to the right source."""
    assert classify_url("https://archive.org/details/item1")[1].name == "archive.org"
    assert classify_url("https://archive.org/download/item1/track.flac")[1].name == "archive.org"
    assert classify_url("https://example.com/music/Track.FLAC?x=1")[1].name == "direct"
    for ext in ("opus", "oga", "aac", "aiff", "wma", "shn", "ape", "wv"):
        assert classify_url(f"https://example.com/a.{ext}")[1].name == "direct", ext
    assert classify_url("https://archive.org/download/x/a.opus")[1].name == "archive.org"


def test_strip_artist_prefix():
    """Artist is removed from the start of the title."""
    from musicbot.sources.base import strip_artist_prefix

    assert strip_artist_prefix("Ben Mason - Easy", "Ben Mason") == "Easy"
    assert strip_artist_prefix("ben mason – Easy", "Ben Mason") == "Easy"
    assert strip_artist_prefix("Easy", "Ben Mason") == "Easy"
    assert strip_artist_prefix("Ben Mason - ", "Ben Mason") == "Ben Mason - "
    assert strip_artist_prefix(None, "X") is None


def test_normalize_domain():
    """/ban_domain input is reduced to a bare domain."""
    assert normalize_domain("https://Sub.Example.com/path") == "sub.example.com"
    assert normalize_domain("example.com") == "example.com"
    assert normalize_domain("  ") is None


def test_url_object_type():
    """Checked link is returned in the internal URL format."""
    url, _ = classify_url("https://example.com/a.mp3")
    assert isinstance(url, URL)
