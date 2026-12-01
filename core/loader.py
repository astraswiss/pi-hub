"""Load enabled modules in isolation, then add core commands (/start, /help) and fallbacks."""
from __future__ import annotations

import importlib
import inspect
import logging
from dataclasses import dataclass, field
from pathlib import Path

from telegram import BotCommand, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from core.auth import GATE_GROUP, make_gate, restricted
from core.config import Config
from core.context import RESERVED_COMMANDS, ModuleContext
from core.notify import Notifier, make_error_handler

log = logging.getLogger("pi-hub.loader")

HANDLER_GROUP = 0


@dataclass
class LoadReport:
    loaded: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)  # name -> short error
    commands: list[tuple[str, str, str]] = field(default_factory=list)  # (cmd, desc, module)
    contexts: list[ModuleContext] = field(default_factory=list)


def load_modules(
    app: Application,
    config: Config,
    notifier: Notifier,
    package: str = "modules",
    data_dir: Path | None = None,
) -> LoadReport:
    """Import and register every enabled module. A failing module is skipped entirely."""
    if app.job_queue is None:
        raise RuntimeError("JobQueue missing: install python-telegram-bot[job-queue]")
    report = LoadReport()
    taken = set(RESERVED_COMMANDS)

    for name, settings in config.modules.items():
        if not config.is_enabled(name):
            log.info("Module %s disabled, not loaded", name)
            continue
        ctx = ModuleContext(name, settings, config.tz, config.allowed_id, notifier, data_dir)
        try:
            module = importlib.import_module(f"{package}.{name}")
            register = getattr(module, "register", None)
            if not callable(register):
                raise TypeError("module has no register(app, ctx) function")
            if inspect.iscoroutinefunction(register):
                raise TypeError("register(app, ctx) must be a normal function, not async")
            register(app, ctx)
            clash = sorted({cmd for cmd, _ in ctx.commands} & taken)
            if clash:
                raise ValueError("command already used by another module: /" + ", /".join(clash))
        except Exception as exc:
            log.exception("Module %s failed to load; skipped", name)
            report.failed[name] = f"{type(exc).__name__}: {exc}"
            ctx.close()
            continue

        # Commit only now: a module that failed above leaves no handlers, commands or jobs.
        for handler in ctx.handlers:
            app.add_handler(handler, group=HANDLER_GROUP)
        for schedule in ctx.jobs:
            schedule(app.job_queue)
        taken.update(cmd for cmd, _ in ctx.commands)
        report.commands.extend((cmd, desc, name) for cmd, desc in ctx.commands)
        report.contexts.append(ctx)
        report.loaded.append(name)
        log.info("Module %s loaded (%d commands, %d jobs)", name, len(ctx.commands), len(ctx.jobs))

    return report


def help_text(report: LoadReport) -> str:
    lines = ["pi-hub — comandi disponibili:", "", "/help — questo elenco"]
    current = None
    for cmd, desc, module in report.commands:
        if module != current:
            lines += ["", f"[{module}]"]
            current = module
        lines.append(f"/{cmd} — {desc}")
    if report.failed:
        lines += ["", "⚠️ Moduli non caricati: " + ", ".join(report.failed)]
    return "\n".join(lines)


def startup_text(report: LoadReport) -> str:
    loaded = ", ".join(report.loaded) or "nessuno"
    failed = ", ".join(report.failed) or "nessuno"
    lines = [f"🟢 pi-hub avviato: moduli attivi {loaded}, falliti {failed}"]
    for name, error in report.failed.items():
        lines.append(f"⚠️ {name}: {error}")
    return "\n".join(lines)


def install(
    app: Application,
    config: Config,
    notifier: Notifier,
    package: str = "modules",
    data_dir: Path | None = None,
) -> LoadReport:
    """Wire everything onto the Application: gate, modules, core commands, fallbacks, errors."""
    allowed = config.allowed_id
    app.add_handler(make_gate(allowed), group=GATE_GROUP)

    report = load_modules(app, config, notifier, package, data_dir)

    async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        active = ", ".join(report.loaded) or "nessuno"
        await update.effective_message.reply_text(
            f"Ciao! pi-hub è attivo.\nModuli attivi: {active}.\nScrivi /help per i comandi."
        )

    async def show_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_message.reply_text(help_text(report))

    async def unknown_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.callback_query.answer("Pulsante non più attivo.")

    async def unknown_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        await update.effective_message.reply_text("Comando sconosciuto. Scrivi /help.")

    only_me = filters.User(user_id=allowed) & filters.ChatType.PRIVATE
    # Added after the modules: inside a group the first matching handler wins, so these
    # fallbacks only see what no module handled.
    for cmd, handler in (("start", start), ("help", show_help)):
        app.add_handler(
            CommandHandler(cmd, restricted(handler, allowed), filters=only_me), group=HANDLER_GROUP
        )
    app.add_handler(CallbackQueryHandler(restricted(unknown_button, allowed)), group=HANDLER_GROUP)
    app.add_handler(
        MessageHandler(filters.COMMAND & only_me, restricted(unknown_command, allowed)),
        group=HANDLER_GROUP,
    )
    app.add_error_handler(make_error_handler(notifier))
    return report


async def announce(app: Application, report: LoadReport, notifier: Notifier) -> None:
    """After start-up: publish the command menu and send the start-up message."""
    menu = [BotCommand("help", "Elenco comandi")]
    menu += [BotCommand(cmd, desc) for cmd, desc, _ in report.commands]
    try:
        await app.bot.set_my_commands(menu[:100])  # Telegram allows at most 100
    except Exception:
        log.exception("set_my_commands failed")
    text = startup_text(report)
    log.info(text.replace("\n", " | "))
    await notifier.send(text)


def close_all(report: LoadReport) -> None:
    for ctx in report.contexts:
        ctx.close()
