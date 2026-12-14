"""Извлечение и проверка ссылок без сетевых запросов (SR-IN-01, SR-VAL-01, -02, -05, -06, -07)."""

from __future__ import annotations

import ipaddress
import re
from typing import TYPE_CHECKING, Collection, Iterable

from yarl import URL

from .errors import BotError

if TYPE_CHECKING:
    from .sources.base import SourceAdapter
    from .sources.registry import SourceRegistry

MAX_URL_LENGTH = 2048
ALLOWED_PORTS: tuple[int, ...] = (80, 443)

_URL_RE = re.compile(r"https?://[^\s<>\"'«»]+", re.IGNORECASE)
#: Знаки, которые прилипают к ссылке в конце предложения.
_TRAILING = ".,;:!?)]}…'\""


def extract_urls(text: str | None) -> list[str]:
    """Находит ссылки в тексте и убирает прилипшие к ним знаки препинания (SR-IN-01)."""
    urls = []
    for match in _URL_RE.finditer(text or ""):
        url = match.group(0).rstrip(_TRAILING)
        if url:
            urls.append(url)
    return urls


def is_public_ip(value: str | ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Проверяет, что адрес публичный; внутренние и зарезервированные запрещены (SR-VAL-03)."""
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif ip.sixtofour is not None:
            ip = ip.sixtofour
        elif ip.teredo is not None:
            return False
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local)


def host_matches(host: str, domains: Iterable[str]) -> bool:
    """Проверяет, что host — один из доменов или его поддомен."""
    host = host.lower().rstrip(".")
    return any(host == d or host.endswith("." + d) for d in domains)


def normalize_domain(value: str) -> str | None:
    """Приводит ввод владельца (домен или ссылку) к имени домена; None — домена в нём нет."""
    value = value.strip()
    if not value:
        return None
    try:
        url = URL(value if "://" in value else f"http://{value}")
    except ValueError:
        return None
    host = (url.raw_host or "").lower().rstrip(".")
    return host or None


def check_url_syntax(raw: str, allowed_ports: Collection[int] | None = ALLOWED_PORTS) -> URL:
    """Проверяет схему, длину, порт, логин в ссылке и IP-адрес; возвращает разобранную ссылку.

    Вызывает E-URL-INVALID, если ссылка недопустима (SR-VAL-01, SR-VAL-02).
    """
    if len(raw) > MAX_URL_LENGTH:
        raise BotError("E-URL-INVALID", "url too long")
    try:
        url = URL(raw)
        port = url.port
    except (ValueError, TypeError) as exc:
        raise BotError("E-URL-INVALID", "malformed url") from exc
    if url.scheme not in ("http", "https"):
        raise BotError("E-URL-INVALID", f"scheme {url.scheme!r}")
    host = (url.raw_host or "").lower().rstrip(".")
    if not host:
        raise BotError("E-URL-INVALID", "no host")
    if url.raw_user or url.raw_password:
        raise BotError("E-URL-INVALID", "credentials in url")
    if allowed_ports is not None and port not in allowed_ports:
        raise BotError("E-URL-INVALID", f"port {port}")
    if host == "localhost" or host.endswith(".localhost"):
        raise BotError("E-URL-INVALID", "localhost")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if not is_public_ip(host):
            raise BotError("E-URL-INVALID", f"non-public ip {host}")
    return url


def check_host_policy(host: str, banned: Iterable[str], streaming: Iterable[str]) -> None:
    """Вызывает E-URL-BLOCKED для заблокированных доменов и E-SRC-PROTECTED для стриминговых сервисов."""
    if host_matches(host, banned):
        raise BotError("E-URL-BLOCKED", f"banned domain {host}")
    if host_matches(host, streaming):
        raise BotError("E-SRC-PROTECTED", f"protected service {host}")


def classify(
    raw: str,
    *,
    registry: SourceRegistry,
    banned: Iterable[str],
    streaming: Iterable[str],
) -> tuple[URL, SourceAdapter]:
    """Проверяет ссылку без запросов в сеть и выбирает источник (SRS 3.2, шаг 3).

    Вызывает E-SRC-UNSUPPORTED, если подходящего источника нет.
    """
    url = check_url_syntax(raw)
    check_host_policy(url.raw_host or "", banned, streaming)
    adapter = registry.match(url)
    if adapter is None:
        raise BotError("E-SRC-UNSUPPORTED", f"no adapter for {url.raw_host}")
    return url, adapter
