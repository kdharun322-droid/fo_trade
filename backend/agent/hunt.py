"""Scan candidate signals under a protocol that makes a lucky winner unlikely.

    python -m agent.hunt

Discovery runs every candidate over the earlier sessions. Only those that both
beat the permutation null and clear the cost hurdle are allowed near the holdout,
and each survivor gets exactly one test there. The holdout is cut before any
measurement happens, so nothing can be tuned against it.

Search this many ideas and one will look good by accident. The runner therefore
prints how many were tried and how many false positives chance alone is expected
to deliver, next to the result, where it cannot be overlooked.
"""

import sys

from .report import load_bars
from .signal_study import cost_hurdle, study
from .signal_zoo import CANDIDATES

HOLDOUT_SESSIONS = 20
HORIZONS = (6, 12)          # 30 and 60 minutes on 5-minute bars.


def _split(bars, holdout_sessions=HOLDOUT_SESSIONS):
    days = sorted({bar["ts"].date() for bar in bars})
    if len(days) <= holdout_sessions + 10:
        raise ValueError(f"{len(days)} sessions is too few to hold {holdout_sessions} back.")
    boundary = set(days[-holdout_sessions:])
    return ([bar for bar in bars if bar["ts"].date() not in boundary],
            [bar for bar in bars if bar["ts"].date() in boundary])


def _row(label, minutes, found, hurdle):
    if "mean_points" not in found:
        return f"{label:<24} {minutes:>5}m {found['events']:>7}   {found['verdict']}"
    flag = "SURVIVES" if found["significant"] and found["mean_points"] > hurdle else ""
    return (f"{label:<24} {minutes:>5}m {found['events']:>7} {found['mean_points']:>9} "
            f"{found['hit_rate']:>6} {found['p_value']:>8} {hurdle:>7}  {flag}")


def run(symbol="NIFTY", period="60d", interval="5m", bar_minutes=5, permutations=1500,
        holdout_sessions=HOLDOUT_SESSIONS):
    bars = load_bars(symbol, period, interval)
    discovery, holdout = _split(bars, holdout_sessions)
    spot = bars[-1]["close"]

    print(f"{symbol} {interval}: {len(bars)} bars, "
          f"{len({b['ts'].date() for b in bars})} sessions")
    print(f"Discovery: {len({b['ts'].date() for b in discovery})} sessions "
          f"({discovery[0]['ts'].date()} to {discovery[-1]['ts'].date()})")
    print(f"Holdout:   {len({b['ts'].date() for b in holdout})} sessions "
          f"({holdout[0]['ts'].date()} to {holdout[-1]['ts'].date()}) — untouched until the end\n")

    header = (f"{'candidate':<24} {'hold':>6} {'events':>7} {'edge pts':>9} "
              f"{'hit%':>6} {'p-value':>8} {'hurdle':>7}")
    print("DISCOVERY")
    print(header)
    print("-" * (len(header) + 11))

    tried, survivors = 0, []
    for label, build in CANDIDATES:
        events = build(discovery)
        for ahead in HORIZONS:
            minutes = ahead * bar_minutes
            tried += 1
            found = study(discovery, events, ahead, permutations=permutations)
            hurdle = cost_hurdle(spot, minutes, days_to_expiry=3, symbol=symbol)["index_points_needed"]
            print(_row(label, minutes, found, hurdle))
            if "mean_points" in found and found["significant"] and found["mean_points"] > hurdle:
                survivors.append((label, build, ahead, minutes, found))

    print("-" * (len(header) + 11))
    print(f"\nCandidates tested: {tried}")
    print(f"False positives expected from chance at the 5% level: {tried * 0.05:.1f}")
    print(f"Survived discovery: {len(survivors)}")

    if not survivors:
        print("\nNothing cleared both bars. No holdout test is warranted, and nothing")
        print("here is worth building on. That is the finding, not a failure to search.")
        return

    print("\nHOLDOUT — one test each, no second chances")
    print(header)
    print("-" * (len(header) + 11))
    confirmed = []
    for label, build, ahead, minutes, discovered in survivors:
        events = build(holdout)
        found = study(holdout, events, ahead, permutations=permutations)
        hurdle = cost_hurdle(spot, minutes, days_to_expiry=3, symbol=symbol)["index_points_needed"]
        print(_row(label, minutes, found, hurdle))
        if "mean_points" in found and found["mean_points"] > hurdle and found["p_value"] < 0.10:
            confirmed.append((label, minutes, discovered, found))

    print("-" * (len(header) + 11))
    if confirmed:
        print("\nHeld up out of sample:")
        for label, minutes, discovered, found in confirmed:
            print(f"   {label} at {minutes}m: "
                  f"{discovered['mean_points']} pts in discovery, "
                  f"{found['mean_points']} pts in holdout")
        held = len({bar["ts"].date() for bar in holdout})
        print(f"\nWorth a proper backtest next. A holdout of {held} sessions is still "
              "a small sample, so treat this as a lead, not a result.")
    else:
        print("\nNone survived the holdout. What looked like edge in discovery was")
        print("the search finding shapes in noise, which is exactly what the split is for.")


if __name__ == "__main__":
    arguments = sys.argv[1:]
    run(period=arguments[0] if arguments else "60d",
        interval=arguments[1] if len(arguments) > 1 else "5m",
        holdout_sessions=int(arguments[2]) if len(arguments) > 2 else HOLDOUT_SESSIONS)
