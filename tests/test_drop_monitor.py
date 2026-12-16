"""Drop monitor unit tests (no live Schwab, no database)."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import app.services.drop_monitor_service as dm
from app.rules.engine import _calculate_contracts
from app.services.drop_monitor_service import (
    DropMonitorService,
    FAST_SCAN_MAX_MINUTES,
    MONITOR_CONTRACTS_PER_RULE,
)


# ── Fakes ─────────────────────────────────────────────────────────────────────

class _Result:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return list(self._rows)

    def first(self):
        return self._rows[0] if self._rows else None

    def scalar_one_or_none(self):
        return self._rows[0] if self._rows else None


class FakeSession:
    """Minimal async session: rules by id, position ids by rule id, captures adds."""

    def __init__(self, rules=None, position_ids=None, existing_rule=None):
        self.rules = rules or {}
        self.position_ids = position_ids or {}
        self.existing_rule = existing_rule
        self.added = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, _model, key):
        return self.rules.get(key)

    async def execute(self, stmt):
        text = str(stmt)
        if "option_positions" in text:
            # Single fast-scan rule per test → return that rule's position ids
            ids = next(iter(self.position_ids.values()), [])
            return _Result(ids)
        return _Result([self.existing_rule] if self.existing_rule else [])

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        pass

    async def refresh(self, obj):
        pass


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    # Never touch a real database from unit tests
    monkeypatch.setattr(dm, "AsyncSessionLocal", lambda: FakeSession())
    dm._fast_scan_rules.clear()
    monkeypatch.setattr(DropMonitorService, "log_event", _noop_async)
    monkeypatch.setattr(DropMonitorService, "_remove_fast_scan_job", lambda self: None)
    yield
    dm._fast_scan_rules.clear()


async def _noop_async(*_a, **_kw):
    return None


def _cfg(**kw):
    base = dict(dm.DEFAULT_MONITOR_CONFIG)
    base.update(kw)
    return SimpleNamespace(**base)


# ── Sizing (blocker #1) ───────────────────────────────────────────────────────

async def test_new_monitor_rule_trades_fixed_contracts(monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(dm, "AsyncSessionLocal", lambda: session)

    await DropMonitorService()._create_sell_put_rule({"symbol": "TSLA"}, _cfg(mode="automatic"))

    rule = session.added[0]
    assert rule.position_size_mode == "contracts"
    assert rule.position_size_contracts == MONITOR_CONTRACTS_PER_RULE
    assert rule.max_open_positions == 1
    assert rule.enabled is True


async def test_existing_monitor_rule_is_resized(monkeypatch):
    old = SimpleNamespace(
        id="r1", enabled=False, position_size_mode="pct", position_size_pct=0.95,
        position_size_contracts=None, max_open_positions=3,
        source="drop_monitor", symbols=[{"symbol": "TSLA", "priority": 1}],
    )
    monkeypatch.setattr(dm, "AsyncSessionLocal", lambda: FakeSession(existing_rule=old))

    rule = await DropMonitorService()._create_sell_put_rule({"symbol": "TSLA"}, _cfg())

    assert rule.position_size_mode == "contracts"
    assert rule.position_size_contracts == MONITOR_CONTRACTS_PER_RULE
    assert rule.max_open_positions == 1
    assert rule.enabled is False  # paused mode stays paused


def test_contracts_mode_ignores_buying_power():
    rule = SimpleNamespace(position_size_pct=0.95, max_position_size_usd=None)
    assert _calculate_contracts(100.0, 1_000_000, rule, "contracts", 1) == 1


def test_default_mode_is_paused():
    assert dm.DEFAULT_MONITOR_CONFIG["mode"] == "paused"


async def test_fit_buying_power_skips_unaffordable(monkeypatch):
    svc = DropMonitorService()

    async def no_rule(_self, _sym):
        return False

    monkeypatch.setattr(DropMonitorService, "_has_active_monitor_rule", no_rule)

    class Schwab:
        async def get_account(self):
            return {"securitiesAccount": {"currentBalances": {"availableFunds": 10_000, "cashBalance": 10_000}}}

    ranked = [
        {"symbol": "BIG", "price": 500.0, "iv": 90},   # ~$43,750 per contract → skip
        {"symbol": "SMALL", "price": 50.0, "iv": 80},  # ~$4,375 per contract → fits
    ]
    selected = await svc._fit_buying_power(ranked, Schwab(), _cfg())
    assert [s["symbol"] for s in selected] == ["SMALL"]


# ── Fast scan (blocker #3) ────────────────────────────────────────────────────

def test_fast_scan_status_empty():
    status = DropMonitorService().get_fast_scan_status()
    assert status == {"fast_scan_active": False, "rule_ids": []}


def _start(rule_id, known=(), minutes_ago=0):
    dm._fast_scan_rules[rule_id] = {
        "started_at": datetime.now(timezone.utc) - timedelta(minutes=minutes_ago),
        "known_pos_ids": set(known),
    }


async def test_old_closed_position_does_not_end_fast_scan(monkeypatch):
    _start("r1", known={"old-pos"})
    session = FakeSession(rules={"r1": SimpleNamespace(enabled=True)}, position_ids={"r1": ["old-pos"]})
    monkeypatch.setattr(dm, "AsyncSessionLocal", lambda: session)

    await DropMonitorService().check_fast_scan_completion()
    assert "r1" in dm._fast_scan_rules


async def test_new_position_ends_fast_scan_and_switches_rule_off(monkeypatch):
    _start("r1", known={"old-pos"})
    rule = SimpleNamespace(enabled=True)
    session = FakeSession(rules={"r1": rule}, position_ids={"r1": ["old-pos", "new-pos"]})
    monkeypatch.setattr(dm, "AsyncSessionLocal", lambda: session)

    await DropMonitorService().check_fast_scan_completion()
    assert "r1" not in dm._fast_scan_rules
    assert rule.enabled is False  # one-shot: one trigger → one order


async def test_disabled_rule_ends_fast_scan(monkeypatch):
    _start("r1")
    session = FakeSession(rules={"r1": SimpleNamespace(enabled=False)})
    monkeypatch.setattr(dm, "AsyncSessionLocal", lambda: session)

    await DropMonitorService().check_fast_scan_completion()
    assert "r1" not in dm._fast_scan_rules


async def test_fast_scan_times_out_and_expires_trigger(monkeypatch):
    _start("r1", minutes_ago=FAST_SCAN_MAX_MINUTES + 1)
    rule = SimpleNamespace(enabled=True)
    session = FakeSession(rules={"r1": rule})
    monkeypatch.setattr(dm, "AsyncSessionLocal", lambda: session)

    await DropMonitorService().check_fast_scan_completion()
    assert "r1" not in dm._fast_scan_rules
    assert rule.enabled is False


async def test_new_drop_rule_uses_otm_strike_band(monkeypatch):
    session = FakeSession()
    monkeypatch.setattr(dm, "AsyncSessionLocal", lambda: session)

    await DropMonitorService()._create_sell_put_rule({"symbol": "TSLA", "price": 200.0}, _cfg())

    rule = session.added[0]
    assert (rule.strike_min, rule.strike_max) == (170.0, 180.0)  # 10–15% below $200
    assert rule.source == "drop_monitor"


async def test_fast_scan_only_scans_monitor_rules(monkeypatch):
    _start("r1")
    scanned = []

    async def fake_run_scan(rule_id=None):
        scanned.append(rule_id)
        return []

    from app.services.scan_service import scan_service
    monkeypatch.setattr(scan_service, "run_scan", fake_run_scan)
    monkeypatch.setattr(DropMonitorService, "check_fast_scan_completion", _noop_async)

    await DropMonitorService().run_fast_scan()
    assert scanned == ["r1"]  # never a global (rule_id=None) scan


async def test_activation_skips_immediate_scan_when_market_closed(monkeypatch):
    scanned = []

    async def fake_run_scan(rule_id=None):
        scanned.append(rule_id)
        return []

    async def no_fast(self, rule_id, monitor="drop"):
        return None

    import app.scheduler.jobs as jobs
    from app.services.scan_service import scan_service
    monkeypatch.setattr(jobs, "is_market_open", lambda: False)
    monkeypatch.setattr(scan_service, "run_scan", fake_run_scan)
    monkeypatch.setattr(DropMonitorService, "_enter_fast_scan", no_fast)

    await DropMonitorService().on_rule_activated("r1", "TSLA")
    assert scanned == []


# ── Configurable fast-scan interval ───────────────────────────────────────────

@pytest.mark.parametrize("value,expected", [(1, 1), (5, 5), (15, 15), (0, 1), (60, 15), (None, 1), ("x", 1)])
def test_clamp_fast_scan_interval(value, expected):
    assert dm.clamp_fast_scan_interval(value) == expected


async def test_fast_scan_job_uses_configured_interval(monkeypatch):
    added = {}

    async def cfg(self):
        return _cfg(fast_scan_interval_minutes=10)

    import app.scheduler.jobs as jobs
    monkeypatch.setattr(DropMonitorService, "get_or_create_config", cfg)
    monkeypatch.setattr(dm, "AsyncSessionLocal", lambda: FakeSession())
    monkeypatch.setattr(jobs, "ensure_interval_job", lambda job_id, func, minutes: added.update({job_id: minutes}))

    await DropMonitorService()._enter_fast_scan("r1")
    assert added == {dm.FAST_SCAN_JOB_ID: 10}


async def test_changing_interval_reschedules_running_fast_scan(monkeypatch):
    rescheduled = {}
    session = FakeSession(existing_rule=SimpleNamespace(**dm.DEFAULT_MONITOR_CONFIG))
    monkeypatch.setattr(dm, "AsyncSessionLocal", lambda: session)

    import app.scheduler.jobs as jobs

    async def no_reschedule(*_a, **_kw):
        return None

    monkeypatch.setattr(jobs, "reschedule_job", no_reschedule)
    monkeypatch.setattr(jobs, "reschedule_if_present", lambda job_id, minutes: rescheduled.update({job_id: minutes}))

    cfg = await DropMonitorService().update_config({"fast_scan_interval_minutes": 99})
    assert cfg.fast_scan_interval_minutes == 15
    assert rescheduled == {dm.FAST_SCAN_JOB_ID: 15}
