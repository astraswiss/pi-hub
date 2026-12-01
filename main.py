"""pi-hub entry point: config -> logger -> loader -> run_polling."""
from __future__ import annotations

import sys
from pathlib import Path

from telegram import Update
from telegram.ext import Application, ApplicationBuilder, Defaults

from core.config import ConfigError, load_config
from core.loader import LoadReport, announce, close_all, install
from core.logger import setup_logging
from core.notify import Notifier

ROOT = Path(__file__).resolve().parent
TIMEOUT = 30  # seconds, for every Telegram call


def main() -> int:
    log = setup_logging(ROOT / "logs")
    try:
        config = load_config(ROOT)
    except ConfigError as exc:
        log.error("Configuration error: %s", exc)
        return 1

    notifier = Notifier(config.allowed_id)
    state: dict[str, LoadReport] = {}

    async def post_init(app: Application) -> None:
        await announce(app, state["report"], notifier)

    async def post_shutdown(app: Application) -> None:
        close_all(state["report"])
        log.info("pi-hub stopped")

    app = (
        ApplicationBuilder()
        .token(config.telegram_token)
        .defaults(Defaults(tzinfo=config.tz))
        .connect_timeout(TIMEOUT)
        .read_timeout(TIMEOUT)
        .write_timeout(TIMEOUT)
        .pool_timeout(TIMEOUT)
        .get_updates_connect_timeout(TIMEOUT)
        .get_updates_read_timeout(TIMEOUT)
        .get_updates_write_timeout(TIMEOUT)
        .get_updates_pool_timeout(TIMEOUT)
        .post_init(post_init)
        .post_shutdown(post_shutdown)
        .build()
    )
    notifier.bind(app.bot)
    state["report"] = install(app, config, notifier)

    log.info("pi-hub starting (long polling)")
    app.run_polling(allowed_updates=[Update.MESSAGE, Update.CALLBACK_QUERY])
    return 0


if __name__ == "__main__":
    sys.exit(main())
