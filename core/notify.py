"""Telegram alerts to ALLOWED_ID (errors, APIs down) and the global error handler."""
from __future__ import annotations

import logging
import time

from telegram import Bot, Update
from telegram.error import NetworkError
from telegram.ext import ContextTypes

log = logging.getLogger("pi-hub.notify")

MAX_LEN = 4000  # Telegram limit is 4096 characters
DEDUPE_SECONDS = 300  # same text within 5 minutes is sent only once (avoids alert storms)


class Notifier:
    def __init__(self, chat_id: int) -> None:
        self.chat_id = chat_id
        self._bot: Bot | None = None
        self._last_sent: dict[str, float] = {}

    def bind(self, bot: Bot) -> None:
        self._bot = bot

    async def send(self, text: str) -> bool:
        """Send an alert. Never raises: a failing alert is logged, nothing else breaks."""
        if self._bot is None:
            log.warning("Notifier not bound to a bot, dropped: %s", text)
            return False
        now = time.monotonic()
        last = self._last_sent.get(text)
        if last is not None and now - last < DEDUPE_SECONDS:
            log.info("Duplicate alert suppressed: %s", text)
            return False
        if len(text) > MAX_LEN:
            text = text[: MAX_LEN - 1] + "…"
        try:
            await self._bot.send_message(self.chat_id, text)
        except Exception:
            log.exception("Could not send Telegram alert: %s", text)
            return False
        self._last_sent[text] = now
        return True


def make_error_handler(notifier: Notifier):
    async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        error = context.error
        if isinstance(error, NetworkError) and update is None:
            # Polling hiccup (Wi-Fi, Telegram down): PTB retries by itself; alerting
            # through Telegram would fail anyway.
            log.warning("Telegram network error while polling: %s", error)
            return
        log.error("Unhandled error", exc_info=error)
        where = ""
        if isinstance(update, Update):
            if update.message and update.message.text:
                where = f" (comando: {update.message.text.split()[0][:40]})"
            elif update.callback_query and update.callback_query.data:
                where = f" (pulsante: {update.callback_query.data[:64]})"
        await notifier.send(f"⚠️ Errore{where}: {type(error).__name__}: {error}")

    return on_error
