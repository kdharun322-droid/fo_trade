"""The live Zerodha account: what is in it, and how an order reaches it.

Everything here talks to the real broker. There is no simulation seam: if a
call in this module succeeds, money moved or was about to.

The client is rebuilt on every call rather than held in a module global. A Kite
access token lasts one trading day, so a cached client is a client that works
until it silently does not, and the failure lands in the middle of a trading
session. Rebuilding costs nothing and always reads whatever token is current.
"""

import logging
from datetime import datetime

from data_fetcher import _kite_client

# Kite rejects a tag longer than 20 characters. This one marks every order this
# app sent, so the order book can be read back and told apart from whatever was
# placed by hand in Kite itself.
ORDER_TAG = "fo-desk"

SIDES = {"BUY", "SELL"}
PRODUCTS = {"MIS", "NRML", "CNC"}
ORDER_TYPES = {"MARKET", "LIMIT", "SL", "SL-M"}

OPEN_STATUSES = {"OPEN", "TRIGGER PENDING", "VALIDATION PENDING", "PUT ORDER REQ RECEIVED",
                 "OPEN PENDING", "MODIFY PENDING", "AMO REQ RECEIVED"}
DONE_STATUSES = {"COMPLETE"}
DEAD_STATUSES = {"REJECTED", "CANCELLED"}


class BrokerError(RuntimeError):
    """Something the user needs to read, not a stack trace."""


def session():
    """The live client, or an error naming the fix."""
    client = _kite_client()
    if client is None:
        raise BrokerError(
            "No live Kite session. Run  ./fo auth refresh  in backend/ to get today's token.")
    return client


def _number(value):
    try:
        return round(float(value or 0), 2)
    except (TypeError, ValueError):
        return 0.0


# --------------------------------------------------------------------------
# Reading the account
# --------------------------------------------------------------------------

def funds():
    """Cash, what is tied up, and the day's mark to market."""
    raw = session().margins()
    out = {}
    for name, block in (raw or {}).items():
        available = block.get("available") or {}
        utilised = block.get("utilised") or {}
        out[name] = {
            "net": _number(block.get("net")),
            "cash": _number(available.get("cash")),
            "opening_balance": _number(available.get("opening_balance")),
            "live_balance": _number(available.get("live_balance")),
            "collateral": _number(available.get("collateral")),
            "used": _number(utilised.get("debits")),
            "span": _number(utilised.get("span")),
            "exposure": _number(utilised.get("exposure")),
            "option_premium": _number(utilised.get("option_premium")),
            "m2m_realised": _number(utilised.get("m2m_realised")),
            "m2m_unrealised": _number(utilised.get("m2m_unrealised")),
        }
    return out


def holdings():
    """Delivery stock. Empty for an account that only trades F&O."""
    rows = session().holdings() or []
    out = []
    for row in rows:
        quantity = int(row.get("quantity") or 0)
        average = _number(row.get("average_price"))
        last = _number(row.get("last_price"))
        out.append({
            "tradingsymbol": row.get("tradingsymbol"),
            "exchange": row.get("exchange"),
            "quantity": quantity,
            "average_price": average,
            "last_price": last,
            "invested": round(average * quantity, 2),
            "value": round(last * quantity, 2),
            "pnl": _number(row.get("pnl")),
            "day_change_percent": _number(row.get("day_change_percentage")),
        })
    return sorted(out, key=lambda item: -abs(item["value"]))


def _position(row):
    """One leg, with a realised number that is actually realised.

    Kite reports `realised` as zero on a flat F&O leg even when the round trip
    clearly made or lost money, and puts the whole result in `unrealised`. For
    a position that is flat there is nothing left to mark, so the honest figure
    is what was sold minus what was bought.
    """
    quantity = int(row.get("quantity") or 0)
    bought = _number(row.get("buy_value"))
    sold = _number(row.get("sell_value"))
    realised = _number(row.get("realised")) or (round(sold - bought, 2) if not quantity else 0.0)
    # What this leg did today, as against what it has done since it was opened.
    # Kite's m2m is already the day figure: it baselines a carried position at
    # the previous close and handles a leg both carried and added to today,
    # which a formula here could not. close_price is 0 on a leg opened today,
    # where m2m and pnl agree. Only a missing m2m falls back to lifetime pnl --
    # a zero m2m is a real answer, meaning nothing has moved since the close.
    m2m = row.get("m2m")
    day_pnl = _number(m2m) if m2m is not None else _number(row.get("pnl"))
    return {
        "tradingsymbol": row.get("tradingsymbol"),
        "exchange": row.get("exchange"),
        "product": row.get("product"),
        "quantity": quantity,
        "side": "LONG" if quantity > 0 else "SHORT" if quantity < 0 else "FLAT",
        "average_price": _number(row.get("average_price")),
        "last_price": _number(row.get("last_price")),
        "value": _number(row.get("value")),
        "pnl": _number(row.get("pnl")),
        "m2m": _number(row.get("m2m")),
        "close_price": _number(row.get("close_price")),
        "carried": bool(_number(row.get("close_price"))),
        "day_pnl": day_pnl,
        "realised": realised,
        "unrealised": round(_number(row.get("pnl")) - realised, 2),
        "buy_quantity": int(row.get("buy_quantity") or 0),
        "sell_quantity": int(row.get("sell_quantity") or 0),
        "buy_value": bought,
        "sell_value": sold,
    }


def positions():
    """Today's book, split into what is still on and what has been closed out.

    Kite keeps a closed position in the list with a quantity of zero, because
    its realised P&L still counts towards the day. Both are worth seeing, but
    not in the same table: only the open ones can still move.
    """
    raw = session().positions() or {}
    day = [_position(row) for row in raw.get("day") or []]
    net = [_position(row) for row in raw.get("net") or []]
    open_legs = [row for row in net if row["quantity"]]
    closed = [row for row in net if not row["quantity"]]
    _attach_lot_sizes(open_legs)
    return {
        "open": sorted(open_legs, key=lambda item: -abs(item["pnl"])),
        "closed": sorted(closed, key=lambda item: -abs(item["pnl"])),
        "day": day,
        "totals": {
            # Lifetime, which is what a position's P&L means on the screen.
            "open_pnl": round(sum(row["pnl"] for row in open_legs), 2),
            "closed_pnl": round(sum(row["pnl"] for row in closed), 2),
            "pnl": round(sum(row["pnl"] for row in net), 2),
            # Today only, which is what a daily loss cap means.
            "open_day_pnl": round(sum(row["day_pnl"] for row in open_legs), 2),
            "closed_day_pnl": round(sum(row["day_pnl"] for row in closed), 2),
            "day_pnl": round(sum(row["day_pnl"] for row in net), 2),
            "open_legs": len(open_legs),
            "carried_legs": sum(1 for row in open_legs if row["carried"]),
        },
    }


def _attach_lot_sizes(rows):
    """Tell each open leg its lot, so a partial exit can be offered in lots.

    One lookup per exchange rather than per leg, and a failure leaves the lot
    unknown instead of failing the whole read: this is a convenience for the
    quantity box, not something the account depends on.
    """
    maps = {}
    for row in rows:
        exchange = row.get("exchange") or "NFO"
        if exchange not in maps:
            try:
                maps[exchange] = _lot_sizes(exchange)
            except Exception as error:
                logging.warning("No lot sizes for %s: %s", exchange, error)
                maps[exchange] = {}
        row["lot_size"] = maps[exchange].get(row["tradingsymbol"])


def _order(row):
    stamp = row.get("order_timestamp")
    status = (row.get("status") or "").upper()
    return {
        "order_id": row.get("order_id"),
        "at": stamp.strftime("%H:%M:%S") if isinstance(stamp, datetime) else str(stamp or ""),
        "tradingsymbol": row.get("tradingsymbol"),
        "exchange": row.get("exchange"),
        "transaction_type": row.get("transaction_type"),
        "order_type": row.get("order_type"),
        "product": row.get("product"),
        "quantity": int(row.get("quantity") or 0),
        "filled_quantity": int(row.get("filled_quantity") or 0),
        "pending_quantity": int(row.get("pending_quantity") or 0),
        "price": _number(row.get("price")),
        "average_price": _number(row.get("average_price")),
        "status": status,
        "message": row.get("status_message") or "",
        "tag": row.get("tag") or "",
        "ours": (row.get("tag") or "") == ORDER_TAG,
        "live": status in OPEN_STATUSES,
        "done": status in DONE_STATUSES,
        "dead": status in DEAD_STATUSES,
    }


def order_book():
    """Every order placed today, newest first, whoever placed it."""
    rows = [_order(row) for row in session().orders() or []]
    return list(reversed(rows))


def order_status(order_id):
    """Where one order ended up. The last entry in its history is the truth."""
    history = session().order_history(order_id) or []
    if not history:
        raise BrokerError(f"Kite has no order {order_id}.")
    return _order(history[-1])


def account():
    """One read of everything the portfolio screen needs."""
    book = positions()
    return {
        "funds": funds(),
        "holdings": holdings(),
        "positions": book,
        "orders": order_book(),
        "as_of": datetime.now().strftime("%H:%M:%S"),
    }


# --------------------------------------------------------------------------
# Sending an order
# --------------------------------------------------------------------------

def _validated(side, product, order_type, quantity, price, trigger_price):
    side = (side or "").upper()
    product = (product or "").upper()
    order_type = (order_type or "").upper()
    if side not in SIDES:
        raise BrokerError(f"Side must be BUY or SELL, not {side!r}.")
    if product not in PRODUCTS:
        raise BrokerError(f"Product must be one of {', '.join(sorted(PRODUCTS))}.")
    if order_type not in ORDER_TYPES:
        raise BrokerError(f"Order type must be one of {', '.join(sorted(ORDER_TYPES))}.")
    try:
        quantity = int(quantity)
    except (TypeError, ValueError):
        raise BrokerError("Quantity must be a whole number.")
    if quantity <= 0:
        raise BrokerError("Quantity must be more than zero.")
    if order_type in {"LIMIT", "SL"} and not (price and float(price) > 0):
        raise BrokerError(f"A {order_type} order needs a price.")
    if order_type in {"SL", "SL-M"} and not (trigger_price and float(trigger_price) > 0):
        raise BrokerError(f"A {order_type} order needs a trigger price.")
    return side, product, order_type, quantity


def net_quantity(tradingsymbol):
    """How much of this contract the account already holds, signed."""
    for row in positions()["open"]:
        if row["tradingsymbol"] == tradingsymbol:
            return row["quantity"]
    return 0


def reduces_position(tradingsymbol, side, quantity):
    """True when this order closes exposure the account already carries.

    Worth knowing before a risk check runs, because a rule that stops you
    opening new trades must never stop you getting out of an old one.
    """
    held = net_quantity(tradingsymbol)
    if side == "SELL":
        return held > 0
    return held < 0


def margin_for(tradingsymbol, exchange, side, quantity, product, order_type, price=0,
               trigger_price=0):
    """What the exchange will block for this order, asked of Kite rather than guessed."""
    try:
        answer = session().order_margins([{
            "exchange": exchange,
            "tradingsymbol": tradingsymbol,
            "transaction_type": side,
            "variety": "regular",
            "product": product,
            "order_type": order_type,
            "quantity": int(quantity),
            "price": float(price or 0),
            "trigger_price": float(trigger_price or 0),
        }]) or []
    except Exception as error:                      # A preflight check must never block a trade.
        logging.warning("Margin preflight failed for %s: %s", tradingsymbol, error)
        return None
    if not answer:
        return None
    row = answer[0]
    return {
        "total": _number(row.get("total")),
        "span": _number(row.get("span")),
        "exposure": _number(row.get("exposure")),
        "option_premium": _number(row.get("option_premium")),
        "additional": _number(row.get("additional")),
        "cash": _number(row.get("cash")),
    }


def place(tradingsymbol, exchange, side, quantity, product="MIS", order_type="MARKET",
          price=None, trigger_price=None, variety="regular"):
    """Send one order and report what the exchange did with it.

    The order id alone is not an answer. Kite returns one for an order it has
    accepted for routing, and a rejection arrives moments later in the order
    book with the reason attached. So the status is read back before this
    returns, and a rejection is reported as a rejection rather than as a
    successfully placed order that quietly never filled.
    """
    if not tradingsymbol:
        raise BrokerError("No contract to trade.")
    side, product, order_type, quantity = _validated(
        side, product, order_type, quantity, price, trigger_price)
    client = session()

    order_id = client.place_order(
        variety=variety,
        exchange=exchange,
        tradingsymbol=tradingsymbol,
        transaction_type=side,
        quantity=quantity,
        product=product,
        order_type=order_type,
        price=float(price) if order_type in {"LIMIT", "SL"} else None,
        trigger_price=float(trigger_price) if order_type in {"SL", "SL-M"} else None,
        tag=ORDER_TAG,
    )

    try:
        final = order_status(order_id)
    except Exception as error:                 # The order is live either way; say so honestly.
        logging.warning("Could not read back order %s: %s", order_id, error)
        return {"order_id": order_id, "tradingsymbol": tradingsymbol, "status": "UNKNOWN",
                "message": "The order was accepted but its status could not be read back. "
                           "Check the order book in Kite.",
                "quantity": quantity, "transaction_type": side, "live": True,
                "done": False, "dead": False}
    return final


# --------------------------------------------------------------------------
# Acting on a position that already exists
# --------------------------------------------------------------------------

def _lot_sizes(exchange):
    """tradingsymbol -> lot size for one exchange, off the cached instrument master."""
    from data_fetcher import get_market_instruments
    return {row["tradingsymbol"]: int(row.get("lot_size") or 1)
            for row in get_market_instruments(exchange)}


def lot_size(tradingsymbol, exchange):
    """The exchange's lot for this contract, or None when it cannot be looked up.

    Only ever used to help someone pick a sensible quantity, so a failure here
    must not stop them trading: the exchange is the one that enforces this.
    """
    try:
        return _lot_sizes(exchange).get(tradingsymbol)
    except Exception as error:
        logging.warning("No lot size for %s on %s: %s", tradingsymbol, exchange, error)
        return None


def square_off(tradingsymbol, quantity=None, order_type="MARKET", price=None):
    """Close some or all of a position the account already holds.

    The side is never passed in. It is read from the position itself, because
    the one mistake worth engineering out here is sending a closing order in
    the direction that doubles the position instead. For the same reason the
    quantity is capped at what is actually held: squaring off cannot, by
    construction, open a position on the other side.
    """
    held = net_quantity(tradingsymbol)
    if not held:
        raise BrokerError(f"No open position in {tradingsymbol} to close.")

    side = "SELL" if held > 0 else "BUY"
    outstanding = abs(held)
    quantity = outstanding if quantity in (None, "", 0) else int(quantity)
    if quantity <= 0:
        raise BrokerError("Quantity must be more than zero.")
    if quantity > outstanding:
        raise BrokerError(
            f"Only {outstanding} of {tradingsymbol} is held, so {quantity} cannot be closed.")

    row = next((item for item in positions()["open"]
                if item["tradingsymbol"] == tradingsymbol), None)
    order = place(
        tradingsymbol=tradingsymbol,
        exchange=(row or {}).get("exchange") or "NFO",
        side=side,
        quantity=quantity,
        product=(row or {}).get("product") or "MIS",
        order_type=order_type,
        price=price,
    )
    order["closing"] = True
    order["was_holding"] = held
    order["partial"] = quantity < outstanding
    return order


def square_off_all(order_type="MARKET"):
    """Get out of every open position at once.

    Each leg is attempted on its own and a failure on one is recorded rather
    than raised, because the alternative is a half-closed book and no account
    of which half. Positions are read once up front: reading them again after
    each fill would race the exchange's own update.
    """
    open_legs = positions()["open"]
    if not open_legs:
        return {"closed": [], "failed": [], "attempted": 0,
                "summary": "There was nothing open to close."}

    closed, failed = [], []
    for leg in open_legs:
        try:
            order = square_off(leg["tradingsymbol"], order_type=order_type)
            closed.append({**order, "pnl": leg["pnl"]})
        except Exception as error:
            failed.append({"tradingsymbol": leg["tradingsymbol"], "error": str(error)})

    rejected = [order for order in closed if order.get("dead")]
    summary = f"Sent {len(closed)} closing order(s) across {len(open_legs)} position(s)."
    if rejected:
        summary += f" {len(rejected)} was rejected by the exchange."
    if failed:
        summary += f" {len(failed)} could not be sent at all."
    return {"closed": closed, "failed": failed, "attempted": len(open_legs), "summary": summary}
