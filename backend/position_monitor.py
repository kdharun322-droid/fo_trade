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
DEFAULT_LOSS_CAP = float(os.getenv('DAILY_LOSS_CAP') or 5000)

STORE = Path(os.getenv('POSITIONS_FILE') or Path(__file__).with_name('positions.json'))

_ids = itertools.count(1)
_open = {}
_closed = []
_settings = {'loss_cap': DEFAULT_LOSS_CAP, 'cap_enabled': True}
_lock = threading.Lock()


class RiskCapBreached(Exception):
    """Raised instead of opening a leg that would carry the day past its loss cap."""


def _save():
    """Write through to disk atomically so a crash mid-write cannot truncate the book."""
    payload = {'open': list(_open.values()), 'closed': _closed[-HISTORY_LIMIT:], 'settings': _settings}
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
    stored = payload.get('settings') or {}
    if isinstance(stored.get('loss_cap'), (int, float)):
        _settings['loss_cap'] = float(stored['loss_cap'])
    _settings['cap_enabled'] = bool(stored.get('cap_enabled', True))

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


def _leg_risk(position):
    """What this leg loses if it goes straight to its stop."""
    return max(position["entry_premium"] - position["stop_premium"], 0) * position["quantity"]


def todays_trades():
    """Only today's closes count. The file keeps older ones for the record."""
    today = date.today().isoformat()
    return [row for row in _closed if str(row.get("closed_at", ""))[:10] == today]


_account_cache = {"at": 0.0, "value": None}
ACCOUNT_TTL_SECONDS = 3


def account_day(force=False):
    """Today at the broker: what is booked, what is open, what can still be lost.

    This is the account the cap is supposed to protect. The local book only
    knows legs opened through this app, which on a day traded from Kite itself
    is no legs at all, and a cap measured against an empty book reports a free
    day on an account that is deeply down.

    Cached for a few seconds because the monitor polls and Kite rate-limits;
    None when there is no session, so the caller can fall back to the book.
    """
    import time as _time

    now = _time.time()
    if not force and _account_cache["value"] is not None \
            and now - _account_cache["at"] < ACCOUNT_TTL_SECONDS:
        return _account_cache["value"]
    try:
        import broker
        book = broker.positions()
    except Exception:
        return None

    legs = book["open"]
    # What is still on the table, had every open leg gone to nothing. A long
    # option loses its whole entry value, which is the same shape as the local
    # book's "entry to stop" with the stop at zero. A short cannot be sized
    # this way at all, so it is counted at the premium taken and flagged.
    further = 0.0
    unbounded = 0
    for leg in legs:
        # Priced where the leg is NOW, because that is what is left to lose.
        #
        # Pricing it at the day's starting mark counts the day's loss twice:
        # once in open_pnl, which is already the move from that mark, and
        # again in the risk still said to be on the table. On a leg carried in
        # at 85.15 and now worth 63.50, the day was -26,738 and the remaining
        # risk 78,423 -- together 105,160, the whole of what it was worth this
        # morning, which is right. Baselining instead at 85.15 reported
        # 131,898, overstating the worst case by exactly the 26,738 already
        # gone, and shutting the desk that much earlier than the cap says.
        #
        # last_price is absent on an illiquid leg that has not traded; the
        # starting mark is the next best estimate of what it is worth, and
        # entry is the fallback for a leg opened today.
        mark = leg.get("last_price") or leg.get("close_price") or leg["average_price"]
        if leg["quantity"] > 0:
            further += mark * leg["quantity"]
        else:
            further += abs(mark * leg["quantity"])
            unbounded += 1

    # The day figures, not the lifetime ones. A position carried overnight
    # arrives with its whole history in pnl, and counting that as today's
    # result shuts the desk every morning for a loss that was taken weeks ago
    # -- in the wrong direction, too, since a carried leg that moved in your
    # favour overnight still reads as a large loss. The lifetime numbers stay
    # alongside, because that is what a position's P&L means on the screen.
    totals = book["totals"]
    value = {
        "realised": totals.get("closed_day_pnl", totals["closed_pnl"]),
        "open_pnl": totals.get("open_day_pnl", totals["open_pnl"]),
        "day": totals.get("day_pnl", totals["pnl"]),
        "realised_lifetime": totals["closed_pnl"],
        "open_pnl_lifetime": totals["open_pnl"],
        "lifetime": totals["pnl"],
        "open_legs": len(legs),
        "carried_legs": totals.get("carried_legs", 0),
        "committed": round(further, 2),
        "unbounded_legs": unbounded,
    }
    _account_cache.update({"at": now, "value": value})
    return value


def risk_state(pending_risk=0):
    """Where the day stands against its loss cap, and what is still allowed.

    The cap is on the day's net result, not on losses alone: a morning's profit
    genuinely does fund an afternoon's risk, which is how a daily stop is read on
    a desk. Open legs are counted at their stop, because risk already on the book
    is risk you have taken, and a cap that only notices it after the loss lands
    is not a cap.
    """
    account = account_day()
    if account:
        # The broker's day, which includes anything placed in Kite by hand.
        booked = account["realised"]
        open_pnl = account["open_pnl"]
        realised = round(booked + open_pnl, 2)
        committed = account["committed"]
        source = "broker"
    else:
        booked = round(sum(row["pnl"] for row in todays_trades()), 2)
        open_pnl = 0.0
        realised = booked
        committed = round(sum(_leg_risk(position) for position in _open.values()
                              if not _stale_reason(position)), 2)
        source = "book"
    cap = _settings["loss_cap"]
    enabled = _settings["cap_enabled"]

    worst_case = round(realised - committed, 2)
    headroom = round(cap + worst_case, 2)
    blocked = enabled and headroom - pending_risk < 0

    if not enabled:
        reason = "The daily cap is off. Nothing is being stopped."
    elif realised <= -cap:
        reason = (f"Down {_money(-realised)} today against a {_money(cap)} cap. "
                  f"The desk is shut until tomorrow.")
    elif headroom <= 0:
        reason = (f"The open legs already risk {_money(committed)}, which reaches the "
                  f"{_money(cap)} cap. Close something before adding more.")
    elif blocked:
        reason = (f"That leg risks {_money(pending_risk)} and only {_money(headroom)} "
                  f"is left under the {_money(cap)} cap.")
    else:
        reason = f"{_money(headroom)} of risk left under the {_money(cap)} cap."

    return {
        "cap": cap,
        "enabled": enabled,
        "source": source,
        "open_legs": (account or {}).get("open_legs", len(_open)),
        "unbounded_legs": (account or {}).get("unbounded_legs", 0),
        # Carried in from an earlier day. Reported so the screen can say why a
        # position showing a large loss contributes nothing to today's figure.
        "carried_legs": (account or {}).get("carried_legs", 0),
        "carried_pnl": (account or {}).get("open_pnl_lifetime", 0.0),
        "realised": realised,
        "booked": booked,
        "open_pnl": open_pnl,
        "committed": committed,
        "worst_case": worst_case,
        "headroom": max(headroom, 0),
        "used_percent": round(min(max(-worst_case / cap * 100, 0), 100), 1) if cap else 0,
        "blocked": blocked,
        "trades_today": len(todays_trades()),
        "reason": reason,
    }


def _money(value):
    return f"₹{value:,.0f}"


def set_loss_cap(amount=None, enabled=None):
    """Change the daily cap. A cap below the risk already on the book is allowed:
    it blocks new trades rather than rewriting what you are already in."""
    with _lock:
        if amount is not None:
            amount = float(amount)
            if amount <= 0:
                raise ValueError("The daily cap has to be more than zero.")
            _settings["loss_cap"] = round(amount, 2)
        if enabled is not None:
            _settings["cap_enabled"] = bool(enabled)
        _save()
    return risk_state()


def open_position(underlying, strike, option_type, expiry, entry_premium,
                  stop_premium, target_premium, lot_size, lots=1,
                  tradingsymbol=None, expected_hold_minutes=None, entry_score=None):
    """Register a leg that has been entered, anchoring the model to the actual fill."""
    pending = max(float(entry_premium) - float(stop_premium), 0) * int(lot_size) * int(lots)
    state = risk_state(pending)
    if state["blocked"]:
        raise RiskCapBreached(state["reason"])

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


def _leg_key(position):
    """The exchange key for a leg, or None if it has no tradingsymbol."""
    if not position.get("tradingsymbol"):
        return None
    exchange = "BFO" if position["underlying"] in {"SENSEX", "BANKEX"} else "NFO"
    return f"{exchange}:{position['tradingsymbol']}"


def _warm_legs(positions):
    """One quote call for every leg about to be re-priced.

    Without this the monitor asked Kite once per leg, every five seconds, on
    top of everything else the desk was asking for. Kite allows one quote
    request a second.
    """
    from data_fetcher import warm_quotes

    warm_quotes([_leg_key(position) for position in positions])


def _live_premium(position, spot):
    """Re-price the leg, preferring a traded quote over the model."""
    from data_fetcher import quote_keys

    key = _leg_key(position)
    if key:
        try:
            quote = quote_keys([key]).get(key)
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
        # Watching nothing is not the same as there being nothing. This is the
        # path that used to render "Flat" over an account carrying a position.
        empty_account = account_day()
        if empty_account:
            empty_account = {**empty_account, "untracked": empty_account["open_legs"]}
        return {"positions": [], "totals": None, "broker": broker_live(),
                "account": empty_account, "risk": risk_state(),
                "as_of": datetime.now().isoformat(timespec="seconds")}

    left = minutes_to_close()
    spots, momenta = {}, {}
    rows = []

    _warm_legs(_open.values())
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

    account = account_day()
    if account:
        # How much of the real book this desk is not watching. A monitor that
        # says "Flat" while the account carries a position is worse than one
        # that admits it is only watching part of it.
        account = {**account, "untracked": max(account["open_legs"] - len(live), 0)}
    return {"positions": rows, "totals": totals, "broker": broker_live(),
            "account": account, "risk": risk_state(),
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
    """Whether a Kite session exists, without building a client to find out.

    Placeholder values from a freshly copied .env do not count: reporting a
    broker as connected when it is not is how the kill switch ends up offering
    to send orders that cannot go anywhere.
    """
    from credentials import credential

    return bool(credential("KITE_API_KEY", "ZERODHA_API_KEY")
                and credential("KITE_ACCESS_TOKEN", "ZERODHA_ACCESS_TOKEN"))


SESSION_TTL_SECONDS = 60
_session_state = {"at": 0.0, "ok": None, "reason": ""}


def broker_session(force=False):
    """Whether the stored credentials actually open a session, not merely exist.

    broker_live above answers only whether a key and a token are present, and
    presence is not validity. A Kite token lasts one trading day, so every
    morning the desk holds credentials that exist and do not work. Reporting
    those as connected puts "Kite connected" in the header above a screen where
    nothing loads, and leaves the order ticket enabled against a dead session.

    Cached for a minute. The frontend polls health, and asking Kite who we are
    on every poll is how a rate limit arrives.
    """
    import time as _time

    if not broker_live():
        return False, "No Kite credentials stored."
    now = _time.time()
    if not force and _session_state["ok"] is not None \
            and now - _session_state["at"] < SESSION_TTL_SECONDS:
        return _session_state["ok"], _session_state["reason"]
    try:
        import broker
        broker.session().profile()
        ok, reason = True, ""
    except Exception as error:
        ok, reason = False, str(error)
    _session_state.update({"at": now, "ok": ok, "reason": reason})
    return ok, reason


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

    _warm_legs(_open.values())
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
    """Today's book. The file holds older sessions too, but a day is judged on itself."""
    today = todays_trades()
    wins = [row for row in today if row["pnl"] > 0]
    return {
        "trades": list(reversed(today)),
        "realised_pnl": round(sum(row["pnl"] for row in today), 2),
        "count": len(today),
        "win_rate": round(len(wins) / len(today) * 100, 1) if today else 0,
        "all_time_count": len(_closed),
    }
