"""Test module that fails halfway through register(), to check the loader isolates it.

Expected with `enabled: true`: start-up alert on Telegram naming crashtest, /crash_cmd is
unknown (the half-registered command was discarded), every other module still works.
"""
from __future__ import annotations

from telegram import Update
from telegram.ext import Application, ContextTypes

from core.context import ModuleContext


def register(app: Application, ctx: ModuleContext) -> None:
    async def never(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_message.reply_text("This must never be reachable.")

    ctx.add_command("crash_cmd", "Must not appear", never)
    raise RuntimeError("crashtest: failure in register() on purpose")
