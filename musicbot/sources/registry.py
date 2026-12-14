"""Реестр источников: находит адаптеры в папке sources/ и выбирает подходящий для ссылки (SR-SRC-07)."""

from __future__ import annotations

import importlib
import logging
import pkgutil
from typing import TYPE_CHECKING, Iterable

from yarl import URL

from .base import SourceAdapter

if TYPE_CHECKING:
    from ..config import Settings

log = logging.getLogger(__name__)

#: Служебные модули папки sources/, в которых источников нет.
_SKIP_MODULES = {"base", "registry"}


class SourceRegistry:
    """Список подключённых источников в порядке приоритета."""

    def __init__(self, adapters: Iterable[SourceAdapter]) -> None:
        """Сортирует адаптеры по приоритету."""
        self._adapters = sorted(adapters, key=lambda a: a.priority)

    @classmethod
    def discover(cls, settings: Settings) -> SourceRegistry:
        """Подключает все модули папки sources/, в которых есть переменная `adapter`."""
        from .. import sources

        adapters = []
        for module_info in pkgutil.iter_modules(sources.__path__):
            if module_info.name in _SKIP_MODULES or module_info.name.startswith("_"):
                continue
            module = importlib.import_module(f"{sources.__name__}.{module_info.name}")
            adapter = getattr(module, "adapter", None)
            if not isinstance(adapter, SourceAdapter):
                continue
            if adapter.setup(settings):
                adapters.append(adapter)
            else:
                log.info("Адаптер %s отключён конфигурацией", adapter.name)
        log.info("Подключены источники: %s", ", ".join(a.name for a in sorted(adapters, key=lambda a: a.priority)))
        return cls(adapters)

    @property
    def adapters(self) -> list[SourceAdapter]:
        """Возвращает подключённые адаптеры."""
        return list(self._adapters)

    def match(self, url: URL) -> SourceAdapter | None:
        """Возвращает адаптер для ссылки или None, если источник не поддерживается."""
        for adapter in self._adapters:
            if adapter.matches(url):
                return adapter
        return None
