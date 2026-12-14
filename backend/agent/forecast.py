"""Fit the ensemble on one slice of history and grade it on another.

    python -m agent.forecast validate      # fit on discovery, score on holdout
    python -m agent.forecast now           # today's reading, fitted on history

The split is the point. An ensemble of twenty candidates has twenty
ways to fit noise, and a number produced by scoring it on the same bars that
chose its weights would be meaningless however good it looked. So the holdout
is cut first, never touched by fit(), and graded once at the end.

A permutation test runs alongside, asking the same question the rest of this
project asks of everything: how often does chance alone do this well?
"""

import random
import statistics
import sys

from .ensemble import fit, forecast, grade, score_at, votes_by_index
from .hunt import HOLDOUT_SESSIONS, _split
from .report import load_bars
from .signal_study import cost_hurdle, forward_move
from .signal_zoo import CANDIDATES

HORIZONS = {6: "30 minutes", 12: "60 minutes"}


def _permutation_p(bars, model, observed_mean, trials=1500, top_fraction=0.1, seed=0):
    """How often does the same number of random calls beat what we just saw?

    The null keeps the ensemble's own mix of up and down calls, so a market
    that simply drifted over the holdout cannot pass itself off as foresight.
    """
    votes = votes_by_index(bars)
    calls, pool = [], []
    for index in range(len(bars)):
        move = forward_move(bars, index, model["horizon"])
        if move is None:
            continue
        pool.append(move)
        calls.append((score_at(index, votes, model["weights"]), move))
    if not pool or not calls:
        return None

    loud = sorted(calls, key=lambda row: -abs(row[0]))
    cut = max(int(len(loud) * top_fraction), 1)
    directions = [1 if score > 0 else -1 for score, _ in loud[:cut]]

    rng = random.Random(seed)
    draw = min(cut, len(pool))
    beaten = 0
    for _ in range(trials):
        drawn = [move * rng.choice(directions) for move in rng.sample(pool, draw)]
        if statistics.mean(drawn) >= observed_mean:
            beaten += 1
    return round((beaten + 1) / (trials + 1), 4)


def validate(symbol="NIFTY", period="365d", interval="5m",
             holdout_sessions=HOLDOUT_SESSIONS * 2):
    bars = load_bars(symbol, period, interval)
    discovery, holdout = _split(bars, holdout_sessions)
    spot = bars[-1]["close"]

    print(f"{symbol} {interval}: {len(bars)} bars, "
          f"{len({b['ts'].date() for b in bars})} sessions")
    print(f"Fitted on   {len({b['ts'].date() for b in discovery})} sessions "
          f"({discovery[0]['ts'].date()} to {discovery[-1]['ts'].date()})")
    print(f"Graded on   {len({b['ts'].date() for b in holdout})} sessions "
          f"({holdout[0]['ts'].date()} to {holdout[-1]['ts'].date()}) — never fitted\n")

    for horizon, label in HORIZONS.items():
        model = fit(discovery, horizon)
        hurdle = cost_hurdle(spot, horizon * 5, days_to_expiry=3,
                             symbol=symbol)["index_points_needed"]
        cheap = cost_hurdle(spot, horizon * 5, days_to_expiry=3, symbol=symbol,
                            spread_percent=0.25)["index_points_needed"]

        print(f"=== {label} ===")
        print(f"  candidates carrying weight: {len(model['weights'])} of "
              f"{len(CANDIDATES)} "
              f"(the rest fired fewer than 50 times)")
        ranked = sorted(model["weights"].items(), key=lambda row: -abs(row[1]))
        for name, weight in ranked[:5]:
            events = model["contributors"][name]["events"]
            print(f"    {name:<26} {weight:>7.2f} pts over {events} firings")

        scored = grade(holdout, model)
        for scope in ("all_bars", "confident"):
            row = scored[scope]
            name = "every bar" if scope == "all_bars" else "strongest 10%"
            if "mean_points" not in row:
                print(f"  {name:<16} {row['verdict']}")
                continue
            print(f"  {name:<16} n={row['n']:<6} edge {row['mean_points']:>6.2f} pts   "
                  f"hit {row['hit_rate']:>5.1f}%   mean error {row['mean_abs_error']:.1f} pts")

        best = scored["confident"]
        if "mean_points" in best:
            p = _permutation_p(holdout, model, best["mean_points"])
            print(f"  p-value on the strongest 10%: {p}")
            print(f"  cost hurdle: {hurdle} pts at the assumed 2.0% spread, "
                  f"{cheap} at the 0.25% measured")
            verdict = ("clears the measured-spread hurdle" if best["mean_points"] > cheap
                       else "does not clear the hurdle, so it is not a trade signal")
            print(f"  VERDICT: {verdict}")
        print()


def now(symbol="NIFTY", period="365d", interval="5m", horizon=12):
    """Today's reading, fitted on everything up to the last session."""
    bars = load_bars(symbol, period, interval)
    history, recent = _split(bars, 1)
    model = fit(history, horizon)
    reading = forecast(bars, model)
    hurdle = cost_hurdle(bars[-1]["close"], horizon * 5, days_to_expiry=3,
                         symbol=symbol, spread_percent=0.25)["index_points_needed"]

    print(f"{symbol} at {reading['at']}, spot {reading['spot']:.2f}")
    if reading["direction"] == "no view":
        print(f"  next {reading['horizon_minutes']} minutes: no view -- nothing is firing.")
        print("  That is the honest answer most of the time; it is not a flat call.")
    else:
        print(f"  next {reading['horizon_minutes']} minutes: {reading['direction']}, "
              f"about {reading['expected_points']:+.2f} points")
        print(f"  historically {reading['historical_hit_up']}% of moves from this band were up")
    print(f"  {reading['firing']} candidates firing, score {reading['score']}")
    for row in reading["agreeing"][:6]:
        print(f"    {row['candidate']:<26} {row['direction']:<5} "
              f"(measured {row['measured_edge']:+.2f} pts)")
    print(f"\n  A round trip costs about {hurdle} points at the spread measured")
    print(f"  on 2026-12-11. This is a forecast, not a trade signal.")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "validate"
    if command == "validate":
        validate()
    elif command == "now":
        now()
    else:
        print(__doc__)
        sys.exit(1)
