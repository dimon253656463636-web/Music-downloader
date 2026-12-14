"""Каталог сообщений (SR-LOC-01, SR-LOC-02): тексты хранятся в locales/*.toml, а не в коде."""

from __future__ import annotations

import sys
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - Python 3.10
    import tomli as tomllib

LOCALES_DIR = Path(__file__).with_name("locales")
DEFAULT_LANGUAGE = "en"


def pick_language(language_code: str | None) -> str:
    """Выбирает язык по коду Telegram: русский для ru, английский для остальных (SR-LOC-01)."""
    return "ru" if language_code and language_code.lower().startswith("ru") else "en"


class _KeepMissing(dict):
    """Словарь для подстановки в текст: неизвестные {поля} остаются как есть."""

    def __missing__(self, key: str) -> str:
        """Возвращает само {поле}, если значения для него нет."""
        return "{" + key + "}"


def _flatten(data: dict, prefix: str = "") -> dict[str, str]:
    """Разворачивает разделы TOML в плоский словарь с ключами вида «раздел.ключ»."""
    result: dict[str, str] = {}
    for key, value in data.items():
        full = f"{prefix}{key}"
        if isinstance(value, dict):
            result.update(_flatten(value, full + "."))
        else:
            result[full] = str(value)
    return result


class I18n:
    """Каталог сообщений на всех языках (SR-LOC-02)."""

    def __init__(self, directory: Path = LOCALES_DIR) -> None:
        """Загружает все файлы *.toml из каталога; имя файла — код языка."""
        self._catalogs: dict[str, dict[str, str]] = {}
        for path in sorted(directory.glob("*.toml")):
            self._catalogs[path.stem] = _flatten(tomllib.loads(path.read_text(encoding="utf-8")))
        if DEFAULT_LANGUAGE not in self._catalogs:
            raise RuntimeError(f"Нет каталога сообщений {DEFAULT_LANGUAGE}.toml в {directory}")

    @property
    def languages(self) -> list[str]:
        """Возвращает коды загруженных языков."""
        return list(self._catalogs)

    def has(self, lang: str, key: str) -> bool:
        """Проверяет, есть ли текст на этом языке."""
        return key in self._catalogs.get(lang, {})

    def t(self, lang: str | None, key: str, **params: object) -> str:
        """Возвращает текст по ключу с подставленными параметрами; если перевода нет — английский."""
        catalog = self._catalogs.get(lang or DEFAULT_LANGUAGE, {})
        text = catalog.get(key) or self._catalogs[DEFAULT_LANGUAGE].get(key) or key
        if "{" not in text:
            return text
        # {btn_sources} и т. п. — подписи кнопок того же языка, чтобы тексты не расходились с кнопками.
        buttons = {f"btn_{k[len('buttons.'):]}": v for k, v in catalog.items() if k.startswith("buttons.")}
        return text.format_map(_KeepMissing({**buttons, **params}))

    def variants(self, key: str) -> set[str]:
        """Возвращает текст ключа на всех языках, чтобы узнавать нажатые кнопки независимо от языка."""
        return {catalog[key] for catalog in self._catalogs.values() if key in catalog}

    def error(self, lang: str | None, code: str, **params: object) -> str:
        """Возвращает текст ошибки по её коду, например E-FMT."""
        return self.t(lang, f"errors.{code}", **params)
