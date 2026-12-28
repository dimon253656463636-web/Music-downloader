"""Точка входа: python -m musicbot.

Читает настройки, не даёт запустить вторую копию и перезапускает бота после сбоев.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import time
from pathlib import Path

from aiogram.exceptions import TelegramNetworkError, TelegramServerError, TelegramUnauthorizedError

from .alerts import Incidents
from .app import run, setup_logging
from .config import ConfigError, Settings, load_settings
from .instance import SingleInstance

log = logging.getLogger("musicbot")

#: Паузы перед перезапуском после аварийной остановки: при входе в Windows сеть может ещё не подняться.
RESTART_DELAYS_S = (5, 15, 30, 60, 120, 300)
#: Если бот проработал дольше, счётчик сбоев сбрасывается.
STABLE_RUN_S = 600

STARTUP_LOG = Path("data") / "logs" / "startup.log"


def _report(message: str) -> None:
    """Сообщает об ошибке до настройки логов: в консоль, а без неё (pythonw.exe) — в data/logs/startup.log."""
    if sys.stderr is not None:
        print(message, file=sys.stderr)
        return
    STARTUP_LOG.parent.mkdir(parents=True, exist_ok=True)
    with STARTUP_LOG.open("a", encoding="utf-8") as fh:
        fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")


def run_with_restarts(settings: Settings) -> int:
    """Запускает бота и перезапускает его после сбоев с растущей паузой (RESTART_DELAYS_S).

    Возвращает код завершения: 0 — обычная остановка, 2 — Telegram отклонил токен (перезапуск не поможет).
    """
    failures = 0
    incidents = Incidents()
    while True:
        started = time.monotonic()
        try:
            asyncio.run(run(settings, incidents))
            return 0
        except KeyboardInterrupt:
            return 0
        except TelegramUnauthorizedError:
            log.critical("Telegram отклонил BOT_TOKEN — проверьте токен в .env")
            return 2
        except Exception as exc:
            incidents.failure(crash=not isinstance(exc, (TelegramNetworkError, TelegramServerError)))
            log.exception("Бот аварийно остановлен")
        if time.monotonic() - started > STABLE_RUN_S:
            failures = 0
        delay = RESTART_DELAYS_S[min(failures, len(RESTART_DELAYS_S) - 1)]
        failures += 1
        log.info("Перезапуск через %s с", delay)
        try:
            time.sleep(delay)
        except KeyboardInterrupt:
            return 0


def main() -> int:
    """Готовит запуск: настройки, защита от второй копии, логи. Возвращает код завершения процесса."""
    try:
        settings = load_settings()
    except ConfigError as exc:
        _report(f"Ошибка конфигурации: {exc}")
        return 2
    lock = SingleInstance(settings.data_dir / "bot.lock")
    if not lock.acquire():
        _report("Бот уже запущен (занят data/bot.lock): второй экземпляр не стартует")
        return 3
    setup_logging(settings)
    try:
        return run_with_restarts(settings)
    finally:
        lock.release()


if __name__ == "__main__":
    sys.exit(main())
