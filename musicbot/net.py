"""HTTP-клиент с SSRF Guard (SR-VAL-03, SR-VAL-04, SR-NF-08) и потоковой загрузкой (SR-DL-01 — SR-DL-03, SR-DL-05).

Проверка IP встроена в резолвер: aiohttp соединяется ровно с теми адресами, которые вернул
резолвер, поэтому подмена DNS-ответа между проверкой и соединением невозможна.
"""

from __future__ import annotations

import asyncio
import json
import logging
import socket
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Awaitable, Callable, Collection, TypeVar

import aiohttp
from aiohttp.abc import AbstractResolver, ResolveResult
from aiohttp.resolver import ThreadedResolver
from yarl import URL

from .errors import BotError
from .urlcheck import ALLOWED_PORTS, check_url_syntax, is_public_ip

log = logging.getLogger(__name__)

MAX_REDIRECTS = 3
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
#: Типы, с которыми серверы отдают аудио, кроме audio/*.
AUDIO_CONTENT_TYPES = frozenset(
    {"application/ogg", "application/octet-stream", "binary/octet-stream", "application/x-flac", "video/ogg"}
)
#: Размер порции при чтении ответа.
CHUNK_SIZE = 64 * 1024
#: Объединяем небольшие сетевые порции в более крупные записи на диск.
WRITE_BUFFER_SIZE = 256 * 1024

T = TypeVar("T")


class UnsafeAddressError(Exception):
    """Имя разрешилось во внутренний или зарезервированный адрес."""


class TransientHttpError(Exception):
    """Ответ 5xx или 429 от источника — повод для повторной попытки."""


class GuardedResolver(AbstractResolver):
    """Оборачивает inner-резолвер и отбрасывает непубличные адреса."""

    def __init__(
        self,
        inner: AbstractResolver | None = None,
        ip_check: Callable[[str], bool] = is_public_ip,
    ) -> None:
        """Запоминает исходный резолвер и функцию проверки IP (в тестах её подменяют)."""
        self._inner = inner or ThreadedResolver()
        self._ip_check = ip_check

    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
    ) -> list[ResolveResult]:
        """Резолвит host и проверяет каждый IP (SR-VAL-03).

        Вызывает UnsafeAddressError, если хотя бы один адрес непубличный или адресов нет.
        """
        infos = await self._inner.resolve(host, port, family)
        bad = [info["host"] for info in infos if not self._ip_check(info["host"])]
        if bad or not infos:
            raise UnsafeAddressError(f"{host} resolves to non-public address {bad}")
        return infos

    async def close(self) -> None:
        """Закрывает исходный резолвер."""
        await self._inner.close()


def _is_unsafe(exc: BaseException) -> bool:
    """Ищет UnsafeAddressError в цепочке исключений: aiohttp может обернуть его в своё."""
    seen = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        if isinstance(current, UnsafeAddressError):
            return True
        seen.add(id(current))
        current = current.__cause__ or current.__context__
    return False


def _check_audio_content_type(content_type: str | None) -> None:
    """Вызывает E-FMT, если заголовок Content-Type говорит, что это не аудио."""
    if not content_type:
        return
    mime = content_type.split(";", 1)[0].strip().lower()
    if mime.startswith("audio/") or mime in AUDIO_CONTENT_TYPES:
        return
    raise BotError("E-FMT", f"content-type {mime}")


def _check_status(resp: aiohttp.ClientResponse) -> None:
    """Проверяет код ответа: 5xx и 429 можно повторить, остальные ошибки — E-DL-FAIL."""
    if resp.status >= 500 or resp.status == 429:
        raise TransientHttpError(f"HTTP {resp.status}")
    if resp.status >= 400:
        raise BotError("E-DL-FAIL", f"HTTP {resp.status}")


class SafeHttp:
    """HTTP-клиент, через который идут все запросы к источникам (SR-NF-08)."""

    def __init__(
        self,
        *,
        user_agent: str,
        connect_timeout_s: float = 10,
        read_timeout_s: float = 60,
        retries: int = 3,
        backoff_s: float = 1.0,
        host_check: Callable[[str], None] | None = None,
        allowed_ports: Collection[int] | None = ALLOWED_PORTS,
        resolver: AbstractResolver | None = None,
    ) -> None:
        """Запоминает параметры; host_check проверяет домен на каждом перенаправлении."""
        self._user_agent = user_agent
        self._timeout = aiohttp.ClientTimeout(sock_connect=connect_timeout_s, sock_read=read_timeout_s)
        self._retries = retries
        self._backoff_s = backoff_s
        self._host_check = host_check
        self._allowed_ports = allowed_ports
        self._resolver = resolver
        self._session: aiohttp.ClientSession | None = None

    async def start(self) -> None:
        """Открывает HTTP-сессию с безопасным резолвером."""
        if self._session is None:
            connector = aiohttp.TCPConnector(resolver=self._resolver or GuardedResolver(), limit=10)
            self._session = aiohttp.ClientSession(
                connector=connector,
                headers={"User-Agent": self._user_agent},
                timeout=self._timeout,
                trust_env=False,
            )

    async def close(self) -> None:
        """Закрывает HTTP-сессию."""
        if self._session is not None:
            await self._session.close()
            self._session = None

    @asynccontextmanager
    async def _open(self, url: str | URL) -> AsyncIterator[aiohttp.ClientResponse]:
        """Выполняет GET, проходя перенаправления вручную: проверки повторяются на каждом шаге (SR-VAL-04)."""
        if self._session is None:
            await self.start()
        assert self._session is not None
        current = str(url)
        for _ in range(MAX_REDIRECTS + 1):
            checked = check_url_syntax(current, self._allowed_ports)
            if self._host_check is not None:
                self._host_check(checked.raw_host or "")
            try:
                resp = await self._session.get(checked, allow_redirects=False)
            except BotError:
                raise
            except Exception as exc:
                if _is_unsafe(exc):
                    raise BotError("E-URL-INVALID", str(exc)) from exc
                raise
            location = resp.headers.get("Location")
            if resp.status in REDIRECT_STATUSES and location:
                resp.release()
                try:
                    current = str(checked.join(URL(location)))
                except ValueError as exc:
                    raise BotError("E-URL-INVALID", "bad redirect") from exc
                continue
            try:
                yield resp
            finally:
                resp.release()
            return
        raise BotError("E-DL-FAIL", "too many redirects")

    async def _with_retries(self, attempt: Callable[[], Awaitable[T]], retries: int | None = None) -> T:
        """Повторяет попытку при временных сбоях, удваивая паузу (SR-DL-03). Вызывает E-DL-FAIL, если не помогло."""
        retries = self._retries if retries is None else retries
        delay = self._backoff_s
        for number in range(retries + 1):
            try:
                return await attempt()
            except BotError:
                raise
            except (aiohttp.ClientError, asyncio.TimeoutError, TransientHttpError) as exc:
                if number >= retries:
                    raise BotError("E-DL-FAIL", f"{type(exc).__name__}: {exc}") from exc
                log.warning("Временная ошибка сети (%s: %s), повтор через %.0f с", type(exc).__name__, exc, delay)
                await asyncio.sleep(delay)
                delay *= 2
        raise AssertionError("unreachable")

    async def get_json(self, url: str | URL, *, max_bytes: int = 5 * 1024 * 1024) -> Any:
        """Запрашивает JSON с лимитом размера. Вызывает E-DL-FAIL, если ответ слишком большой или повреждён."""

        async def attempt() -> Any:
            """Одна попытка запроса."""
            async with self._open(url) as resp:
                _check_status(resp)
                body = bytearray()
                async for chunk in resp.content.iter_chunked(CHUNK_SIZE):
                    body += chunk
                    if len(body) > max_bytes:
                        raise BotError("E-DL-FAIL", "json response too large")
                try:
                    return json.loads(body)
                except ValueError as exc:
                    raise BotError("E-DL-FAIL", "invalid json") from exc

        return await self._with_retries(attempt)

    async def download(
        self,
        url: str | URL,
        dest: Path,
        *,
        max_bytes: int,
        timeout_s: float,
        audio_only: bool = True,
        retries: int | None = None,
    ) -> int:
        """Скачивает файл потоком в dest и возвращает его размер (SR-DL-01, SR-DL-02).

        Вызывает E-SIZE-SOURCE при превышении max_bytes, даже если сервер не сообщил размер.
        """

        async def attempt() -> int:
            """Одна попытка скачивания; файл каждый раз записывается заново."""
            async with self._open(url) as resp:
                _check_status(resp)
                if audio_only:
                    _check_audio_content_type(resp.headers.get("Content-Type"))
                if resp.content_length is not None and resp.content_length > max_bytes:
                    raise BotError("E-SIZE-SOURCE", f"content-length {resp.content_length}")
                size = 0
                with dest.open("wb", buffering=WRITE_BUFFER_SIZE) as fh:
                    async for chunk in resp.content.iter_chunked(CHUNK_SIZE):
                        size += len(chunk)
                        if size > max_bytes:
                            raise BotError("E-SIZE-SOURCE", f"more than {max_bytes} bytes")
                        fh.write(chunk)
                return size

        try:
            return await asyncio.wait_for(self._with_retries(attempt, retries), timeout_s)
        except asyncio.TimeoutError as exc:
            raise BotError("E-DL-FAIL", f"download timeout {timeout_s}s") from exc
