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

_SKIP_MODULES = {"base", "registry"}


class SourceRegistry:
    def __init__(self, adapters: Iterable[SourceAdapter]) -> None:
        self._adapters = sorted(adapters, key=lambda a: a.priority)

    @classmethod
    def discover(cls, settings: Settings) -> SourceRegistry:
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
        return list(self._adapters)

    def match(self, url: URL) -> SourceAdapter | None:
        for adapter in self._adapters:
            if adapter.matches(url):
                return adapter
        return None
