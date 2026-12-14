"""What the book actually cost, measured only on quotes someone could have paid.

A snapshot taken after the close still returns a book -- the closing one,
wider than anything tradable, and unchanged however long it sits there. The
first real measurement drew 8 of NIFTY's 80 legs from a 21:38 snapshot the
night before, at 0.66% against the session's 0.24%, and those night rows made
one trading day look like two.

A trap worth naming, because it is the one that makes this file useless
without anybody noticing: every fixture here must carry a real in-session
timestamp. A placeholder stamp is now filtered out, `tradeable()` returns an
empty list, and an assertion about what survives the filter passes vacuously
on nothing at all. `test_every_fixture_in_this_file_is_inside_the_session`
exists to make that failure loud.
"""

import unittest

from agent import spreads
from agent.spreads import _in_session, overall, tradeable


# A real session's date. The day does not matter, the clock does.
DAY = "2026-12-11"


def chain_row(time="11:20:00", strike=25700.0, spot=25700.0, last_price=61.25,
              bid=61.00, ask=61.45, spread_percent=0.73, day=DAY):
    """One recorded chain leg, quoted both sides, at a time of day."""
    return {"ts": f"{day}T{time}", "strike": strike, "spot": spot,
            "last_price": last_price, "bid": bid, "ask": ask,
            "spread": None if bid is None or ask is None else round(ask - bid, 2),
            "spread_percent": spread_percent, "option_type": "PE",
            "oi": 125000, "volume": 90000, "iv": 13.6}


def a_days_ladder(time="11:20:00"):
    """Five strikes either side of the money, all of them tradable."""
    return [chain_row(time=time, strike=strike, spread_percent=percent)
            for strike, percent in ((25600.0, 0.31), (25650.0, 0.24),
                                    (25700.0, 0.19), (25750.0, 0.28),
                                    (25800.0, 0.44))]


class WhenTheMarketWasOpen(unittest.TestCase):
    """NSE continuous trading, 09:15 to 15:30, both ends included."""

    def test_the_opening_bell_is_inside_the_session(self):
        self.assertTrue(_in_session(f"{DAY}T09:15:00"))

    def test_a_minute_before_the_bell_is_not(self):
        """The pre-open auction is not a book anyone could have traded into."""
        self.assertFalse(_in_session(f"{DAY}T09:14:59"))
        self.assertFalse(_in_session(f"{DAY}T09:14:00"))

    def test_the_closing_minute_is_inside_the_session(self):
        self.assertTrue(_in_session(f"{DAY}T15:30:00"))
        self.assertTrue(_in_session(f"{DAY}T15:29:59"))

    def test_a_minute_after_the_close_is_not(self):
        self.assertFalse(_in_session(f"{DAY}T15:31:00"))

    def test_an_evening_snapshot_is_not(self):
        """`./fo collect once` run by hand at 21:38 writes rows like any other."""
        self.assertFalse(_in_session(f"{DAY}T21:38:12"))

    def test_a_small_hours_snapshot_is_not(self):
        self.assertFalse(_in_session(f"{DAY}T03:04:05"))

    def test_a_stamp_that_cannot_be_read_is_not_in_the_session(self):
        """Including the placeholder a fixture reaches for when nobody is looking."""
        self.assertFalse(_in_session("not a timestamp"))
        self.assertFalse(_in_session(None))
        self.assertFalse(_in_session(""))


class WhichLegsAScalperCouldHaveBought(unittest.TestCase):

    def test_every_fixture_in_this_file_is_inside_the_session(self):
        """The guard against this whole file asserting nothing.

        If a fixture's stamp ever stops being a real trading time, every
        assertion below starts passing on an empty list. This one fails first.
        """
        rows = a_days_ladder()
        self.assertEqual(len(tradeable(rows)), len(rows))
        self.assertTrue(all(_in_session(row["ts"]) for row in rows))

    def test_rows_recorded_out_of_hours_are_dropped(self):
        rows = a_days_ladder() + [chain_row(time="21:38:12", spread_percent=0.66),
                                  chain_row(time="08:59:00", spread_percent=0.71)]
        self.assertEqual(len(tradeable(rows)), 5)

    def test_an_evening_row_cannot_make_one_session_look_like_two(self):
        """What the contamination actually broke: the sample-size guard."""
        rows = a_days_ladder() + [chain_row(time="21:38:12", day="2026-12-10")]
        sessions = sorted({row["ts"][:10] for row in tradeable(rows)})
        self.assertEqual(sessions, [DAY])

    def test_the_evening_rows_wider_spread_never_reaches_the_average(self):
        clean = overall(tradeable(a_days_ladder()))
        polluted = overall(tradeable(a_days_ladder() + [chain_row(time="21:38:12",
                                                                  spread_percent=0.66)]))
        self.assertEqual(clean, polluted)
        self.assertEqual(clean["worst"], 0.44)

    def test_a_leg_quoted_on_only_one_side_is_dropped(self):
        """No bid means nothing to sell into, whatever the ask says."""
        rows = a_days_ladder() + [chain_row(strike=25650.0, bid=None),
                                  chain_row(strike=25750.0, ask=None)]
        self.assertEqual(len(tradeable(rows)), 5)

    def test_a_leg_too_cheap_to_model_is_dropped(self):
        """Below 20 rupees a one-tick spread is a tick size, not a cost."""
        rows = a_days_ladder() + [chain_row(strike=25650.0, last_price=4.50)]
        self.assertEqual(len(tradeable(rows)), 5)

    def test_a_leg_far_from_the_money_is_dropped(self):
        """500 points out quotes 25% and drags any average that includes it."""
        rows = a_days_ladder() + [chain_row(strike=26200.0, spread_percent=25.0)]
        self.assertEqual(len(tradeable(rows)), 5)
        self.assertNotIn(25.0, [row["spread_percent"] for row in tradeable(rows)])

    def test_the_strike_step_is_read_from_the_data_rather_than_assumed(self):
        """BANKNIFTY's ladder is 100 wide, and near-the-money means 200 either side."""
        rows = [chain_row(strike=strike, spot=57000.0)
                for strike in (56800.0, 56900.0, 57000.0, 57100.0, 57200.0)]
        self.assertEqual(spreads._strike_step(rows), 100.0)
        self.assertEqual(len(tradeable(rows)), 5)
        self.assertEqual(len(tradeable(rows + [chain_row(strike=57400.0, spot=57000.0)])), 5)

    def test_an_empty_recording_measures_nothing_rather_than_failing(self):
        self.assertEqual(tradeable([]), [])


class ReadingTheNumbersBack(unittest.TestCase):

    def test_the_upper_quartile_is_reported_beside_the_median(self):
        """A scalper does not get the median: entries cluster in the fast moves."""
        found = overall(tradeable(a_days_ladder()))
        self.assertEqual(found["legs"], 5)
        self.assertEqual(found["median"], 0.28)
        self.assertEqual(found["p75"], 0.31)
        self.assertEqual(found["worst"], 0.44)

    def test_the_first_fifteen_minutes_are_bucketed_on_their_own(self):
        """A different market from eleven o'clock, and worth seeing apart."""
        self.assertEqual(spreads._bucket(f"{DAY}T09:16:00"), "09:15-09:30")
        self.assertEqual(spreads._bucket(f"{DAY}T09:29:59"), "09:15-09:30")
        self.assertEqual(spreads._bucket(f"{DAY}T09:30:00"), "09:30-10:00")
        self.assertEqual(spreads._bucket(f"{DAY}T11:20:00"), "11:00-11:30")
        self.assertEqual(spreads._bucket(f"{DAY}T15:29:00"), "15:00-15:30")

    def test_the_day_is_reported_by_half_hour(self):
        rows = a_days_ladder(time="09:20:00") + a_days_ladder(time="11:20:00")
        found = spreads.by_time(tradeable(rows))
        self.assertEqual(sorted(found), ["09:15-09:30", "11:00-11:30"])
        self.assertEqual(found["09:15-09:30"]["legs"], 5)

    def test_a_measurement_counts_what_was_recorded_and_what_was_usable(self):
        """Both numbers, because the gap between them is the point."""
        class FakeStore:
            def load_range(self, stream, symbol, start, end):
                return a_days_ladder() + [chain_row(time="21:38:12")]

        found = spreads.measure("nifty", store=FakeStore())
        self.assertEqual(found["symbol"], "NIFTY")
        self.assertEqual(found["records"], 6)
        self.assertEqual(found["tradeable"], 5)
        self.assertEqual(found["sessions"], [DAY])


if __name__ == "__main__":
    unittest.main()
