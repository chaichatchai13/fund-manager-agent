"""Drop-monitor watchlist, settings, activity, and manual triggers."""
from fastapi import APIRouter, HTTPException
from typing import Literal

from pydantic import BaseModel, Field

from app.services.drop_monitor_service import drop_monitor_service

router = APIRouter(prefix="/api/drop-monitor", tags=["drop-monitor"])


class WatchlistAdd(BaseModel):
    symbol: str


class ConfigUpdate(BaseModel):
    enabled: bool | None = None
    drop_pct: float | None = Field(default=None, ge=0.1, le=50)
    otm_pct_min: float | None = Field(default=None, ge=0, le=50)
    otm_pct_max: float | None = Field(default=None, ge=0, le=50)
    dte_min_weeks: int | None = Field(default=None, ge=1, le=12)
    dte_max_weeks: int | None = Field(default=None, ge=1, le=12)
    mode: str | None = None  # paused | automatic
    interval_minutes: int | None = Field(default=None, ge=1, le=120)
    fast_scan_interval_minutes: int | None = Field(default=None, ge=1, le=15)
    bid_ask_fill_pct: float | None = Field(default=None, ge=0, le=1)
    profit_target_pct: float | None = Field(default=None, ge=0.05, le=0.99)
    stop_loss_pct: float | None = Field(default=None, ge=0, le=10)  # null/≤1 = off
    itm_action: Literal["let_assign", "roll"] | None = None
    roll_when_dte: int | None = Field(default=None, ge=0, le=30)
    roll_target_weeks: int | None = Field(default=None, ge=1, le=12)


@router.get("/watchlist")
async def list_watchlist():
    return await drop_monitor_service.list_watchlist()


@router.post("/watchlist")
async def add_symbol(body: WatchlistAdd):
    if not body.symbol.strip():
        raise HTTPException(400, "symbol required")
    return await drop_monitor_service.add_symbol(body.symbol)


@router.delete("/watchlist/{symbol}")
async def remove_symbol(symbol: str):
    ok = await drop_monitor_service.remove_symbol(symbol)
    if not ok:
        raise HTTPException(404, "Symbol not on watchlist")
    return {"ok": True}


@router.get("/config")
async def get_config():
    cfg = await drop_monitor_service.get_or_create_config()
    return {
        "enabled": cfg.enabled,
        "drop_pct": cfg.drop_pct,
        "otm_pct_min": cfg.otm_pct_min,
        "otm_pct_max": cfg.otm_pct_max,
        "dte_min_weeks": cfg.dte_min_weeks,
        "dte_max_weeks": cfg.dte_max_weeks,
        "mode": cfg.mode,
        "interval_minutes": cfg.interval_minutes,
        "fast_scan_interval_minutes": cfg.fast_scan_interval_minutes,
        "bid_ask_fill_pct": cfg.bid_ask_fill_pct,
        "profit_target_pct": cfg.profit_target_pct,
        "stop_loss_pct": cfg.stop_loss_pct,
        "itm_action": cfg.itm_action,
        "roll_when_dte": cfg.roll_when_dte,
        "roll_target_weeks": cfg.roll_target_weeks,
        "fast_scan": drop_monitor_service.get_fast_scan_status(),
    }


@router.put("/config")
async def update_config(body: ConfigUpdate):
    updates = body.model_dump(exclude_unset=True)
    if "mode" in updates and updates["mode"] not in ("paused", "automatic"):
        raise HTTPException(400, "mode must be 'paused' or 'automatic'")
    cfg = await drop_monitor_service.update_config(updates)
    return {
        "enabled": cfg.enabled,
        "drop_pct": cfg.drop_pct,
        "otm_pct_min": cfg.otm_pct_min,
        "otm_pct_max": cfg.otm_pct_max,
        "dte_min_weeks": cfg.dte_min_weeks,
        "dte_max_weeks": cfg.dte_max_weeks,
        "mode": cfg.mode,
        "interval_minutes": cfg.interval_minutes,
        "fast_scan_interval_minutes": cfg.fast_scan_interval_minutes,
        "bid_ask_fill_pct": cfg.bid_ask_fill_pct,
        "profit_target_pct": cfg.profit_target_pct,
        "stop_loss_pct": cfg.stop_loss_pct,
        "itm_action": cfg.itm_action,
        "roll_when_dte": cfg.roll_when_dte,
        "roll_target_weeks": cfg.roll_target_weeks,
        "fast_scan": drop_monitor_service.get_fast_scan_status(),
    }


@router.get("/activity")
async def activity(limit: int = 50):
    return await drop_monitor_service.recent_activity(limit=min(limit, 200))


@router.post("/run")
async def run_now():
    """Manually trigger one monitor cycle (for testing / agent)."""
    result = await drop_monitor_service.run_cycle()
    return result


@router.post("/rules/{rule_id}/activate")
async def activate_rule(rule_id: str):
    """Enable a paused monitor-created rule and enter fast scan."""
    rule = await drop_monitor_service.activate_paused_rule(rule_id)
    if not rule:
        raise HTTPException(404, "Rule not found")
    return {"ok": True, "rule_id": rule.id, "enabled": rule.enabled}
