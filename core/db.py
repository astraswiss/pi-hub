"""One SQLite file per module: data/<module>.db. Modules create their own tables."""
from __future__ import annotations

import re
import sqlite3
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


def open_db(module_name: str, data_dir: Path | None = None) -> sqlite3.Connection:
    if not _NAME_RE.match(module_name):
        raise ValueError(f"Invalid module name for a database: {module_name!r}")
    directory = data_dir or DATA_DIR
    directory.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(directory / f"{module_name}.db")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")  # safer on power loss (SD card / SSD on the Pi)
    return conn
