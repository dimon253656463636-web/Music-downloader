"""Команды владельца (SR-ADM-01 — SR-ADM-03, SR-ADM-05). Для остальных пользователей роутер не срабатывает."""

from __future__ import annotations

import time
from datetime import datetime

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from ..context import AppContext
from ..storage import FOREVER
from ..urlcheck import normalize_domain

PERIODS = (("admin.period_day", 24 * 3600), ("admin.period_week", 7 * 24 * 3600), ("admin.period_all", None))


def create_admin_router(owner_id: int) -> Router:
    router = Router(name="admin")
    router.message.filter(F.from_user.id == owner_id)

    @router.message(Command("stats"))
    async def cmd_stats(message: Message, ctx: AppContext, lang: str) -> None:
        t = ctx.i18n.t
        blocks = [t(lang, "admin.stats_header"), t(lang, "admin.stats_queue", queued=ctx.jobs.queued, running=ctx.jobs.running)]
        now = ctx.storage.now()
        for title_key, period in PERIODS:
            data = await ctx.storage.stats(now - period if period else 0)

            def fmt(pairs: list[tuple[str, int]]) -> str:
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
        try:
            user_id = int((command.args or "").split()[0])
        except (IndexError, ValueError):
            await message.answer(ctx.i18n.t(lang, "admin.usage_unban"))
            return
        key = "admin.unbanned" if await ctx.storage.unban_user(user_id) else "admin.not_banned"
        await message.answer(ctx.i18n.t(lang, key, user_id=user_id))

    @router.message(Command("ban_domain"))
    async def cmd_ban_domain(message: Message, command: CommandObject, ctx: AppContext, lang: str) -> None:
        domain = normalize_domain(command.args or "")
        if not domain:
            await message.answer(ctx.i18n.t(lang, "admin.usage_ban_domain"))
            return
        await ctx.storage.ban_domain(domain, "owner")
        await ctx.jobs.cancel_domain(domain)
        await message.answer(ctx.i18n.t(lang, "admin.domain_banned", domain=domain))

    @router.message(Command("unban_domain"))
    async def cmd_unban_domain(message: Message, command: CommandObject, ctx: AppContext, lang: str) -> None:
        domain = normalize_domain(command.args or "")
        if not domain:
            await message.answer(ctx.i18n.t(lang, "admin.usage_unban_domain"))
            return
        key = "admin.domain_unbanned" if await ctx.storage.unban_domain(domain) else "admin.domain_not_banned"
        await message.answer(ctx.i18n.t(lang, key, domain=domain))

    return router
