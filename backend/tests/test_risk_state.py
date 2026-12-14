"""The daily cap arithmetic: what the day lost, and what is still on the table.

This is the money path. `risk_state()` decides whether the desk may open
another leg, and it is wrong in two directions that both cost real money: too
loose and the cap does not cap, too tight and the desk shuts on a loss it has
already counted once. Both have happened here, and both are pinned below.

The shape to hold on to is one line:

    worst_case = realised - committed

`realised` is the day's result so far, booked plus open. `committed` is what
the open legs would still lose if every one of them went to nothing, priced
where they are NOW. For a long book those two add up to exactly the negative
of what the book was worth when the session opened -- no more, because the
day's loss is already inside `realised`, and counting it again in `committed`
is the double-count that shut the desk early.
"""

import unittest

from tests.support import broker_book, empty_local_book, kite_row

import position_monitor


# A leg carried in from an earlier day, now well down on it. The numbers are
# the ones from the day the double-count was found: worth 85.15 at the close,
# 63.50 now, 1235 of them.
def a_carried_leg():
    return kite_row(tradingsymbol="NIFTY26D1125650PE", quantity=1235,
                    average_price=92.00, close_price=85.15, last_price=63.50,
                    pnl=-35197.50, m2m=-26737.75)


# Bought this morning, so Kite reports no close_price for it at all.
def a_leg_opened_today():
    return kite_row(tradingsymbol="NIFTY26D1125700CE", quantity=150,
                    average_price=120.00, close_price=0.0, last_price=104.25,
                    pnl=-2362.50, m2m=-2362.50)


# Illiquid: nothing has traded in it today, so there is no last_price to read.
def a_leg_that_has_not_traded():
    return kite_row(tradingsymbol="MIDCPNIFTY26D1113000PE", quantity=200,
                    average_price=70.00, close_price=90.00, last_price=0.0,
                    pnl=4000.00, m2m=0.0)


# Opened today and not traded since: neither a last price nor a close.
def a_leg_opened_today_that_has_not_traded():
    return kite_row(tradingsymbol="FINNIFTY26D1126000PE", quantity=50,
                    average_price=150.00, close_price=0.0, last_price=0.0,
                    pnl=0.0, m2m=0.0)


# Up on the day. Still has its whole premium on the table.
def a_leg_up_on_the_day():
    return kite_row(tradingsymbol="BANKNIFTY26D1157000CE", quantity=300,
                    average_price=40.00, close_price=0.0, last_price=58.75,
                    pnl=5625.00, m2m=5625.00)


# Sold, not bought. Carried, and moving against the seller.
def a_short_leg():
    return kite_row(tradingsymbol="NIFTY26D1125500PE", quantity=-75,
                    average_price=210.00, close_price=180.00, last_price=195.50,
                    pnl=1087.50, m2m=-1162.50)


# Squared off in Kite by hand, which Kite keeps in the list at quantity zero.
def a_leg_closed_by_hand_today():
    return kite_row(tradingsymbol="NIFTY26D1125600CE", quantity=0,
                    buy_value=50000.0, sell_value=53500.0,
                    realised=3500.0, pnl=3500.0, m2m=3500.0)


THE_LONG_BOOK = [a_carried_leg, a_leg_opened_today, a_leg_that_has_not_traded,
                 a_leg_opened_today_that_has_not_traded, a_leg_up_on_the_day]

# What each long leg was worth when the session opened: the close for a leg
# carried in, what was paid for one opened today.
MORNING_VALUE = 85.15 * 1235 + 120.00 * 150 + 90.00 * 200 + 150.00 * 50 + 40.00 * 300


class HowAnOpenLegIsPriced(unittest.TestCase):
    """`committed` reads last_price, then close_price, then average_price."""

    def test_a_carried_leg_is_committed_at_what_it_is_worth_now(self):
        with broker_book([a_carried_leg()]):
            self.assertEqual(position_monitor.account_day()["committed"], 78422.50)

    def test_a_carried_leg_is_not_committed_at_this_mornings_mark(self):
        """The bug: 85.15 x 1235 is this morning's value, not what is left to lose.

        Pricing it there reported 131,898 of remaining risk against a real
        105,160, and shut the desk 26,738 early -- exactly the loss already
        sitting in open_pnl.
        """
        with broker_book([a_carried_leg()]):
            self.assertNotAlmostEqual(position_monitor.account_day()["committed"],
                                      85.15 * 1235, places=2)

    def test_a_leg_opened_today_is_committed_at_its_traded_price(self):
        with broker_book([a_leg_opened_today()]):
            self.assertEqual(position_monitor.account_day()["committed"], 15637.50)

    def test_a_leg_that_has_not_traded_falls_back_to_the_days_starting_mark(self):
        """No last_price to read, so the close is the next best estimate."""
        with broker_book([a_leg_that_has_not_traded()]):
            self.assertEqual(position_monitor.account_day()["committed"], 18000.00)

    def test_a_leg_with_neither_a_last_price_nor_a_close_falls_back_to_what_was_paid(self):
        with broker_book([a_leg_opened_today_that_has_not_traded()]):
            self.assertEqual(position_monitor.account_day()["committed"], 7500.00)

    def test_a_leg_up_on_the_day_still_has_its_whole_premium_on_the_table(self):
        """Being ahead is not the same as having nothing left to lose."""
        with broker_book([a_leg_up_on_the_day()]):
            account = position_monitor.account_day()
            self.assertEqual(account["committed"], 17625.00)
            self.assertEqual(account["open_pnl"], 5625.00)

    def test_a_short_leg_is_counted_at_the_premium_taken_and_flagged_unbounded(self):
        """A short cannot be sized this way, so the figure comes with a warning."""
        with broker_book([a_short_leg()]):
            account = position_monitor.account_day()
            self.assertEqual(account["committed"], 14662.50)
            self.assertEqual(account["unbounded_legs"], 1)

    def test_only_a_short_leg_is_flagged_unbounded(self):
        with broker_book([leg() for leg in THE_LONG_BOOK]):
            self.assertEqual(position_monitor.account_day()["unbounded_legs"], 0)

    def test_a_leg_carried_in_from_an_earlier_day_is_reported_as_carried(self):
        """So the screen can say why a position showing a large loss adds nothing today."""
        with broker_book([a_carried_leg(), a_leg_opened_today()]):
            self.assertEqual(position_monitor.account_day()["carried_legs"], 1)


class TheWorstCase(unittest.TestCase):
    """realised - committed, and what it has to add up to."""

    def test_the_worst_case_is_the_mornings_value_of_the_long_book_and_no_more(self):
        """The whole invariant in one assertion.

        Every long leg contributes (what it has done today) minus (what it is
        worth now), which is minus (what it was worth this morning) however
        the leg got here -- carried, opened today, traded or not.
        """
        with empty_local_book(loss_cap=200000.0), \
                broker_book([leg() for leg in THE_LONG_BOOK]):
            state = position_monitor.risk_state()
            self.assertAlmostEqual(state["worst_case"], -MORNING_VALUE, places=2)

    def test_the_days_loss_is_counted_once_and_not_twice(self):
        """What the overstatement was, stated as the difference it made.

        Baselining `committed` at the morning mark gives a worst case that is
        worse by exactly the day's loss -- which is the loss counted once in
        open_pnl and again in the risk said to be left.
        """
        with empty_local_book(loss_cap=200000.0), \
                broker_book([leg() for leg in THE_LONG_BOOK]):
            state = position_monitor.risk_state()
            double_counted = state["open_pnl"] - MORNING_VALUE
            self.assertAlmostEqual(state["worst_case"] - double_counted,
                                   -state["open_pnl"], places=2)

    def test_the_committed_figure_is_what_the_open_legs_are_worth_now(self):
        with empty_local_book(loss_cap=200000.0), \
                broker_book([leg() for leg in THE_LONG_BOOK]):
            self.assertAlmostEqual(position_monitor.risk_state()["committed"],
                                   137185.00, places=2)

    def test_headroom_is_what_is_left_of_the_cap_after_the_worst_case(self):
        with empty_local_book(loss_cap=200000.0), \
                broker_book([leg() for leg in THE_LONG_BOOK]):
            state = position_monitor.risk_state()
            self.assertAlmostEqual(state["headroom"], 200000.0 - MORNING_VALUE, places=2)
            self.assertFalse(state["blocked"])

    def test_a_leg_that_would_breach_the_cap_is_blocked(self):
        with empty_local_book(loss_cap=200000.0), \
                broker_book([leg() for leg in THE_LONG_BOOK]):
            room = position_monitor.risk_state()["headroom"]
            self.assertTrue(position_monitor.risk_state(pending_risk=room + 1)["blocked"])
            self.assertFalse(position_monitor.risk_state(pending_risk=room - 1)["blocked"])

    def test_nothing_is_blocked_while_the_cap_is_switched_off(self):
        with empty_local_book(loss_cap=5000.0, cap_enabled=False), \
                broker_book([leg() for leg in THE_LONG_BOOK]):
            state = position_monitor.risk_state(pending_risk=1000000)
            self.assertFalse(state["blocked"])
            self.assertIn("cap is off", state["reason"])


class WhichDayTheCapMeasures(unittest.TestCase):
    """Today's result, not a carried position's whole history."""

    def test_the_cap_is_measured_against_the_day_not_a_positions_lifetime(self):
        """The carried leg is down 35,197 since it was opened and 26,738 today.

        Reading the lifetime figure shut the desk every morning for a loss
        taken weeks ago.
        """
        with empty_local_book(loss_cap=200000.0), broker_book([a_carried_leg()]):
            state = position_monitor.risk_state()
            self.assertAlmostEqual(state["open_pnl"], -26737.75, places=2)
            self.assertAlmostEqual(state["carried_pnl"], -35197.50, places=2)

    def test_a_carried_leg_that_moved_your_way_overnight_is_not_a_loss_today(self):
        """Lifetime would read this as deeply down; today it is up 4,000."""
        leg = kite_row(tradingsymbol="NIFTY26D1125650PE", quantity=200,
                       average_price=300.00, close_price=50.00, last_price=70.00,
                       pnl=-46000.00, m2m=4000.00)
        with empty_local_book(loss_cap=200000.0), broker_book([leg]):
            state = position_monitor.risk_state()
            self.assertEqual(state["open_pnl"], 4000.00)
            self.assertEqual(state["realised"], 4000.00)

    def test_realised_counts_what_was_squared_off_in_kite_by_hand(self):
        """The cap protects the account, not only the legs this app opened."""
        with empty_local_book(loss_cap=200000.0), \
                broker_book([a_leg_closed_by_hand_today(), a_leg_up_on_the_day()]):
            state = position_monitor.risk_state()
            self.assertEqual(state["booked"], 3500.00)
            self.assertEqual(state["realised"], 3500.00 + 5625.00)
            self.assertEqual(state["source"], "broker")

    def test_the_desk_is_shut_once_the_day_is_down_past_its_cap(self):
        with empty_local_book(loss_cap=5000.0), broker_book([a_carried_leg()]):
            state = position_monitor.risk_state()
            self.assertTrue(state["blocked"])
            self.assertIn("The desk is shut until tomorrow", state["reason"])


class WhenThereIsNoBrokerSession(unittest.TestCase):
    """The local book is the fallback, and says so."""

    def test_the_local_book_is_used_when_the_broker_cannot_be_reached(self):
        import broker
        from unittest import mock

        with empty_local_book(loss_cap=5000.0), \
                mock.patch.object(broker, "session", side_effect=broker.BrokerError("no session")):
            position_monitor._account_cache.update({"at": 0.0, "value": None})
            state = position_monitor.risk_state()
            self.assertEqual(state["source"], "book")
            self.assertEqual(state["committed"], 0.0)
            self.assertIsNone(position_monitor.account_day())

    def test_an_empty_local_book_reports_a_whole_day_of_room(self):
        import broker
        from unittest import mock

        with empty_local_book(loss_cap=5000.0), \
                mock.patch.object(broker, "session", side_effect=broker.BrokerError("no session")):
            position_monitor._account_cache.update({"at": 0.0, "value": None})
            self.assertEqual(position_monitor.risk_state()["headroom"], 5000.0)


class HowOftenTheAccountIsRead(unittest.TestCase):
    """Kite rate-limits, and the monitor polls."""

    def test_the_account_is_read_once_and_then_held_for_a_few_seconds(self):
        with broker_book([a_leg_up_on_the_day()]) as client:
            position_monitor.account_day()
            position_monitor.account_day()
            position_monitor.account_day()
            self.assertEqual(client.calls, 1)

    def test_forcing_a_read_goes_back_to_the_broker(self):
        with broker_book([a_leg_up_on_the_day()]) as client:
            position_monitor.account_day()
            position_monitor.account_day(force=True)
            self.assertEqual(client.calls, 2)


if __name__ == "__main__":
    unittest.main()
