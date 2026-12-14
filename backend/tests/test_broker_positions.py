"""Reading the account: one leg at a time, and the totals built on top.

Two Kite quirks are handled here, and both are the kind that read as plausible
numbers rather than as errors.

Kite reports `realised` as zero on a flat F&O leg even when the round trip
clearly made or lost money, and puts the whole result in `unrealised`. For a
flat position there is nothing left to mark, so the honest figure is what was
sold minus what was bought.

And `m2m` is the day figure while `pnl` is the lifetime one. The daily loss
cap means the first; a position's P&L on the screen means the second. Reading
one for the other shut the desk every morning for a loss taken weeks ago.
"""

import unittest

from tests.support import FakeKite, kite_row

import broker


class OneLeg(unittest.TestCase):

    def test_a_long_leg_is_reported_as_long(self):
        leg = broker._position(kite_row(quantity=150))
        self.assertEqual(leg["side"], "LONG")

    def test_a_sold_leg_is_reported_as_short(self):
        leg = broker._position(kite_row(quantity=-75))
        self.assertEqual(leg["side"], "SHORT")

    def test_a_squared_off_leg_is_reported_as_flat(self):
        """Kite keeps it in the list at quantity zero, because its result counts."""
        self.assertEqual(broker._position(kite_row(quantity=0))["side"], "FLAT")

    def test_a_flat_legs_result_is_what_was_sold_less_what_was_bought(self):
        """Kite says realised is zero here. It plainly is not."""
        leg = broker._position(kite_row(quantity=0, realised=0.0,
                                        buy_value=50000.0, sell_value=53500.0,
                                        pnl=3500.0))
        self.assertEqual(leg["realised"], 3500.00)

    def test_a_realised_figure_kite_does_supply_is_taken_at_its_word(self):
        leg = broker._position(kite_row(quantity=0, realised=1234.50,
                                        buy_value=50000.0, sell_value=53500.0))
        self.assertEqual(leg["realised"], 1234.50)

    def test_an_open_leg_has_realised_nothing_yet(self):
        leg = broker._position(kite_row(quantity=150, buy_value=18000.0,
                                        sell_value=0.0, pnl=-2362.50))
        self.assertEqual(leg["realised"], 0.0)
        self.assertEqual(leg["unrealised"], -2362.50)

    def test_the_days_result_comes_from_m2m_not_from_lifetime_pnl(self):
        """A carried leg: down 35,197 since it was opened, 26,738 of it today."""
        leg = broker._position(kite_row(quantity=1235, close_price=85.15,
                                        last_price=63.50, pnl=-35197.50,
                                        m2m=-26737.75))
        self.assertEqual(leg["day_pnl"], -26737.75)
        self.assertEqual(leg["pnl"], -35197.50)

    def test_an_m2m_of_zero_means_nothing_has_moved_rather_than_no_answer(self):
        """A real zero, not a missing value: do not fall back to lifetime here."""
        leg = broker._position(kite_row(quantity=200, close_price=90.00,
                                        last_price=0.0, pnl=4000.00, m2m=0.0))
        self.assertEqual(leg["day_pnl"], 0.0)

    def test_a_missing_m2m_falls_back_to_lifetime_pnl(self):
        row = kite_row(quantity=200, pnl=4000.00)
        row.pop("m2m")
        self.assertEqual(broker._position(row)["day_pnl"], 4000.00)

    def test_a_leg_with_a_close_price_was_carried_in_from_an_earlier_day(self):
        self.assertTrue(broker._position(kite_row(quantity=150, close_price=85.15))["carried"])

    def test_a_leg_opened_today_has_no_close_price_and_is_not_carried(self):
        self.assertFalse(broker._position(kite_row(quantity=150, close_price=0.0))["carried"])

    def test_a_missing_number_reads_as_zero_rather_than_failing(self):
        row = kite_row(quantity=150, last_price=None, pnl="not a number")
        leg = broker._position(row)
        self.assertEqual(leg["last_price"], 0.0)
        self.assertEqual(leg["pnl"], 0.0)


class TheWholeBook(unittest.TestCase):

    def setUp(self):
        self.open_leg = kite_row(tradingsymbol="NIFTY26D1125700CE", quantity=150,
                                 pnl=-2362.50, m2m=-2362.50)
        self.carried = kite_row(tradingsymbol="NIFTY26D1125650PE", quantity=1235,
                                close_price=85.15, last_price=63.50,
                                pnl=-35197.50, m2m=-26737.75)
        self.closed = kite_row(tradingsymbol="NIFTY26D1125600CE", quantity=0,
                               buy_value=50000.0, sell_value=53500.0,
                               pnl=3500.0, m2m=3500.0)

    def book(self):
        from unittest import mock
        client = FakeKite([self.open_leg, self.carried, self.closed])
        with mock.patch.object(broker, "session", return_value=client), \
                mock.patch.object(broker, "_lot_sizes", return_value={}):
            return broker.positions()

    def test_only_the_legs_that_can_still_move_are_open(self):
        book = self.book()
        self.assertEqual(len(book["open"]), 2)
        self.assertEqual(len(book["closed"]), 1)

    def test_the_open_legs_are_shown_biggest_mover_first(self):
        self.assertEqual([leg["tradingsymbol"] for leg in self.book()["open"]],
                         ["NIFTY26D1125650PE", "NIFTY26D1125700CE"])

    def test_the_days_totals_and_the_lifetime_totals_are_both_reported(self):
        """One is what the cap means; the other is what the screen means."""
        totals = self.book()["totals"]
        self.assertEqual(totals["open_day_pnl"], -29100.25)
        self.assertEqual(totals["open_pnl"], -37560.00)
        self.assertEqual(totals["closed_day_pnl"], 3500.00)
        self.assertEqual(totals["day_pnl"], -25600.25)

    def test_the_book_counts_how_many_legs_were_carried_in(self):
        totals = self.book()["totals"]
        self.assertEqual(totals["open_legs"], 2)
        self.assertEqual(totals["carried_legs"], 1)

    def test_a_lot_size_lookup_that_fails_leaves_the_lot_unknown(self):
        """A convenience for the quantity box, not something the account needs."""
        from unittest import mock
        client = FakeKite([self.open_leg])
        with mock.patch.object(broker, "session", return_value=client), \
                mock.patch.object(broker, "_lot_sizes", side_effect=Exception("no master")):
            book = broker.positions()
        self.assertIsNone(book["open"][0]["lot_size"])

    def test_an_empty_account_reads_as_an_empty_book_rather_than_failing(self):
        from unittest import mock
        client = FakeKite([])
        with mock.patch.object(broker, "session", return_value=client), \
                mock.patch.object(broker, "_lot_sizes", return_value={}):
            book = broker.positions()
        self.assertEqual(book["open"], [])
        self.assertEqual(book["totals"]["day_pnl"], 0)


class WhenThereIsNoToken(unittest.TestCase):

    def test_the_error_names_the_command_that_fixes_it(self):
        """A message somebody can act on, not a stack trace."""
        with self.assertRaises(broker.BrokerError) as raised:
            broker.session()
        self.assertIn("./fo auth refresh", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
