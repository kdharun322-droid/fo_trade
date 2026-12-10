"""What the book actually cost, read back out of the recorded chain.

The backtests charge a flat spread on both sides of every option trade. That
number was a guess until the recorder started running, and a guess in the
wrong direction decides the whole question: at 2.0% a weekly at-the-money buy
has to find about 18.7 index points in an hour to break even, and at 0.8% it
needs about 12.8. Signals have been rejected on the difference.

So the number has to be measured, and measured the way it will be paid:

  * Only the strikes worth trading. A leg 500 points out of the money quotes a
    50 paise spread on a 2 rupee premium, which is 25% and utterly irrelevant,
    but it drags any average that includes it.
  * By time of day, because the first fifteen minutes are a different market
    from eleven o'clock, and signals do not fire uniformly across the session.
  * The upper quartile alongside the median. A scalper does not get the median
    spread: entries cluster in exactly the fast moves that widen the book.
"""

import json
from collections import defaultdict
from datetime import datetime

from .store import Store

# A leg this far from the money is not a scalping instrument, and its premium
# is small enough that the quoted spread says more about the tick size than
# about liquidity.
NEAR_THE_MONEY_STRIKES = 2

# Below this, a one-tick spread is already a large percentage and the figure
# stops describing a cost worth modelling.
MIN_PREMIUM = 20.0


def _percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(int(round((len(ordered) - 1) * fraction)), len(ordered) - 1)]


def _strike_step(records):
    """The gap between adjacent strikes, taken from the data rather than assumed."""
    strikes = sorted({float(r["strike"]) for r in records})
    gaps = [b - a for a, b in zip(strikes, strikes[1:]) if b > a]
    return min(gaps) if gaps else 50.0


def tradeable(records, near=NEAR_THE_MONEY_STRIKES, min_premium=MIN_PREMIUM):
    """The subset a scalper could actually buy: quoted both sides, near the money."""
    if not records:
        return []
    step = _strike_step(records)
    keep = []
    for row in records:
        premium = row.get("last_price") or 0
        if not row.get("bid") or not row.get("ask") or row.get("spread_percent") is None:
            continue
        if premium < min_premium:
            continue
        spot = row.get("spot")
        if not spot:
            continue
        if abs(float(row["strike"]) - float(spot)) > near * step + 1e-9:
            continue
        keep.append(row)
    return keep


def _bucket(stamp):
    """Half-hour buckets, except the open, which deserves to be seen alone."""
    moment = datetime.fromisoformat(stamp)
    if (moment.hour, moment.minute) < (9, 30):
        return "09:15-09:30"
    minute = 0 if moment.minute < 30 else 30
    end_hour, end_minute = (moment.hour, 30) if minute == 0 else (moment.hour + 1, 0)
    return f"{moment.hour:02d}:{minute:02d}-{end_hour:02d}:{end_minute:02d}"


def by_time(records):
    """Median and upper-quartile spread for each half hour of the session."""
    buckets = defaultdict(list)
    for row in records:
        buckets[_bucket(row["ts"])].append(row["spread_percent"])
    return {name: {"legs": len(values),
                   "median": _percentile(values, 0.50),
                   "p75": _percentile(values, 0.75),
                   "p95": _percentile(values, 0.95)}
            for name, values in sorted(buckets.items())}


def overall(records):
    values = [r["spread_percent"] for r in records]
    return {"legs": len(values),
            "median": _percentile(values, 0.50),
            "p75": _percentile(values, 0.75),
            "p95": _percentile(values, 0.95),
            "worst": max(values) if values else None}


def measure(symbol="NIFTY", store=None, start=None, end=None):
    store = store or Store()
    raw = store.load_range("chain", symbol, start, end)
    near = tradeable(raw)
    return {"symbol": symbol.upper(),
            "records": len(raw),
            "tradeable": len(near),
            "sessions": sorted({r["ts"][:10] for r in near}),
            "overall": overall(near),
            "by_time": by_time(near)}


def _show(value):
    return "    -" if value is None else f"{value:5.2f}%"


def report(symbols=("NIFTY", "BANKNIFTY"), store=None):
    """Print what the book cost, and what the harness should therefore assume."""
    store = store or Store()
    seen = False
    for symbol in symbols:
        found = measure(symbol, store)
        if not found["tradeable"]:
            if found["records"]:
                print(f"{symbol}: {found['records']} legs recorded, none near the money "
                      f"with a two-sided quote above Rs{MIN_PREMIUM:.0f}.")
            else:
                print(f"{symbol}: nothing recorded yet.")
            print()
            continue
        seen = True
        days = found["sessions"]
        span = days[0] if len(days) == 1 else f"{days[0]} to {days[-1]}"
        print(f"{symbol}  {found['tradeable']} tradeable legs of {found['records']} recorded, {span}")
        print(f"  (within {NEAR_THE_MONEY_STRIKES} strikes of spot, premium above Rs{MIN_PREMIUM:.0f}, both sides quoted)")
        print()
        print(f"  {'window':<14}{'legs':>7}{'median':>9}{'p75':>9}{'p95':>9}")
        for name, row in found["by_time"].items():
            print(f"  {name:<14}{row['legs']:>7}{_show(row['median']):>9}"
                  f"{_show(row['p75']):>9}{_show(row['p95']):>9}")
        whole = found["overall"]
        print(f"  {'all day':<14}{whole['legs']:>7}{_show(whole['median']):>9}"
              f"{_show(whole['p75']):>9}{_show(whole['p95']):>9}")
        print()
        if len(days) < 2:
            print("  One session is a sample of one. Let the recorder run a week before")
            print("  changing the harness on the strength of this.")
        else:
            print(f"  Suggested assumption for the harness: {whole['p75']:.1f}% "
                  f"(the upper quartile, not the median,")
            print("  because entries cluster in the fast moves that widen the book).")
        print()
    if not seen:
        print("Chain snapshots are only taken while the market is open.")
        print("Run  ./fo collect run  through a session, then come back.")


if __name__ == "__main__":
    report()
