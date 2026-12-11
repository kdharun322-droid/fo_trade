"""Minute-level options scalping signals for NSE/BSE F&O underlyings."""

from datetime import datetime, time

from data_fetcher import fetch_history
from options_chain import (
    atm_strike, black_scholes, build_chain, contract_spec,
    days_to_expiry, live_premium, strike_step_for, tradingsymbol_for,
)

MARKET_CLOSE = time(15, 30)
MARKET_OPEN = time(9, 15)
SESSION_MINUTES = 375

TIMEFRAMES = {"1m": 1, "3m": 3, "5m": 5, "15m": 15}


def _ema(values, period):
    if not values:
        return []
    multiplier = 2 / (period + 1)
    series = [values[0]]
    for value in values[1:]:
        series.append((value - series[-1]) * multiplier + series[-1])
    return series


def _rsi(values, period):
    if len(values) <= period:
        return 50.0
    gains, losses = [], []
    for previous, current in zip(values, values[1:]):
        change = current - previous
        gains.append(max(change, 0))
        losses.append(max(-change, 0))
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for gain, loss in zip(gains[period:], losses[period:]):
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
    if avg_loss == 0:
        return 100.0
    return 100 - (100 / (1 + avg_gain / avg_loss))


def _atr(highs, lows, closes, period=14):
    if len(closes) < 2:
        return 0.0
    ranges = []
    for i in range(1, len(closes)):
        ranges.append(max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        ))
    window = ranges[-period:] or ranges
    return sum(window) / len(window)


def _vwap(highs, lows, closes, volumes):
    """Volume-weighted average price, or None when there is no volume to weight by.

    None, emphatically, and not the latest close. Returning the close made VWAP
    equal to spot on every index — the exchange publishes no index volume — so
    the comparison `spot > vwap` was false on every single bar and the signal
    carried a permanent point against it.
    """
    total_volume = sum(volumes)
    if not total_volume:
        return None
    typical = [(h + l + c) / 3 for h, l, c in zip(highs, lows, closes)]
    return sum(t * v for t, v in zip(typical, volumes)) / total_volume


def _session_anchor(highs, lows, closes, volumes):
    """The session's average price, and an honest name for whichever one it is.

    An index has no volume, so there the average is a plain one and is called a
    session average rather than a VWAP. A stock has real volume and gets the
    real thing. Either way it is a level price can actually be above or below,
    which is the whole point of the term that uses it.
    """
    weighted = _vwap(highs, lows, closes, volumes)
    if weighted is not None:
        return weighted, "VWAP"
    typical = [(h + l + c) / 3 for h, l, c in zip(highs, lows, closes)]
    return (sum(typical) / len(typical) if typical else 0.0), "session average"


def _todays_rows(frame):
    """Just the latest session. An anchor that spans days anchors to nothing."""
    if frame.empty:
        return frame
    last_day = frame.index[-1].date()
    return frame[[stamp.date() == last_day for stamp in frame.index]]


def _resample(frame, minutes):
    if minutes <= 1:
        return frame
    rule = f"{minutes}min"
    resampled = frame.resample(rule).agg({
        "Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum",
    }).dropna(subset=["Close"])
    return resampled


PRE_OPEN = time(9, 0)


def market_phase(now=None):
    """Which part of the day it is, in the exchange's terms.

    The desk reads minute bars, and NSE publishes none before 09:15. Between
    09:00 and 09:15 quotes move in the pre-open auction while the chart, the
    signal and the scan all still show yesterday, which looks exactly like a
    desk that has stopped working. Naming the phase is the difference between
    "nothing is updating" and "nothing has traded yet".
    """
    moment = (now or datetime.now()).time()
    if moment < PRE_OPEN:
        return "before"
    if moment < MARKET_OPEN:
        return "pre-open"
    if moment < MARKET_CLOSE:
        return "open"
    return "closed"


PHASE_NOTES = {
    "before": "The market has not opened. Prices and bars are from the last session.",
    "pre-open": "Pre-open auction. Quotes move, but no minute bars print until 09:15, "
                "so the chart and the signals still show the last session.",
    "open": "",
    "closed": "The market has closed. Everything shown is from today's session.",
}


def minutes_to_close(now=None):
    now = (now or datetime.now()).time()
    if now >= MARKET_CLOSE:
        return 0
    if now < MARKET_OPEN:
        return SESSION_MINUTES
    return (MARKET_CLOSE.hour * 60 + MARKET_CLOSE.minute) - (now.hour * 60 + now.minute)


def _read_momentum(frame):
    """Score minute-level momentum on the underlying from -6 (bearish) to +6 (bullish)."""
    closes = [float(v) for v in frame["Close"].tolist()]
    highs = [float(v) for v in frame["High"].tolist()]
    lows = [float(v) for v in frame["Low"].tolist()]
    volumes = [float(v) for v in frame["Volume"].fillna(0).tolist()]

    ema_fast = _ema(closes, 9)
    ema_slow = _ema(closes, 21)
    rsi = _rsi(closes, 9)
    atr = _atr(highs, lows, closes)
    spot = closes[-1]

    # Anchored to today only. The history fetch can span more than one session,
    # and an average taken across days is not a level this session respects.
    session = _todays_rows(frame)
    anchor, anchor_label = _session_anchor(
        [float(v) for v in session["High"].tolist()],
        [float(v) for v in session["Low"].tolist()],
        [float(v) for v in session["Close"].tolist()],
        [float(v) for v in session["Volume"].fillna(0).tolist()])

    lookback = min(5, len(closes) - 1)
    roc = ((spot / closes[-1 - lookback]) - 1) * 100 if lookback else 0.0
    has_volume = sum(volumes) > 0
    recent_volume = volumes[-1] if volumes else 0
    avg_volume = sum(volumes[-20:]) / max(len(volumes[-20:]), 1) if volumes else 0
    volume_ratio = (recent_volume / avg_volume) if (has_volume and avg_volume) else None

    trend_up = ema_fast[-1] > ema_slow[-1]
    trend_strengthening = len(ema_fast) > 2 and (ema_fast[-1] - ema_slow[-1]) > (ema_fast[-2] - ema_slow[-2])
    ema_gap = abs(ema_fast[-1] - ema_slow[-1])

    # Chop guard. Buying premium while the EMAs keep crossing is how a scalping
    # account bleeds out, so a tape that flips sides or has no separation scores flat.
    sides = [f > s for f, s in zip(ema_fast[-11:], ema_slow[-11:])]
    flips = sum(1 for a, b in zip(sides, sides[1:]) if a != b)
    if flips >= 3 or (atr > 0 and ema_gap < 0.15 * atr):
        return {
            "spot": round(spot, 2), "score": 0, "choppy": True,
            "reasons": [f"EMAs crossed {flips}x in the last 10 candles with no separation — chop, not trend"],
            "ema9": round(ema_fast[-1], 2), "ema21": round(ema_slow[-1], 2),
            "rsi": round(rsi, 1), "vwap": round(anchor, 2), "atr": round(atr, 2),
            "anchor": round(anchor, 2), "anchor_label": anchor_label,
            "roc": round(roc, 3),
            "volume_ratio": round(volume_ratio, 2) if volume_ratio is not None else None,
            "has_volume": has_volume, "ema_flips": flips,
        }

    score = 0
    reasons = []
    if trend_up:
        score += 2
        reasons.append("9 EMA above 21 EMA")
    else:
        score -= 2
        reasons.append("9 EMA below 21 EMA")

    if trend_strengthening and trend_up:
        score += 1
        reasons.append("EMA gap widening upward")
    elif not trend_strengthening and not trend_up:
        score -= 1
        reasons.append("EMA gap widening downward")

    # Exactly equal scores nothing. It used to fall through to the bearish arm,
    # which on an index was every bar of every session.
    if spot > anchor:
        score += 1
        reasons.append(f"Price above {anchor_label}")
    elif spot < anchor:
        score -= 1
        reasons.append(f"Price below {anchor_label}")

    if 55 <= rsi <= 72:
        score += 1
        reasons.append(f"RSI {rsi:.0f} in bullish momentum band")
    elif 28 <= rsi <= 45:
        score -= 1
        reasons.append(f"RSI {rsi:.0f} in bearish momentum band")
    elif rsi > 78:
        score -= 1
        reasons.append(f"RSI {rsi:.0f} overbought, reversal risk")
    elif rsi < 22:
        score += 1
        reasons.append(f"RSI {rsi:.0f} oversold, bounce risk")

    if roc > 0.05:
        score += 1
        reasons.append(f"Up {roc:.2f}% over last {lookback} candles")
    elif roc < -0.05:
        score -= 1
        reasons.append(f"Down {roc:.2f}% over last {lookback} candles")

    # Skipped outright without volume, rather than scored on a ratio of one.
    if volume_ratio is not None and volume_ratio > 1.3:
        score += 1 if trend_up else -1
        reasons.append(f"Volume {volume_ratio:.1f}x the recent average")

    return {
        "spot": round(spot, 2),
        "score": score,
        "choppy": False,
        "ema_flips": flips,
        "reasons": reasons,
        "ema9": round(ema_fast[-1], 2),
        "ema21": round(ema_slow[-1], 2),
        "rsi": round(rsi, 1),
        "vwap": round(anchor, 2),
        "anchor": round(anchor, 2),
        "anchor_label": anchor_label,
        "atr": round(atr, 2),
        "roc": round(roc, 3),
        "volume_ratio": round(volume_ratio, 2) if volume_ratio is not None else None,
        "has_volume": has_volume,
    }


def scalp_signal(underlying, timeframe="1m", expiry=None, stop_pct=25, target_pct=50, iv=0.18):
    """Translate minute momentum on the underlying into a single option leg to scalp."""
    underlying = (underlying or "").strip().upper()
    if timeframe not in TIMEFRAMES:
        raise ValueError(f"Unsupported timeframe: {timeframe}")

    history = fetch_history(underlying, period="1d", interval="1m")
    frame = _resample(history, TIMEFRAMES[timeframe])
    if len(frame) < 25:
        raise ValueError(f"Not enough {timeframe} candles for {underlying} yet.")

    momentum = _read_momentum(frame)
    spot = momentum["spot"]
    score = momentum["score"]

    spec = contract_spec(underlying)
    step = strike_step_for(underlying, spot, spec.get("strike_step"))
    expiry = expiry or (spec["expiries"][0] if spec["expiries"] else None)
    dte = days_to_expiry(expiry)
    years = max(dte, 0.25) / 365
    lot_size = spec["lot_size"]
    centre = atm_strike(spot, step)

    if score >= 3:
        side, action = "CE", "BUY"
    elif score <= -3:
        side, action = "PE", "BUY"
    else:
        return {
            "underlying": underlying, "timeframe": timeframe, "action": "WAIT",
            "spot": spot, "score": score, "confidence": round(abs(score) / 6, 2),
            "reasons": momentum["reasons"], "indicators": momentum,
            "expiry": expiry, "days_to_expiry": dte, "lot_size": lot_size,
            "atm_strike": centre, "minutes_to_close": minutes_to_close(),
            "note": "Tape is chopping — stay out, premium decays on both legs."
                    if momentum.get("choppy")
                    else "Momentum is mixed. Wait for the EMAs to separate before paying premium.",
        }

    # High conviction moves one strike out of the money for cheaper premium and more gamma.
    conviction = abs(score)
    offset = step if conviction >= 5 else 0
    strike = centre + offset if side == "CE" else centre - offset
    greeks = black_scholes(spot, strike, years, 0.065, iv, side)

    # Rank setups on the model, but price them on the market. Everything below
    # this line is money: the outlay, the stop, the target and the risk all
    # scale off `entry`, so a modelled premium puts a wrong number on each one.
    tradingsymbol = tradingsymbol_for(underlying, expiry, strike, side)
    quoted = live_premium(
        tradingsymbol, "BFO" if underlying.upper() in {"SENSEX", "BANKEX"} else "NFO")
    entry = quoted or greeks["premium"]
    priced_from = "market" if quoted else "model"
    stop = round(entry * (1 - stop_pct / 100), 2)
    target = round(entry * (1 + target_pct / 100), 2)
    delta = abs(greeks["delta"]) or 0.01

    spot_move_for_target = round((target - entry) / delta, 2)
    spot_move_for_stop = round((entry - stop) / delta, 2)
    direction = 1 if side == "CE" else -1
    atr = momentum["atr"] or 0.01
    expected_minutes = max(1, round(spot_move_for_target / atr))
    theta_per_minute = round(greeks["theta"] / SESSION_MINUTES, 4)
    left = minutes_to_close()

    warnings = []
    if dte == 0:
        warnings.append("Expiry day: premium decays fastest, do not hold a losing leg.")
    if left and left < 20:
        warnings.append(f"Only {left} minutes to close, exit before the last 5 minutes.")
    if expected_minutes > max(left, 1):
        warnings.append("Target needs more time than the session has left at the current pace.")
    if momentum["volume_ratio"] is not None and momentum["volume_ratio"] < 0.8:
        warnings.append("Volume is below average, fills may slip on this leg.")

    return {
        "underlying": underlying,
        "timeframe": timeframe,
        "action": action,
        "option_type": side,
        "strike": strike,
        "moneyness": "ATM" if offset == 0 else "OTM",
        "expiry": expiry,
        "tradingsymbol": tradingsymbol,
        "priced_from": priced_from,
        "model_premium": greeks["premium"],
        "days_to_expiry": dte,
        "spot": spot,
        "score": score,
        "confidence": round(min(conviction / 6, 1.0), 2),
        "lot_size": lot_size,
        "entry_premium": entry,
        "stop_premium": stop,
        "target_premium": target,
        "capital_required": round(entry * lot_size, 2),
        "max_loss": round((entry - stop) * lot_size, 2),
        "max_gain": round((target - entry) * lot_size, 2),
        "risk_reward": round((target - entry) / (entry - stop), 2) if entry > stop else 0,
        "spot_target_level": round(spot + direction * spot_move_for_target, 2),
        "spot_stop_level": round(spot - direction * spot_move_for_stop, 2),
        "spot_move_for_target": spot_move_for_target,
        "spot_move_for_stop": spot_move_for_stop,
        "expected_hold_minutes": expected_minutes,
        "minutes_to_close": left,
        "theta_per_minute": theta_per_minute,
        "greeks": greeks,
        "indicators": momentum,
        "reasons": momentum["reasons"],
        "warnings": warnings,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }


def scan(underlyings, timeframe="1m", iv=0.18):
    """Rank several underlyings so a scalper can see where the move actually is."""
    results = []
    for symbol in underlyings:
        try:
            signal = scalp_signal(symbol, timeframe=timeframe, iv=iv)
            results.append({
                "underlying": symbol,
                "action": signal["action"],
                "option_type": signal.get("option_type"),
                "strike": signal.get("strike"),
                "spot": signal["spot"],
                "score": signal["score"],
                "confidence": signal["confidence"],
                "entry_premium": signal.get("entry_premium"),
                "rsi": signal["indicators"]["rsi"],
                "volume_ratio": signal["indicators"]["volume_ratio"],
            })
        except Exception as error:
            results.append({"underlying": symbol, "action": "ERROR", "error": str(error)})

    tradable = [r for r in results if r["action"] == "BUY"]
    waiting = [r for r in results if r["action"] == "WAIT"]
    failed = [r for r in results if r["action"] == "ERROR"]
    tradable.sort(key=lambda r: abs(r["score"]), reverse=True)
    return {"timeframe": timeframe, "signals": tradable + waiting + failed, "generated_at": datetime.now().isoformat(timespec="seconds")}
