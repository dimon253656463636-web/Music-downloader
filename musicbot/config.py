"""Загрузка конфигурации (SRS, раздел 9).

Порядок приоритета: переменные окружения > файл .env > config.toml > значения по умолчанию.
Секреты (BOT_TOKEN, JAMENDO_CLIENT_ID) в config.toml не допускаются.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Mapping

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover - Python 3.10
    import tomli as tomllib

DEFAULT_STREAMING_BLOCKLIST = (
    "open.spotify.com",
    "music.yandex.ru",
    "music.yandex.com",
    "youtube.com",
    "youtu.be",
    "music.youtube.com",
)

#: Параметры, которые нельзя хранить в config.toml.
SECRET_KEYS = frozenset({"bot_token", "jamendo_client_id"})


class ConfigError(ValueError):
    """Ошибка в настройках: бот с ними не запускается."""


@dataclass(frozen=True)
class Settings:
    """Все параметры бота со значениями по умолчанию (SRS, раздел 9)."""

    bot_token: str = ""
    owner_id: int = 0
    owner_contact: str = ""
    max_file_bytes: int = 50_000_000
    max_source_mb: int = 200
    max_duration_min: int = 34
    mp3_bitrate: str = "192k"
    workers: int = 2
    queue_max: int = 20
    rate_per_min: int = 5
    rate_per_day: int = 50
    violations_per_hour: int = 10
    auto_ban_minutes: int = 60
    connect_timeout_s: int = 10
    download_timeout_s: int = 300
    download_retries: int = 3
    ffmpeg_timeout_s: int = 300
    log_retention_days: int = 30
    streaming_blocklist: tuple = DEFAULT_STREAMING_BLOCKLIST
    jamendo_client_id: str = ""
    data_dir: Path = Path("data")
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    user_agent: str = "OpenMusicLinkBot/0.1"
    terms_url: str = ""
    privacy_url: str = ""
    log_level: str = "INFO"

    @property
    def max_source_bytes(self) -> int:
        """Возвращает лимит исходного файла в байтах."""
        return self.max_source_mb * 1024 * 1024

    @property
    def tmp_dir(self) -> Path:
        """Возвращает каталог временных файлов задач."""
        return self.data_dir / "tmp"

    @property
    def db_path(self) -> Path:
        """Возвращает путь к базе SQLite."""
        return self.data_dir / "bot.sqlite3"

    @property
    def log_dir(self) -> Path:
        """Возвращает каталог логов."""
        return self.data_dir / "logs"


def _read_dotenv(path: Path) -> dict[str, str]:
    """Читает пары КЛЮЧ=значение из файла .env; если файла нет, возвращает пустой словарь."""
    if not path.is_file():
        return {}
    result: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        result[key.strip()] = value
    return result


def _coerce(name: str, default: object, value: object, from_env: bool) -> object:
    """Приводит значение к типу параметра по умолчанию. Вызывает ConfigError, если это невозможно."""
    try:
        if isinstance(default, bool):
            if from_env:
                return str(value).strip().lower() in {"1", "true", "yes", "on"}
            return bool(value)
        if isinstance(default, int):
            return int(value)  # type: ignore[arg-type]
        if isinstance(default, tuple):
            if from_env:
                items = str(value).split(",")
            elif isinstance(value, list):
                items = value
            else:
                raise TypeError("ожидается список")
            return tuple(str(i).strip().lower() for i in items if str(i).strip())
        if isinstance(default, Path):
            return Path(str(value))
        return str(value)
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"Некорректное значение параметра {name.upper()}: {value!r}") from exc


def load_settings(
    config_path: Path = Path("config.toml"),
    env_path: Path = Path(".env"),
    environ: Mapping[str, str] | None = None,
) -> Settings:
    """Собирает настройки из окружения, .env и config.toml.

    Вызывает ConfigError, если нет токена, секрет записан в config.toml или параметр неизвестен.
    """
    # Переменные окружения важнее файла .env.
    env = dict(os.environ if environ is None else environ)
    for key, value in _read_dotenv(env_path).items():
        env.setdefault(key, value)

    # config.toml: без секретов и незнакомых параметров.
    raw: dict[str, object] = {}
    if config_path.is_file():
        try:
            raw = tomllib.loads(config_path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            raise ConfigError(f"Ошибка в {config_path}: {exc}") from exc
    leaked = SECRET_KEYS & raw.keys()
    if leaked:
        names = ", ".join(sorted(k.upper() for k in leaked))
        raise ConfigError(f"{names} нельзя хранить в {config_path}: используйте переменные окружения или .env")
    unknown = raw.keys() - {f.name for f in fields(Settings)}
    if unknown:
        raise ConfigError(f"Неизвестные параметры в {config_path}: {', '.join(sorted(unknown))}")

    # Для каждого параметра: окружение, затем config.toml, иначе значение по умолчанию.
    values: dict[str, object] = {}
    for f in fields(Settings):
        env_key = f.name.upper()
        if env_key in env and env[env_key] != "":
            values[f.name] = _coerce(f.name, f.default, env[env_key], from_env=True)
        elif f.name in raw:
            values[f.name] = _coerce(f.name, f.default, raw[f.name], from_env=False)

    settings = Settings(**values)  # type: ignore[arg-type]
    if not settings.bot_token:
        raise ConfigError("Не задан BOT_TOKEN (переменная окружения или файл .env)")
    if settings.workers < 1 or settings.queue_max < 1:
        raise ConfigError("WORKERS и QUEUE_MAX должны быть не меньше 1")
    return settings
