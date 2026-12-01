"""ALLOWED_ID filter.

Two layers:
1. A gate handler in group GATE_GROUP (runs before every other handler). Any update that does
   not come from ALLOWED_ID in its private chat is logged and stopped with
   ApplicationHandlerStop, so no handler can ever see it, even one added directly via `app`.
2. `restricted()` wraps every module/core handler as a second, independent check.
"""
from __future__ import annotations

import functools
import logging
from typing import Any, Awaitable, Callable

from telegram import Update
from telegram.ext import ApplicationHandlerStop, ContextTypes, TypeHandler

log = logging.getLogger("pi-hub.auth")

GATE_GROUP = -100

Handler = Callable[[Update, ContextTypes.DEFAULT_TYPE], Awaitable[Any]]


def is_allowed(update: object, allowed_id: int) -> bool:
    """True only for updates from ALLOWED_ID, in the private chat with the bot (or no chat)."""
    if not isinstance(update, Update):
        return False
    user = update.effective_user
    if user is None or user.id != allowed_id:
        return False
    chat = update.effective_chat
    # In a private chat the chat id equals the user id; this blocks groups/channels where
    # replies would be visible to other people.
    if chat is not None and chat.id != allowed_id:
        return False
    return True


def _describe(update: object) -> str:
    if not isinstance(update, Update):
        return f"non-Update object {type(update).__name__}"
    user = update.effective_user
    chat = update.effective_chat
    kind = "callback" if update.callback_query else "message" if update.message else "other"
    return (
        f"update {update.update_id} ({kind}) from user "
        f"{user.id if user else None} (@{user.username if user else None}) "
        f"in chat {chat.id if chat else None}"
    )


def make_gate(allowed_id: int) -> TypeHandler:
    async def gate(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
        if is_allowed(update, allowed_id):
            return
        log.warning("Blocked %s", _describe(update))
        raise ApplicationHandlerStop

    # object, not Update: the gate also stops anything unusual put on the update queue.
    return TypeHandler(object, gate)


def restricted(handler: Handler, allowed_id: int) -> Handler:
    @functools.wraps(handler)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> Any:
        if not is_allowed(update, allowed_id):
            log.warning("Blocked (handler check) %s", _describe(update))
            return None
        return await handler(update, context)

    return wrapper
