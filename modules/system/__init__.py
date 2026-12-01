"""system module: /stato and alerts when CPU temperature or disk usage cross a threshold.

An alert is sent only when the state changes (normal -> alarm, alarm -> normal). The state is
kept in data/system.db, so a restart never sends the same alert twice.
"""
from __future__ import annotations

import asyncio
from datetime import datetime

from telegram import Update
from telegram.ext import Application, ContextTypes

from core.context import ModuleContext

from . import metrics

# First check shortly after start-up (not after a whole interval).
FIRST_CHECK_SECONDS = 15

SCHEMA = """
CREATE TABLE IF NOT EXISTS alert_state (
  key    TEXT PRIMARY KEY,
  active INTEGER NOT NULL DEFAULT 0,
  since  TEXT
)
"""


def register(app: Application, ctx: ModuleContext) -> None:
    interval_min = _positive(ctx.settings, "check_interval_min", 5)
    temp_max = _positive(ctx.settings, "temp_max_c", 75)
    disk_max = _positive(ctx.settings, "disk_max_pct", 90)

    ctx.db.execute(SCHEMA)
    ctx.db.commit()
    warned_no_sensor = False

    async def stato(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        snapshot = await asyncio.to_thread(metrics.collect)
        await update.effective_message.reply_text(format_status(snapshot))

    async def check_alerts(context: ContextTypes.DEFAULT_TYPE) -> None:
        nonlocal warned_no_sensor
        temp = metrics.read_cpu_temp()
        if temp is None:
            # Unknown is neither "too hot" nor "back to normal": leave the state alone.
            if not warned_no_sensor:
                ctx.log.warning("CPU temperature not readable (%s)", metrics.THERMAL_PATH)
                warned_no_sensor = True
        else:
            await update_alert(
                ctx,
                "cpu_temp",
                temp > temp_max,
                alarm=f"⚠️ Temperatura CPU alta: {temp:.1f} °C (soglia {temp_max:g} °C)",
                recovery=f"✅ Temperatura CPU tornata normale: {temp:.1f} °C "
                f"(soglia {temp_max:g} °C)",
            )

        disk = metrics.read_disk()
        await update_alert(
            ctx,
            "disk",
            disk.pct > disk_max,
            alarm=f"⚠️ Disco quasi pieno: {disk.pct:.1f}% (soglia {disk_max:g}%), "
            f"liberi {format_gb(disk.total - disk.used)}",
            recovery=f"✅ Disco tornato normale: {disk.pct:.1f}% (soglia {disk_max:g}%)",
        )

    ctx.add_command("stato", "Salute del Pi: temperatura, CPU, RAM, disco, uptime", stato)
    ctx.run_repeating(check_alerts, interval_min * 60, first=FIRST_CHECK_SECONDS)


async def update_alert(
    ctx: ModuleContext, key: str, is_over: bool, *, alarm: str, recovery: str
) -> None:
    """Notify and store the new state, only if it differs from the stored one."""
    row = ctx.db.execute("SELECT active FROM alert_state WHERE key = ?", (key,)).fetchone()
    was_over = bool(row and row["active"])
    if is_over == was_over:
        return
    if not await ctx.notify(alarm if is_over else recovery):
        return  # not delivered: keep the old state so the next check tries again
    since = datetime.now(ctx.tz).isoformat(timespec="seconds") if is_over else None
    with ctx.db:
        ctx.db.execute(
            "INSERT INTO alert_state (key, active, since) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET active = excluded.active, since = excluded.since",
            (key, int(is_over), since),
        )


def format_status(m: metrics.Metrics) -> str:
    temp = "non disponibile" if m.cpu_temp_c is None else f"{m.cpu_temp_c:.1f} °C"
    return "\n".join(
        [
            "📊 Stato del sistema",
            "",
            f"🌡 Temperatura CPU: {temp}",
            f"⚙️ CPU: {m.cpu_pct:.0f}%",
            f"🧠 RAM: {m.ram.pct:.0f}% ({format_gb(m.ram.used)} di {format_gb(m.ram.total)})",
            f"💾 Disco: {m.disk.pct:.0f}% "
            f"({format_gb(m.disk.used)} di {format_gb(m.disk.total)})",
            f"⏱ Acceso da: {format_uptime(m.uptime_s)}",
        ]
    )


def format_gb(size: int) -> str:
    return f"{size / 1024**3:.1f} GB"


def format_uptime(seconds: float) -> str:
    minutes = max(0, int(seconds)) // 60
    days, minutes = divmod(minutes, 24 * 60)
    hours, minutes = divmod(minutes, 60)
    parts = []
    if days:
        parts.append("1 giorno" if days == 1 else f"{days} giorni")
    if days or hours:
        parts.append(f"{hours} h")
    parts.append(f"{minutes} min")
    return " ".join(parts)


def _positive(settings: dict, key: str, default: float) -> float:
    value = settings.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ValueError(f"system.{key} in config.yaml must be a number greater than 0")
    return value
