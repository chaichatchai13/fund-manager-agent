"""Agent tools for drop-monitor (sell puts) and call-monitor (covered calls) awareness and control."""
from typing import Any

from app.services.drop_monitor_service import EXIT_FIELDS

TOOL_DEFINITIONS = [
    {
        "name": "get_drop_monitor_status",
        "description": (
            "Get the Put Monitor (code name drop monitor) config, watchlist, fast-scan status, and recent activity. "
            "Use this to answer questions about what the monitor/scheduler is doing."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "activity_limit": {
                    "type": "integer",
                    "description": "How many recent activity log entries to include (default 20)",
                    "default": 20,
                },
            },
            "required": [],
        },
    },
    {
        "name": "add_drop_monitor_symbol",
        "description": "Add a stock symbol to the drop-monitor watchlist.",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string", "description": "Ticker symbol, e.g. TSLA"},
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "remove_drop_monitor_symbol",
        "description": "Remove a stock symbol from the drop-monitor watchlist.",
        "input_schema": {
            "type": "object",
            "properties": {
                "symbol": {"type": "string"},
            },
            "required": ["symbol"],
        },
    },
    {
        "name": "update_drop_monitor_config",
        "description": (
            "Update drop-monitor settings. mode='paused' creates rules disabled (default); "
            "mode='automatic' creates enabled rules and scans immediately. "
            "drop_pct default 5; OTM 10-15%; DTE 2-4 weeks; interval_minutes default 15; "
            "fast_scan_interval_minutes (1-15, default 1) = how often an activated monitor rule "
            "is re-scanned until its order is placed."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "enabled": {"type": "boolean"},
                "drop_pct": {"type": "number"},
                "otm_pct_min": {"type": "number"},
                "otm_pct_max": {"type": "number"},
                "dte_min_weeks": {"type": "integer"},
                "dte_max_weeks": {"type": "integer"},
                "mode": {"type": "string", "enum": ["paused", "automatic"]},
                "interval_minutes": {"type": "integer"},
                "fast_scan_interval_minutes": {"type": "integer", "minimum": 1, "maximum": 15},
                "bid_ask_fill_pct": {"type": "number"},
                "profit_target_pct": {"type": "number", "description": "0.75 = buy back at 75% profit"},
                "stop_loss_pct": {"type": ["number", "null"], "description": "Buy back if option costs this × premium (e.g. 2). null = off"},
                "itm_action": {"type": "string", "enum": ["let_assign", "roll"]},
                "roll_when_dte": {"type": "integer"},
                "roll_target_weeks": {"type": "integer"},
            },
            "required": [],
        },
    },
    {
        "name": "run_drop_monitor_now",
        "description": "Manually run one drop-monitor cycle now (market hours / Schwab connected).",
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "activate_drop_monitor_rule",
        "description": (
            "Enable a paused drop-monitor sell-put rule and start an immediate scan plus fast "
            "scanning (every fast_scan_interval_minutes) until the sell-put order is placed."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "rule_id": {"type": "string"},
            },
            "required": ["rule_id"],
        },
    },
    {
        "name": "get_call_monitor_status",
        "description": (
            "Get covered-call jump monitor settings, eligible holdings (≥100 shares) with "
            "covered/free lots and next trigger price, and recent activity."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"activity_limit": {"type": "integer", "default": 20}},
            "required": [],
        },
    },
    {
        "name": "update_call_monitor_config",
        "description": (
            "Update covered-call jump monitor settings. Triggers when a ≥100-share holding rises "
            "jump_pct (default 5) above the open, then another jump_pct above each trigger (ladder). "
            "allocation_pct (default 50) = % of the holding's 100-share lots sold per trigger. "
            "Strikes otm_pct_min–otm_pct_max % above price; DTE in weeks. "
            "mode='paused' (default) leaves rules off for review; 'automatic' trades immediately. "
            "enabled defaults to false — confirm with the user before enabling or switching to automatic."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "enabled": {"type": "boolean"},
                "jump_pct": {"type": "number"},
                "otm_pct_min": {"type": "number"},
                "otm_pct_max": {"type": "number"},
                "dte_min_weeks": {"type": "integer"},
                "dte_max_weeks": {"type": "integer"},
                "allocation_pct": {"type": "number", "minimum": 1, "maximum": 100},
                "mode": {"type": "string", "enum": ["paused", "automatic"]},
                "interval_minutes": {"type": "integer"},
                "bid_ask_fill_pct": {"type": "number"},
                "profit_target_pct": {"type": "number", "description": "0.75 = buy back at 75% profit"},
                "stop_loss_pct": {"type": ["number", "null"], "description": "Buy back if option costs this × premium (e.g. 2). null = off"},
                "itm_action": {"type": "string", "enum": ["let_assign", "roll"]},
                "roll_when_dte": {"type": "integer"},
                "roll_target_weeks": {"type": "integer"},
            },
            "required": [],
        },
    },
]


async def handle_tool_call(name: str, input: dict[str, Any]) -> Any:
    from app.services.drop_monitor_service import drop_monitor_service

    if name == "get_drop_monitor_status":
        cfg = await drop_monitor_service.get_or_create_config()
        limit = int(input.get("activity_limit") or 20)
        return {
            "config": {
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
                **{f: getattr(cfg, f) for f in EXIT_FIELDS},
            },
            "watchlist": await drop_monitor_service.list_watchlist(),
            "fast_scan": drop_monitor_service.get_fast_scan_status(),
            "recent_activity": await drop_monitor_service.recent_activity(limit=limit),
        }

    if name == "add_drop_monitor_symbol":
        return await drop_monitor_service.add_symbol(input["symbol"])

    if name == "remove_drop_monitor_symbol":
        ok = await drop_monitor_service.remove_symbol(input["symbol"])
        return {"ok": ok, "symbol": input["symbol"]}

    if name == "update_drop_monitor_config":
        cfg = await drop_monitor_service.update_config(input)
        return {
            "enabled": cfg.enabled,
            "drop_pct": cfg.drop_pct,
            "mode": cfg.mode,
            "interval_minutes": cfg.interval_minutes,
            "fast_scan_interval_minutes": cfg.fast_scan_interval_minutes,
            "otm_pct_min": cfg.otm_pct_min,
            "otm_pct_max": cfg.otm_pct_max,
            "dte_min_weeks": cfg.dte_min_weeks,
            "dte_max_weeks": cfg.dte_max_weeks,
            **{f: getattr(cfg, f) for f in EXIT_FIELDS},
        }

    if name == "run_drop_monitor_now":
        return await drop_monitor_service.run_cycle()

    if name == "activate_drop_monitor_rule":
        rule = await drop_monitor_service.activate_paused_rule(input["rule_id"])
        if not rule:
            return {"error": "Rule not found"}
        return {"ok": True, "rule_id": rule.id, "enabled": rule.enabled}

    if name == "get_call_monitor_status":
        from app.services.call_monitor_service import call_monitor_service
        cfg = await call_monitor_service.get_or_create_config()
        limit = int(input.get("activity_limit") or 20)
        return {
            "config": _call_cfg(cfg),
            "holdings": await call_monitor_service.holdings_overview(),
            "recent_activity": await drop_monitor_service.recent_activity(limit=limit, monitor="call"),
        }

    if name == "update_call_monitor_config":
        from app.services.call_monitor_service import call_monitor_service
        return _call_cfg(await call_monitor_service.update_config(input))

    return None


def _call_cfg(cfg) -> dict:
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
        **{f: getattr(cfg, f) for f in EXIT_FIELDS},
    }
