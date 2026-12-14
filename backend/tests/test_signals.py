"""The indicator arithmetic every candidate signal is built on.

Each signal in signal_zoo reduces to a list of (bar index, direction) so the
permutation test can score them all identically. That uniformity only means
something if the arithmetic underneath is right, and the arithmetic is where a
quiet error survives: a signal computed from a subtly wrong ATR still returns
plausible-looking events, still gets scored, and still gets believed.

So these check the helpers against properties that can be worked out by hand
rather than against recorded output, which would only pin today's answer.
"""

import unittest
from datetime import datetime, timedelta

from agent import signal_zoo
from agent.signal_zoo import _atr_series, _ema_series, _macd_series, _rsi_series


def bars(closes, day="2026-12-11", start_hour=9, start_minute=15, spread=5.0):
    """A session of 5-minute bars at these closes, each with a plausible range."""
    opening = datetime.fromisoformat(f"{day}T{start_hour:02d}:{start_minute:02d}:00")
    return [{"ts": opening + timedelta(minutes=5 * index),
             "open": close, "close": close,
             "high": close + spread, "low": close - spread}
            for index, close in enumerate(closes)]


def two_sessions(first, second):
    return bars(first, day="2026-12-10") + bars(second, day="2026-12-11")


class GroupingBarsIntoSessions(unittest.TestCase):

    def test_bars_are_grouped_by_the_day_they_belong_to(self):
        days = signal_zoo._by_day(two_sessions([100, 101, 102], [103, 104]))
        self.assertEqual([len(day) for day in days], [3, 2])

    def test_the_sessions_come_back_in_order(self):
        rows = bars([100, 101], day="2026-12-11") + bars([98, 99], day="2026-12-10")
        days = signal_zoo._by_day(rows)
        self.assertEqual(days[0], [2, 3])

    def test_a_sessions_first_bar_is_known_so_a_gap_can_be_skipped(self):
        opens = signal_zoo._session_opens(two_sessions([100, 101, 102], [103, 104]))
        self.assertEqual(opens, {0, 3})


class TheMovingAverage(unittest.TestCase):

    def test_the_average_is_seeded_on_the_first_value_like_a_charting_package(self):
        self.assertEqual(_ema_series([42.0], 12)[0], 42.0)
        self.assertEqual(_ema_series([42.0, 42.0, 42.0], 12), [42.0, 42.0, 42.0])

    def test_the_average_moves_a_known_fraction_of_the_way_to_each_new_value(self):
        """Span 9 weights the new value 2/(9+1), which is a fifth."""
        series = _ema_series([0.0, 100.0], 9)
        self.assertAlmostEqual(series[1], 20.0, places=9)

    def test_the_average_chases_a_rising_series_without_overtaking_it(self):
        values = [float(x) for x in range(50)]
        series = _ema_series(values, 12)
        self.assertTrue(all(a < b for a, b in zip(series, series[1:])))
        self.assertTrue(all(e <= v for e, v in zip(series[1:], values[1:])))

    def test_an_empty_series_averages_to_nothing_rather_than_failing(self):
        self.assertEqual(_ema_series([], 12), [])


class TheMacd(unittest.TestCase):

    def test_the_histogram_is_the_line_less_its_own_signal(self):
        rows = bars([100 + (index % 7) * 3 for index in range(80)])
        line, signal, histogram = _macd_series(rows)
        for a, b, c in zip(line, signal, histogram):
            self.assertAlmostEqual(c, a - b, places=9)

    def test_a_steadily_rising_market_puts_the_fast_average_above_the_slow(self):
        line, _, _ = _macd_series(bars([float(100 + index) for index in range(80)]))
        self.assertGreater(line[-1], 0)

    def test_the_averages_run_through_the_close_rather_than_resetting_each_day(self):
        """A 26-period EMA reset at every open is blind until 09:15 plus two hours.

        Which is most of the move, so the EMAs run continuously as they do on
        the chart a trader is looking at.
        """
        rising = [float(100 + index) for index in range(60)]
        continuous, _, _ = _macd_series(bars(rising))
        split, _, _ = _macd_series(two_sessions(rising[:30], rising[30:]))
        self.assertAlmostEqual(continuous[-1], split[-1], places=9)

    def test_no_crossing_is_ever_reported_on_a_sessions_first_bar(self):
        """The one place an overnight gap can manufacture a crossing."""
        first = [float(100 + index) for index in range(40)]
        second = [float(40 - index) for index in range(40)]
        rows = two_sessions(first, second)
        opens = signal_zoo._session_opens(rows)
        events = signal_zoo.macd_cross(rows)
        self.assertTrue(events)
        self.assertFalse({index for index, _ in events} & opens)

    def test_a_crossing_fires_once_rather_than_for_every_bar_of_the_state(self):
        """Acting on the state pays brokerage for every bar of it."""
        rows = bars([float(100 + index) for index in range(40)]
                    + [float(140 - index * 2) for index in range(40)])
        events = signal_zoo.macd_cross(rows)
        self.assertEqual(len(events), len({index for index, _ in events}))
        self.assertLess(len(events), 5)

    def test_fading_a_signal_turns_every_direction_around(self):
        rows = bars([float(100 + index) for index in range(40)]
                    + [float(140 - index * 2) for index in range(40)])
        plain = signal_zoo.macd_cross(rows)
        faded = signal_zoo.macd_cross(rows, fade=True)
        self.assertEqual([(i, -d) for i, d in plain], faded)


class TheTrueRange(unittest.TestCase):

    def test_the_first_bar_of_a_session_is_its_own_range(self):
        """There is no previous close to gap from."""
        rows = bars([100.0, 101.0], spread=5.0)
        day = signal_zoo._by_day(rows)[0]
        self.assertEqual(signal_zoo._true_ranges(rows, day)[0], 10.0)

    def test_a_gap_away_from_the_previous_close_counts_as_range(self):
        """Wilder's point: the gap is movement, even if the bar itself is small."""
        rows = bars([100.0, 140.0], spread=1.0)
        day = signal_zoo._by_day(rows)[0]
        # The second bar spans 139 to 141, but it opened 39 above yesterday's close.
        self.assertEqual(signal_zoo._true_ranges(rows, day)[1], 41.0)

    def test_the_average_range_of_an_unchanging_market_is_that_range(self):
        rows = bars([100.0] * 30, spread=5.0)
        day = signal_zoo._by_day(rows)[0]
        series = _atr_series(rows, day, 10)
        self.assertAlmostEqual(series[-1], 10.0, places=9)

    def test_the_average_range_is_undefined_until_there_are_enough_bars(self):
        rows = bars([100.0] * 30, spread=5.0)
        day = signal_zoo._by_day(rows)[0]
        series = _atr_series(rows, day, 10)
        self.assertTrue(all(value is None for value in series[:9]))
        self.assertIsNotNone(series[9])

    def test_a_session_shorter_than_the_period_has_no_average_range_at_all(self):
        rows = bars([100.0] * 5, spread=5.0)
        day = signal_zoo._by_day(rows)[0]
        self.assertTrue(all(value is None for value in _atr_series(rows, day, 10)))


class TheRelativeStrengthIndex(unittest.TestCase):

    def test_a_market_that_only_rises_reads_as_completely_overbought(self):
        """No losses at all, so the ratio is undefined and the answer is 100."""
        rows = bars([float(100 + index) for index in range(30)])
        day = signal_zoo._by_day(rows)[0]
        self.assertEqual(_rsi_series(rows, day, 14)[-1], 100.0)

    def test_a_market_that_only_falls_reads_as_completely_oversold(self):
        rows = bars([float(200 - index) for index in range(30)])
        day = signal_zoo._by_day(rows)[0]
        self.assertAlmostEqual(_rsi_series(rows, day, 14)[-1], 0.0, places=9)

    def test_a_market_that_merely_oscillates_sits_near_the_middle(self):
        """Not exactly 50: Wilder's smoothing still leans on the latest bar,
        and a series that ends on an up tick ends a little above the middle."""
        rows = bars([100.0 + (index % 2) for index in range(40)])
        day = signal_zoo._by_day(rows)[0]
        self.assertAlmostEqual(_rsi_series(rows, day, 14)[-1], 50.0, delta=5.0)

    def test_the_index_is_undefined_until_there_are_enough_bars(self):
        rows = bars([float(100 + index) for index in range(30)])
        day = signal_zoo._by_day(rows)[0]
        series = _rsi_series(rows, day, 14)
        self.assertTrue(all(value is None for value in series[:14]))
        self.assertIsNotNone(series[14])


class EveryCandidateHasTheSameShape(unittest.TestCase):
    """The permutation test scores them all identically, or it scores nothing."""

    CANDIDATES = ("opening_range", "gap", "momentum", "twap_extension",
                  "squeeze_break", "supertrend", "alphatrend", "candle_range",
                  "time_of_day", "macd_cross", "macd_zero", "macd_histogram",
                  "macd_divergence")

    def test_every_signal_returns_bar_indices_and_directions_and_nothing_else(self):
        rows = bars([100 + (index % 11) * 4 for index in range(120)])
        for name in self.CANDIDATES:
            events = getattr(signal_zoo, name)(rows)
            self.assertIsInstance(events, list, name)
            for index, direction in events:
                self.assertIsInstance(index, int, name)
                self.assertIn(direction, (1, -1), name)
                self.assertLess(index, len(rows), name)

    def test_every_signal_survives_a_market_too_short_to_say_anything_about(self):
        for name in self.CANDIDATES:
            self.assertEqual(getattr(signal_zoo, name)(bars([100.0, 101.0])), [], name)


class NoCandidateIsAnotherOneBackwards(unittest.TestCase):
    """A fade listed beside its parent is one fact that gets counted twice.

    The ensemble weights each candidate by its measured edge and sums the
    weighted votes, so an entry that fires on exactly the same bars with the
    sign flipped pushes the score twice for one piece of evidence -- and hunt,
    counting how many candidates it tried, understates how many false
    positives chance should produce. Five such pairs were in this list and
    were removed; this is what stops them coming back.

    A signal that works backwards is kept by its parent carrying a negative
    measured edge, which says the same thing in one entry.
    """

    def _votes(self, rows):
        return {label: dict(build(rows)) for label, build in signal_zoo.CANDIDATES}

    def test_no_two_candidates_fire_on_the_same_bars_with_opposite_signs(self):
        rows = two_sessions([100 + (index % 13) * 6 for index in range(90)],
                            [120 - (index % 17) * 5 for index in range(90)])
        votes = self._votes(rows)
        labels = [label for label, _ in signal_zoo.CANDIDATES]
        for position, first in enumerate(labels):
            for second in labels[position + 1:]:
                one, other = votes[first], votes[second]
                if not one or set(one) != set(other):
                    continue
                self.assertFalse(
                    all(one[bar] == -other[bar] for bar in one),
                    f"{first} is {second} backwards: the same bars with the sign "
                    f"flipped, so the ensemble counts one fact as two")

    def test_the_removed_inverses_are_not_back_under_their_old_names(self):
        gone = {"opening range fade", "gap fade", "reversal 30m",
                "reversal 60m", "TWAP fade 1.5x"}
        present = {label for label, _ in signal_zoo.CANDIDATES}
        self.assertEqual(gone & present, set())

    def test_the_candidate_names_are_unique(self):
        labels = [label for label, _ in signal_zoo.CANDIDATES]
        self.assertEqual(len(labels), len(set(labels)))


if __name__ == "__main__":
    unittest.main()
