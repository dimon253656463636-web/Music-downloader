"""Проверка ссылок без сети: формат, внутренние адреса, запрещённые сервисы, выбор источника (TC-05, TC-06)."""

import pytest
from yarl import URL

from musicbot.config import DEFAULT_STREAMING_BLOCKLIST
from musicbot.errors import BotError
from musicbot.sources.archive_org import InternetArchiveAdapter
from musicbot.sources.direct import DirectLinkAdapter
from musicbot.sources.registry import SourceRegistry
from musicbot.urlcheck import check_url_syntax, classify, extract_urls, host_matches, is_public_ip, normalize_domain
from tests.scenarios import case

REGISTRY = SourceRegistry([DirectLinkAdapter(), InternetArchiveAdapter()])


def classify_url(raw, banned=()):
    """Проверяет ссылку с тестовым списком источников."""
    return classify(raw, registry=REGISTRY, banned=banned, streaming=DEFAULT_STREAMING_BLOCKLIST)


@pytest.mark.unit
def test_extract_urls_strips_punctuation_and_keeps_order():
    """Несколько ссылок в тексте → сохранён порядок, знаки препинания в конце удалены"""
    text = "смотри https://archive.org/details/abc, и ещё (http://example.com/a.mp3)."
    assert extract_urls(text) == ["https://archive.org/details/abc", "http://example.com/a.mp3"]


@pytest.mark.unit
def test_extract_urls_none():
    """Текст без ссылок HTTP или HTTPS → список ссылок пуст"""
    assert extract_urls("привет, ссылки нет") == []
    assert extract_urls("ftp://example.com/file.mp3") == []


@pytest.mark.unit
@pytest.mark.parametrize(
    "ip,expected",
    [
        case("Публичный адрес IPv4 {ip} → доступ разрешён", "8.8.8.8", True, id="public-ipv4 -> allowed"),
        case(
            "Публичный адрес IPv6 {ip} → доступ разрешён",
            "2606:4700:4700::1111",
            True,
            id="public-ipv6 -> allowed",
        ),
        case(
            "Адрес этого компьютера {ip} → доступ запрещён",
            "127.0.0.1",
            False,
            id="this-computer -> blocked",
        ),
        case(
            "Частная сеть 10, адрес {ip} → доступ запрещён",
            "10.1.2.3",
            False,
            id="private-network-10 -> blocked",
        ),
        case(
            "Частная сеть 172, адрес {ip} → доступ запрещён",
            "172.16.0.1",
            False,
            id="private-network-172 -> blocked",
        ),
        case(
            "Локальная сеть, адрес {ip} → доступ запрещён",
            "192.168.1.1",
            False,
            id="home-router -> blocked",
        ),
        case(
            "Служебный адрес облака {ip} → доступ запрещён",
            "169.254.169.254",
            False,
            id="cloud-metadata -> blocked",
        ),
        case(
            "Внутренняя сеть провайдера {ip} → доступ запрещён",
            "100.64.0.1",
            False,
            id="provider-network -> blocked",
        ),
        case("Неопределённый адрес {ip} → доступ запрещён", "0.0.0.0", False, id="zero-address -> blocked"),
        case(
            "Адрес групповой рассылки {ip} → доступ запрещён", "224.0.0.1", False, id="multicast -> blocked"
        ),
        case("Зарезервированный адрес {ip} → доступ запрещён", "240.0.0.1", False, id="reserved -> blocked"),
        case("Локальный IPv6 {ip} → доступ запрещён", "::1", False, id="this-computer-ipv6 -> blocked"),
        case(
            "Канальный адрес IPv6 {ip} → доступ запрещён", "fe80::1", False, id="link-local-ipv6 -> blocked"
        ),
        case("Частный IPv6 {ip} → доступ запрещён", "fc00::1", False, id="private-ipv6 -> blocked"),
        case(
            "Локальный IPv4 внутри IPv6 {ip} → доступ запрещён",
            "::ffff:127.0.0.1",
            False,
            id="ipv4-inside-ipv6 -> blocked",
        ),
        case(
            "Адрес 6to4 {ip} ведёт на этот компьютер → доступ запрещён",
            "2002:7f00:1::",
            False,
            id="6to4-to-this-computer -> blocked",
        ),
        case(
            "Вместо IP-адреса введено «{ip}» → значение отклонено",
            "not-an-ip",
            False,
            id="not-an-address -> blocked",
        ),
    ],
)
def test_is_public_ip(ip, expected):
    """Public and internal IP addresses are told apart."""
    assert is_public_ip(ip) is expected


@pytest.mark.unit
@pytest.mark.parametrize(
    "url",
    [
        case(
            "Адрес начинается с ftp → схема отклонена (E-URL-INVALID)",
            "ftp://archive.org/file.mp3",
            id="ftp-link",
        ),
        case(
            "Введена команда JavaScript вместо ссылки → отказ (E-URL-INVALID)",
            "javascript:alert(1)",
            id="javascript-link",
        ),
        case(
            "Адрес localhost → обращение к этому компьютеру запрещено (E-URL-INVALID)",
            "http://localhost/a.mp3",
            id="localhost",
        ),
        case(
            "Поддомен localhost → обращение к этому компьютеру запрещено (E-URL-INVALID)",
            "http://api.localhost/a.mp3",
            id="localhost-subdomain",
        ),
        case(
            "Адрес 127.0.0.1 → обращение к этому компьютеру запрещено (E-URL-INVALID)",
            "http://127.0.0.1/a.mp3",
            id="this-computer-ip",
        ),
        case(
            "Служебный адрес облачной сети → обращение запрещено (E-URL-INVALID)",
            "http://169.254.169.254/latest/meta-data",
            id="cloud-metadata-ip",
        ),
        case(
            "Адрес ::1 → локальный IPv6 заблокирован (E-URL-INVALID)",
            "http://[::1]/a.mp3",
            id="this-computer-ipv6",
        ),
        case(
            "Адрес 10.0.0.1 → обращение в частную сеть запрещено (E-URL-INVALID)",
            "http://10.0.0.1/a.mp3",
            id="private-network-ip",
        ),
        case(
            "Порт 8080 вместо разрешённых 80 или 443 → ссылка отклонена (E-URL-INVALID)",
            "http://example.com:8080/a.mp3",
            id="unusual-port",
        ),
        case(
            "В ссылке переданы логин и пароль → ссылка отклонена (E-URL-INVALID)",
            "http://user:pass@example.com/a.mp3",
            id="password-in-link",
        ),
        case(
            "Ссылка длиннее 2 048 символов → отказ по длине (E-URL-INVALID)",
            "https://example.com/" + "a" * 2100 + ".mp3",
            id="too-long-link",
        ),
    ],
)
def test_check_url_syntax_rejects(url):
    """Unsafe or malformed link is refused."""
    with pytest.raises(BotError) as err:
        check_url_syntax(url)
    assert err.value.code == "E-URL-INVALID"


@pytest.mark.unit
def test_check_url_syntax_accepts_standard_ports():
    """Обычные ссылки на портах 80 и 443 → синтаксис принят"""
    assert check_url_syntax("https://example.com:443/a.mp3").raw_host == "example.com"
    assert check_url_syntax("http://example.com:80/a.mp3").raw_host == "example.com"
    assert check_url_syntax("HTTPS://Example.COM/a.mp3").raw_host == "example.com"


@pytest.mark.unit
def test_host_matches_subdomains():
    """Домен в списке блокировок → запрет распространяется на его поддомены"""
    assert host_matches("www.youtube.com", ["youtube.com"])
    assert host_matches("youtube.com.", ["youtube.com"])
    assert not host_matches("notyoutube.com", ["youtube.com"])


@pytest.mark.unit
@pytest.mark.parametrize(
    "url",
    [
        case(
            "Ссылка Spotify → отказ для защищённого сервиса (E-SRC-PROTECTED)",
            "https://open.spotify.com/track/1",
            id="spotify",
        ),
        case(
            "Обычная ссылка YouTube → отказ для защищённого сервиса (E-SRC-PROTECTED)",
            "https://www.youtube.com/watch?v=x",
            id="youtube",
        ),
        case(
            "Ссылка Яндекс Музыки → отказ для защищённого сервиса (E-SRC-PROTECTED)",
            "https://music.yandex.ru/album/1/track/2",
            id="yandex-music",
        ),
        case(
            "Короткая ссылка YouTube → отказ для защищённого сервиса (E-SRC-PROTECTED)",
            "https://youtu.be/x",
            id="youtube-short-link",
        ),
    ],
)
def test_streaming_services_are_protected(url):
    """Streaming service link is refused as protected."""
    with pytest.raises(BotError) as err:
        classify_url(url)
    assert err.value.code == "E-SRC-PROTECTED"


@pytest.mark.unit
def test_banned_domain_wins():
    """Прямая аудиоссылка на заблокированном домене → срабатывает запрет домена"""
    with pytest.raises(BotError) as err:
        classify_url("https://files.bad.example/a.mp3", banned={"bad.example"})
    assert err.value.code == "E-URL-BLOCKED"


@pytest.mark.integration
def test_unsupported_source():
    """Неизвестный сайт → отказ с указанием неподдерживаемого источника"""
    with pytest.raises(BotError) as err:
        classify_url("https://example.com/page.html")
    assert err.value.code == "E-SRC-UNSUPPORTED"


@pytest.mark.integration
def test_adapter_selection():
    """Ссылки разных типов → выбран подходящий обработчик источника"""
    assert classify_url("https://archive.org/details/item1")[1].name == "archive.org"
    assert classify_url("https://archive.org/download/item1/track.flac")[1].name == "archive.org"
    assert classify_url("https://example.com/music/Track.FLAC?x=1")[1].name == "direct"
    for ext in ("opus", "oga", "aac", "aiff", "wma", "shn", "ape", "wv"):
        assert classify_url(f"https://example.com/a.{ext}")[1].name == "direct", ext
    assert classify_url("https://archive.org/download/x/a.opus")[1].name == "archive.org"


@pytest.mark.unit
def test_strip_artist_prefix():
    """Исполнитель указан в начале названия → повтор имени удалён"""
    from musicbot.sources.base import strip_artist_prefix

    assert strip_artist_prefix("Ben Mason - Easy", "Ben Mason") == "Easy"
    assert strip_artist_prefix("ben mason – Easy", "Ben Mason") == "Easy"
    assert strip_artist_prefix("Easy", "Ben Mason") == "Easy"
    assert strip_artist_prefix("Ben Mason - ", "Ben Mason") == "Ben Mason - "
    assert strip_artist_prefix(None, "X") is None


@pytest.mark.unit
def test_normalize_domain():
    """Ввод для /ban_domain → из ссылки выделено имя домена"""
    assert normalize_domain("https://Sub.Example.com/path") == "sub.example.com"
    assert normalize_domain("example.com") == "example.com"
    assert normalize_domain("  ") is None


@pytest.mark.integration
def test_url_object_type():
    """Проверка корректной ссылки → получен объект URL для дальнейшей обработки"""
    url, _ = classify_url("https://example.com/a.mp3")
    assert isinstance(url, URL)
