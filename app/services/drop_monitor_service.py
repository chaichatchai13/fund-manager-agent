"""
Put Monitor (code name: drop monitor) — watches a dedicated symbol list for intraday drops, ranks by IV,
and creates sell-put rules via the existing rules/scan pipeline.

Modes:
  paused     (DEFAULT) — create rules with enabled=False (user activates later)
  automatic  — create enabled rules and trigger immediate + fast scan

Fast scan: when a monitor-created rule is activated (or auto-created enabled),
a dedicated job (every fast_scan_interval_minutes, default 1) scans ONLY that rule until its sell-to-open order is
placed (a new position appears), the rule is disabled/deleted, or
FAST_SCAN_MAX_MINUTES passes. The global scan_job interval is never changed,
so other rules keep their normal cadence.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import structlog
from sqlalchemy import select, desc

from app.database import AsyncSessionLocal
from app.models.drop_monitor import MonitorWatchlistSymbol, MonitorConfig, MonitorActivityLog
from app.models.rule import SellPutRule
from app.models.position import OptionPosition

logger = structlog.get_logger(__name__)

# Every drop-monitor rule trades exactly this many contracts.
MONITOR_CONTRACTS_PER_RULE = 1

DROP_SOURCE = "drop_monitor"
CALL_SOURCE = "call_monitor"
MONITOR_SOURCES = (DROP_SOURCE, CALL_SOURCE)


def put_strike_band(price: float, otm_min_pct: float, otm_max_pct: float) -> tuple[float | None, float | None]:
    """Strike range for a put `otm_min..otm_max` % below price (None if price unknown)."""
    if not price or price <= 0:
        return None, None
    lo, hi = sorted((otm_min_pct, otm_max_pct))
    return round(price * (1 - hi / 100), 2), round(price * (1 - lo / 100), 2)


def call_strike_band(price: float, otm_min_pct: float, otm_max_pct: float) -> tuple[float | None, float | None]:
    """Strike range for a call `otm_min..otm_max` % above price (None if price unknown)."""
    if not price or price <= 0:
        return None, None
    lo, hi = sorted((otm_min_pct, otm_max_pct))
    return round(price * (1 + lo / 100), 2), round(price * (1 + hi / 100), 2)


def rule_symbol(rule: SellPutRule) -> str | None:
    symbols = rule.symbols or []
    return (symbols[0].get("symbol") or "").upper() if symbols else None


# ── Exit settings shared by both monitors ─────────────────────────────────────
# The monitor card is the source of truth: these are copied onto every rule the
# monitor creates, and saving the card updates its existing rules (and so the
# profit target / stop-loss / ITM handling of their open trades).

EXIT_FIELDS = ("profit_target_pct", "stop_loss_pct", "itm_action", "roll_when_dte", "roll_target_weeks")

DEFAULT_EXIT_SETTINGS: dict[str, Any] = {
    "profit_target_pct": 0.75,   # buy back at 25% of the premium received
    "stop_loss_pct": None,       # None = no stop-loss; 2.0 = buy back if the option costs 2× the premium
    "itm_action": "let_assign",  # or "roll"
    "roll_when_dte": 7,
    "roll_target_weeks": 4,
}


def normalize_exit_settings(cfg) -> None:
    """Clamp exit settings to safe ranges in place."""
    cfg.profit_target_pct = max(0.05, min(0.99, float(cfg.profit_target_pct or 0.75)))
    stop = cfg.stop_loss_pct
    # A stop at or below 1× would close the trade immediately — treat as "off"
    cfg.stop_loss_pct = min(10.0, float(stop)) if stop is not None and float(stop) > 1.0 else None
    if cfg.itm_action not in ("let_assign", "roll"):
        cfg.itm_action = "let_assign"
    cfg.roll_when_dte = max(0, min(30, int(cfg.roll_when_dte if cfg.roll_when_dte is not None else 7)))
    cfg.roll_target_weeks = max(1, min(12, int(cfg.roll_target_weeks or 4)))


def apply_exit_settings(rule, cfg) -> None:
    for field in EXIT_FIELDS:
        setattr(rule, field, getattr(cfg, field))


def apply_config_updates(cfg, updates: dict[str, Any], allowed: set[str]) -> None:
    """Set allowed fields; None is ignored except for stop_loss_pct, where it means 'off'."""
    for k, v in updates.items():
        if k not in allowed:
            continue
        if v is None and k != "stop_loss_pct":
            continue
        setattr(cfg, k, v)


async def propagate_exit_settings(source: str, cfg) -> int:
    """Copy the monitor's exit settings onto all of its rules. Returns how many changed."""
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(SellPutRule).where(SellPutRule.source == source))
        rules = result.scalars().all()
        for rule in rules:
            apply_exit_settings(rule, cfg)
        await db.commit()
    return len(rules)


async def find_monitor_rule(db, source: str, symbol: str) -> SellPutRule | None:
    """The single monitor rule of `source` for `symbol`, if any."""
    result = await db.execute(select(SellPutRule).where(SellPutRule.source == source))
    symbol = symbol.upper()
    for rule in result.scalars().all():
        if rule_symbol(rule) == symbol:
            return rule
    return None

# In-memory open prices for watchlist symbols (also refreshed at market open)
_open_prices: dict[str, float] = {}

# Rules in fast-scan mode. Maps rule_id → state captured at activation:
#   started_at:    when fast scan began (used for the safety time cap)
#   known_pos_ids: positions that already existed for the rule, so an old
#                  CLOSED position from a previous run doesn't end fast scan early
_fast_scan_rules: dict[str, dict[str, Any]] = {}

DEFAULT_MONITOR_CONFIG: dict[str, Any] = {
    "enabled": True,
    "drop_pct": 5.0,
    "otm_pct_min": 10.0,
    "otm_pct_max": 15.0,
    "dte_min_weeks": 2,
    "dte_max_weeks": 4,
    "mode": "paused",          # never auto-trade until the user opts in
    "interval_minutes": 15,
    "fast_scan_interval_minutes": 1,
    "bid_ask_fill_pct": 0.65,
    **DEFAULT_EXIT_SETTINGS,
}

FAST_SCAN_JOB_ID = "drop_monitor_fast_scan_job"
FAST_SCAN_INTERVAL_MIN = 1
FAST_SCAN_INTERVAL_MAX = 15
# Stop fast-scanning a rule after one regular session (6.5 h) even if nothing filled.
FAST_SCAN_MAX_MINUTES = 390


def clamp_fast_scan_interval(value: Any) -> int:
    """Keep the fast-scan interval within 1–15 minutes (default 1)."""
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        return FAST_SCAN_INTERVAL_MIN
    return max(FAST_SCAN_INTERVAL_MIN, min(FAST_SCAN_INTERVAL_MAX, minutes))


class DropMonitorService:

    # ── Config / watchlist CRUD ───────────────────────────────────────────────

    async def get_or_create_config(self) -> MonitorConfig:
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(MonitorConfig).limit(1))
            cfg = result.scalar_one_or_none()
            if not cfg:
                cfg = MonitorConfig(**DEFAULT_MONITOR_CONFIG)
                db.add(cfg)
                await db.commit()
                await db.refresh(cfg)
            return cfg

    async def update_config(self, updates: dict[str, Any]) -> MonitorConfig:
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(MonitorConfig).limit(1))
            cfg = result.scalar_one_or_none()
            if not cfg:
                cfg = MonitorConfig(**DEFAULT_MONITOR_CONFIG)
                db.add(cfg)
            allowed = {
                "enabled", "drop_pct", "otm_pct_min", "otm_pct_max",
                "dte_min_weeks", "dte_max_weeks", "mode", "interval_minutes",
                "fast_scan_interval_minutes", "bid_ask_fill_pct", *EXIT_FIELDS,
            }
            apply_config_updates(cfg, updates, allowed)
            normalize_exit_settings(cfg)
            if cfg.mode not in ("paused", "automatic"):
                cfg.mode = "paused"
            cfg.interval_minutes = max(1, int(cfg.interval_minutes or 15))
            cfg.fast_scan_interval_minutes = clamp_fast_scan_interval(cfg.fast_scan_interval_minutes)
            await db.commit()
            await db.refresh(cfg)

        # Reschedule monitor job if interval changed
        try:
            from app.scheduler.jobs import reschedule_job
            await reschedule_job("drop_monitor_job", cfg.interval_minutes)
        except Exception as exc:
            logger.warning("Could not reschedule drop_monitor_job", error=str(exc))

        # Apply a new fast-scan interval immediately if a fast scan is running
        if "fast_scan_interval_minutes" in updates:
            try:
                from app.scheduler.jobs import reschedule_if_present
                reschedule_if_present(FAST_SCAN_JOB_ID, cfg.fast_scan_interval_minutes)
            except Exception as exc:
                logger.warning("Could not reschedule fast scan job", error=str(exc))

        if any(f in updates for f in EXIT_FIELDS):
            await propagate_exit_settings(DROP_SOURCE, cfg)

        return cfg

    async def list_watchlist(self) -> list[dict]:
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(MonitorWatchlistSymbol).order_by(MonitorWatchlistSymbol.symbol)
            )
            rows = result.scalars().all()
        return [
            {"id": r.id, "symbol": r.symbol, "added_at": r.added_at.isoformat() if r.added_at else None}
            for r in rows
        ]

    async def add_symbol(self, symbol: str) -> dict:
        symbol = symbol.upper().strip()
        async with AsyncSessionLocal() as db:
            existing = await db.execute(
                select(MonitorWatchlistSymbol).where(MonitorWatchlistSymbol.symbol == symbol)
            )
            if existing.scalar_one_or_none():
                return {"ok": True, "symbol": symbol, "already_exists": True}
            row = MonitorWatchlistSymbol(symbol=symbol)
            db.add(row)
            await db.commit()
            await db.refresh(row)
        await self.log_event("watchlist_add", f"Added {symbol} to monitor watchlist", symbol=symbol)
        return {"ok": True, "symbol": symbol, "id": row.id}

    async def remove_symbol(self, symbol: str) -> bool:
        symbol = symbol.upper().strip()
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(MonitorWatchlistSymbol).where(MonitorWatchlistSymbol.symbol == symbol)
            )
            row = result.scalar_one_or_none()
            if not row:
                return False
            await db.delete(row)
            await db.commit()
        await self.log_event("watchlist_remove", f"Removed {symbol} from monitor watchlist", symbol=symbol)
        return True

    async def log_event(
        self,
        event_type: str,
        message: str,
        *,
        symbol: str | None = None,
        details: dict | None = None,
        rule_id: str | None = None,
        push: bool = False,
        monitor: str = "drop",
    ) -> None:
        async with AsyncSessionLocal() as db:
            entry = MonitorActivityLog(
                monitor=monitor,
                event_type=event_type,
                message=message[:500],
                symbol=symbol,
                details=details,
                rule_id=rule_id,
            )
            db.add(entry)
            await db.commit()
        logger.info("Monitor event", monitor=monitor, event_type=event_type, symbol=symbol, message=message)
        if push:
            try:
                from app.services.push_service import push_service
                label = "Call Monitor" if monitor == "call" else "Put Monitor"
                title = f"{label}: {symbol or 'Update'}"
                await push_service.send_push(title, message[:180], url="/?tab=rules")
            except Exception as exc:
                logger.warning("Monitor push failed", error=str(exc))

    async def recent_activity(self, limit: int = 50, monitor: str = "drop") -> list[dict]:
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(MonitorActivityLog)
                .where(MonitorActivityLog.monitor == monitor)
                .order_by(desc(MonitorActivityLog.created_at))
                .limit(limit)
            )
            rows = result.scalars().all()
        return [
            {
                "id": r.id,
                "created_at": r.created_at.isoformat() if r.created_at else None,
                "event_type": r.event_type,
                "symbol": r.symbol,
                "message": r.message,
                "details": r.details,
                "rule_id": r.rule_id,
            }
            for r in rows
        ]

    # ── Open prices ───────────────────────────────────────────────────────────

    async def load_open_prices(self) -> None:
        symbols = [s["symbol"] for s in await self.list_watchlist()]
        if not symbols:
            return
        try:
            from app.schwab.client import schwab_client
            quotes = await schwab_client.get_quotes(symbols)
            for sym, data in quotes.items():
                open_p = data.get("quote", {}).get("openPrice")
                if open_p:
                    _open_prices[sym] = float(open_p)
            logger.info("Monitor open prices loaded", count=len(_open_prices))
        except Exception as exc:
            logger.warning("Monitor open price load failed", error=str(exc))

    # ── Main monitor cycle ────────────────────────────────────────────────────

    async def run_cycle(self) -> dict[str, Any]:
        """
        Check watchlist for ≥drop% moves, rank by IV, fit buying power,
        create sell-put rules. Called by drop_monitor_job.
        """
        cfg = await self.get_or_create_config()
        if not cfg.enabled:
            return {"skipped": True, "reason": "disabled"}

        from app.schwab.client import schwab_client
        if not schwab_client.is_connected:
            return {"skipped": True, "reason": "schwab_disconnected"}

        watchlist = await self.list_watchlist()
        symbols = [w["symbol"] for w in watchlist]
        if not symbols:
            return {"skipped": True, "reason": "empty_watchlist"}

        quotes = await schwab_client.get_quotes(symbols)
        hits: list[dict] = []

        for sym in symbols:
            q = quotes.get(sym, {}).get("quote", {})
            last = float(q.get("lastPrice") or q.get("mark") or 0)
            open_p = float(q.get("openPrice") or _open_prices.get(sym) or 0)
            if open_p <= 0 and last > 0:
                # Fallback: use net percent change from quote if available
                net_pct = q.get("netPercentChangeInDouble") or q.get("netPercentChange")
                if net_pct is not None and float(net_pct) <= -cfg.drop_pct:
                    drop_pct = abs(float(net_pct))
                    hits.append({"symbol": sym, "drop_pct": drop_pct, "price": last, "open": None})
                continue
            if open_p <= 0 or last <= 0:
                continue
            drop_pct = (open_p - last) / open_p * 100
            if drop_pct >= cfg.drop_pct:
                hits.append({"symbol": sym, "drop_pct": drop_pct, "price": last, "open": open_p})

        if not hits:
            return {"hits": 0, "created": []}

        for h in hits:
            await self.log_event(
                "hit",
                f"{h['symbol']} down {h['drop_pct']:.1f}% (≥{cfg.drop_pct}%) — evaluating for sell-put",
                symbol=h["symbol"],
                details=h,
                push=True,
            )

        # Enrich with IV and rank highest IV first
        ranked = await self._rank_by_iv(hits, schwab_client)
        if not ranked:
            await self.log_event("skipped", "Hits found but no IV data available", push=True)
            return {"hits": len(hits), "created": [], "reason": "no_iv"}

        # Fit buying power — greedy by IV rank
        selected = await self._fit_buying_power(ranked, schwab_client, cfg)
        if not selected:
            await self.log_event(
                "skipped",
                "Hits ranked but insufficient buying power for any candidate",
                details={"ranked": [r["symbol"] for r in ranked]},
                push=True,
            )
            return {"hits": len(hits), "created": [], "reason": "no_buying_power"}

        created = []
        for item in selected:
            rule = await self._create_sell_put_rule(item, cfg)
            if rule:
                created.append({"symbol": item["symbol"], "rule_id": rule.id, "enabled": rule.enabled})
                event = "created" if rule.enabled else "paused"
                await self.log_event(
                    event,
                    f"{'Created & activated' if rule.enabled else 'Created (paused)'} sell-put rule for {item['symbol']}",
                    symbol=item["symbol"],
                    rule_id=rule.id,
                    details={"drop_pct": item.get("drop_pct"), "iv": item.get("iv")},
                    push=True,
                )
                if rule.enabled:
                    await self.on_rule_activated(rule.id, item["symbol"])

        return {"hits": len(hits), "created": created, "ranked": [r["symbol"] for r in ranked]}

    async def _rank_by_iv(self, hits: list[dict], schwab_client) -> list[dict]:
        enriched = []
        for h in hits:
            iv = await self._estimate_iv(h["symbol"], schwab_client)
            enriched.append({**h, "iv": iv or 0.0})
        enriched.sort(key=lambda x: x["iv"], reverse=True)
        return enriched

    async def _estimate_iv(self, symbol: str, schwab_client) -> float | None:
        """Best-effort IV from near-term put chain or IV rank tracker."""
        rank = None
        try:
            from app.schwab.iv_rank import iv_rank_tracker
            rank = float(iv_rank_tracker.get_iv_rank(symbol))
            current = iv_rank_tracker._data.get(symbol, {}).get("current_iv") or 0.0
            if current:
                return float(current)
        except Exception:
            rank = None

        try:
            raw = await schwab_client.get_option_chain(
                symbol, min_dte=14, max_dte=35, contract_type="PUT", strike_count=20
            )
            from app.schwab.option_chain import parse_option_chain
            candidates = parse_option_chain(raw, iv_rank=rank or 0.0, contract_type="PUT")
            ivs = [c.iv for c in candidates if getattr(c, "iv", None)]
            if ivs:
                return float(max(ivs))
        except Exception as exc:
            logger.debug("IV estimate from chain failed", symbol=symbol, error=str(exc))

        if rank is not None:
            return float(rank)
        return None

    async def _fit_buying_power(
        self, ranked: list[dict], schwab_client, cfg: MonitorConfig
    ) -> list[dict]:
        """
        Select one large name or a combo of smaller names that fit available cash.
        Uses ~OTM mid strike estimate: price * (1 - otm_mid/100) * 100 per contract.
        """
        account = await schwab_client.get_account()
        balances = account.get("securitiesAccount", {}).get("currentBalances", {})
        available_funds = float(
            balances.get("availableFunds")
            or balances.get("availableFundsNonMarginableTrade")
            or 0
        )
        cash_balance = float(balances.get("cashBalance") or 0)
        raw_bp = float(balances.get("buyingPower") or 0)
        candidates_bp = [v for v in [available_funds, cash_balance] if v > 0]
        buying_power = min(candidates_bp) if candidates_bp else raw_bp

        otm_mid = (cfg.otm_pct_min + cfg.otm_pct_max) / 2.0
        selected: list[dict] = []
        remaining = buying_power

        for item in ranked:
            # Skip if an active monitor rule already exists for this symbol
            if await self._has_active_monitor_rule(item["symbol"]):
                await self.log_event(
                    "skipped",
                    f"{item['symbol']}: monitor rule already exists",
                    symbol=item["symbol"],
                )
                continue
            price = item.get("price") or 0
            if price <= 0:
                continue
            est_strike = price * (1 - otm_mid / 100.0)
            capital = est_strike * 100  # 1 contract
            if capital <= remaining and capital > 0:
                selected.append({**item, "est_strike": est_strike, "est_capital": capital})
                remaining -= capital

        return selected

    async def _has_active_monitor_rule(self, symbol: str) -> bool:
        async with AsyncSessionLocal() as db:
            rule = await find_monitor_rule(db, DROP_SOURCE, symbol)
            if not rule:
                return False
            # Treat as active if enabled OR has open/closing position
            if rule.enabled:
                return True
            pos = await db.execute(
                select(OptionPosition).where(
                    OptionPosition.rule_id == rule.id,
                    OptionPosition.status.in_(["OPEN", "CLOSING"]),
                )
            )
            return pos.scalars().first() is not None

    async def _create_sell_put_rule(self, item: dict, cfg: MonitorConfig) -> SellPutRule | None:
        symbol = item["symbol"]
        name = f"Put Monitor — {symbol}"
        min_dte = max(1, int(cfg.dte_min_weeks) * 7)
        max_dte = max(min_dte, int(cfg.dte_max_weeks) * 7)
        enabled = cfg.mode == "automatic"

        strike_min, strike_max = put_strike_band(item.get("price") or 0, cfg.otm_pct_min, cfg.otm_pct_max)

        async with AsyncSessionLocal() as db:
            # One rule per symbol, found by source + symbol (not by name, which users can edit)
            existing = await find_monitor_rule(db, DROP_SOURCE, symbol)
            if existing:
                existing.enabled = enabled
                existing.source = DROP_SOURCE
                existing.min_dte = min_dte
                existing.max_dte = max_dte
                existing.min_strike_otm_pct = cfg.otm_pct_min
                existing.strike_min = strike_min
                existing.strike_max = strike_max
                existing.bid_ask_fill_pct = cfg.bid_ask_fill_pct
                existing.min_daily_drop_pct = None  # already triggered
                existing.max_open_positions = 1
                existing.position_size_mode = "contracts"
                existing.position_size_contracts = MONITOR_CONTRACTS_PER_RULE
                apply_exit_settings(existing, cfg)
                await db.commit()
                await db.refresh(existing)
                return existing

            rule = SellPutRule(
                name=name,
                enabled=enabled,
                source=DROP_SOURCE,
                symbols=[{"symbol": symbol, "priority": 1}],
                strike_min=strike_min,
                strike_max=strike_max,
                min_dte=min_dte,
                max_dte=max_dte,
                min_premium_mode="pct",
                min_premium_pct=0.5,  # prefer high premium via score; low floor
                min_strike_otm_pct=cfg.otm_pct_min,
                # Prefer mid→ask for better premium fill
                bid_ask_fill_pct=cfg.bid_ask_fill_pct,
                max_open_positions=1,
                # Sized to match _fit_buying_power's 1-contract estimate. Never use a
                # pct of buying power here — that would let one drop take the whole account.
                position_size_mode="contracts",
                position_size_contracts=MONITOR_CONTRACTS_PER_RULE,
                position_size_pct=0.05,
                strategy_type="SELL_PUT",
                scan_interval_minutes=15,
            )
            apply_exit_settings(rule, cfg)
            db.add(rule)
            await db.commit()
            await db.refresh(rule)
            return rule

    # ── Fast scan lifecycle ───────────────────────────────────────────────────

    async def on_rule_activated(self, rule_id: str, symbol: str | None = None) -> None:
        """Immediate scan (market hours only) + fast scan until the order is placed."""
        monitor = await self._prepare_call_rule(rule_id)
        await self.log_event(
            "activated",
            "Rule activated — starting immediate scan + fast scan until the order is placed",
            symbol=symbol,
            rule_id=rule_id,
            push=True,
            monitor=monitor,
        )
        try:
            # Never place orders off-hours: they would queue at stale prices for the next open.
            # Fast scan (below) also only runs during market hours.
            from app.scheduler.jobs import is_market_open
            if is_market_open():
                from app.services.scan_service import scan_service
                await scan_service.run_scan(rule_id=rule_id)
        except Exception as exc:
            await self.log_event(
                "error",
                f"Immediate scan failed: {exc}",
                symbol=symbol,
                rule_id=rule_id,
                push=True,
                monitor=monitor,
            )

        await self._enter_fast_scan(rule_id, monitor)

    async def _prepare_call_rule(self, rule_id: str) -> str:
        """
        A call-monitor rule may open exactly one more position than it has now.
        Returns which monitor owns the rule ("call" or "drop") for activity logging.
        """
        async with AsyncSessionLocal() as db:
            rule = await db.get(SellPutRule, rule_id)
            if not rule or getattr(rule, "source", None) != CALL_SOURCE:
                return "drop"
            result = await db.execute(
                select(OptionPosition.id).where(
                    OptionPosition.rule_id == rule_id,
                    OptionPosition.status.in_(["OPEN", "CLOSING"]),
                )
            )
            rule.max_open_positions = len(result.scalars().all()) + 1
            await db.commit()
        return "call"

    async def _enter_fast_scan(self, rule_id: str, monitor: str = "drop") -> None:
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(OptionPosition.id).where(OptionPosition.rule_id == rule_id)
            )
            known = set(result.scalars().all())
        _fast_scan_rules[rule_id] = {
            "started_at": datetime.now(timezone.utc),
            "known_pos_ids": known,
        }
        cfg = await self.get_or_create_config()
        interval = clamp_fast_scan_interval(cfg.fast_scan_interval_minutes)
        try:
            from app.scheduler.jobs import ensure_interval_job, drop_monitor_fast_scan_job
            ensure_interval_job(FAST_SCAN_JOB_ID, drop_monitor_fast_scan_job, interval)
        except Exception as exc:
            logger.error("Failed to start fast scan job", error=str(exc))
        await self.log_event(
            "scan_fast",
            f"Fast scan ({interval} min) started for this rule — watching {len(_fast_scan_rules)} rule(s)",
            rule_id=rule_id,
            details={"fast_rule_ids": list(_fast_scan_rules)},
            monitor=monitor,
        )

    async def run_fast_scan(self) -> None:
        """Scan only the fast-scan rules, then drop any that are finished."""
        if not _fast_scan_rules:
            return
        from app.services.scan_service import scan_service
        for rule_id in list(_fast_scan_rules):
            try:
                await scan_service.run_scan(rule_id=rule_id)
            except Exception as exc:
                logger.error("Fast scan failed", rule_id=rule_id, error=str(exc))
        await self.check_fast_scan_completion()

    async def check_fast_scan_completion(self) -> None:
        """
        Leave fast-scan mode for a rule when:
          - the rule was deleted or disabled,
          - a NEW position (not present at activation) exists for it, or
          - FAST_SCAN_MAX_MINUTES has passed.
        When no rules remain, remove the fast-scan job.
        """
        if not _fast_scan_rules:
            self._remove_fast_scan_job()
            return

        now = datetime.now(timezone.utc)
        done: list[tuple[str, str, str]] = []  # (rule_id, reason, monitor)
        async with AsyncSessionLocal() as db:
            for rule_id, state in list(_fast_scan_rules.items()):
                rule = await db.get(SellPutRule, rule_id)
                monitor = "call" if getattr(rule, "source", None) == CALL_SOURCE else "drop"
                if not rule or not rule.enabled:
                    done.append((rule_id, "rule disabled or deleted", monitor))
                    continue
                result = await db.execute(
                    select(OptionPosition.id).where(OptionPosition.rule_id == rule_id)
                )
                if set(result.scalars().all()) - state["known_pos_ids"]:
                    # Monitor rules are one-shot: one trigger → one order.
                    # Profit-taking and rolls don't depend on the rule being enabled.
                    rule.enabled = False
                    done.append((rule_id, "order placed — rule switched off until the next trigger", monitor))
                    continue
                elapsed_min = (now - state["started_at"]).total_seconds() / 60
                if elapsed_min >= FAST_SCAN_MAX_MINUTES:
                    rule.enabled = False
                    done.append((rule_id, f"no order after {FAST_SCAN_MAX_MINUTES} min — trigger expired, rule switched off", monitor))
            await db.commit()

        for rule_id, reason, monitor in done:
            _fast_scan_rules.pop(rule_id, None)
            await self.log_event(
                "scan_restore",
                f"Leaving fast scan — {reason}",
                rule_id=rule_id,
                push=True,
                monitor=monitor,
            )

        if not _fast_scan_rules:
            self._remove_fast_scan_job()

    def _remove_fast_scan_job(self) -> None:
        try:
            from app.scheduler.jobs import remove_job
            remove_job(FAST_SCAN_JOB_ID)
        except Exception as exc:
            logger.error("Failed to remove fast scan job", error=str(exc))

    def get_fast_scan_status(self) -> dict:
        return {
            "fast_scan_active": bool(_fast_scan_rules),
            "rule_ids": list(_fast_scan_rules),
        }

    async def activate_paused_rule(self, rule_id: str) -> SellPutRule | None:
        async with AsyncSessionLocal() as db:
            rule = await db.get(SellPutRule, rule_id)
            if not rule:
                return None
            rule.enabled = True
            await db.commit()
            await db.refresh(rule)
            symbol = (rule.symbols or [{}])[0].get("symbol")
        await self.on_rule_activated(rule.id, symbol)
        return rule


drop_monitor_service = DropMonitorService()
