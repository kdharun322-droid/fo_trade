"""The implied vol the recorder writes down, and the tenor it is solved against.

This column read quote.get("implied_volatility") for the whole of the
recorder's life. A Kite option quote has no such key -- it carries last_price,
ohlc, depth, oi, volume and the circuit limits, and nothing else -- so every
row ever written stored None: 1,260 of 1,260 when it was found. Implied vol is
one of the things published only live, with no history endpoint behind it,
which made it the one column that could not be reconstructed afterwards, and
the one being thrown away.

Two things matter about the replacement. It is solved from the recorded
premium, and it is solved against the real tenor: parsed strictly, rather than
through days_to_expiry, which answers 7 for a date it cannot read. On a screen
that is a harmless guess; in a file kept to be read back months later it is a
vol solved against the wrong tenor, stored as though it had been measured.
"""

import unittest
from datetime import date, timedelta

from agent.recorder import _implied
from options_chain import RATE, black_scholes


SPOT = 25700.0


def a_contract(strike=25650.0, option_type="PE"):
    return {"strike": strike, "instrument_type": option_type}


def in_days(days):
    return (date.today() + timedelta(days=days)).isoformat()


class SolvingTheRecordedPremium(unittest.TestCase):

    def test_a_premium_priced_at_a_known_vol_is_recorded_at_that_vol(self):
        premium = black_scholes(SPOT, 25650, 3 / 365, RATE, 0.136, "PE", floor=0)["premium"]
        found = _implied(SPOT, a_contract(), in_days(3), premium)
        self.assertAlmostEqual(found, 13.6, places=1)

    def test_the_volatility_is_recorded_as_a_percentage(self):
        """Which is how it is read and quoted, everywhere else in the project."""
        premium = black_scholes(SPOT, 25650, 3 / 365, RATE, 0.22, "PE", floor=0)["premium"]
        self.assertAlmostEqual(_implied(SPOT, a_contract(), in_days(3), premium), 22.0,
                               places=1)

    def test_a_call_and_a_put_are_each_solved_as_what_they_are(self):
        for option_type in ("CE", "PE"):
            premium = black_scholes(SPOT, 25650, 3 / 365, RATE, 0.19,
                                    option_type, floor=0)["premium"]
            found = _implied(SPOT, a_contract(option_type=option_type),
                             in_days(3), premium)
            self.assertAlmostEqual(found, 19.0, places=1, msg=option_type)

    def test_the_tenor_is_the_contracts_own_rather_than_a_guess(self):
        """The same premium on a different expiry is a different volatility.

        A premium solved against seven days when the contract had three is a
        number nobody can use, and nothing in the file would say so.
        """
        premium = black_scholes(SPOT, 25650, 3 / 365, RATE, 0.136, "PE", floor=0)["premium"]
        three_days = _implied(SPOT, a_contract(), in_days(3), premium)
        seven_days = _implied(SPOT, a_contract(), in_days(7), premium)
        self.assertNotAlmostEqual(three_days, seven_days, places=1)
        self.assertLess(seven_days, three_days)

    def test_an_expiry_that_cannot_be_read_records_nothing_rather_than_a_guess(self):
        """days_to_expiry would answer 7 here, and the row would look measured."""
        self.assertIsNone(_implied(SPOT, a_contract(), "not a date", 61.25))
        self.assertIsNone(_implied(SPOT, a_contract(), None, 61.25))

    def test_an_expiry_already_past_is_floored_rather_than_run_negative(self):
        found = _implied(SPOT, a_contract(), in_days(-5), 61.25)
        self.assertTrue(found is None or found > 0)

    def test_a_premium_at_or_under_intrinsic_records_no_measurement(self):
        """A row that says it has no measurement, rather than one that lies."""
        self.assertIsNone(_implied(SPOT, a_contract(strike=25000.0, option_type="CE"),
                                   in_days(3), 650.0))

    def test_a_missing_premium_or_spot_records_nothing(self):
        self.assertIsNone(_implied(SPOT, a_contract(), in_days(3), None))
        self.assertIsNone(_implied(SPOT, a_contract(), in_days(3), 0))
        self.assertIsNone(_implied(None, a_contract(), in_days(3), 61.25))
        self.assertIsNone(_implied(0, a_contract(), in_days(3), 61.25))

    def test_a_contract_that_makes_no_sense_records_nothing_rather_than_failing(self):
        """A recorder pass must never die on one bad row."""
        self.assertIsNone(_implied(SPOT, {"strike": "nonsense",
                                          "instrument_type": "PE"}, in_days(3), 61.25))
        self.assertIsNone(_implied(SPOT, {}, in_days(3), 61.25))

    def test_the_recorded_volatility_reprices_to_the_premium_it_came_from(self):
        """The round trip, against the same tenor the recorder used."""
        premium = 61.25
        found = _implied(SPOT, a_contract(), in_days(3), premium)
        again = black_scholes(SPOT, 25650, 3 / 365, RATE, found / 100, "PE", floor=0)
        self.assertAlmostEqual(again["premium"], premium, places=1)


if __name__ == "__main__":
    unittest.main()
