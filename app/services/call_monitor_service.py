"""
Call Monitor — sells covered calls into intraday jumps on stocks you already own.

Every cycle (market hours, Schwab connected) it looks at each holding with
≥100 shares:

  1. Trigger: price ≥ base × (1 + jump_pct/100). The base is the day's open,
     then the price at each trigger — so a stock that jumps 5% triggers once,
     and has to jump another 5% from there to trigger again (a ladder).
  2. Size: allocation_pct of the holding's 100-share lots per trigger
     (e.g. 50% of 2 lots = 1 call), never more than the lots not already
     backing a short call.
  3. Creates/updates the symbol's "Call Monitor — SYMBOL" covered-call rule
     with a strike band otm_pct_min..otm_pct_max above the trigger price.

Modes (same as the Put Monitor):
  paused     (DEFAULT) — the rule is updated but left off for you to review
  automatic  — the rule is switched on and fast-scanned until its order is placed

Each trigger places at most one order: the rule switches itself off once its
order is placed (see drop_monitor_service.check_fast_scan_completion), and the
next ladder step re-enables it with a fresh strike and expiry.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy import select

from app.database import AsyncSessionLocal
from app.models.drop_monitor import CallMonitorConfig, CallMonitorState
from app.models.position import OptionPosition
from app.models.rule import SellPutRule
from app.rules.holdings import equity_shares, free_call_lots
from app.services.drop_monitor_service import (
    CALL_SOURCE,
    DEFAULT_EXIT_SETTINGS,
    EXIT_FIELDS,
    apply_config_updates,
    apply_exit_settings,
    normalize_exit_settings,
    propagate_exit_settings,
    call_strike_band,
    drop_monitor_service,
    find_monitor_rule,
)

logger = structlog.get_logger(__name__)

_ET = ZoneInfo("America/New_York")

DEFAULT_CALL_CONFIG: dict[str, Any] = {
    "enabled": False,          # opt-in: this sells calls against shares you own
    "jump_pct": 5.0,
    "otm_pct_min": 10.0,
    "otm_pct_max": 15.0,
    "dte_min_weeks": 2,
    "dte_max_weeks": 4,
    "allocation_pct": 50.0,
    "mode": "paused",          # never auto-trade until the user opts in
    "interval_minutes": 15,
    "bid_ask_fill_pct": 0.65,
    **DEFAULT_EXIT_SETTINGS,
}

_ALLOWED_UPDATES = set(DEFAULT_CALL_CONFIG)


def contracts_per_trigger(total_lots: int, allocation_pct: float) -> int:
    """Calls to sell per trigger: allocation % of lots, at least 1 if any lots exist."""
    if total_lots <= 0:
        return 0
    pct = max(1.0, min(100.0, float(allocation_pct or 0)))
    return max(1, int(total_lots * pct / 100))


def trigger_level(base_price: float, jump_pct: float) -> float:
    return base_price * (1 + jump_pct / 100.0)


class CallMonitorService:

    # ── Config ────────────────────────────────────────────────────────────────

    async def get_or_create_config(self) -> CallMonitorConfig:
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(CallMonitorConfig).limit(1))
            cfg = result.scalar_one_or_none()
            if not cfg:
                cfg = CallMonitorConfig(**DEFAULT_CALL_CONFIG)
                db.add(cfg)
                await db.commit()
                await db.refresh(cfg)
            return cfg

    async def update_config(self, updates: dict[str, Any]) -> CallMonitorConfig:
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(CallMonitorConfig).limit(1))
            cfg = result.scalar_one_or_none()
            if not cfg:
                cfg = CallMonitorConfig(**DEFAULT_CALL_CONFIG)
                db.add(cfg)
            apply_config_updates(cfg, updates, _ALLOWED_UPDATES)
            normalize_exit_settings(cfg)
            if cfg.mode not in ("paused", "automatic"):
                cfg.mode = "paused"
            cfg.interval_minutes = max(1, int(cfg.interval_minutes or 15))
            cfg.allocation_pct = max(1.0, min(100.0, float(cfg.allocation_pct or 50)))
            await db.commit()
            await db.refresh(cfg)

        if "interval_minutes" in updates:
            try:
                from app.scheduler.jobs import reschedule_job
                await reschedule_job("call_monitor_job", cfg.interval_minutes)
            except Exception as exc:
                logger.warning("Could not reschedule call_monitor_job", error=str(exc))

        if any(f in updates for f in EXIT_FIELDS):
            await propagate_exit_settings(CALL_SOURCE, cfg)
        return cfg

    # ── Holdings overview (for the UI) ────────────────────────────────────────

    async def holdings_overview(self) -> list[dict]:
        """Every ≥100-share holding with lots, covered lots and today's next trigger price."""
        from app.schwab.client import schwab_client
        if not schwab_client.is_connected:
            return []
        cfg = await self.get_or_create_config()
        account = await schwab_client.get_account()
        shares = equity_shares(account)
        symbols = sorted(s for s, n in shares.items() if n >= 100)
        if not symbols:
            return []
        quotes = await schwab_client.get_quotes(symbols)
        states = await self._load_states(symbols)
        today = datetime.now(_ET).date()
        rows = []
        for sym in symbols:
            total, covered, free = free_call_lots(account, sym)
            q = quotes.get(sym, {}).get("quote", {})
            last = float(q.get("lastPrice") or q.get("mark") or 0)
            open_p = float(q.get("openPrice") or 0)
            st = states.get(sym)
            base = st.base_price if st and st.trade_date == today else open_p
            rows.append({
                "symbol": sym,
                "shares": shares.get(sym, 0),
                "total_lots": total,
                "covered_lots": covered,
                "free_lots": free,
                "price": last or None,
                "open": open_p or None,
                "next_trigger_price": round(trigger_level(base, cfg.jump_pct), 2) if base else None,
                "triggers_today": st.triggers_today if st and st.trade_date == today else 0,
                "contracts_per_trigger": min(contracts_per_trigger(total, cfg.allocation_pct), free),
            })
        return rows

    # ── Main cycle ────────────────────────────────────────────────────────────

    async def run_cycle(self) -> dict[str, Any]:
        cfg = await self.get_or_create_config()
        if not cfg.enabled:
            return {"skipped": True, "reason": "disabled"}

        from app.schwab.client import schwab_client
        if not schwab_client.is_connected:
            return {"skipped": True, "reason": "schwab_disconnected"}

        account = await schwab_client.get_account()
        symbols = sorted(s for s, n in equity_shares(account).items() if n >= 100)
        if not symbols:
            return {"skipped": True, "reason": "no_100_share_holdings"}

        quotes = await schwab_client.get_quotes(symbols)
        states = await self._load_states(symbols)
        today = datetime.now(_ET).date()

        triggered: list[dict] = []
        for sym in symbols:
            q = quotes.get(sym, {}).get("quote", {})
            last = float(q.get("lastPrice") or q.get("mark") or 0)
            open_p = float(q.get("openPrice") or 0)
            if last <= 0 or open_p <= 0:
                continue

            st = states.get(sym)
            base = st.base_price if st and st.trade_date == today else open_p
            level = trigger_level(base, cfg.jump_pct)
            if last < level:
                continue

            result = await self._handle_trigger(sym, last, base, account, cfg, st, today)
            if result:
                triggered.append(result)

        return {"checked": len(symbols), "triggered": triggered}

    async def _handle_trigger(self, symbol, price, base, account, cfg, state, today) -> dict | None:
        up_pct = (price - base) / base * 100
        total, covered, free = free_call_lots(account, symbol)

        if free <= 0:
            # Move the base anyway so we only log once per further jump
            await self._save_state(symbol, today, price, state, count_trigger=False)
            await drop_monitor_service.log_event(
                "skipped",
                f"{symbol} up {up_pct:.1f}% but all {total} lot(s) already have calls sold",
                symbol=symbol, monitor="call",
            )
            return None

        async with AsyncSessionLocal() as db:
            existing = await find_monitor_rule(db, CALL_SOURCE, symbol)
            if existing and existing.enabled:
                # Previous ladder step hasn't placed its order yet — don't stack
                await drop_monitor_service.log_event(
                    "skipped",
                    f"{symbol} up {up_pct:.1f}% — previous covered-call order still pending",
                    symbol=symbol, rule_id=existing.id, monitor="call",
                )
                return None

        contracts = min(contracts_per_trigger(total, cfg.allocation_pct), free)
        rule = await self._upsert_rule(symbol, price, contracts, cfg)
        await self._save_state(symbol, today, price, state, count_trigger=True)

        verb = "Created & activated" if rule.enabled else "Created (paused)"
        await drop_monitor_service.log_event(
            "created" if rule.enabled else "paused",
            f"{symbol} up {up_pct:.1f}% — {verb} covered-call rule: sell {contracts} call(s), "
            f"{free - contracts} of {total} lot(s) left uncovered",
            symbol=symbol, rule_id=rule.id, push=True, monitor="call",
            details={"price": price, "base": base, "contracts": contracts, "total_lots": total, "covered_lots": covered},
        )
        if rule.enabled:
            await drop_monitor_service.on_rule_activated(rule.id, symbol)

        return {"symbol": symbol, "rule_id": rule.id, "contracts": contracts, "enabled": rule.enabled}

    async def _upsert_rule(self, symbol: str, price: float, contracts: int, cfg: CallMonitorConfig) -> SellPutRule:
        min_dte = max(1, int(cfg.dte_min_weeks) * 7)
        max_dte = max(min_dte, int(cfg.dte_max_weeks) * 7)
        strike_min, strike_max = call_strike_band(price, cfg.otm_pct_min, cfg.otm_pct_max)
        enabled = cfg.mode == "automatic"

        async with AsyncSessionLocal() as db:
            open_count = 0
            rule = await find_monitor_rule(db, CALL_SOURCE, symbol)
            if rule:
                result = await db.execute(
                    select(OptionPosition.id).where(
                        OptionPosition.rule_id == rule.id,
                        OptionPosition.status.in_(["OPEN", "CLOSING"]),
                    )
                )
                open_count = len(result.scalars().all())
            else:
                rule = SellPutRule(
                    name=f"Call Monitor — {symbol}",
                    source=CALL_SOURCE,
                    symbols=[{"symbol": symbol, "priority": 1}],
                    strategy_type="SELL_COVERED_CALL",
                    min_premium_mode="pct",
                    min_premium_pct=0.5,
                    position_size_pct=0.05,
                    scan_interval_minutes=15,
                )
                db.add(rule)

            rule.enabled = enabled
            rule.min_dte = min_dte
            rule.max_dte = max_dte
            rule.min_strike_otm_pct = cfg.otm_pct_min
            rule.strike_min = strike_min
            rule.strike_max = strike_max
            rule.bid_ask_fill_pct = cfg.bid_ask_fill_pct
            rule.position_size_mode = "contracts"
            rule.position_size_contracts = contracts
            # Exactly one more position than it has open now
            rule.max_open_positions = open_count + 1
            apply_exit_settings(rule, cfg)
            await db.commit()
            await db.refresh(rule)
            return rule

    # ── State ─────────────────────────────────────────────────────────────────

    async def _load_states(self, symbols: list[str]) -> dict[str, CallMonitorState]:
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(CallMonitorState).where(CallMonitorState.symbol.in_(symbols)))
            return {s.symbol: s for s in result.scalars().all()}

    async def _save_state(self, symbol, today, price, state, *, count_trigger: bool) -> None:
        async with AsyncSessionLocal() as db:
            row = await db.get(CallMonitorState, symbol)
            if not row:
                row = CallMonitorState(symbol=symbol, trade_date=today, base_price=price, triggers_today=0)
                db.add(row)
            if row.trade_date != today:
                row.trade_date = today
                row.triggers_today = 0
            row.base_price = price
            if count_trigger:
                row.triggers_today = (row.triggers_today or 0) + 1
            await db.commit()


call_monitor_service = CallMonitorService()
