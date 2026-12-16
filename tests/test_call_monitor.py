"""Call monitor (covered calls on jumps) unit tests — no live Schwab, no database."""
from datetime import date
from types import SimpleNamespace

import pytest

import app.services.call_monitor_service as cm
import app.services.drop_monitor_service as dm
from app.rules.holdings import equity_shares, free_call_lots, short_calls_by_underlying
from app.services.call_monitor_service import CallMonitorService, contracts_per_trigger
from app.services.drop_monitor_service import call_strike_band, put_strike_band


def _account(*positions):
    return {"securitiesAccount": {"positions": list(positions)}}


def _equity(symbol, shares):
    return {"instrument": {"symbol": symbol, "assetType": "EQUITY"}, "longQuantity": shares, "shortQuantity": 0}


def _option(symbol, short=0, long=0, **inst):
    return {"instrument": {"symbol": symbol, "assetType": "OPTION", **inst}, "longQuantity": long, "shortQuantity": short}


# ── Sizing ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("lots,pct,expected", [
    (2, 50, 1),    # the user's example: 2 lots, 50% → 1 call per jump
    (3, 50, 1),
    (4, 50, 2),
    (1, 50, 1),    # always at least one call when a lot exists
    (5, 100, 5),
    (0, 50, 0),
])
def test_contracts_per_trigger(lots, pct, expected):
    assert contracts_per_trigger(lots, pct) == expected


# ── Holdings maths ────────────────────────────────────────────────────────────

def test_short_calls_parsed_from_every_symbol_format():
    acct = _account(
        _option("IREN  260508C00048000", short=1),                       # padded OCC, no putCall
        _option("IREN_260515C00050000", short=2, putCall="CALL"),
        _option("X", short=1, putCall="CALL", underlyingSymbol="NVDA"),  # underlyingSymbol wins
        _option("IREN_260515P00040000", short=3),                        # puts don't count
        _option("IREN_260515C00060000", long=1),                         # long calls don't count
    )
    assert short_calls_by_underlying(acct) == {"IREN": 3, "NVDA": 1}


def test_free_call_lots_subtracts_sold_calls():
    acct = _account(_equity("IREN", 350), _option("IREN_260515C00050000", short=1, putCall="CALL"))
    assert free_call_lots(acct, "iren") == (3, 1, 2)


def test_free_call_lots_never_negative():
    acct = _account(_equity("IREN", 100), _option("IREN_260515C00050000", short=2, putCall="CALL"))
    assert free_call_lots(acct, "IREN") == (1, 2, 0)


def test_equity_shares():
    assert equity_shares(_account(_equity("tsla", 150), _equity("IREN", 50))) == {"TSLA": 150, "IREN": 50}


def test_strike_bands():
    assert call_strike_band(100, 10, 15) == (110.0, 115.0)
    assert put_strike_band(100, 10, 15) == (85.0, 90.0)
    assert call_strike_band(100, 15, 10) == (110.0, 115.0)  # order-insensitive
    assert call_strike_band(0, 10, 15) == (None, None)


# ── Trigger ladder ────────────────────────────────────────────────────────────

class FakeSchwab:
    is_connected = True

    def __init__(self, account, quotes):
        self.account, self.quotes = account, quotes

    async def get_account(self):
        return self.account

    async def get_quotes(self, symbols):
        return {s: {"quote": self.quotes[s]} for s in symbols if s in self.quotes}


class _NullSession:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


@pytest.fixture
def harness(monkeypatch):
    """Runs CallMonitorService.run_cycle with every DB/Schwab touch faked out."""
    state = {"rule": None, "states": {}, "logs": [], "created": [], "activated": []}

    cfg = SimpleNamespace(**cm.DEFAULT_CALL_CONFIG)
    cfg.enabled = True

    async def get_cfg(self):
        return cfg

    async def load_states(self, symbols):
        return dict(state["states"])

    async def save_state(self, symbol, today, price, st, *, count_trigger):
        prev = state["states"].get(symbol)
        n = (prev.triggers_today if prev and prev.trade_date == today else 0) + (1 if count_trigger else 0)
        state["states"][symbol] = SimpleNamespace(symbol=symbol, trade_date=today, base_price=price, triggers_today=n)

    async def upsert_rule(self, symbol, price, contracts, c):
        rule = SimpleNamespace(id="r-" + symbol, enabled=c.mode == "automatic", contracts=contracts, price=price)
        state["created"].append(rule)
        return rule

    async def find_rule(db, source, symbol):
        return state["rule"]

    async def log(*a, **kw):
        state["logs"].append((a, kw))

    async def activated(rule_id, symbol=None):
        state["activated"].append(rule_id)

    monkeypatch.setattr(CallMonitorService, "get_or_create_config", get_cfg)
    monkeypatch.setattr(CallMonitorService, "_load_states", load_states)
    monkeypatch.setattr(CallMonitorService, "_save_state", save_state)
    monkeypatch.setattr(CallMonitorService, "_upsert_rule", upsert_rule)
    monkeypatch.setattr(cm, "find_monitor_rule", find_rule)
    monkeypatch.setattr(cm, "AsyncSessionLocal", lambda: _NullSession())
    monkeypatch.setattr(cm.drop_monitor_service, "log_event", log)
    monkeypatch.setattr(cm.drop_monitor_service, "on_rule_activated", activated)

    def run(account, quotes):
        import app.schwab.client as client_mod
        monkeypatch.setattr(client_mod, "schwab_client", FakeSchwab(account, quotes))
        return CallMonitorService().run_cycle()

    state["cfg"] = cfg
    state["run"] = run
    return state


async def test_jump_below_threshold_does_nothing(harness):
    acct = _account(_equity("IREN", 200))
    result = await harness["run"](acct, {"IREN": {"openPrice": 100, "lastPrice": 104.9}})
    assert result["triggered"] == [] and harness["created"] == []


async def test_ladder_sells_one_call_per_jump(harness):
    acct = _account(_equity("IREN", 200))  # 2 lots, 50% → 1 call per jump

    # +5.5% from the open → first call
    await harness["run"](acct, {"IREN": {"openPrice": 100, "lastPrice": 105.5}})
    assert [r.contracts for r in harness["created"]] == [1]
    assert harness["states"]["IREN"].base_price == 105.5

    # Up only ~2.4% from the last trigger → no new call
    await harness["run"](acct, {"IREN": {"openPrice": 100, "lastPrice": 108.0}})
    assert len(harness["created"]) == 1

    # Another 5%+ from the last trigger → second call, new strike band from the new price
    acct2 = _account(_equity("IREN", 200), _option("IREN_260515C00120000", short=1, putCall="CALL"))
    await harness["run"](acct2, {"IREN": {"openPrice": 100, "lastPrice": 111.0}})
    assert [r.contracts for r in harness["created"]] == [1, 1]
    assert harness["created"][1].price == 111.0
    assert harness["states"]["IREN"].triggers_today == 2


async def test_all_lots_covered_skips_and_moves_base(harness):
    acct = _account(_equity("IREN", 200), _option("IREN_260515C00120000", short=2, putCall="CALL"))
    await harness["run"](acct, {"IREN": {"openPrice": 100, "lastPrice": 106}})
    assert harness["created"] == []
    assert harness["states"]["IREN"].base_price == 106
    assert harness["states"]["IREN"].triggers_today == 0
    assert any("already have calls sold" in a[1] for a, _ in harness["logs"])


async def test_pending_rule_blocks_stacking(harness):
    harness["rule"] = SimpleNamespace(id="r-IREN", enabled=True)
    acct = _account(_equity("IREN", 400))
    await harness["run"](acct, {"IREN": {"openPrice": 100, "lastPrice": 106}})
    assert harness["created"] == []
    assert any("still pending" in a[1] for a, _ in harness["logs"])


async def test_contracts_capped_by_free_lots(harness):
    harness["cfg"].allocation_pct = 100
    acct = _account(_equity("IREN", 300), _option("IREN_260515C00120000", short=2, putCall="CALL"))
    await harness["run"](acct, {"IREN": {"openPrice": 100, "lastPrice": 106}})
    assert [r.contracts for r in harness["created"]] == [1]  # 3 lots, 2 already covered


async def test_under_100_shares_ignored(harness):
    acct = _account(_equity("IREN", 99))
    result = await harness["run"](acct, {"IREN": {"openPrice": 100, "lastPrice": 200}})
    assert result == {"skipped": True, "reason": "no_100_share_holdings"}


async def test_automatic_mode_activates_rule(harness):
    harness["cfg"].mode = "automatic"
    acct = _account(_equity("IREN", 200))
    await harness["run"](acct, {"IREN": {"openPrice": 100, "lastPrice": 106}})
    assert harness["activated"] == ["r-IREN"]


async def test_paused_mode_does_not_activate(harness):
    acct = _account(_equity("IREN", 200))
    await harness["run"](acct, {"IREN": {"openPrice": 100, "lastPrice": 106}})
    assert harness["activated"] == [] and harness["created"][0].enabled is False


async def test_disabled_monitor_does_nothing(harness):
    harness["cfg"].enabled = False
    result = await harness["run"](_account(_equity("IREN", 200)), {"IREN": {"openPrice": 100, "lastPrice": 150}})
    assert result == {"skipped": True, "reason": "disabled"}


def test_call_monitor_off_by_default():
    assert cm.DEFAULT_CALL_CONFIG["enabled"] is False
    assert cm.DEFAULT_CALL_CONFIG["mode"] == "paused"
