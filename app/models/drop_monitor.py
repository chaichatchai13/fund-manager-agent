"""Drop-monitor watchlist, settings, and activity log."""
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, Float, Integer, String, Text, JSON, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class MonitorWatchlistSymbol(Base):
    __tablename__ = "monitor_watchlist"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    symbol: Mapped[str] = mapped_column(String(20), unique=True, nullable=False, index=True)
    added_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class MonitorConfig(Base):
    """Singleton-ish config row (id=1)."""
    __tablename__ = "monitor_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Trigger when intraday drop >= this %
    drop_pct: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    # OTM strike band (% below spot for puts)
    otm_pct_min: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    otm_pct_max: Mapped[float] = mapped_column(Float, nullable=False, default=15.0)
    # DTE as weeks → converted to days in service (2–4 weeks default)
    dte_min_weeks: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    dte_max_weeks: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    # "paused" = auto-create rules disabled (DEFAULT); "automatic" = create enabled + scan
    mode: Mapped[str] = mapped_column(String(20), nullable=False, default="paused")
    interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    # How often to re-scan an activated monitor rule until its order is placed (1–15 min)
    fast_scan_interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # Mid→ask fill: 0.5=mid, 1.0=ask — default slightly above mid
    bid_ask_fill_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.65)
    # Exit settings applied to every rule this monitor creates (and its open trades)
    profit_target_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.75)
    # Buy back if the option costs this multiple of the premium received (None = no stop-loss)
    stop_loss_pct: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    itm_action: Mapped[str] = mapped_column(String(20), nullable=False, default="let_assign")  # let_assign | roll
    roll_when_dte: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    roll_target_weeks: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class CallMonitorConfig(Base):
    """Covered-call jump monitor settings (one row)."""
    __tablename__ = "call_monitor_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Trigger when price rises >= this % above the day's open (or above the last trigger)
    jump_pct: Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    # OTM strike band (% above spot for calls)
    otm_pct_min: Mapped[float] = mapped_column(Float, nullable=False, default=10.0)
    otm_pct_max: Mapped[float] = mapped_column(Float, nullable=False, default=15.0)
    dte_min_weeks: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    dte_max_weeks: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    # % of a holding's 100-share lots to sell per trigger (e.g. 50% of 2 lots = 1 call)
    allocation_pct: Mapped[float] = mapped_column(Float, nullable=False, default=50.0)
    mode: Mapped[str] = mapped_column(String(20), nullable=False, default="paused")
    interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    bid_ask_fill_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.65)
    # Exit settings applied to every rule this monitor creates (and its open trades)
    profit_target_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.75)
    # Buy back if the option costs this multiple of the premium received (None = no stop-loss)
    stop_loss_pct: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    itm_action: Mapped[str] = mapped_column(String(20), nullable=False, default="let_assign")  # let_assign | roll
    roll_when_dte: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    roll_target_weeks: Mapped[int] = mapped_column(Integer, nullable=False, default=4)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class CallMonitorState(Base):
    """Per-symbol trigger ladder for the current trading day."""
    __tablename__ = "call_monitor_state"

    symbol: Mapped[str] = mapped_column(String(20), primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, nullable=False)
    # Price the next jump is measured from: the open, then each trigger's price
    base_price: Mapped[float] = mapped_column(Float, nullable=False)
    triggers_today: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class MonitorActivityLog(Base):
    __tablename__ = "monitor_activity_log"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )
    # Which monitor wrote the entry: "drop" (sell puts) or "call" (covered calls)
    monitor: Mapped[str] = mapped_column(String(10), nullable=False, default="drop", server_default="drop", index=True)
    # hit | created | paused | activated | skipped | error | scan_fast | scan_restore
    event_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    symbol: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    rule_id: Mapped[str | None] = mapped_column(String, nullable=True)
