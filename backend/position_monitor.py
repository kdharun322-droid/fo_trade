"""Track open option legs and say when to get out.

A scalp rarely ends at the stop or the target. It ends because the move that
justified the trade died, because theta started outrunning the move, or because
the session is closing. This module watches for all of those, not just the levels.
"""

import itertools
import json
import logging
import os
import threading
from datetime import date, datetime
from pathlib import Path

from data_fetcher import fetch_history, fetch_latest_quote
from options_chain import black_scholes, days_to_expiry, implied_vol
from options_scalper import SESSION_MINUTES, _read_momentum, _resample, minutes_to_close

RATE = 0.065
SQUARE_OFF_BUFFER = 5          # MIS positions are squared off by the broker near the close.
DEAD_TRADE_MULTIPLE = 2.5      # Past this much of the expected hold with nothing to show, recycle.
TRAIL_FRACTION = 0.7           # Most of the move is banked; protect it.
MIN_TRADING_MINUTES = 10       # Black-Scholes theta diverges as time to expiry hits zero.
HISTORY_LIMIT = 500

STORE = Path(os.getenv('POSITIONS_FILE') or Path(__file__).with_name('positions.json'))

_ids = itertools.count(1)
_open = {}
_closed = []
_lock = threading.Lock()


def _save():
    """Write through to disk atomically so a crash mid-write cannot truncate the book."""
    payload = {'open': list(_open.values()), 'closed': _closed[-HISTORY_LIMIT:]}
    temporary = STORE.with_suffix('.tmp')
    try:
        temporary.write_text(json.dumps(payload, indent=2))
        temporary.replace(STORE)
    except OSError as error:
        logging.warning('Could not persist positions to %s: %s', STORE, error)


def _load():
    """Restore the book, leaving it empty if the file is missing or unreadable."""
    global _closed, _ids
    if not STORE.exists():
        return
    try:
        payload = json.loads(STORE.read_text())
    except (OSError, ValueError) as error:
        logging.warning('Ignoring unreadable position file %s: %s', STORE, error)
        return

    _open.clear()
    for position in payload.get('open', []):
        _open[position['id']] = position
    _closed = payload.get('closed', [])

    used = [int(key[3:]) for key in _open if key[3:].isdigit()]
    used += [int(row['id'][3:]) for row in _closed if row.get('id', '')[3:].isdigit()]
    _ids = itertools.count(max(used, default=0) + 1)


def _stale_reason(position):
    """Why a restored leg cannot still be open, if it cannot.

    An intraday leg does not survive the session: the broker squares it off. A
    restored position from an earlier day is therefore a bookkeeping leftover,
    and pricing it as live would be worse than saying nothing.
    """
    today = date.today()
    try:
        opened = datetime.fromisoformat(position['opened_at']).date()
    except (KeyError, ValueError):
        opened = today

    if days_to_expiry(position.get('expiry')) == 0 and str(position.get('expiry')) < today.isoformat():
        return f"This contract expired on {position['expiry']}."
    if opened < today:
        return f"Opened on {opened.isoformat()}, before today's session."
    return None


_load()


def _years_to_expiry(expiry):
    """Time to expiry in years, counting only the part of today still tradable.

    Floored at a few minutes: an at-the-money option priced with no time left has
    unbounded theta, which would report absurd decay on an expiry-day scalp.
    """
    days = days_to_expiry(expiry)
    remaining_today = minutes_to_close() / SESSION_MINUTES
    return max(days + remaining_today, MIN_TRADING_MINUTES / SESSION_MINUTES) / 365


def open_position(underlying, strike, option_type, expiry, entry_premium,
                  stop_premium, target_premium, lot_size, lots=1,
                  tradingsymbol=None, expected_hold_minutes=None, entry_score=None):
    """Register a leg that has been entered, anchoring the model to the actual fill."""
    spot = fetch_latest_quote(underlying)["price"]
    years = _years_to_expiry(expiry)
    iv = implied_vol(spot, float(strike), years, RATE, float(entry_premium), option_type)

    position = {
        "id": f"POS{next(_ids)}",
        "underlying": underlying.upper(),
        "strike": float(strike),
        "option_type": option_type,
        "expiry": expiry,
        "tradingsymbol": tradingsymbol,
        "entry_premium": round(float(entry_premium), 2),
        "stop_premium": round(float(stop_premium), 2),
        "target_premium": round(float(target_premium), 2),
        "lot_size": int(lot_size),
        "lots": int(lots),
        "quantity": int(lot_size) * int(lots),
        "entry_spot": spot,
        "entry_iv": iv,
        "entry_years": years,
        "entry_score": entry_score,
        "expected_hold_minutes": expected_hold_minutes,
        "opened_at": datetime.now().isoformat(timespec="seconds"),
    }
    with _lock:
        _open[position["id"]] = position
        _save()
    return position


def drop_position(position_id):
    """Remove a leg without recording a trade, for one that was never really open."""
    with _lock:
        position = _open.pop(position_id, None)
        if position is None:
            raise ValueError(f"{position_id} is not an open position.")
        _save()
    return position


def _live_premium(position, spot):
    """Re-price the leg, preferring a traded quote over the model."""
    from data_fetcher import _kite_client

    client = _kite_client()
    if client is not None and position.get("tradingsymbol"):
        exchange = "BFO" if position["underlying"] in {"SENSEX", "BANKEX"} else "NFO"
        key = f"{exchange}:{position['tradingsymbol']}"
        try:
            quote = client.quote(key).get(key)
            if quote and quote.get("last_price"):
                return round(float(quote["last_price"]), 2), "Kite live"
        except Exception:
            pass

    greeks = black_scholes(spot, position["strike"], _years_to_expiry(position["expiry"]),
                           RATE, position["entry_iv"], position["option_type"])
    return greeks["premium"], "Black-Scholes estimate"


def _verdict(position, premium, momentum, minutes_in, left):
    """Decide whether to stay in, and say why in a trader's words."""
    entry = position["entry_premium"]
    stop = position["stop_premium"]
    target = position["target_premium"]
    is_call = position["option_type"] == "CE"
    expected = position["expected_hold_minutes"] or 5

    if premium <= stop:
        return "EXIT", "critical", "Stop hit. Take the loss as planned."
    if premium >= target:
        return "EXIT", "good", "Target hit. Book it."
    if left is not None and 0 < left <= SQUARE_OFF_BUFFER:
        return "EXIT", "critical", f"{left} minutes to the close. Square off before the broker does it for you."

    # The setup that justified the trade has turned over.
    score = momentum["score"]
    turned = (is_call and score <= -3) or (not is_call and score >= 3)
    if turned and not momentum.get("choppy"):
        return "EXIT", "warning", "The move that got you in has reversed. Leave, do not wait for the stop."

    if minutes_in > expected * DEAD_TRADE_MULTIPLE and premium <= entry:
        return "EXIT", "warning", "Dead trade. Theta is the only thing moving. Recycle the capital."

    if premium >= entry + TRAIL_FRACTION * (target - entry):
        return "TRAIL", "good", "Most of the move is in. Pull the stop to your entry and let the rest run."

    if premium > entry:
        return "HOLD", "good", "Working. Leave the stop where it is."
    return "HOLD", "neutral", "Still in the noise. The stop is doing its job."


def snapshot():
    """Current state and an exit verdict for every open leg."""
    if not _open:
        return {"positions": [], "totals": None, "broker": broker_live(),
                "as_of": datetime.now().isoformat(timespec="seconds")}

    left = minutes_to_close()
    spots, momenta = {}, {}
    rows = []

    for position in list(_open.values()):
        stale = _stale_reason(position)
        if stale:
            rows.append({
                **position, "stale": True, "action": "RECONCILE", "tone": "warning",
                "note": f"{stale} Check the fill with your broker, then close or discard it here.",
            })
            continue

        underlying = position["underlying"]
        try:
            if underlying not in spots:
                spots[underlying] = fetch_latest_quote(underlying)["price"]
                frame = _resample(fetch_history(underlying, period="1d", interval="1m"), 1)
                momenta[underlying] = _read_momentum(frame)
        except Exception as error:
            rows.append({**position, "error": str(error)})
            continue

        spot = spots[underlying]
        momentum = momenta[underlying]
        premium, source = _live_premium(position, spot)

        quantity = position["quantity"]
        entry = position["entry_premium"]
        pnl = (premium - entry) * quantity
        minutes_in = max((datetime.now() - datetime.fromisoformat(position["opened_at"])).total_seconds() / 60, 0)

        years = _years_to_expiry(position["expiry"])
        greeks = black_scholes(spot, position["strike"], years, RATE,
                               position["entry_iv"], position["option_type"])

        # Decay actually suffered: revalue at the entry's time to expiry against the
        # same spot, so the difference is time alone. Integrating the instantaneous
        # theta instead would explode near expiry.
        at_entry_clock = black_scholes(spot, position["strike"], position.get("entry_years", years),
                                       RATE, position["entry_iv"], position["option_type"])
        theta_paid = max(at_entry_clock["premium"] - greeks["premium"], 0) * quantity
        delta = abs(greeks["delta"]) or 0.01
        action, tone, note = _verdict(position, premium, momentum, minutes_in, left)

        rows.append({
            **position,
            "spot": spot,
            "premium": premium,
            "premium_source": source,
            "pnl": round(pnl, 2),
            "pnl_percent": round((premium / entry - 1) * 100, 2) if entry else 0,
            "to_stop": round(premium - position["stop_premium"], 2),
            "to_target": round(position["target_premium"] - premium, 2),
            "spot_to_stop": round((premium - position["stop_premium"]) / delta, 1),
            "spot_to_target": round((position["target_premium"] - premium) / delta, 1),
            "theta_paid": round(theta_paid, 2),
            "minutes_in": round(minutes_in, 1),
            "minutes_to_close": left,
            "momentum_score": momentum["score"],
            "rsi": momentum["rsi"],
            "action": action,
            "tone": tone,
            "note": note,
        })

    live = [row for row in rows if "error" not in row and not row.get("stale")]
    totals = {
        "open": len(live),
        "stale": sum(1 for row in rows if row.get("stale")),
        "pnl": round(sum(row["pnl"] for row in live), 2),
        "capital": round(sum(row["entry_premium"] * row["quantity"] for row in live), 2),
        "at_risk": round(sum((row["entry_premium"] - row["stop_premium"]) * row["quantity"] for row in live), 2),
        "needs_action": sum(1 for row in rows if row.get("action") in {"EXIT", "RECONCILE"}),
    } if rows else None

    return {"positions": rows, "totals": totals, "broker": broker_live(),
            "as_of": datetime.now().isoformat(timespec="seconds")}


def close_position(position_id, exit_premium=None):
    """Close a leg and move it to history with its realised P&L."""
    with _lock:
        position = _open.get(position_id)
    if position is None:
        raise ValueError(f"{position_id} is not an open position.")

    if exit_premium is None:
        spot = fetch_latest_quote(position["underlying"])["price"]
        exit_premium = _live_premium(position, spot)[0]

    exit_premium = round(float(exit_premium), 2)
    record = {
        **position,
        "exit_premium": exit_premium,
        "pnl": round((exit_premium - position["entry_premium"]) * position["quantity"], 2),
        "pnl_percent": round((exit_premium / position["entry_premium"] - 1) * 100, 2),
        "closed_at": datetime.now().isoformat(timespec="seconds"),
    }
    with _lock:
        _open.pop(position_id, None)
        _closed.append(record)
        _save()
    return record


def broker_live():
    """Whether a Kite session exists, without building a client to find out."""
    return bool((os.getenv("KITE_API_KEY") or os.getenv("ZERODHA_API_KEY"))
                and (os.getenv("KITE_ACCESS_TOKEN") or os.getenv("ZERODHA_ACCESS_TOKEN")))


def _exit_order(position, product="MIS"):
    """Send a market SELL to close one long option leg, returning the order id.

    Raises when there is no broker session or the order is rejected, so the
    caller can leave the leg open in the book instead of reporting it flat.
    """
    from data_fetcher import _kite_client

    client = _kite_client()
    if client is None:
        raise RuntimeError("No broker session, so nothing can be routed.")
    if not position.get("tradingsymbol"):
        raise RuntimeError("This leg has no tradingsymbol, so it cannot be routed.")

    exchange = "BFO" if position["underlying"] in {"SENSEX", "BANKEX"} else "NFO"
    return client.place_order(
        variety="regular",
        tradingsymbol=position["tradingsymbol"],
        exchange=exchange,
        transaction_type="SELL",
        quantity=int(position["quantity"]),
        order_type="MARKET",
        product=product,
    )


def flatten_all(send_orders=False, product="MIS"):
    """Get out of every live leg at once.

    Stale legs are left where they are. The broker squared those off at some
    earlier close, so selling them again would open a fresh short rather than
    close anything — they need reconciling, not flattening.

    A leg whose exit order is rejected stays open in the book. The risk is still
    live, and a book that says flat when it is not is worse than no book at all.
    Once an order does go through the leg is always closed here, falling back to
    the entry premium if it cannot be priced, so the two can never disagree.
    """
    closed, failed, skipped = [], [], []
    spots = {}

    for position in list(_open.values()):
        stale = _stale_reason(position)
        if stale:
            skipped.append({"id": position["id"], "reason": f"{stale} Reconcile it instead."})
            continue

        order_id = None
        if send_orders:
            try:
                order_id = _exit_order(position, product)
            except Exception as error:
                failed.append({"id": position["id"], "error": str(error)})
                continue

        priced = True
        try:
            underlying = position["underlying"]
            if underlying not in spots:
                spots[underlying] = fetch_latest_quote(underlying)["price"]
            premium = _live_premium(position, spots[underlying])[0]
        except Exception:
            premium, priced = position["entry_premium"], False

        try:
            record = close_position(position["id"], premium)
        except Exception as error:
            failed.append({"id": position["id"], "error": str(error), "order_id": order_id})
            continue

        closed.append({**record, "exit_order_id": order_id, "priced": priced})

    return {
        "closed": closed,
        "failed": failed,
        "skipped": skipped,
        "orders_sent": bool(send_orders),
        "realised": round(sum(row["pnl"] for row in closed), 2),
    }


def history():
    realised = sum(row["pnl"] for row in _closed)
    wins = [row for row in _closed if row["pnl"] > 0]
    return {
        "trades": list(reversed(_closed)),
        "realised_pnl": round(realised, 2),
        "count": len(_closed),
        "win_rate": round(len(wins) / len(_closed) * 100, 1) if _closed else 0,
    }
