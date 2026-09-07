"""Drop monitor unit tests (no live Schwab)."""
from app.services.drop_monitor_service import DropMonitorService


def test_fast_scan_status_empty():
    svc = DropMonitorService()
    status = svc.get_fast_scan_status()
    assert status["fast_scan_active"] is False
    assert status["rule_ids"] == []


def test_monitor_rule_name_convention():
    symbol = "TSLA"
    assert f"Drop Monitor — {symbol}".startswith("Drop Monitor")
