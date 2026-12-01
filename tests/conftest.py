"""Shared test helpers: a Telegram bot that never touches the network, and fake modules."""
from __future__ import annotations

import sys
import textwrap
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from telegram import Update
from telegram.ext import ApplicationBuilder, ExtBot

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import Config  # noqa: E402

ALLOWED = 1111
STRANGER = 2222
BOT_USER = {"id": 999, "is_bot": True, "first_name": "pi-hub", "username": "pihub_test_bot"}


class FakeBot(ExtBot):
    """Answers every Bot API call locally and records it in `calls`."""

    calls: list[tuple[str, dict]]  # set per instance via make_bot()

    async def _do_post(self, endpoint, data, **kwargs):  # noqa: D401
        self.calls.append((endpoint, dict(data)))
        if endpoint == "getMe":
            return BOT_USER
        if endpoint in ("sendMessage", "editMessageText"):
            return {
                "message_id": 42,
                "date": 0,
                "chat": {"id": data.get("chat_id", ALLOWED), "type": "private"},
                "text": data.get("text", ""),
            }
        return True


def make_bot() -> FakeBot:
    bot = FakeBot(token="123:TEST")
    with bot._unfrozen():
        bot.calls = []
    return bot


def sent_texts(bot: FakeBot) -> list[tuple[int, str]]:
    return [(d["chat_id"], d["text"]) for e, d in bot.calls if e == "sendMessage"]


@pytest.fixture
def modules_pkg(tmp_path, monkeypatch):
    """Create a throw-away modules package. Returns (package_name, add_module)."""
    name = f"testmods_{uuid.uuid4().hex[:8]}"
    pkg = tmp_path / name
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path))

    def add_module(mod_name: str, source: str) -> None:
        d = pkg / mod_name
        d.mkdir()
        (d / "__init__.py").write_text(textwrap.dedent(source), encoding="utf-8")

    return name, add_module


def make_config(modules: dict, allowed: int = ALLOWED) -> Config:
    return Config(
        root=ROOT,
        tz=ZoneInfo("Europe/Zurich"),
        modules=modules,
        telegram_token="123:TEST",
        allowed_id=allowed,
    )


def build_app(bot: FakeBot):
    return ApplicationBuilder().bot(bot).updater(None).build()


def msg_update(update_id: int, text: str, user_id: int = ALLOWED, chat_id: int | None = None,
               chat_type: str = "private") -> dict:
    chat_id = user_id if chat_id is None else chat_id
    data = {
        "update_id": update_id,
        "message": {
            "message_id": update_id,
            "date": 0,
            "chat": {"id": chat_id, "type": chat_type},
            "from": {"id": user_id, "is_bot": False, "first_name": "Test"},
            "text": text,
        },
    }
    if text.startswith("/"):
        length = len(text.split()[0])
        data["message"]["entities"] = [{"type": "bot_command", "offset": 0, "length": length}]
    return data


def cb_update(update_id: int, data: str, user_id: int = ALLOWED) -> dict:
    return {
        "update_id": update_id,
        "callback_query": {
            "id": f"q{update_id}",
            "from": {"id": user_id, "is_bot": False, "first_name": "Test"},
            "chat_instance": "ci",
            "data": data,
            "message": {
                "message_id": 7,
                "date": 0,
                "chat": {"id": user_id, "type": "private"},
                "text": "old",
            },
        },
    }


def to_update(data: dict, bot: FakeBot) -> Update:
    return Update.de_json(data, bot)
