"""Команды владельца (SR-ADM-01 — SR-ADM-03, SR-ADM-05). Для остальных пользователей роутер не срабатывает.

Статистика доступна кнопкой «📊 Статистика» (она есть только у владельца) и командой /stats;
блокировки — командами с аргументом (/ban ID [часы] и т. д.).
"""

from __future__ import annotations

import time
from datetime import datetime

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from ..context import AppContext
from ..i18n import I18n
from ..keyboards import button_texts
from ..storage import FOREVER
from ..urlcheck import normalize_domain

#: Периоды статистики: ключ заголовка и длительность в секундах (None — всё время).
PERIODS = (("admin.period_day", 24 * 3600), ("admin.period_week", 7 * 24 * 3600), ("admin.period_all", None))


def create_admin_router(owner_id: int, i18n: I18n) -> Router:
    """Создаёт роутер команд владельца; сообщения остальных пользователей он пропускает дальше (SR-ADM-03)."""
    router = Router(name="admin")
    router.message.filter(F.from_user.id == owner_id)

    @router.message(F.text.in_(button_texts(i18n, "stats")))
    @router.message(Command("stats"))
    async def cmd_stats(message: Message, ctx: AppContext, lang: str) -> None:
        """Показывает очередь и статистику за 24 часа, 7 дней и всё время (SR-ADM-02)."""
        t = ctx.i18n.t
        blocks = [t(lang, "admin.stats_header"), t(lang, "admin.stats_queue", queued=ctx.jobs.queued, running=ctx.jobs.running)]
        now = ctx.storage.now()
        for title_key, period in PERIODS:
            data = await ctx.storage.stats(now - period if period else 0)

            def fmt(pairs: list[tuple[str, int]]) -> str:
                """Собирает пары «название число» в строку через запятую."""
                return ", ".join(f"{k} {v}" for k, v in pairs) or t(lang, "admin.none")

            blocks.append(
                t(
                    lang,
                    "admin.stats_period",
                    title=t(lang, title_key),
                    requests=data["requests"],
                    done=data["done"],
                    errors=fmt(data["errors"]),
                    users=data["users"],
                    sources=fmt(data["sources"]),
                )
            )
        await message.answer("\n\n".join(blocks))

    @router.message(Command("ban"))
    async def cmd_ban(message: Message, command: CommandObject, ctx: AppContext, lang: str) -> None:
        """Блокирует пользователя: /ban ID [часы], без часов — бессрочно. Его текущая задача отменяется (SR-ADM-05)."""
        args = (command.args or "").split()
        try:
            user_id = int(args[0])
            hours = float(args[1]) if len(args) > 1 else None
        except (IndexError, ValueError):
            await message.answer(ctx.i18n.t(lang, "admin.usage_ban"))
            return
        until = time.time() + hours * 3600 if hours else FOREVER
        await ctx.storage.ban_user(user_id, until, "owner")
        cancelled = await ctx.jobs.cancel_user(user_id, "E-BANNED")
        when = (
            ctx.i18n.t(lang, "admin.banned_until", until=datetime.fromtimestamp(until).strftime("%Y-%m-%d %H:%M"))
            if hours
            else ctx.i18n.t(lang, "admin.banned_forever")
        )
        text = ctx.i18n.t(lang, "admin.banned", user_id=user_id, until=when)
        if cancelled:
            text += "\n" + ctx.i18n.t(lang, "admin.job_cancelled")
        await message.answer(text)

    @router.message(Command("unban"))
    async def cmd_unban(message: Message, command: CommandObject, ctx: AppContext, lang: str) -> None:
        """Снимает блокировку пользователя: /unban ID."""
        try:
            user_id = int((command.args or "").split()[0])
        except (IndexError, ValueError):
            await message.answer(ctx.i18n.t(lang, "admin.usage_unban"))
            return
        key = "admin.unbanned" if await ctx.storage.unban_user(user_id) else "admin.not_banned"
        await message.answer(ctx.i18n.t(lang, key, user_id=user_id))

    @router.message(Command("ban_domain"))
    async def cmd_ban_domain(message: Message, command: CommandObject, ctx: AppContext, lang: str) -> None:
        """Блокирует домен с поддоменами и отменяет связанные с ним задачи: /ban_domain домен."""
        domain = normalize_domain(command.args or "")
        if not domain:
            await message.answer(ctx.i18n.t(lang, "admin.usage_ban_domain"))
            return
        await ctx.storage.ban_domain(domain, "owner")
        await ctx.jobs.cancel_domain(domain)
        await message.answer(ctx.i18n.t(lang, "admin.domain_banned", domain=domain))

    @router.message(Command("unban_domain"))
    async def cmd_unban_domain(message: Message, command: CommandObject, ctx: AppContext, lang: str) -> None:
        """Снимает блокировку домена: /unban_domain домен."""
        domain = normalize_domain(command.args or "")
        if not domain:
            await message.answer(ctx.i18n.t(lang, "admin.usage_unban_domain"))
            return
        key = "admin.domain_unbanned" if await ctx.storage.unban_domain(domain) else "admin.domain_not_banned"
        await message.answer(ctx.i18n.t(lang, key, domain=domain))

    return router
