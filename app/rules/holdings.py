"""
Helpers for reading share and option holdings out of a Schwab account payload.

Used to size covered calls: a call is only "covered" if 100 shares back it and
those shares aren't already backing another short call.
"""
from __future__ import annotations

import re
from typing import Any

# OCC-style option symbols: "IREN  260508C00048000", "IREN_260508C00048000", "TSLA_250515P310"
_OPTION_SYMBOL = re.compile(r"^([A-Z][A-Z.]*)[ _]*\d{6}([CP])")


def _positions(account: dict[str, Any]) -> list[dict[str, Any]]:
    return account.get("securitiesAccount", {}).get("positions", []) or []


def equity_shares(account: dict[str, Any]) -> dict[str, int]:
    """Long share count per equity symbol."""
    shares: dict[str, int] = {}
    for pos in _positions(account):
        inst = pos.get("instrument", {})
        if inst.get("assetType") == "EQUITY":
            sym = (inst.get("symbol") or "").upper()
            if sym:
                shares[sym] = shares.get(sym, 0) + int(pos.get("longQuantity", 0) or 0)
    return shares


def short_calls_by_underlying(account: dict[str, Any]) -> dict[str, int]:
    """Number of short call contracts currently open per underlying symbol."""
    calls: dict[str, int] = {}
    for pos in _positions(account):
        inst = pos.get("instrument", {})
        if inst.get("assetType") != "OPTION":
            continue
        short_qty = int(pos.get("shortQuantity", 0) or 0)
        if short_qty <= 0:
            continue
        symbol = (inst.get("symbol") or "").upper()
        match = _OPTION_SYMBOL.match(symbol)
        put_call = (inst.get("putCall") or (("CALL" if match.group(2) == "C" else "PUT") if match else "")).upper()
        if put_call != "CALL":
            continue
        underlying = (inst.get("underlyingSymbol") or (match.group(1) if match else "")).upper()
        if underlying:
            calls[underlying] = calls.get(underlying, 0) + short_qty
    return calls


def free_call_lots(account: dict[str, Any], symbol: str) -> tuple[int, int, int]:
    """
    Returns (total_lots, covered_lots, free_lots) for a symbol, where a lot is
    100 shares. free_lots = how many more covered calls can safely be sold.
    """
    symbol = symbol.upper()
    total = equity_shares(account).get(symbol, 0) // 100
    covered = short_calls_by_underlying(account).get(symbol, 0)
    return total, covered, max(0, total - covered)
