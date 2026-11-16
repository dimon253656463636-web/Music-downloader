"""Сборка и запуск бота."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import logging.handlers
import sys

from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand, BotCommandScopeAllPrivateChats

from .config import Settings
from .context import AppContext
from .handlers.admin import create_admin_router
from .handlers.middleware import UserContextMiddleware
from .handlers.user import create_user_router
from .i18n import I18n
from .jobs import JobManager
from .media import Media
from .net import SafeHttp
from .ratelimit import RateLimiter
from .sources.registry import SourceRegistry
from .storage import Storage
from .tg import tg_call
from .urlcheck import check_host_policy

log = logging.getLogger("musicbot")

MAINTENANCE_INTERVAL_S = 600
USER_COMMANDS = ("start", "help", "sources", "cancel", "lang", "delete_my_data")


class SecretFilter(logging.Filter):
    """SR-NF-09: секреты не попадают в логи."""

    def __init__(self, secrets: list[str]) -> None:
        super().__init__()
        self._secrets = [s for s in secrets if s]

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        if any(s in message for s in self._secrets):
            for secret in self._secrets:
                message = message.replace(secret, "***")
            record.msg, record.args = message, None
        return True


def setup_logging(settings: Settings) -> None:
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    secret_filter = SecretFilter([settings.bot_token, settings.jamendo_client_id])
    handlers: list[logging.Handler] = [
        logging.handlers.TimedRotatingFileHandler(
            settings.log_dir / "bot.log", when="midnight", backupCount=settings.log_retention_days, encoding="utf-8"
        )
    ]
    if sys.stderr is not None:  # при запуске через pythonw.exe (автозапуск) консоли нет
        handlers.append(logging.StreamHandler(sys.stderr))
    root = logging.getLogger()
    for old in root.handlers[:]:
        root.removeHandler(old)
        old.close()
    for handler in handlers:
        handler.setFormatter(formatter)
        handler.addFilter(secret_filter)
        root.addHandler(handler)
    root.setLevel(settings.log_level.upper())
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)


async def _set_commands(bot: Bot, i18n: I18n) -> None:
    for lang in i18n.languages:
        commands = [BotCommand(command=c, description=i18n.t(lang, f"commands.{c}")) for c in USER_COMMANDS]
        await bot.set_my_commands(
            commands, scope=BotCommandScopeAllPrivateChats(), language_code=None if lang == "en" else lang
        )


async def _notify_owner(ctx: AppContext, bot: Bot, key: str) -> None:
    if not ctx.settings.owner_id:
        return
    owner = await ctx.storage.get_user(ctx.settings.owner_id)
    with contextlib.suppress(Exception):
        await tg_call(lambda: bot.send_message(ctx.settings.owner_id, ctx.i18n.t(owner.language if owner else "ru", key)))


async def _notify_interrupted(ctx: AppContext, bot: Bot) -> None:
    """SR-NF-05: пользователи прерванных перезапуском задач получают E-RESTART."""
    for job in await ctx.storage.take_interrupted_jobs():
        try:
            await tg_call(lambda: bot.send_message(job.user_id, ctx.i18n.error(job.language, "E-RESTART")))
        except Exception as exc:
            log.info("Не удалось уведомить %s о перезапуске: %s", job.user_id, exc)


async def _maintenance(ctx: AppContext) -> None:
    while True:
        await asyncio.sleep(MAINTENANCE_INTERVAL_S)
        try:
            removed = ctx.jobs.cleanup_tmp()
            if removed:
                log.info("Удалено устаревших временных каталогов: %s", removed)
            await ctx.storage.purge(ctx.storage.now() - ctx.settings.log_retention_days * 86400)
        except Exception:
            log.exception("Ошибка обслуживания")


def build_dispatcher(ctx: AppContext) -> Dispatcher:
    """Диспетчер и роутеры создаются заново при каждом запуске (в том числе после перезапуска в том же процессе)."""
    dp = Dispatcher(ctx=ctx)
    middleware = UserContextMiddleware()
    dp.message.outer_middleware(middleware)
    dp.callback_query.outer_middleware(middleware)
    if ctx.settings.owner_id:
        dp.include_router(create_admin_router(ctx.settings.owner_id))
    else:
        log.warning("OWNER_ID не задан: команды администратора недоступны")
    dp.include_router(create_user_router())
    return dp


async def run(settings: Settings) -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.tmp_dir.mkdir(parents=True, exist_ok=True)

    storage = await Storage.open(settings.db_path)
    i18n = I18n()
    registry = SourceRegistry.discover(settings)
    http = SafeHttp(
        user_agent=settings.user_agent,
        connect_timeout_s=settings.connect_timeout_s,
        retries=settings.download_retries,
        host_check=lambda host: check_host_policy(host, storage.banned_domains, settings.streaming_blocklist),
    )
    media = Media(settings.ffmpeg_path, settings.ffprobe_path, settings.ffmpeg_timeout_s)
    bot = Bot(settings.bot_token)
    jobs = JobManager(bot=bot, storage=storage, http=http, media=media, i18n=i18n, settings=settings)
    ctx = AppContext(
        settings=settings,
        storage=storage,
        i18n=i18n,
        registry=registry,
        limiter=RateLimiter(storage, settings),
        jobs=jobs,
        http=http,
        media=media,
    )

    dp = build_dispatcher(ctx)
    background: list[asyncio.Task[None]] = []
    try:
        await http.start()
        removed = jobs.cleanup_tmp(max_age_s=None)
        if removed:
            log.info("Удалены временные каталоги прошлого запуска: %s", removed)
        await storage.purge(storage.now() - settings.log_retention_days * 86400)
        me = await bot.get_me()
        log.info("Бот @%s запущен", me.username)
        await _set_commands(bot, i18n)
        if not media.available():
            log.critical("Не найдены ffmpeg/ffprobe (%s, %s)", settings.ffmpeg_path, settings.ffprobe_path)
            await _notify_owner(ctx, bot, "admin.ffmpeg_missing")
        jobs.start()
        background.append(asyncio.create_task(_notify_interrupted(ctx, bot)))
        background.append(asyncio.create_task(_maintenance(ctx)))
        await dp.start_polling(bot, allowed_updates=["message", "callback_query"])
    finally:
        for task in background:
            task.cancel()
        await asyncio.gather(*background, return_exceptions=True)
        await jobs.stop()
        await http.close()
        await bot.session.close()
        await storage.close()
        log.info("Бот остановлен")
