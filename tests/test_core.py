"""Core tests: ALLOWED_ID filter, module isolation, ModuleContext rules, config."""
from __future__ import annotations

import asyncio
import importlib
from datetime import time as dtime, timedelta

import pytest
from telegram.ext import CallbackQueryHandler, CommandHandler

from conftest import (
    ALLOWED,
    STRANGER,
    build_app,
    cb_update,
    make_bot,
    make_config,
    msg_update,
    sent_texts,
    to_update,
)
from core.config import ConfigError, load_config
from core.context import ModuleContext
from core.loader import announce, help_text, install
from core.notify import Notifier

GOOD = """
CALLS = []

def register(app, ctx):
    async def hello(update, context):
        CALLS.append("hello")
        await update.effective_message.reply_text("hi")

    async def fail(update, context):
        raise RuntimeError("kaputt")

    async def on_button(update, context):
        CALLS.append(update.callback_query.data)
        await update.callback_query.answer()

    ctx.add_command("hello", "Say hi", hello)
    ctx.add_command("fail", "Raise", fail)
    ctx.add_callback(on_button)
"""

BROKEN = """
def register(app, ctx):
    async def h(update, context):
        pass
    ctx.add_command("broken_cmd", "Never", h)
    ctx.run_repeating(h, 60)
    raise RuntimeError("boom in register")
"""

DUPLICATE = """
def register(app, ctx):
    async def h(update, context):
        pass
    ctx.add_command("hello", "Same name as good", h)
"""

NOT_IMPORTED = """
raise RuntimeError("a disabled module must never be imported")
"""


def setup(modules_pkg, tmp_path, enabled: dict[str, bool]):
    pkg, add = modules_pkg
    sources = {"good": GOOD, "broken": BROKEN, "dup": DUPLICATE, "off": NOT_IMPORTED}
    for name in enabled:
        add(name, sources[name])
    config = make_config({n: {"enabled": e} for n, e in enabled.items()})
    bot = make_bot()
    app = build_app(bot)
    notifier = Notifier(ALLOWED)
    notifier.bind(bot)
    report = install(app, config, notifier, package=pkg, data_dir=tmp_path / "data")
    good = importlib.import_module(f"{pkg}.good") if "good" in report.loaded else None
    return bot, app, notifier, report, good


async def feed(app, bot, *updates):
    await app.initialize()
    try:
        for data in updates:
            await app.process_update(to_update(data, bot))
    finally:
        await app.shutdown()


def run(coro):
    return asyncio.run(coro)


# --- ALLOWED_ID filter -------------------------------------------------------------------------


def test_allowed_user_reaches_module_command(modules_pkg, tmp_path):
    bot, app, _, _, good = setup(modules_pkg, tmp_path, {"good": True})
    run(feed(app, bot, msg_update(1, "/hello")))
    assert good.CALLS == ["hello"]
    assert sent_texts(bot) == [(ALLOWED, "hi")]


def test_stranger_gets_no_answer_at_all(modules_pkg, tmp_path, caplog):
    bot, app, _, _, good = setup(modules_pkg, tmp_path, {"good": True})
    run(feed(
        app, bot,
        msg_update(1, "/hello", user_id=STRANGER),
        msg_update(2, "/help", user_id=STRANGER),
        msg_update(3, "/start", user_id=STRANGER),
        msg_update(4, "/nonexistent", user_id=STRANGER),
        msg_update(5, "ciao", user_id=STRANGER),
        cb_update(6, "good:x:1", user_id=STRANGER),
        cb_update(7, "other:x:1", user_id=STRANGER),
    ))
    assert good.CALLS == []
    sent = [e for e, _ in bot.calls if e not in ("getMe",)]
    assert sent == [], f"stranger received something: {sent}"
    assert caplog.text.count("Blocked update") == 7


def test_allowed_user_in_a_group_is_blocked(modules_pkg, tmp_path):
    bot, app, _, _, good = setup(modules_pkg, tmp_path, {"good": True})
    run(feed(app, bot, msg_update(1, "/hello", chat_id=-100555, chat_type="supergroup")))
    assert good.CALLS == []
    assert sent_texts(bot) == []


def test_handler_added_directly_on_app_is_still_gated(modules_pkg, tmp_path):
    pkg, add = modules_pkg
    add("raw", """
CALLS = []
from telegram.ext import MessageHandler, filters

def register(app, ctx):
    async def anything(update, context):
        CALLS.append(update.effective_user.id)
    app.add_handler(MessageHandler(filters.ALL, anything), group=5)
""")
    bot = make_bot()
    app = build_app(bot)
    notifier = Notifier(ALLOWED)
    notifier.bind(bot)
    install(app, make_config({"raw": {"enabled": True}}), notifier, pkg, tmp_path / "data")
    raw = importlib.import_module(f"{pkg}.raw")
    run(feed(app, bot, msg_update(1, "hi", user_id=STRANGER), msg_update(2, "hi")))
    assert raw.CALLS == [ALLOWED]


def test_callbacks_are_routed_by_prefix_and_unknown_ones_answered(modules_pkg, tmp_path):
    bot, app, _, _, good = setup(modules_pkg, tmp_path, {"good": True})
    run(feed(app, bot, cb_update(1, "good:press:9"), cb_update(2, "goodx:press:9"),
             cb_update(3, "radar:used:CHE-1")))
    assert good.CALLS == ["good:press:9"]
    answers = [d.get("text") for e, d in bot.calls if e == "answerCallbackQuery"]
    assert answers == [None, "Pulsante non più attivo.", "Pulsante non più attivo."]


# --- loader isolation --------------------------------------------------------------------------


def test_broken_module_is_isolated_and_reported(modules_pkg, tmp_path):
    bot, app, notifier, report, good = setup(
        modules_pkg, tmp_path, {"broken": True, "good": True}
    )
    assert report.loaded == ["good"]
    assert "boom in register" in report.failed["broken"]
    commands = {c for h in app.handlers[0] if isinstance(h, CommandHandler) for c in h.commands}
    assert "broken_cmd" not in commands and "hello" in commands
    assert app.job_queue.jobs() == ()  # the broken module's job was never scheduled

    async def go():
        await app.initialize()
        try:
            await announce(app, report, notifier)
            await app.process_update(to_update(msg_update(1, "/broken_cmd"), bot))
            await app.process_update(to_update(msg_update(2, "/hello"), bot))
        finally:
            await app.shutdown()

    run(go())
    texts = [t for _, t in sent_texts(bot)]
    assert "moduli attivi good, falliti broken" in texts[0]
    assert "boom in register" in texts[0]
    assert texts[1] == "Comando sconosciuto. Scrivi /help."
    assert texts[2] == "hi"
    menu = next(d for e, d in bot.calls if e == "setMyCommands")["commands"]
    assert [c["command"] for c in menu] == ["help", "hello", "fail"]


def test_disabled_module_is_not_even_imported(modules_pkg, tmp_path):
    _, _, _, report, _ = setup(modules_pkg, tmp_path, {"off": False, "good": True})
    assert report.loaded == ["good"] and report.failed == {}


def test_duplicate_command_makes_second_module_fail(modules_pkg, tmp_path):
    _, _, _, report, _ = setup(modules_pkg, tmp_path, {"good": True, "dup": True})
    assert report.loaded == ["good"]
    assert "/hello" in report.failed["dup"]


def test_help_lists_module_commands(modules_pkg, tmp_path):
    bot, app, _, report, _ = setup(modules_pkg, tmp_path, {"good": True, "broken": True})
    run(feed(app, bot, msg_update(1, "/help")))
    (_, text), = sent_texts(bot)
    assert text == help_text(report)
    assert "/hello — Say hi" in text and "[good]" in text
    assert "Moduli non caricati: broken" in text


def test_handler_exception_is_notified(modules_pkg, tmp_path):
    bot, app, _, _, _ = setup(modules_pkg, tmp_path, {"good": True})
    run(feed(app, bot, msg_update(1, "/fail")))
    (chat, text), = sent_texts(bot)
    assert chat == ALLOWED
    assert text == "⚠️ Errore (comando: /fail): RuntimeError: kaputt"


# --- ModuleContext ----------------------------------------------------------------------------


def make_ctx(tmp_path, name="mod"):
    bot = make_bot()
    notifier = Notifier(ALLOWED)
    notifier.bind(bot)
    from zoneinfo import ZoneInfo
    return ModuleContext(name, {}, ZoneInfo("Europe/Zurich"), ALLOWED, notifier,
                         tmp_path / "data"), bot


async def _noop(*args):
    return None


@pytest.mark.parametrize("cmd", ["start", "help", "Bad", "with-dash", "", "x" * 33])
def test_invalid_or_reserved_commands_rejected(tmp_path, cmd):
    ctx, _ = make_ctx(tmp_path)
    with pytest.raises(ValueError):
        ctx.add_command(cmd, "desc", _noop)


def test_callback_handler_and_data(tmp_path):
    ctx, _ = make_ctx(tmp_path, "radar")
    ctx.add_callback(_noop)
    (handler,) = ctx.handlers
    assert isinstance(handler, CallbackQueryHandler)
    assert ctx.callback_data("used", "CHE-123.456.789") == "radar:used:CHE-123.456.789"
    with pytest.raises(ValueError):
        ctx.callback_data("used", "x" * 60)


def test_run_daily_parses_time_and_days(tmp_path):
    ctx, _ = make_ctx(tmp_path)
    assert ctx._parse_time("07:30") == dtime(7, 30, tzinfo=ctx.tz)
    assert ctx._parse_days(["mon", "tue", "wed", "thu", "fri"]) == (1, 2, 3, 4, 5)
    assert ctx._parse_days(None) == (0, 1, 2, 3, 4, 5, 6)
    for bad in (["lun"], "mon", []):
        with pytest.raises((ValueError, TypeError)):
            ctx._parse_days(bad)
    with pytest.raises(ValueError):
        ctx._parse_time("7.30")
    with pytest.raises(ValueError):
        ctx.run_repeating(_noop, timedelta(0))


def test_failing_job_is_logged_and_notified_not_raised(tmp_path):
    ctx, bot = make_ctx(tmp_path, "system")

    async def check(context):
        raise OSError("sensor gone")

    guarded = ctx._guard_job(check)
    run(guarded(None))  # must not raise
    assert sent_texts(bot) == [
        (ALLOWED, "[system] ⚠️ Errore nel job check: OSError: sensor gone")
    ]


def test_jobs_are_scheduled_on_commit(modules_pkg, tmp_path):
    pkg, add = modules_pkg
    add("jobs", """
def register(app, ctx):
    async def tick(context):
        pass
    ctx.run_daily(tick, "07:30", ["mon", "fri"])
    ctx.run_repeating(tick, 300)
""")
    bot = make_bot()
    app = build_app(bot)
    notifier = Notifier(ALLOWED)
    install(app, make_config({"jobs": {"enabled": True}}), notifier, pkg, tmp_path / "data")
    names = sorted(j.name for j in app.job_queue.jobs())
    assert names == ["jobs:tick", "jobs:tick"]


def test_db_is_per_module_file(tmp_path):
    ctx, _ = make_ctx(tmp_path, "radar")
    ctx.db.execute("CREATE TABLE IF NOT EXISTS t (x)")
    ctx.close()
    assert (tmp_path / "data" / "radar.db").is_file()


def test_notifier_dedupes_and_never_raises():
    class Boom:
        async def send_message(self, *a, **k):
            raise ConnectionError("down")

    n = Notifier(ALLOWED)
    assert run(n.send("x")) is False  # not bound
    n.bind(Boom())
    assert run(n.send("x")) is False  # send failed, no exception

    bot = make_bot()
    n.bind(bot)
    assert run(n.send("same")) is True
    assert run(n.send("same")) is False
    assert len(sent_texts(bot)) == 1


# --- config -----------------------------------------------------------------------------------


def write_config(tmp_path, text):
    (tmp_path / "config.yaml").write_text(text, encoding="utf-8")


def test_config_loads(tmp_path, monkeypatch):
    write_config(tmp_path, "timezone: Europe/Zurich\nmodules:\n  demo:\n    enabled: true\n"
                           "  other:\n    enabled: false\n")
    monkeypatch.setenv("TELEGRAM_TOKEN", "1:abc")
    monkeypatch.setenv("ALLOWED_ID", "42")
    cfg = load_config(tmp_path)
    assert cfg.allowed_id == 42
    assert cfg.is_enabled("demo") and not cfg.is_enabled("other")


@pytest.mark.parametrize("env, yaml_text", [
    ({"TELEGRAM_TOKEN": "", "ALLOWED_ID": "42"}, "modules: {}\n"),
    ({"TELEGRAM_TOKEN": "1:abc", "ALLOWED_ID": "me"}, "modules: {}\n"),
    ({"TELEGRAM_TOKEN": "1:abc", "ALLOWED_ID": "42"}, "modules:\n  Bad-Name: {}\n"),
    ({"TELEGRAM_TOKEN": "1:abc", "ALLOWED_ID": "42"}, "timezone: Mars/Base\n"),
])
def test_config_errors_are_clear(tmp_path, monkeypatch, env, yaml_text):
    write_config(tmp_path, yaml_text)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(ConfigError):
        load_config(tmp_path)


def test_real_config_yaml_is_valid(monkeypatch):
    from conftest import ROOT
    monkeypatch.setenv("TELEGRAM_TOKEN", "1:abc")
    monkeypatch.setenv("ALLOWED_ID", "42")
    cfg = load_config(ROOT)
    assert cfg.is_enabled("demo")
    assert len(cfg.modules["radar"]["communes"]) > 50
