"""Candidate signals, each reduced to the same shape: when, and which way.

Every one returns a list of (bar index, direction) so the permutation test in
signal_study can score them all identically. That uniformity is the point. A
signal only earns attention by beating the same null and the same cost hurdle
every other candidate faced, rather than by arriving with its own flattering
chart.

Volume is absent on purpose. The index publishes none, and an ETF's own
liquidity is not the index's participation, so a volume signal built on that
proxy would be measuring the wrong thing. Real futures volume needs a broker
feed; until then these are price alone.
"""

import statistics
from collections import defaultdict


def _by_day(bars):
    """Bar indices grouped by session, in order."""
    days = defaultdict(list)
    for index, bar in enumerate(bars):
        days[bar["ts"].date()].append(index)
    return [days[day] for day in sorted(days)]


def _typical(bar):
    return (bar["high"] + bar["low"] + bar["close"]) / 3


def opening_range(bars, minutes=30, bar_minutes=5, fade=False):
    """Break of the first half hour's range, or the fade of it.

    The oldest intraday idea there is: the opening auction sets a range, and
    leaving it is supposed to mean the day has chosen a side.
    """
    span = max(minutes // bar_minutes, 1)
    events = []
    for day in _by_day(bars):
        if len(day) < span + 10:
            continue
        window = [bars[i] for i in day[:span]]
        high = max(bar["high"] for bar in window)
        low = min(bar["low"] for bar in window)
        for index in day[span:]:
            if bars[index]["close"] > high:
                events.append((index, -1 if fade else 1))
                break
            if bars[index]["close"] < low:
                events.append((index, 1 if fade else -1))
                break
    return events


def gap(bars, wait_bars=6, fade=False):
    """Yesterday's close against today's open, acted on after the open settles."""
    events = []
    days = _by_day(bars)
    for previous, today in zip(days, days[1:]):
        if len(today) <= wait_bars:
            continue
        overnight = bars[today[0]]["open"] - bars[previous[-1]]["close"]
        if overnight == 0:
            continue
        direction = 1 if overnight > 0 else -1
        events.append((today[wait_bars], -direction if fade else direction))
    return events


def momentum(bars, lookback=6, stride=6, reverse=False):
    """Does the last stretch of the tape predict the next one, or undo it?

    The most basic question that can be asked of a price series. Sampled on a
    fixed grid rather than every bar so the events do not overlap into one
    long, self-correlated blur.
    """
    events = []
    for day in _by_day(bars):
        for position in range(lookback, len(day), stride):
            index = day[position]
            change = bars[index]["close"] - bars[day[position - lookback]]["close"]
            if change == 0:
                continue
            direction = 1 if change > 0 else -1
            events.append((index, -direction if reverse else direction))
    return events


def twap_extension(bars, multiple=1.5, fade=True):
    """Distance from the session's average price, measured in bar ranges.

    Called TWAP and not VWAP deliberately. Without volume this is a plain
    average of typical price, and calling it VWAP would overstate what it is.
    """
    events = []
    for day in _by_day(bars):
        if len(day) < 12:
            continue
        running, ranges = [], []
        for position, index in enumerate(day):
            bar = bars[index]
            running.append(_typical(bar))
            ranges.append(bar["high"] - bar["low"])
            if position < 10:
                continue
            average = statistics.mean(running)
            spread = statistics.mean(ranges[-10:])
            if spread <= 0:
                continue
            distance = (bar["close"] - average) / spread
            if abs(distance) < multiple:
                continue
            direction = -1 if distance > 0 else 1      # Fade the stretch.
            events.append((index, -direction if not fade else direction))
    return events


def squeeze_break(bars, window=20, tightness=0.6):
    """A bar far narrower than its neighbours, then the break of it.

    Volatility clusters, so a contraction is supposed to precede an expansion.
    Whether the expansion has a predictable direction is the open question.
    """
    events = []
    for day in _by_day(bars):
        if len(day) < window + 5:
            continue
        for position in range(window, len(day) - 1):
            index = day[position]
            recent = [bars[i]["high"] - bars[i]["low"] for i in day[position - window:position]]
            median = statistics.median(recent)
            bar = bars[index]
            if median <= 0 or (bar["high"] - bar["low"]) > tightness * median:
                continue
            following = bars[day[position + 1]]
            if following["close"] > bar["high"]:
                events.append((day[position + 1], 1))
            elif following["close"] < bar["low"]:
                events.append((day[position + 1], -1))
    return events


def time_of_day(bars, minute_offset=60, bar_minutes=5, direction=1):
    """Fire at the same moment every session, always the same way.

    A control, not a strategy. If a fixed clock beats the null then the period
    simply drifted, and any signal firing at that hour inherits the drift
    without predicting anything.
    """
    position = max(minute_offset // bar_minutes, 0)
    return [(day[position], direction) for day in _by_day(bars) if len(day) > position + 6]


CANDIDATES = [
    ("opening range break", lambda b: opening_range(b, 30)),
    ("opening range fade", lambda b: opening_range(b, 30, fade=True)),
    ("opening range break 15m", lambda b: opening_range(b, 15)),
    ("gap continuation", lambda b: gap(b, 6)),
    ("gap fade", lambda b: gap(b, 6, fade=True)),
    ("momentum 30m", lambda b: momentum(b, 6, 6)),
    ("reversal 30m", lambda b: momentum(b, 6, 6, reverse=True)),
    ("momentum 60m", lambda b: momentum(b, 12, 12)),
    ("reversal 60m", lambda b: momentum(b, 12, 12, reverse=True)),
    ("TWAP fade 1.5x", lambda b: twap_extension(b, 1.5, fade=True)),
    ("TWAP follow 1.5x", lambda b: twap_extension(b, 1.5, fade=False)),
    ("squeeze break", lambda b: squeeze_break(b)),
    ("clock control 60m", lambda b: time_of_day(b, 60)),
]
