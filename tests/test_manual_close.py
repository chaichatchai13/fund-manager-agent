"""Manual close from Positions / chat: never leaves two buy-to-close orders working."""
from types import SimpleNamespace

import pytest

import app.services.manual_close as mc
import app.services.order_manager as om_mod
import app.services.position_manager as pm_mod
import app.agent.skills.wheel_strategy as ws
from app.services.manual_close import ManualCloseError, close_position_now


class _Session:
    def __init__(self, objs):
        self.objs = objs

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, model, key):
        return self.objs.get((model.__name__, key))


def _setup(monkeypatch, position, order=None, cancel_ok=True):
    objs = {("OptionPosition", "p1"): position}
    if order:
        objs[("Order", order.id)] = order
    monkeypatch.setattr(mc, "AsyncSessionLocal", lambda: _Session(objs))
    calls = {"cancel": [], "btc": [], "closing": []}

    async def cancel_order(o):
        calls["cancel"].append(o.id)
        return cancel_ok

    async def place_buy_to_close(**kw):
        calls["btc"].append(kw)
        return SimpleNamespace(id="new-order")

    async def mark_closing(pid, oid):
        calls["closing"].append((pid, oid))

    monkeypatch.setattr(om_mod.order_manager, "cancel_order", cancel_order)
    monkeypatch.setattr(om_mod.order_manager, "place_buy_to_close", place_buy_to_close)
    monkeypatch.setattr(pm_mod.position_manager, "mark_closing", mark_closing)
    return calls


def _pos(**kw):
    base = dict(id="p1", status="OPEN", exit_order_id=None, option_symbol="TSLA_261218P00300000",
                contracts=1, current_price=0.8, premium_received=2.0)
    base.update(kw)
    return SimpleNamespace(**base)


async def test_open_position_closes_at_given_price(monkeypatch):
    calls = _setup(monkeypatch, _pos())
    res = await close_position_now("p1", 0.75)
    assert calls["cancel"] == []
    assert calls["btc"][0]["limit_price"] == 0.75 and calls["btc"][0]["quantity"] == 1
    assert calls["closing"] == [("p1", "new-order")]
    assert res["replaced_order_id"] is None


async def test_defaults_to_current_price(monkeypatch):
    calls = _setup(monkeypatch, _pos(current_price=0.83))
    await close_position_now("p1")
    assert calls["btc"][0]["limit_price"] == 0.83


async def test_working_profit_order_is_cancelled_first(monkeypatch):
    order = SimpleNamespace(id="gtc", status="WORKING")
    calls = _setup(monkeypatch, _pos(status="CLOSING", exit_order_id="gtc"), order)
    res = await close_position_now("p1", 1.0)
    assert calls["cancel"] == ["gtc"] and len(calls["btc"]) == 1
    assert res["replaced_order_id"] == "gtc"


async def test_failed_cancel_places_no_second_order(monkeypatch):
    order = SimpleNamespace(id="gtc", status="WORKING")
    calls = _setup(monkeypatch, _pos(status="CLOSING", exit_order_id="gtc"), order, cancel_ok=False)
    with pytest.raises(ManualCloseError, match="buy back twice"):
        await close_position_now("p1", 1.0)
    assert calls["btc"] == []


async def test_filled_exit_order_is_not_closed_again(monkeypatch):
    order = SimpleNamespace(id="gtc", status="FILLED")
    calls = _setup(monkeypatch, _pos(status="CLOSING", exit_order_id="gtc"), order)
    with pytest.raises(ManualCloseError):
        await close_position_now("p1")
    assert calls["btc"] == []


@pytest.mark.parametrize("status", ["CLOSED", "EXPIRED", "ASSIGNED"])
async def test_finished_positions_cannot_be_closed(monkeypatch, status):
    calls = _setup(monkeypatch, _pos(status=status))
    with pytest.raises(ManualCloseError):
        await close_position_now("p1")
    assert calls["btc"] == []


async def test_agent_close_tool_returns_error_instead_of_raising(monkeypatch):
    _setup(monkeypatch, _pos(status="CLOSED"))
    res = await ws._manually_close_position("manually_close_position", {"position_id": "p1"})
    assert "error" in res


def test_agent_can_no_longer_create_rules():
    names = {t["name"] for t in ws.TOOL_DEFINITIONS}
    assert "create_rule" not in names
    assert {"list_positions", "get_position_detail", "manually_close_position"} <= names
    update = next(t for t in ws.TOOL_DEFINITIONS if t["name"] == "update_rule")
    assert "symbols" not in update["input_schema"]["properties"]
    assert "strategy_type" not in update["input_schema"]["properties"]


async def test_update_rule_ignores_symbol_and_strategy_changes(monkeypatch):
    rule = SimpleNamespace(symbols=[{"symbol": "PLTR"}], strategy_type="SELL_PUT", profit_target_pct=0.75)

    class S(_Session):
        async def get(self, model, key):
            return rule

        async def commit(self):
            pass

        async def refresh(self, obj):
            pass

    monkeypatch.setattr(ws, "AsyncSessionLocal", lambda: S({}))
    await ws._update_rule("update_rule", {"rule_id": "r1", "symbols": [{"symbol": "GME"}],
                                          "strategy_type": "SELL_COVERED_CALL", "profit_target_pct": 0.5})
    assert rule.symbols == [{"symbol": "PLTR"}] and rule.strategy_type == "SELL_PUT"
    assert rule.profit_target_pct == 0.5
