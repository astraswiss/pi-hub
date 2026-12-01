"""Load secrets from .env and settings from config.yaml."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from dotenv import load_dotenv

MODULE_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


class ConfigError(Exception):
    """Configuration or secret is missing/invalid. The message is meant for humans."""


@dataclass(frozen=True)
class Config:
    root: Path
    tz: ZoneInfo
    modules: dict[str, dict[str, Any]]  # every module listed in config.yaml -> its settings
    telegram_token: str
    allowed_id: int

    def is_enabled(self, name: str) -> bool:
        return self.modules.get(name, {}).get("enabled") is True


def secret(key: str) -> str:
    """Return a secret from the environment (.env). Raise a clear error if missing."""
    value = os.environ.get(key, "").strip()
    if not value:
        raise ConfigError(f"Secret {key!r} is missing: add it to .env (see .env.example)")
    return value


def load_config(root: Path) -> Config:
    load_dotenv(root / ".env")  # does not override variables already set in the environment

    path = root / "config.yaml"
    if not path.is_file():
        raise ConfigError(f"{path} not found")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"config.yaml is not valid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError("config.yaml must be a mapping")

    tz_name = raw.get("timezone", "Europe/Zurich")
    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ConfigError(f"Unknown timezone {tz_name!r}") from exc

    modules_raw = raw.get("modules") or {}
    if not isinstance(modules_raw, dict):
        raise ConfigError("'modules' in config.yaml must be a mapping")
    modules: dict[str, dict[str, Any]] = {}
    for name, settings in modules_raw.items():
        if not isinstance(name, str) or not MODULE_NAME_RE.match(name):
            raise ConfigError(f"Invalid module name {name!r} (use lowercase letters, digits, _)")
        if settings is None:
            settings = {}
        if not isinstance(settings, dict):
            raise ConfigError(f"Settings of module {name!r} must be a mapping")
        modules[name] = settings

    token = secret("TELEGRAM_TOKEN")
    allowed_raw = secret("ALLOWED_ID")
    try:
        allowed_id = int(allowed_raw)
    except ValueError as exc:
        raise ConfigError("ALLOWED_ID must be a numeric Telegram user id") from exc

    return Config(root=root, tz=tz, modules=modules, telegram_token=token, allowed_id=allowed_id)
