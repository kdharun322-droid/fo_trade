"""Does the signal predict the index at all, before any option is involved?

This is the question that should be asked before strike selection, sizing or
exit rules, because none of those can rescue a signal that does not know which
way the market is about to go. It is also much cheaper to answer: forward
returns of the index need no premium model, no spread assumption and no theta.

The test is a permutation. Take the moments the signal fired, measure what the
index did next, then ask how often the same number of randomly chosen moments
would have done as well. If random timing matches the signal's timing, the
signal is not timing anything.

The multiple-comparisons trap is handled by counting. Try twenty parameter sets
at the five percent level and one will look significant by luck alone, so the
runner reports how many configurations were tried alongside the result, and the
summary says plainly how many false positives to expect.
"""

import random
import statistics

from options_scalper import _atr, _ema, _rsi


def crossover_events(bars, fast=12, slow=26, signal=9, rsi_veto=None, warmup=None):
    """Every bar where the MACD line crosses its signal line.

    Returns the bar index and the direction, which is all the study needs. The
    option-side filters are deliberately left out: this is a test of the raw
    signal, and adding filters here would only make a weak edge look strong by
    discarding the cases that disagree.
    """
    closes = [bar["close"] for bar in bars]
    warmup = warmup if warmup is not None else slow + signal + 2
    if len(closes) < warmup:
        return []

    fast_line = _ema(closes, fast)
    slow_line = _ema(closes, slow)
    macd_line = [f - s for f, s in zip(fast_line, slow_line)]
    signal_line = _ema(macd_line, signal)

    events = []
    for index in range(warmup, len(bars)):
        now = macd_line[index] - signal_line[index]
        before = macd_line[index - 1] - signal_line[index - 1]
        direction = None
        if before <= 0 < now:
            direction = 1
        elif before >= 0 > now:
            direction = -1
        if direction is None:
            continue
        if rsi_veto is not None:
            rsi = _rsi(closes[: index + 1], 14)
            if direction == 1 and rsi > rsi_veto:
                continue
            if direction == -1 and rsi < 100 - rsi_veto:
                continue
        events.append((index, direction))
    return events


def forward_move(bars, index, horizon):
    """Index points gained in the signal's own direction, or None if the day ends first.

    Capped at the session: a move that only happens after an overnight gap is
    not something an intraday system could have collected.
    """
    start = bars[index]
    end_index = index + horizon
    if end_index >= len(bars):
        return None
    end = bars[end_index]
    if end["ts"].date() != start["ts"].date():
        return None
    return end["close"] - start["close"]


def study(bars, events, horizon, permutations=2000, seed=0):
    """Measure the signal's forward edge and ask whether chance explains it."""
    moves = []
    for index, direction in events:
        move = forward_move(bars, index, horizon)
        if move is not None:
            moves.append(move * direction)   # Signed by what the signal predicted.

    if len(moves) < 20:
        return {"events": len(moves), "verdict": "too few events to say anything"}

    observed = statistics.mean(moves)
    hits = sum(1 for move in moves if move > 0) / len(moves) * 100

    # The null: the same number of moments, chosen at random, scored the same way.
    # Directions are drawn from the signal's own mix so a market that simply rose
    # over the period cannot masquerade as predictive skill.
    rng = random.Random(seed)
    directions = [direction for _, direction in events]
    pool = [move for move in (forward_move(bars, i, horizon) for i in range(len(bars)))
            if move is not None]

    draw = min(len(moves), len(pool))
    null_means = []
    for _ in range(permutations):
        drawn = [move * rng.choice(directions) for move in rng.sample(pool, draw)]
        null_means.append(statistics.mean(drawn))

    better = sum(1 for mean in null_means if mean >= observed)
    p_value = (better + 1) / (permutations + 1)

    return {
        "events": len(moves),
        "horizon_bars": horizon,
        "mean_points": round(observed, 2),
        "median_points": round(statistics.median(moves), 2),
        "hit_rate": round(hits, 1),
        "stdev_points": round(statistics.pstdev(moves), 2),
        "null_mean": round(statistics.mean(null_means), 3),
        "null_p95": round(sorted(null_means)[int(0.95 * len(null_means))], 2),
        "p_value": round(p_value, 4),
        "significant": p_value < 0.05,
    }


def typical_atr(bars, period=14):
    """Median ATR across the series, as a yardstick for whether an edge is large."""
    values = []
    for end in range(period + 1, len(bars), max(len(bars) // 400, 1)):
        window = bars[max(0, end - 100):end]
        values.append(_atr([b["high"] for b in window], [b["low"] for b in window],
                           [b["close"] for b in window], period))
    return round(statistics.median(values), 2) if values else 0.0


def lot_size_for(symbol="NIFTY"):
    """The exchange lot, asked for rather than assumed.

    Lots are revised every few months and the revisions are not small: NIFTY
    went 75 to 65 while `lot_size=75` sat in the signature below, so every
    hurdle in the research priced a contract that no longer traded. The error
    was mild in that direction -- a fixed Rs20 brokerage spread over fewer
    units raises the per-unit cost, moving the hurdle about 0.19 points, and
    no candidate sat that close to its bar -- but it is not a number worth
    carrying by hand. contract_spec prefers the live instrument master and
    falls back to a table, so this works offline too.
    """
    try:
        from options_chain import contract_spec
        return int(contract_spec(symbol)["lot_size"])
    except Exception:
        return 65


def cost_hurdle(spot, hold_minutes, days_to_expiry=3, iv=0.18, lot_size=None, lots=1,
                spread_percent=2.0, strike_step=50, rates=None, symbol="NIFTY"):
    """How far the index must move for an at-the-money option buy to break even.

    This is the number the measured edge has to beat. It puts both sides of the
    argument in the same units: the signal's forward move is in index points, so
    the cost of acting on it is expressed in index points too.

    Three things are being paid for, and the theta term is usually the largest:
    the quoted spread on both sides, the statutory charges and brokerage, and
    the time value that drains while the trade is held.
    """
    from options_chain import black_scholes

    from .costs import round_trip
    from .pricing import SESSION_MINUTES

    quantity = (lot_size or lot_size_for(symbol)) * lots
    strike = round(float(spot) / strike_step) * strike_step

    entry_years = (days_to_expiry + 1.0) / 365
    exit_years = max(entry_years - (hold_minutes / SESSION_MINUTES) / 365, 1e-6)

    at_entry = black_scholes(spot, strike, entry_years, 0.065, iv, "CE")
    at_exit = black_scholes(spot, strike, exit_years, 0.065, iv, "CE")

    premium = at_entry["premium"]
    delta = max(abs(at_entry["delta"]), 0.01)

    theta_paid = max(premium - at_exit["premium"], 0)
    spread = premium * spread_percent / 100
    charges = round_trip(premium, premium, quantity, rates)["total"] / quantity

    hurdle = theta_paid + spread + charges
    return {
        "premium": round(premium, 2),
        "delta": round(delta, 4),
        "theta_paid": round(theta_paid, 2),
        "spread": round(spread, 2),
        "charges_per_unit": round(charges, 2),
        "premium_hurdle": round(hurdle, 2),
        "index_points_needed": round(hurdle / delta, 2),
        "hold_minutes": hold_minutes,
        "days_to_expiry": days_to_expiry,
    }


def hurdle_by_instrument(spot, hold_minutes, lot_size=None, rates=None, symbol="NIFTY"):
    """What each way of expressing a view costs, in index points.

    Any signal has to be bigger than one of these numbers to be worth acting on,
    so this is really a specification for the search: it says how much edge is
    worth looking for before the looking starts.

    Delta is the lever people miss. The charges and the decay are paid in
    premium, but the payoff arrives in index points multiplied by delta, so a
    deep in-the-money option with delta 0.8 needs a far smaller move than an
    at-the-money one with delta 0.5 paying the same rupees.
    """
    from options_chain import black_scholes

    from .costs import round_trip
    from .pricing import SESSION_MINUTES

    lot_size = lot_size or lot_size_for(symbol)

    def option(days, offset, spread_percent, label):
        strike = round((spot - offset) / 50) * 50
        entry_years = (days + 1.0) / 365
        exit_years = max(entry_years - (hold_minutes / SESSION_MINUTES) / 365, 1e-6)
        at_entry = black_scholes(spot, strike, entry_years, 0.065, 0.18, "CE")
        at_exit = black_scholes(spot, strike, exit_years, 0.065, 0.18, "CE")
        premium = at_entry["premium"]
        delta = max(abs(at_entry["delta"]), 0.01)
        theta = max(premium - at_exit["premium"], 0)
        spread = premium * spread_percent / 100
        charges = round_trip(premium, premium, lot_size, rates)["total"] / lot_size
        return {"instrument": label, "delta": round(delta, 3), "premium": round(premium, 1),
                "theta": round(theta, 2), "spread": round(spread, 2),
                "charges": round(charges, 2),
                "points_needed": round((theta + spread + charges) / delta, 1)}

    def future(stt_percent, spread_points, label):
        notional = spot * lot_size
        brokerage = 2 * min(20.0, notional * 0.0003)
        stt = notional * stt_percent / 100
        exchange = 2 * notional * 0.0000173
        stamp = notional * 0.00002
        gst = (brokerage + exchange) * 0.18
        rupees = brokerage + stt + exchange + stamp + gst + spread_points * lot_size
        return {"instrument": label, "delta": 1.0, "premium": None, "theta": 0.0,
                "spread": round(spread_points, 2),
                "charges": round((rupees - spread_points * lot_size) / lot_size, 2),
                "points_needed": round(rupees / lot_size, 1)}

    return [
        option(3, 0, 2.0, "weekly ATM, 2% spread"),
        option(3, 0, 0.8, "weekly ATM, 0.8% spread"),
        option(3, 300, 0.8, "weekly 300 ITM, 0.8%"),
        option(3, 600, 0.8, "weekly 600 ITM, 0.8%"),
        option(25, 0, 0.8, "monthly ATM, 0.8%"),
        option(25, 600, 0.8, "monthly 600 ITM, 0.8%"),
        future(0.05, 0.5, "future, STT 0.05%"),
        future(0.02, 0.5, "future, STT 0.02%"),
    ]
