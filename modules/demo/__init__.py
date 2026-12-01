"""Demo module, only to test the core (step 1). Disable it once system/radar are live."""
from __future__ import annotations

from datetime import datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, ContextTypes

from core.context import ModuleContext


def register(app: Application, ctx: ModuleContext) -> None:
    ctx.db.execute("CREATE TABLE IF NOT EXISTS pings (at TEXT NOT NULL)")
    ctx.db.commit()

    async def ping(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        now = datetime.now(ctx.tz)
        with ctx.db:
            ctx.db.execute("INSERT INTO pings (at) VALUES (?)", (now.isoformat(),))
        total = ctx.db.execute("SELECT COUNT(*) FROM pings").fetchone()[0]
        keyboard = InlineKeyboardMarkup(
            [[InlineKeyboardButton("👆 Premi", callback_data=ctx.callback_data("press", total))]]
        )
        await update.effective_message.reply_text(
            f"pong 🏓 — ore {now:%H:%M:%S}, ping totali: {total}", reply_markup=keyboard
        )

    async def boom(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        raise RuntimeError("errore di prova dal modulo demo")

    async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        _, action, item_id = query.data.split(":", 2)
        await query.answer()
        if action == "press":
            await query.edit_message_text(f"{query.message.text}\n\n✅ Pulsante premuto (ping {item_id})")

    ctx.add_command("ping", "Prova: risponde pong con un pulsante", ping)
    ctx.add_command("demo_errore", "Prova: genera un errore (deve arrivare un avviso)", boom)
    ctx.add_callback(on_button)
    ctx.log.info("demo registered")
