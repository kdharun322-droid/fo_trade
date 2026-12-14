"""Volatility solved from the premium, and the greeks that have to follow it.

The chain used to price every leg at a flat 18% and then overwrite the premium
with the traded one, which left delta, gamma, theta and vega describing an
option nobody was quoting. Theta is where it hurt: it is the number a scalper
is racing, and at a measured 13.6% the 25650 put decays 15.98 a day against
the 21.83 the assumption showed -- 37% of decay that was not there.

So the direction of the fix is: take the premium the market set, back the vol
out of it, and recompute the greeks at that vol. Where the premium cannot be
solved -- at or below intrinsic, where bisection has no monotonic range -- say
so with iv=None rather than passing the assumption off as a measurement.
"""

import unittest
from datetime import date, timedelta
from unittest import mock

import options_chain
from options_chain import RATE, black_scholes, build_chain, implied_vol


SPOT = 25700.0
YEARS = 3 / 365


class SolvingTheVolatility(unittest.TestCase):

    def test_a_premium_priced_at_a_known_vol_solves_back_to_that_vol(self):
        """The round trip, which is the whole claim this function makes."""
        for vol in (0.08, 0.136, 0.18, 0.42, 1.10):
            for option_type in ("CE", "PE"):
                premium = black_scholes(SPOT, 25650, YEARS, RATE, vol,
                                        option_type, floor=0)["premium"]
                solved = implied_vol(SPOT, 25650, YEARS, RATE, premium, option_type)
                self.assertAlmostEqual(solved, vol, places=2,
                                       msg=f"{option_type} at {vol}")

    def test_the_solved_vol_reprices_to_the_premium_it_came_from(self):
        premium = 61.25
        solved = implied_vol(SPOT, 25650, YEARS, RATE, premium, "PE")
        again = black_scholes(SPOT, 25650, YEARS, RATE, solved, "PE", floor=0)["premium"]
        self.assertAlmostEqual(again, premium, places=1)

    def test_a_premium_at_or_below_intrinsic_will_not_solve(self):
        """Deep in the money there is no monotonic range to bisect.

        A 25000 call with the index at 25700 is worth at least 700; anything
        at or under that is not a volatility, it is an arbitrage or a stale
        print.
        """
        self.assertIsNone(implied_vol(SPOT, 25000, YEARS, RATE, 700.0, "CE", default=None))
        self.assertIsNone(implied_vol(SPOT, 25000, YEARS, RATE, 650.0, "CE", default=None))

    def test_a_premium_that_will_not_solve_hands_back_the_default_it_was_given(self):
        """Two callers want two different answers, and both are right.

        The position monitor would rather re-price at 18% than not price the
        leg at all. The chain would rather say it does not know.
        """
        self.assertEqual(implied_vol(SPOT, 25000, YEARS, RATE, 650.0, "CE"), 0.18)
        self.assertEqual(implied_vol(SPOT, 25000, YEARS, RATE, 650.0, "CE", default=0.25), 0.25)
        self.assertIsNone(implied_vol(SPOT, 25000, YEARS, RATE, 650.0, "CE", default=None))

    def test_the_position_monitors_fallback_is_still_eighteen_percent(self):
        """Nothing else in the project supplies that number any more.

        position_monitor re-prices an open leg through implied_vol without
        passing a default, so the signature's own 0.18 is the fallback the
        monitor relies on. Changing it changes how every open leg is marked.
        """
        self.assertEqual(implied_vol.__defaults__[-1], 0.18)

    def test_a_premium_of_almost_nothing_will_not_solve(self):
        """A 5 paise print on a far strike says tick size, not volatility."""
        self.assertIsNone(implied_vol(SPOT, 26500, YEARS, RATE, 0.05, "CE", default=None))

    def test_solving_is_not_floored_the_way_a_quote_is(self):
        """black_scholes floors a premium at a tradable tick; the solver must not.

        A floored price is flat in vol, and bisection on a flat function
        returns whatever the midpoint happened to be.
        """
        cheap = black_scholes(SPOT, 27000, YEARS, RATE, 0.05, "CE", floor=0)["premium"]
        self.assertLess(cheap, 0.05)
        self.assertEqual(black_scholes(SPOT, 27000, YEARS, RATE, 0.05, "CE")["premium"], 0.05)


class TakingTheGreeksThatGoWithThePremium(unittest.TestCase):
    """_marked: the premium the market set, and greeks recomputed at its vol."""

    def _model(self, strike, option_type, iv=0.18):
        return black_scholes(SPOT, strike, YEARS, RATE, iv, option_type)

    def _live(self, premium):
        return {"premium": premium, "oi": 125000, "volume": 90000,
                "tradingsymbol": "NIFTY26D1125650PE"}

    def test_the_premium_reported_is_the_one_the_market_set(self):
        marked = options_chain._marked(self._model(25650, "PE"), self._live(61.25),
                                       SPOT, 25650, YEARS, 0.18, "PE")
        self.assertEqual(marked["premium"], 61.25)

    def test_the_greeks_are_recomputed_at_the_vol_the_premium_implies(self):
        """Not left describing an option priced at the assumption."""
        marked = options_chain._marked(self._model(25650, "PE"), self._live(61.25),
                                       SPOT, 25650, YEARS, 0.18, "PE")
        solved = marked["iv"] / 100
        expected = black_scholes(SPOT, 25650, YEARS, RATE, solved, "PE")
        self.assertAlmostEqual(marked["theta"], expected["theta"], places=3)
        self.assertAlmostEqual(marked["delta"], expected["delta"], places=4)
        self.assertAlmostEqual(marked["vega"], expected["vega"], places=3)
        self.assertAlmostEqual(marked["gamma"], expected["gamma"], places=6)

    def test_theta_from_the_premium_differs_from_theta_at_the_assumption(self):
        """The 37% of decay that was not there, as a failing comparison."""
        model = self._model(25650, "PE")
        marked = options_chain._marked(model, self._live(61.25),
                                       SPOT, 25650, YEARS, 0.18, "PE")
        self.assertLess(marked["iv"], 18.0)
        self.assertLess(abs(marked["theta"]), abs(model["theta"]))

    def test_a_solved_leg_says_where_its_volatility_came_from(self):
        marked = options_chain._marked(self._model(25650, "PE"), self._live(61.25),
                                       SPOT, 25650, YEARS, 0.18, "PE")
        self.assertEqual(marked["iv_source"], "solved from the premium")

    def test_a_leg_that_will_not_solve_keeps_the_model_greeks_and_admits_it(self):
        """Deep in the money: iv is None and the source says assumed."""
        model = self._model(25000, "CE")
        marked = options_chain._marked(model, self._live(650.0),
                                       SPOT, 25000, YEARS, 0.18, "CE")
        self.assertIsNone(marked["iv"])
        self.assertEqual(marked["iv_source"], "assumed")
        self.assertEqual(marked["theta"], model["theta"])

    def test_the_open_interest_and_volume_come_through_untouched(self):
        marked = options_chain._marked(self._model(25650, "PE"), self._live(61.25),
                                       SPOT, 25650, YEARS, 0.18, "PE")
        self.assertEqual(marked["oi"], 125000)
        self.assertEqual(marked["volume"], 90000)
        self.assertEqual(marked["tradingsymbol"], "NIFTY26D1125650PE")


class TheChainAsAWhole(unittest.TestCase):
    """build_chain, with Kite's three inputs stubbed and nothing else changed."""

    # Three sessions out, so the chain's own days_to_expiry matches the tenor
    # these premiums were priced at. A fixed date in the fixture would drift
    # out of the money's way and quietly make every vol assertion meaningless.
    EXPIRY = (date.today() + timedelta(days=3)).isoformat()

    def _chain(self, premiums):
        """Build a NIFTY chain where these (strike, type) pairs have live prints."""
        live = {key: {"premium": premium, "oi": 1000, "volume": 500,
                      "tradingsymbol": f"NIFTY{int(key[0])}{key[1]}"}
                for key, premium in premiums.items()}
        spec = {"underlying": "NIFTY", "lot_size": 75, "strike_step": 50,
                "expiries": [self.EXPIRY], "source": "test"}
        with mock.patch.object(options_chain, "fetch_latest_quote",
                               return_value={"price": SPOT, "change_percent": 0.4}), \
                mock.patch.object(options_chain, "contract_spec", return_value=spec), \
                mock.patch.object(options_chain, "_live_premiums", return_value=live):
            return build_chain("NIFTY", depth=2)

    def _row(self, chain, strike):
        return next(row for row in chain["rows"] if row["strike"] == strike)

    def test_each_leg_reports_the_greeks_its_own_premium_implies(self):
        """Two strikes quoted at two different vols get two different vols.

        Under the flat assumption both printed the same iv, and both sets of
        greeks belonged to an option neither price described.
        """
        cheap = black_scholes(SPOT, 25650, 3 / 365, RATE, 0.11, "PE", floor=0)["premium"]
        dear = black_scholes(SPOT, 25750, 3 / 365, RATE, 0.26, "CE", floor=0)["premium"]
        chain = self._chain({(25650.0, "PE"): round(cheap, 2),
                             (25750.0, "CE"): round(dear, 2)})

        put = self._row(chain, 25650)["put"]
        call = self._row(chain, 25750)["call"]
        self.assertAlmostEqual(put["iv"], 11.0, places=0)
        self.assertAlmostEqual(call["iv"], 26.0, places=0)
        self.assertNotAlmostEqual(put["iv"], call["iv"], places=0)

    def test_a_legs_greeks_are_the_ones_its_reported_vol_prices(self):
        """The consistency check, run against the chain rather than the helper."""
        chain = self._chain({(25650.0, "PE"): 61.25})
        put = self._row(chain, 25650)["put"]
        years = max(chain["days_to_expiry"], 0.25) / 365
        expected = black_scholes(SPOT, 25650, years, RATE, put["iv"] / 100, "PE")
        self.assertAlmostEqual(put["theta"], expected["theta"], places=3)
        self.assertAlmostEqual(put["delta"], expected["delta"], places=4)

    def test_a_leg_with_no_live_print_stays_on_the_model(self):
        """No quote is not the same as a quote that will not solve."""
        chain = self._chain({(25650.0, "PE"): 61.25})
        untouched = self._row(chain, 25600)["put"]
        self.assertNotIn("iv", untouched)
        self.assertNotIn("tradingsymbol", untouched)

    def test_the_chain_says_whether_its_premiums_are_live_or_modelled(self):
        self.assertEqual(self._chain({(25650.0, "PE"): 61.25})["premium_source"],
                         "Kite live")
        self.assertEqual(self._chain({})["premium_source"], "Black-Scholes estimate")

    def test_the_ladder_is_centred_on_the_money(self):
        chain = self._chain({})
        self.assertEqual(chain["atm_strike"], 25700)
        self.assertEqual([row["strike"] for row in chain["rows"]],
                         [25600, 25650, 25700, 25750, 25800])
        self.assertEqual(self._row(chain, 25700)["moneyness"], "ATM")


if __name__ == "__main__":
    unittest.main()
