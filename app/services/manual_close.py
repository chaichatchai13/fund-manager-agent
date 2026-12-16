"""
Manual close of a position (from the Positions table or the chat agent).

If the position already has a working exit order (e.g. a GTC profit-target
order, status CLOSING), that order is cancelled first. Otherwise a second
buy-to-close could fill too and leave the account long the option.
"""
from __future__ import annotations

import structlog

from app.database import AsyncSessionLocal
from app.models.order import Order
from app.models.position import OptionPosition

logger = structlog.get_logger(__name__)


class ManualCloseError(Exception):
    """Raised when a position can't be closed; the message is safe to show the user."""


async def close_position_now(position_id: str, limit_price: float | None = None) -> dict:
    from app.services.order_manager import order_manager
    from app.services.position_manager import position_manager

    async with AsyncSessionLocal() as db:
        position = await db.get(OptionPosition, position_id)
        existing = await db.get(Order, position.exit_order_id) if position and position.exit_order_id else None
    if not position:
        raise ManualCloseError("Position not found")
    if position.status not in ("OPEN", "CLOSING"):
        raise ManualCloseError(f"Position status is {position.status}, cannot close")

    if existing and existing.status == "FILLED":
        raise ManualCloseError("The existing buy-to-close order already filled — the position is closing")
    if existing and existing.status == "WORKING":
        cancelled = await order_manager.cancel_order(existing)
        if not cancelled:
            raise ManualCloseError(
                "Could not cancel the existing buy-to-close order, so no new order was placed "
                "(placing a second one could buy back twice). Try again or cancel it in Schwab."
            )
        logger.info("Cancelled existing exit order before manual close", position_id=position_id, order_id=existing.id)

    price = limit_price or position.current_price or position.premium_received * 0.25
    price = round(float(price), 2)
    order = await order_manager.place_buy_to_close(
        option_symbol=position.option_symbol,
        quantity=position.contracts,
        limit_price=price,
        position_id=position_id,
    )
    await position_manager.mark_closing(position_id, order.id)
    return {
        "message": f"Buy-to-close order placed at ${price}",
        "order_id": order.id,
        "replaced_order_id": existing.id if existing and existing.status == "WORKING" else None,
    }
