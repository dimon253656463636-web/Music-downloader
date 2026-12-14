"""Общий контекст: объекты, которые создаются один раз при запуске и нужны всем обработчикам."""

from __future__ import annotations

from dataclasses import dataclass

from .config import Settings
from .i18n import I18n
from .jobs import JobManager
from .media import Media
from .net import SafeHttp
from .ratelimit import RateLimiter
from .sources.registry import SourceRegistry
from .storage import Storage


@dataclass
class AppContext:
    """Зависимости, которые aiogram передаёт в обработчики аргументом `ctx`."""

    settings: Settings
    storage: Storage
    i18n: I18n
    registry: SourceRegistry
    limiter: RateLimiter
    jobs: JobManager
    http: SafeHttp
    media: Media
