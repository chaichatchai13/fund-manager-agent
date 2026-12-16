"""Drop-monitor watchlist, settings, and activity log."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text, JSON, func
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
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class MonitorActivityLog(Base):
    __tablename__ = "monitor_activity_log"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
        index=True,
    )
    # hit | created | paused | activated | skipped | error | scan_fast | scan_restore
    event_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    symbol: Mapped[str | None] = mapped_column(String(20), nullable=True, index=True)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    rule_id: Mapped[str | None] = mapped_column(String, nullable=True)
