"""
Drop Monitor — watches a dedicated symbol list for intraday drops, ranks by IV,
and creates sell-put rules via the existing rules/scan pipeline.

Modes:
  paused     (DEFAULT) — create rules with enabled=False (user activates later)
  automatic  — create enabled rules and trigger immediate + fast scan

Fast scan: when a monitor-created rule is activated (or auto-created enabled),
scan every 1 minute until a sell-put for that rule is filled/executed, then
restore the normal scan interval.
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

# In-memory open prices for watchlist symbols (also refreshed at market open)
_open_prices: dict[str, float] = {}

# Rules currently in 1-minute fast-scan mode (until filled)
_fast_scan_rule_ids: set[str] = set()
_normal_scan_interval: int | None = None


class DropMonitorService:

    # ── Config / watchlist CRUD ───────────────────────────────────────────────

    async def get_or_create_config(self) -> MonitorConfig:
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(MonitorConfig).limit(1))
            cfg = result.scalar_one_or_none()
            if not cfg:
                cfg = MonitorConfig(
                    enabled=True,
                    drop_pct=5.0,
                    otm_pct_min=10.0,
                    otm_pct_max=15.0,
                    dte_min_weeks=2,
                    dte_max_weeks=4,
                    mode="paused",
                    interval_minutes=15,
                    bid_ask_fill_pct=0.65,
                )
                db.add(cfg)
                await db.commit()
                await db.refresh(cfg)
            return cfg

    async def update_config(self, updates: dict[str, Any]) -> MonitorConfig:
        async with AsyncSessionLocal() as db:
            result = await db.execute(select(MonitorConfig).limit(1))
            cfg = result.scalar_one_or_none()
            if not cfg:
                cfg = MonitorConfig(
                    enabled=True,
                    drop_pct=5.0,
                    otm_pct_min=10.0,
                    otm_pct_max=15.0,
                    dte_min_weeks=2,
                    dte_max_weeks=4,
                    mode="paused",
                    interval_minutes=15,
                    bid_ask_fill_pct=0.65,
                )
                db.add(cfg)
            allowed = {
                "enabled", "drop_pct", "otm_pct_min", "otm_pct_max",
                "dte_min_weeks", "dte_max_weeks", "mode", "interval_minutes",
                "bid_ask_fill_pct",
            }
            for k, v in updates.items():
                if k in allowed and v is not None:
                    setattr(cfg, k, v)
            if cfg.mode not in ("paused", "automatic"):
                cfg.mode = "paused"
            cfg.interval_minutes = max(1, int(cfg.interval_minutes or 15))
            await db.commit()
            await db.refresh(cfg)

        # Reschedule monitor job if interval changed
        try:
            from app.scheduler.jobs import reschedule_job
            await reschedule_job("drop_monitor_job", cfg.interval_minutes)
        except Exception as exc:
            logger.warning("Could not reschedule drop_monitor_job", error=str(exc))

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
    ) -> None:
        async with AsyncSessionLocal() as db:
            entry = MonitorActivityLog(
                event_type=event_type,
                message=message[:500],
                symbol=symbol,
                details=details,
                rule_id=rule_id,
            )
            db.add(entry)
            await db.commit()
        logger.info("Monitor event", event_type=event_type, symbol=symbol, message=message)
        if push:
            try:
                from app.services.push_service import push_service
                title = f"Drop Monitor: {symbol or 'Update'}"
                await push_service.send_push(title, message[:180], url="/?tab=settings")
            except Exception as exc:
                logger.warning("Monitor push failed", error=str(exc))

    async def recent_activity(self, limit: int = 50) -> list[dict]:
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(MonitorActivityLog)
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
        name_prefix = f"Drop Monitor — {symbol}"
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(SellPutRule).where(SellPutRule.name == name_prefix)
            )
            rule = result.scalar_one_or_none()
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
            return pos.scalar_one_or_none() is not None

    async def _create_sell_put_rule(self, item: dict, cfg: MonitorConfig) -> SellPutRule | None:
        symbol = item["symbol"]
        name = f"Drop Monitor — {symbol}"
        min_dte = max(1, int(cfg.dte_min_weeks) * 7)
        max_dte = max(min_dte, int(cfg.dte_max_weeks) * 7)
        enabled = cfg.mode == "automatic"

        async with AsyncSessionLocal() as db:
            # Upsert by name
            result = await db.execute(select(SellPutRule).where(SellPutRule.name == name))
            existing = result.scalar_one_or_none()
            if existing:
                existing.enabled = enabled
                existing.min_dte = min_dte
                existing.max_dte = max_dte
                existing.min_strike_otm_pct = cfg.otm_pct_min
                existing.bid_ask_fill_pct = cfg.bid_ask_fill_pct
                existing.min_daily_drop_pct = None  # already triggered
                await db.commit()
                await db.refresh(existing)
                return existing

            rule = SellPutRule(
                name=name,
                enabled=enabled,
                symbols=[{"symbol": symbol, "priority": 1}],
                min_dte=min_dte,
                max_dte=max_dte,
                min_premium_mode="pct",
                min_premium_pct=0.5,  # prefer high premium via score; low floor
                min_strike_otm_pct=cfg.otm_pct_min,
                # Prefer mid→ask for better premium fill
                bid_ask_fill_pct=cfg.bid_ask_fill_pct,
                max_open_positions=1,
                position_size_mode="pct",
                position_size_pct=0.95,  # use most of allocated capital for this single-name rule
                strategy_type="SELL_PUT",
                scan_interval_minutes=15,
                profit_target_pct=0.75,
            )
            db.add(rule)
            await db.commit()
            await db.refresh(rule)
            return rule

    # ── Fast scan lifecycle ───────────────────────────────────────────────────

    async def on_rule_activated(self, rule_id: str, symbol: str | None = None) -> None:
        """Immediate scan + enter 1-min scan until filled."""
        await self.log_event(
            "activated",
            f"Rule activated — starting immediate + 1-min scan until filled",
            symbol=symbol,
            rule_id=rule_id,
            push=True,
        )
        try:
            from app.services.scan_service import scan_service
            await scan_service.run_scan(rule_id=rule_id)
        except Exception as exc:
            await self.log_event(
                "error",
                f"Immediate scan failed: {exc}",
                symbol=symbol,
                rule_id=rule_id,
                push=True,
            )

        await self._enter_fast_scan(rule_id)

    async def _enter_fast_scan(self, rule_id: str) -> None:
        global _normal_scan_interval
        _fast_scan_rule_ids.add(rule_id)
        try:
            from app.scheduler.jobs import reschedule_job, get_scan_interval
            if _normal_scan_interval is None:
                _normal_scan_interval = await get_scan_interval()
            await reschedule_job("scan_job", 1)
            await self.log_event(
                "scan_fast",
                f"Scan interval set to 1 min (watching {len(_fast_scan_rule_ids)} rule(s))",
                rule_id=rule_id,
                details={"fast_rule_ids": list(_fast_scan_rule_ids)},
            )
        except Exception as exc:
            logger.error("Failed to enter fast scan", error=str(exc))

    async def check_fast_scan_completion(self) -> None:
        """
        Called after scans / order polls. If a fast-scan rule has a position
        (OPEN/CLOSING/CLOSED) or the rule was deleted, leave fast-scan mode.
        When none remain, restore the normal scan interval.
        """
        if not _fast_scan_rule_ids:
            return

        done: list[str] = []
        async with AsyncSessionLocal() as db:
            for rule_id in list(_fast_scan_rule_ids):
                rule = await db.get(SellPutRule, rule_id)
                if not rule:
                    done.append(rule_id)
                    continue
                pos = await db.execute(
                    select(OptionPosition).where(
                        OptionPosition.rule_id == rule_id,
                        OptionPosition.status.in_(["OPEN", "CLOSING", "CLOSED"]),
                    )
                )
                if pos.scalars().first():
                    done.append(rule_id)

        for rule_id in done:
            _fast_scan_rule_ids.discard(rule_id)
            await self.log_event(
                "scan_restore",
                "Sell-put filled/present for rule — leaving fast scan",
                rule_id=rule_id,
                push=True,
            )

        if not _fast_scan_rule_ids:
            await self._restore_normal_scan()

    async def _restore_normal_scan(self) -> None:
        global _normal_scan_interval
        try:
            from app.scheduler.jobs import reschedule_job, get_scan_interval
            interval = _normal_scan_interval or await get_scan_interval()
            await reschedule_job("scan_job", interval)
            await self.log_event(
                "scan_restore",
                f"Restored normal scan interval ({interval} min)",
                details={"interval_minutes": interval},
            )
            _normal_scan_interval = None
        except Exception as exc:
            logger.error("Failed to restore scan interval", error=str(exc))

    def get_fast_scan_status(self) -> dict:
        return {
            "fast_scan_active": bool(_fast_scan_rule_ids),
            "rule_ids": list(_fast_scan_rule_ids),
            "saved_normal_interval": _normal_scan_interval,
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
