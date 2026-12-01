"""ModuleContext: the only door between a module and the core.

Everything a module registers (commands, buttons, jobs) is collected here first and handed to
the Application by the loader only after register() succeeded. A module that fails halfway
therefore leaves nothing behind.
"""
from __future__ import annotations

import functools
import logging
import re
import sqlite3
from datetime import time as dtime, timedelta
from pathlib import Path
from typing import Any, Awaitable, Callable, Iterable
from zoneinfo import ZoneInfo

from telegram import Update
from telegram.ext import (
    BaseHandler,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    JobQueue,
    filters,
)

from core import config as core_config
from core.auth import restricted
from core.db import open_db
from core.notify import Notifier

Handler = Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable[Any]]
JobCallback = Callable[[ContextTypes.DEFAULT_TYPE], Awaitable[Any]]

RESERVED_COMMANDS = frozenset({"start", "help"})
COMMAND_RE = re.compile(r"^[a-z0-9_]{1,32}$")  # Telegram's rule for bot commands
CALLBACK_MAX_BYTES = 64  # Telegram's limit for callback_data
# python-telegram-bot numbers weekdays 0-6 starting from Sunday.
DAYS = {"sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6}
ALL_DAYS = tuple(range(7))


class ModuleContext:
    def __init__(
        self,
        name: str,
        settings: dict[str, Any],
        tz: ZoneInfo,
        allowed_id: int,
        notifier: Notifier,
        data_dir: Path | None = None,
    ) -> None:
        self.name = name
        self.settings = settings
        self.tz = tz
        self.log = logging.getLogger(f"pi-hub.{name}")
        self._allowed_id = allowed_id
        self._notifier = notifier
        self._data_dir = data_dir
        self._db: sqlite3.Connection | None = None
        # Collected during register(); committed by the loader.
        self.handlers: list[BaseHandler] = []
        self.commands: list[tuple[str, str]] = []
        self.jobs: list[Callable[[JobQueue], Any]] = []

    # --- resources -------------------------------------------------------------------------

    @property
    def db(self) -> sqlite3.Connection:
        """Connection to data/<name>.db, opened on first use."""
        if self._db is None:
            self._db = open_db(self.name, self._data_dir)
        return self._db

    def close(self) -> None:
        if self._db is not None:
            self._db.close()
            self._db = None

    def secret(self, key: str) -> str:
        return core_config.secret(key)

    async def notify(self, text: str) -> bool:
        return await self._notifier.send(f"[{self.name}] {text}")

    # --- Telegram --------------------------------------------------------------------------

    def add_command(self, command: str, description: str, handler: Handler) -> None:
        if not COMMAND_RE.match(command):
            raise ValueError(f"Invalid command {command!r}: use 1-32 chars a-z, 0-9, _")
        if command in RESERVED_COMMANDS:
            raise ValueError(f"/{command} is reserved for the core")
        if any(c == command for c, _ in self.commands):
            raise ValueError(f"/{command} registered twice")
        if not 1 <= len(description) <= 256:
            raise ValueError("Command description must be 1-256 characters")
        self.handlers.append(
            CommandHandler(
                command,
                restricted(handler, self._allowed_id),
                filters=filters.User(user_id=self._allowed_id) & filters.ChatType.PRIVATE,
            )
        )
        self.commands.append((command, description))

    def add_callback(self, handler: Handler) -> None:
        """Receive only button presses whose data starts with '<name>:'."""
        self.handlers.append(
            CallbackQueryHandler(
                restricted(handler, self._allowed_id), pattern=rf"^{re.escape(self.name)}:"
            )
        )

    def callback_data(self, action: str, item_id: str | int = "") -> str:
        """Build '<name>:<action>:<id>' and check Telegram's 64-byte limit."""
        data = f"{self.name}:{action}:{item_id}"
        if len(data.encode("utf-8")) > CALLBACK_MAX_BYTES:
            raise ValueError(f"callback_data longer than {CALLBACK_MAX_BYTES} bytes: {data!r}")
        return data

    # --- jobs ------------------------------------------------------------------------------

    def run_daily(
        self, callback: JobCallback, time: str | dtime, days: Iterable[str] | None = None
    ) -> None:
        """Run at `time` ("HH:MM" or datetime.time, in ctx.tz) on `days` (["mon", ...])."""
        at = self._parse_time(time)
        day_numbers = self._parse_days(days)
        job = self._guard_job(callback)
        name = f"{self.name}:{callback.__name__}"
        self.jobs.append(lambda jq: jq.run_daily(job, time=at, days=day_numbers, name=name))

    def run_repeating(
        self,
        callback: JobCallback,
        interval: float | timedelta,
        first: float | timedelta | None = None,
    ) -> None:
        """Run every `interval` (seconds or timedelta).

        First run after `first` (seconds from now or timedelta); default: after one interval.
        0 does not mean "now" (APScheduler limitation): use a few seconds instead.
        """
        seconds = interval.total_seconds() if isinstance(interval, timedelta) else float(interval)
        if seconds <= 0:
            raise ValueError("interval must be positive")
        job = self._guard_job(callback)
        name = f"{self.name}:{callback.__name__}"
        self.jobs.append(
            lambda jq: jq.run_repeating(job, interval=interval, first=first, name=name)
        )

    def _guard_job(self, callback: JobCallback) -> JobCallback:
        @functools.wraps(callback)
        async def job(context: ContextTypes.DEFAULT_TYPE) -> None:
            try:
                await callback(context)
            except Exception as exc:
                self.log.exception("Job %s failed", callback.__name__)
                await self.notify(
                    f"⚠️ Errore nel job {callback.__name__}: {type(exc).__name__}: {exc}"
                )

        return job

    def _parse_time(self, value: str | dtime) -> dtime:
        if isinstance(value, str):
            match = re.fullmatch(r"(\d{1,2}):(\d{2})", value.strip())
            if not match:
                raise ValueError(f"Invalid time {value!r}: use 'HH:MM'")
            value = dtime(int(match[1]), int(match[2]))
        if not isinstance(value, dtime):
            raise TypeError("time must be 'HH:MM' or datetime.time")
        return value if value.tzinfo else value.replace(tzinfo=self.tz)

    @staticmethod
    def _parse_days(days: Iterable[str] | None) -> tuple[int, ...]:
        if days is None:
            return ALL_DAYS
        if isinstance(days, str):
            raise TypeError("days must be a list like ['mon', 'tue'], not a string")
        result = []
        for day in days:
            key = str(day).strip().lower()[:3]
            if key not in DAYS:
                raise ValueError(f"Invalid day {day!r}: use mon, tue, wed, thu, fri, sat, sun")
            result.append(DAYS[key])
        if not result:
            raise ValueError("days is empty")
        return tuple(sorted(set(result)))
