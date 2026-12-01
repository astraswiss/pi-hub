"""Read the health of the machine. Pure functions, no Telegram and no database."""
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

import psutil

THERMAL_PATH = Path("/sys/class/thermal/thermal_zone0/temp")  # millidegrees Celsius
DISK_PATH = "/"
CPU_SAMPLE_SECONDS = 1.0


@dataclass(frozen=True)
class Usage:
    used: int  # bytes
    total: int  # bytes
    pct: float


@dataclass(frozen=True)
class Metrics:
    cpu_temp_c: float | None  # None when there is no sensor (e.g. on a Windows PC)
    cpu_pct: float
    ram: Usage
    disk: Usage
    uptime_s: float


def read_cpu_temp() -> float | None:
    try:
        return int(THERMAL_PATH.read_text(encoding="ascii").strip()) / 1000
    except (OSError, ValueError):
        return None


def read_ram() -> Usage:
    mem = psutil.virtual_memory()
    # total - available matches `percent`; mem.used does not count the same things on Linux.
    return Usage(mem.total - mem.available, mem.total, mem.percent)


def read_disk() -> Usage:
    disk = psutil.disk_usage(DISK_PATH)
    return Usage(disk.used, disk.total, disk.percent)


def collect() -> Metrics:
    """Take a full snapshot. Blocks for CPU_SAMPLE_SECONDS: call it in a thread."""
    cpu = psutil.cpu_percent(interval=CPU_SAMPLE_SECONDS)
    return Metrics(
        cpu_temp_c=read_cpu_temp(),
        cpu_pct=cpu,
        ram=read_ram(),
        disk=read_disk(),
        uptime_s=time.time() - psutil.boot_time(),
    )
