"""Monitor exit settings: profit target, stop-loss, ITM handling."""
from types import SimpleNamespace

import pytest

import app.services.drop_monitor_service as dm
from app.services.drop_monitor_service import (
    DEFAULT_EXIT_SETTINGS,
    DropMonitorService,
    apply_config_updates,
    apply_exit_settings,
    normalize_exit_settings,
    propagate_exit_settings,
)


def _exit_cfg(**kw):
    base = dict(DEFAULT_EXIT_SETTINGS)
    base.update(kw)
    return SimpleNamespace(**base)


def test_defaults_match_previous_behaviour():
    # Same exits monitor rules had before this setting existed
    assert DEFAULT_EXIT_SETTINGS == {
        "profit_target_pct": 0.75, "stop_loss_pct": None, "itm_action": "let_assign",
        "roll_when_dte": 7, "roll_target_weeks": 4,
    }


@pytest.mark.parametrize("stop,expected", [(None, None), (0, None), (1.0, None), (0.5, None), (2.0, 2.0), (50, 10.0)])
def test_stop_loss_at_or_below_1x_is_off(stop, expected):
    # A stop ≤ 1× premium would close the trade the moment it opens
    cfg = _exit_cfg(stop_loss_pct=stop)
    normalize_exit_settings(cfg)
    assert cfg.stop_loss_pct == expected


def test_normalize_clamps_everything():
    cfg = _exit_cfg(profit_target_pct=5, itm_action="bogus", roll_when_dte=99, roll_target_weeks=0)
    normalize_exit_settings(cfg)
    assert (cfg.profit_target_pct, cfg.itm_action, cfg.roll_when_dte, cfg.roll_target_weeks) == (0.99, "let_assign", 30, 4)


def test_null_clears_stop_loss_but_not_other_fields():
    cfg = _exit_cfg(stop_loss_pct=2.0, profit_target_pct=0.5)
    apply_config_updates(cfg, {"stop_loss_pct": None, "profit_target_pct": None}, {"stop_loss_pct", "profit_target_pct"})
    assert cfg.stop_loss_pct is None
    assert cfg.profit_target_pct == 0.5


def test_apply_exit_settings_copies_all_fields():
    rule = SimpleNamespace()
    apply_exit_settings(rule, _exit_cfg(profit_target_pct=0.6, stop_loss_pct=3.0, itm_action="roll", roll_when_dte=5, roll_target_weeks=6))
    assert vars(rule) == {"profit_target_pct": 0.6, "stop_loss_pct": 3.0, "itm_action": "roll", "roll_when_dte": 5, "roll_target_weeks": 6}


class _Rules:
    def __init__(self, rules):
        self.rules = rules
        self.committed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, stmt):
        rules = self.rules

        class R:
            def scalars(self):
                return self

            def all(self):
                return rules
        return R()

    async def commit(self):
        self.committed = True


async def test_saving_card_updates_existing_rules(monkeypatch):
    rules = [SimpleNamespace(profit_target_pct=0.75), SimpleNamespace(profit_target_pct=0.75)]
    session = _Rules(rules)
    monkeypatch.setattr(dm, "AsyncSessionLocal", lambda: session)

    n = await propagate_exit_settings("drop_monitor", _exit_cfg(profit_target_pct=0.5, itm_action="roll"))
    assert n == 2 and session.committed
    assert all(r.profit_target_pct == 0.5 and r.itm_action == "roll" for r in rules)


async def test_new_put_rule_gets_card_exit_settings(monkeypatch):
    added = []

    class S(_Rules):
        def add(self, obj):
            added.append(obj)

        async def refresh(self, obj):
            pass

    monkeypatch.setattr(dm, "AsyncSessionLocal", lambda: S([]))
    cfg = SimpleNamespace(**{**dm.DEFAULT_MONITOR_CONFIG, "profit_target_pct": 0.6, "stop_loss_pct": 2.5})
    await DropMonitorService()._create_sell_put_rule({"symbol": "TSLA", "price": 100.0}, cfg)
    assert added[0].profit_target_pct == 0.6 and added[0].stop_loss_pct == 2.5
