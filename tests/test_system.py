"""system module: metrics reading, /stato, alerts only on state change."""
from __future__ import annotations

import asyncio

import pytest

from conftest import ALLOWED, build_app, make_bot, make_config, msg_update, sent_texts, to_update
from core.loader import install
from core.notify import Notifier
from modules import system
from modules.system import metrics

SETTINGS = {"enabled": True, "check_interval_min": 5, "temp_max_c": 75, "disk_max_pct": 90}


class Machine:
    """Fake sensor values that tests can change."""

    def __init__(self, monkeypatch):
        self.temp: float | None = 50.0
        self.disk = 40.0
        monkeypatch.setattr(metrics, "read_cpu_temp", lambda: self.temp)
        monkeypatch.setattr(
            metrics, "read_disk", lambda: metrics.Usage(int(self.disk), 100, self.disk)
        )


@pytest.fixture
def machine(monkeypatch):
    return Machine(monkeypatch)


def start(tmp_path, settings=SETTINGS):
    """Start pi-hub with only the system module. Calling it again simulates a restart."""
    bot = make_bot()
    app = build_app(bot)
    notifier = Notifier(ALLOWED)
    notifier.bind(bot)
    report = install(app, make_config({"system": settings}), notifier, data_dir=tmp_path)
    return bot, app, report


def check(app):
    (job,) = app.job_queue.jobs()
    asyncio.run(job.callback(None))


def texts(bot):
    return [t for _, t in sent_texts(bot)]


def test_nothing_sent_when_all_normal(tmp_path, machine):
    bot, app, report = start(tmp_path)
    assert report.loaded == ["system"]
    check(app)
    assert texts(bot) == []


@pytest.mark.parametrize("attr, high, low, label", [
    ("temp", 80.0, 60.0, "Temperatura CPU"),
    ("disk", 95.0, 50.0, "Disco"),
])
def test_one_alert_then_one_recovery(tmp_path, machine, attr, high, low, label):
    bot, app, _ = start(tmp_path)
    setattr(machine, attr, high)
    check(app)
    check(app)
    assert len(texts(bot)) == 1
    assert texts(bot)[0].startswith("[system] ⚠️") and label in texts(bot)[0]

    setattr(machine, attr, low)
    check(app)
    check(app)
    assert len(texts(bot)) == 2
    assert texts(bot)[1].startswith("[system] ✅") and "normale" in texts(bot)[1]


def test_value_equal_to_threshold_is_normal(tmp_path, machine):
    bot, app, _ = start(tmp_path)
    machine.temp, machine.disk = 75.0, 90.0
    check(app)
    assert texts(bot) == []


def test_no_second_alert_after_restart(tmp_path, machine):
    machine.disk = 95.0
    bot, app, report = start(tmp_path)
    check(app)
    assert len(texts(bot)) == 1
    report.contexts[0].close()

    bot2, app2, _ = start(tmp_path)
    check(app2)
    assert texts(bot2) == []


def test_raising_threshold_after_restart_sends_recovery(tmp_path, machine):
    machine.disk = 40.0
    bot, app, report = start(tmp_path, {**SETTINGS, "disk_max_pct": 1})
    check(app)
    report.contexts[0].close()

    bot2, app2, _ = start(tmp_path)
    check(app2)
    assert len(texts(bot)) == 1 and len(texts(bot2)) == 1
    assert "✅ Disco tornato normale" in texts(bot2)[0]


def test_undelivered_alert_is_retried(tmp_path, machine, monkeypatch):
    bot, app, report = start(tmp_path)
    ctx = report.contexts[0]
    real_notify = ctx.notify

    async def offline(text):
        return False

    machine.disk = 95.0
    monkeypatch.setattr(ctx, "notify", offline)
    check(app)
    assert ctx.db.execute("SELECT COUNT(*) FROM alert_state").fetchone()[0] == 0

    monkeypatch.setattr(ctx, "notify", real_notify)
    check(app)
    assert len(texts(bot)) == 1


def test_unreadable_temperature_keeps_state(tmp_path, machine):
    bot, app, report = start(tmp_path)
    machine.temp = 80.0
    check(app)
    machine.temp = None
    check(app)
    assert len(texts(bot)) == 1  # no false "back to normal"
    row = report.contexts[0].db.execute(
        "SELECT active, since FROM alert_state WHERE key = 'cpu_temp'"
    ).fetchone()
    assert row["active"] == 1 and row["since"]


def test_stato_shows_five_values(tmp_path, monkeypatch):
    gb = 1024**3
    monkeypatch.setattr(metrics, "collect", lambda: metrics.Metrics(
        cpu_temp_c=48.234, cpu_pct=7.4,
        ram=metrics.Usage(2 * gb, 8 * gb, 25.0),
        disk=metrics.Usage(30 * gb, 120 * gb, 25.0),
        uptime_s=2 * 86400 + 3 * 3600 + 5 * 60,
    ))
    bot, app, _ = start(tmp_path)

    async def go():
        await app.initialize()
        try:
            await app.process_update(to_update(msg_update(1, "/stato"), bot))
        finally:
            await app.shutdown()

    asyncio.run(go())
    (text,) = texts(bot)
    for part in ("48.2 °C", "CPU: 7%", "RAM: 25% (2.0 GB di 8.0 GB)",
                 "Disco: 25% (30.0 GB di 120.0 GB)", "2 giorni 3 h 5 min"):
        assert part in text


@pytest.mark.parametrize("seconds, expected", [
    (0, "0 min"), (59, "0 min"), (3600, "1 h 0 min"), (86400, "1 giorno 0 h 0 min"),
])
def test_format_uptime(seconds, expected):
    assert system.format_uptime(seconds) == expected


@pytest.mark.parametrize("content, expected", [
    ("48234\n", 48.234), ("garbage", None), (None, None),
])
def test_read_cpu_temp(tmp_path, monkeypatch, content, expected):
    path = tmp_path / "temp"
    if content is not None:
        path.write_text(content)
    monkeypatch.setattr(metrics, "THERMAL_PATH", path)
    assert metrics.read_cpu_temp() == expected


@pytest.mark.parametrize("bad", [0, -1, "75", None, True])
def test_invalid_setting_makes_module_fail_with_clear_message(tmp_path, bad):
    _, _, report = start(tmp_path, {**SETTINGS, "temp_max_c": bad})
    assert report.loaded == []
    assert "temp_max_c" in report.failed["system"]
