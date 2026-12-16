"""Covered-call jump monitor: settings, eligible holdings, activity, manual run."""
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from app.services.call_monitor_service import call_monitor_service
from app.services.drop_monitor_service import drop_monitor_service

router = APIRouter(prefix="/api/call-monitor", tags=["call-monitor"])


class CallConfigUpdate(BaseModel):
    enabled: bool | None = None
    jump_pct: float | None = Field(default=None, ge=0.5, le=50)
    otm_pct_min: float | None = Field(default=None, ge=0, le=50)
    otm_pct_max: float | None = Field(default=None, ge=0, le=50)
    dte_min_weeks: int | None = Field(default=None, ge=1, le=12)
    dte_max_weeks: int | None = Field(default=None, ge=1, le=12)
    allocation_pct: float | None = Field(default=None, ge=1, le=100)
    mode: str | None = None  # paused | automatic
    interval_minutes: int | None = Field(default=None, ge=1, le=120)
    bid_ask_fill_pct: float | None = Field(default=None, ge=0, le=1)
    profit_target_pct: float | None = Field(default=None, ge=0.05, le=0.99)
    stop_loss_pct: float | None = Field(default=None, ge=0, le=10)  # null/≤1 = off
    itm_action: Literal["let_assign", "roll"] | None = None
    roll_when_dte: int | None = Field(default=None, ge=0, le=30)
    roll_target_weeks: int | None = Field(default=None, ge=1, le=12)

    @model_validator(mode="after")
    def _ranges(self):
        if self.otm_pct_min is not None and self.otm_pct_max is not None and self.otm_pct_min > self.otm_pct_max:
            raise ValueError("otm_pct_min must be ≤ otm_pct_max")
        if self.dte_min_weeks is not None and self.dte_max_weeks is not None and self.dte_min_weeks > self.dte_max_weeks:
            raise ValueError("dte_min_weeks must be ≤ dte_max_weeks")
        return self


def _serialize(cfg) -> dict:
    return {
        "enabled": cfg.enabled,
        "jump_pct": cfg.jump_pct,
        "otm_pct_min": cfg.otm_pct_min,
        "otm_pct_max": cfg.otm_pct_max,
        "dte_min_weeks": cfg.dte_min_weeks,
        "dte_max_weeks": cfg.dte_max_weeks,
        "allocation_pct": cfg.allocation_pct,
        "mode": cfg.mode,
        "interval_minutes": cfg.interval_minutes,
        "bid_ask_fill_pct": cfg.bid_ask_fill_pct,
        "profit_target_pct": cfg.profit_target_pct,
        "stop_loss_pct": cfg.stop_loss_pct,
        "itm_action": cfg.itm_action,
        "roll_when_dte": cfg.roll_when_dte,
        "roll_target_weeks": cfg.roll_target_weeks,
        "fast_scan": drop_monitor_service.get_fast_scan_status(),
    }


@router.get("/config")
async def get_config():
    return _serialize(await call_monitor_service.get_or_create_config())


@router.put("/config")
async def update_config(body: CallConfigUpdate):
    updates = body.model_dump(exclude_unset=True)
    if "mode" in updates and updates["mode"] not in ("paused", "automatic"):
        raise HTTPException(400, "mode must be 'paused' or 'automatic'")
    return _serialize(await call_monitor_service.update_config(updates))


@router.get("/holdings")
async def holdings():
    """Holdings with ≥100 shares, their covered/free lots and next trigger price."""
    return await call_monitor_service.holdings_overview()


@router.get("/activity")
async def activity(limit: int = 50):
    return await drop_monitor_service.recent_activity(limit=min(limit, 200), monitor="call")


@router.post("/run")
async def run_now():
    """Run one call-monitor cycle now (only acts while the market is open)."""
    from app.scheduler.jobs import is_market_open
    if not is_market_open():
        return {"skipped": True, "reason": "market_closed"}
    return await call_monitor_service.run_cycle()
