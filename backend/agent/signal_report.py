"""Ask whether the signal predicts the index, and print the answer with its caveats.

    python -m agent.signal_report              # 5-minute bars, 60 sessions
    python -m agent.signal_report 60d 5m

Every configuration is measured against two things: a permutation null, which
says whether chance explains the result, and the cost hurdle, which says whether
the edge is large enough to act on through options. A signal has to clear both.
"""

import sys

from .report import load_bars
from .signal_study import cost_hurdle, crossover_events, study, typical_atr

CONFIGS = [
    ("MACD 12/26/9", dict(fast=12, slow=26, signal=9)),
    ("MACD 12/26/9 +RSI70", dict(fast=12, slow=26, signal=9, rsi_veto=70)),
    ("MACD 6/19/5", dict(fast=6, slow=19, signal=5)),
    ("MACD 5/13/4", dict(fast=5, slow=13, signal=4)),
]


def run(symbol="NIFTY", period="60d", interval="5m", bar_minutes=5, permutations=1500):
    bars = load_bars(symbol, period, interval)
    sessions = len({bar["ts"].date() for bar in bars})
    print(f"{symbol} {interval}: {len(bars)} bars, {sessions} sessions, "
          f"{bars[0]['ts'].date()} to {bars[-1]['ts'].date()}")
    print(f"Typical {interval} ATR: {typical_atr(bars)} points\n")

    header = (f"{'configuration':<22} {'hold':>6} {'events':>7} {'edge pts':>9} "
              f"{'hit%':>6} {'p-value':>8} {'hurdle':>7} {'clears?':>8}")
    print(header)
    print("-" * len(header))

    tried, significant = 0, []
    for label, params in CONFIGS:
        events = crossover_events(bars, **params)
        for ahead in (3, 6, 9, 12):
            minutes = ahead * bar_minutes
            tried += 1
            found = study(bars, events, ahead, permutations=permutations)
            if "mean_points" not in found:
                print(f"{label:<22} {minutes:>5}m {found['events']:>7}  {found['verdict']}")
                continue
            hurdle = cost_hurdle(bars[-1]["close"], minutes, days_to_expiry=3, symbol=symbol)["index_points_needed"]
            if found["significant"]:
                significant.append((label, minutes, found["p_value"]))
            print(f"{label:<22} {minutes:>5}m {found['events']:>7} {found['mean_points']:>9} "
                  f"{found['hit_rate']:>6} {found['p_value']:>8} {hurdle:>7} "
                  f"{'YES' if found['mean_points'] > hurdle else 'no':>8}")

    print("-" * len(header))
    print(f"\nConfigurations tried: {tried}")
    print(f"At the 5% level, {tried * 0.05:.1f} false positives are expected from luck alone.")
    print(f"Configurations reaching p<0.05: {len(significant)}")
    for label, minutes, value in significant:
        print(f"   {label} at {minutes}m, p={value}")
    if len(significant) <= tried * 0.05:
        print("\nThat is at or below what chance produces, so none of these is evidence.")


if __name__ == "__main__":
    arguments = sys.argv[1:]
    run(period=arguments[0] if arguments else "60d",
        interval=arguments[1] if len(arguments) > 1 else "5m")
