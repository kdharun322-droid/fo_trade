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


def _true_ranges(bars, day):
    """Wilder's true range for each bar of a session, the first one its own range."""
    ranges = []
    for position, index in enumerate(day):
        bar = bars[index]
        if position == 0:
            ranges.append(bar["high"] - bar["low"])
            continue
        previous = bars[day[position - 1]]["close"]
        ranges.append(max(bar["high"] - bar["low"],
                          abs(bar["high"] - previous),
                          abs(bar["low"] - previous)))
    return ranges


def _atr_series(bars, day, period):
    """Rolling ATR, Wilder-smoothed, as a value per bar. None until it is defined."""
    ranges = _true_ranges(bars, day)
    out = [None] * len(ranges)
    if len(ranges) <= period:
        return out
    average = sum(ranges[:period]) / period
    out[period - 1] = average
    for position in range(period, len(ranges)):
        average = (average * (period - 1) + ranges[position]) / period
        out[position] = average
    return out


def _rsi_series(bars, day, period):
    """Rolling RSI on closes, Wilder-smoothed. None until it is defined."""
    closes = [bars[index]["close"] for index in day]
    out = [None] * len(closes)
    if len(closes) <= period:
        return out
    gains = [max(b - a, 0) for a, b in zip(closes, closes[1:])]
    losses = [max(a - b, 0) for a, b in zip(closes, closes[1:])]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for position in range(period, len(gains) + 1):
        if position > period:
            avg_gain = (avg_gain * (period - 1) + gains[position - 1]) / period
            avg_loss = (avg_loss * (period - 1) + losses[position - 1]) / period
        out[position] = 100.0 if avg_loss == 0 else 100 - (100 / (1 + avg_gain / avg_loss))
    return out


def supertrend(bars, period=10, multiplier=3.0):
    """The band flip: ATR bands either side of the median price, ratcheted.

    The band only ever moves towards price while the trend holds, so it behaves
    as a trailing stop that is also the entry for the other side. The event is
    the flip, not the state, for the same reason the MACD rule fires on its
    crossover: "price is above the band" stays true for hours, and an agent
    acting on the state pays brokerage for every bar of it.

    Computed per session rather than continuously. An overnight gap flips this
    indicator reliably and the flip is untradeable, because it has already
    happened by the time the market reopens.
    """
    events = []
    for day in _by_day(bars):
        atr = _atr_series(bars, day, period)
        trend = None
        upper = lower = None
        for position, index in enumerate(day):
            if atr[position] is None:
                continue
            bar = bars[index]
            middle = (bar["high"] + bar["low"]) / 2
            raw_upper = middle + multiplier * atr[position]
            raw_lower = middle - multiplier * atr[position]
            previous_close = bars[day[position - 1]]["close"] if position else bar["close"]

            # The ratchet: a band holds its ground unless price has broken it.
            upper = raw_upper if upper is None or previous_close > upper else min(raw_upper, upper)
            lower = raw_lower if lower is None or previous_close < lower else max(raw_lower, lower)

            if trend is None:
                trend = 1 if bar["close"] >= middle else -1
                continue
            if trend == 1 and bar["close"] < lower:
                trend = -1
                events.append((index, -1))
            elif trend == -1 and bar["close"] > upper:
                trend = 1
                events.append((index, 1))
    return events


def alphatrend(bars, period=14, multiplier=1.0, gate=50):
    """A trailing line offset by ATR, with the direction gated by RSI.

    The published script gates on money flow and falls back to RSI when there
    is no volume. There is no volume here, so the fallback is the only version
    available, and it is the one implemented rather than a volume proxy that
    would measure something else.

    The event is the line crossing where it stood two bars ago, which is how
    the original marks its turns.
    """
    events = []
    for day in _by_day(bars):
        atr = _atr_series(bars, day, period)
        rsi = _rsi_series(bars, day, period)
        line = []
        for position, index in enumerate(day):
            if atr[position] is None or rsi[position] is None:
                line.append(None)
                continue
            bar = bars[index]
            previous = next((value for value in reversed(line) if value is not None), None)
            if rsi[position] >= gate:
                value = bar["low"] - atr[position] * multiplier
                value = value if previous is None else max(value, previous)
            else:
                value = bar["high"] + atr[position] * multiplier
                value = value if previous is None else min(value, previous)
            line.append(value)

            if position < 2 or line[position - 2] is None or line[position - 1] is None:
                continue
            was, now = line[position - 2], value
            before = line[position - 1]
            if before <= line[position - 2] and now > was:
                events.append((index, 1))
            elif before >= line[position - 2] and now < was:
                events.append((index, -1))
    return events


def candle_range(bars, min_range_multiple=1.0, window=20):
    """Candle Range Theory: a sweep of one candle's extreme that closes back inside.

    Structure rather than an average, which is why it is worth testing next to
    the trend family: the claim is that running a prior candle's high and
    failing to hold above it is the move being sold into, so the next leg goes
    the other way.

    The reference candle has to be of a size worth sweeping, or this fires on
    every doji in the session and measures nothing.
    """
    events = []
    for day in _by_day(bars):
        if len(day) < window + 2:
            continue
        for position in range(window, len(day) - 1):
            index = day[position]
            reference = bars[index]
            recent = [bars[i]["high"] - bars[i]["low"] for i in day[position - window:position]]
            median = statistics.median(recent)
            size = reference["high"] - reference["low"]
            if median <= 0 or size < min_range_multiple * median:
                continue
            following = bars[day[position + 1]]
            swept_high = following["high"] > reference["high"] and following["close"] < reference["high"]
            swept_low = following["low"] < reference["low"] and following["close"] > reference["low"]
            if swept_high and not swept_low:
                events.append((day[position + 1], -1))
            elif swept_low and not swept_high:
                events.append((day[position + 1], 1))
    return events


def time_of_day(bars, minute_offset=60, bar_minutes=5, direction=1):
    """Fire at the same moment every session, always the same way.

    A control, not a strategy. If a fixed clock beats the null then the period
    simply drifted, and any signal firing at that hour inherits the drift
    without predicting anything.
    """
    position = max(minute_offset // bar_minutes, 0)
    return [(day[position], direction) for day in _by_day(bars) if len(day) > position + 6]


def _ema_series(values, span):
    """The EMA at every point, seeded on the first value like a charting package."""
    if not values:
        return []
    weight = 2 / (span + 1)
    series = [values[0]]
    for value in values[1:]:
        series.append(value * weight + series[-1] * (1 - weight))
    return series


def _macd_series(bars, fast=12, slow=26, signal=9):
    """MACD line, signal line and histogram, computed straight through.

    Not reset per session, unlike supertrend above. The difference is deliberate:
    a gap flips a ratcheted band once, cleanly, and that flip has already
    happened by the time anyone can act on it, so resetting costs nothing. A
    26-period EMA reset at every open is blind until 09:15 plus two hours, which
    is most of the move. So the EMAs run continuously, as they do on the chart a
    trader is actually looking at, and the callers below drop any event landing
    on a session's first bar — the one place a gap can manufacture a crossing.
    """
    closes = [bar["close"] for bar in bars]
    fast_line = _ema_series(closes, fast)
    slow_line = _ema_series(closes, slow)
    line = [f - s for f, s in zip(fast_line, slow_line)]
    signal_line = _ema_series(line, signal)
    histogram = [l - s for l, s in zip(line, signal_line)]
    return line, signal_line, histogram


def _session_opens(bars):
    return {day[0] for day in _by_day(bars)}


def macd_cross(bars, fast=12, slow=26, signal=9, zero_filter=False, fade=False):
    """The signal-line crossover: MACD crossing its own 9-period EMA.

    The textbook entry, and the one most often quoted. Fires on the crossing
    rather than the state, because "MACD is above its signal" stays true for
    hours and an agent acting on the state pays brokerage for every bar of it.

    With zero_filter the crossing only counts on the side of zero that agrees
    with it — a bullish cross above the zero line, a bearish one below. That is
    the trend filter the textbooks bolt on to cut whipsaws.
    """
    line, signal_line, _ = _macd_series(bars, fast, slow, signal)
    opens = _session_opens(bars)
    warmup = slow + signal
    events = []
    for index in range(max(warmup, 1), len(bars)):
        if index in opens:
            continue
        before = line[index - 1] - signal_line[index - 1]
        now = line[index] - signal_line[index]
        direction = 1 if before <= 0 < now else -1 if before >= 0 > now else 0
        if not direction:
            continue
        if zero_filter and direction * line[index] <= 0:
            continue
        events.append((index, -direction if fade else direction))
    return events


def macd_zero(bars, fast=12, slow=26, signal=9, fade=False):
    """The MACD line crossing zero, which is the fast EMA crossing the slow one.

    A slower, less frequent event than the signal cross, and the one that claims
    to mark a change of trend rather than a wobble inside one.
    """
    line, _, _ = _macd_series(bars, fast, slow, signal)
    opens = _session_opens(bars)
    warmup = slow + signal
    events = []
    for index in range(max(warmup, 1), len(bars)):
        if index in opens:
            continue
        before, now = line[index - 1], line[index]
        direction = 1 if before <= 0 < now else -1 if before >= 0 > now else 0
        if direction:
            events.append((index, -direction if fade else direction))
    return events


def macd_histogram(bars, fast=12, slow=26, signal=9, run=3):
    """The histogram turning over after a run, which is meant to lead the cross.

    Bars growing means the gap between the lines is widening; the first bar that
    shrinks after a run of growth is the earliest hint that momentum is fading.
    Taken as a fade: a turn down at the top of a positive histogram reads short,
    a turn up at the bottom of a negative one reads long.
    """
    _, _, histogram = _macd_series(bars, fast, slow, signal)
    opens = _session_opens(bars)
    warmup = slow + signal
    events = []
    for index in range(max(warmup, 1) + run, len(bars)):
        if index in opens:
            continue
        prior = histogram[index - run - 1:index]
        rising = all(b > a for a, b in zip(prior, prior[1:]))
        falling = all(b < a for a, b in zip(prior, prior[1:]))
        last = histogram[index - 1]
        if rising and histogram[index] < last and last > 0:
            events.append((index, -1))
        elif falling and histogram[index] > last and last < 0:
            events.append((index, 1))
    return events


def macd_divergence(bars, fast=12, slow=26, signal=9, lookback=12):
    """A new price extreme the MACD line refuses to confirm.

    The one MACD reading people actually attribute an edge to. A higher high in
    price with a lower high in MACD is read as the move running out of fuel, and
    traded against. Judged over a fixed lookback rather than by hand-picked
    swings, because a swing anyone can see in hindsight is not a signal.
    """
    line, _, _ = _macd_series(bars, fast, slow, signal)
    opens = _session_opens(bars)
    warmup = slow + signal
    events = []
    last = -lookback
    for index in range(max(warmup, 1) + lookback, len(bars)):
        if index in opens or index - last < lookback:
            continue
        window = range(index - lookback, index)
        direction = 0
        if bars[index]["high"] > max(bars[j]["high"] for j in window) \
                and line[index] < max(line[j] for j in window):
            direction = -1
        elif bars[index]["low"] < min(bars[j]["low"] for j in window) \
                and line[index] > min(line[j] for j in window):
            direction = 1
        if direction:
            # One event per lookback window. A price grinding to new highs on
            # flat momentum satisfies this on every bar of the grind, and an
            # agent cannot take the same trade sixty times in a row.
            events.append((index, direction))
            last = index
    return events


# Each fade/reverse variant fired on exactly the same bars as its parent with
# the sign flipped -- verified over 18,397 bars, all five pairs exact -- so it
# is the same hypothesis written twice, not a second piece of evidence. Both
# places that read this list were counting them as two:
#
#   ensemble.fit weights every candidate by its measured edge and sums the
#   weighted votes, so a mirrored pair pushed the score by its weight twice;
#   a reading showing eight candidates firing was carrying four facts.
#
#   hunt counts what it tried to say how many false positives chance alone
#   should produce, and an inverse is not an independent test.
#
# A signal that works backwards is kept by its parent carrying a negative
# measured edge, which is the same information in one entry instead of two.
CANDIDATES = [
    ("opening range break", lambda b: opening_range(b, 30)),
    ("opening range break 15m", lambda b: opening_range(b, 15)),
    ("gap continuation", lambda b: gap(b, 6)),
    ("momentum 30m", lambda b: momentum(b, 6, 6)),
    ("momentum 60m", lambda b: momentum(b, 12, 12)),
    ("TWAP follow 1.5x", lambda b: twap_extension(b, 1.5, fade=False)),
    ("squeeze break", lambda b: squeeze_break(b)),
    ("supertrend 10/3", lambda b: supertrend(b, 10, 3.0)),
    ("supertrend 7/2", lambda b: supertrend(b, 7, 2.0)),
    ("alphatrend 14/1", lambda b: alphatrend(b, 14, 1.0)),
    ("alphatrend 14/2", lambda b: alphatrend(b, 14, 2.0)),
    ("candle range 1.0x", lambda b: candle_range(b, 1.0)),
    ("candle range 1.5x", lambda b: candle_range(b, 1.5)),
    ("macd cross 12/26/9", lambda b: macd_cross(b)),
    ("macd cross 5/13/5", lambda b: macd_cross(b, 5, 13, 5)),
    ("macd cross + zero filter", lambda b: macd_cross(b, zero_filter=True)),
    ("macd zero line", lambda b: macd_zero(b)),
    ("macd histogram turn", lambda b: macd_histogram(b)),
    ("macd divergence", lambda b: macd_divergence(b)),
    ("clock control 60m", lambda b: time_of_day(b, 60)),
]
