"""Hand-made fixtures: a broker book, and the seams the tests drive it through.

Nothing here talks to Kite. `broker_book` stands a fake client in front of
broker.session(), so the real broker.positions() mapping runs over rows shaped
the way Kite shapes them -- which means a test of the risk arithmetic also
exercises the mapping underneath it, rather than asserting against a book this
file invented.
"""

import contextlib
from unittest import mock


def kite_row(**overrides):
    """One row of Kite's `net` position list, with every key it really carries.

    Defaults describe a flat, uninteresting leg. Each test overrides only the
    numbers that make its point, so the row reads as the difference from
    nothing rather than as a wall of zeros.
    """
    row = {
        "tradingsymbol": "NIFTY26D1125650PE",
        "exchange": "NFO",
        "product": "NRML",
        "quantity": 0,
        "average_price": 0.0,
        "last_price": 0.0,
        "close_price": 0.0,
        "value": 0.0,
        "pnl": 0.0,
        "m2m": 0.0,
        "realised": 0.0,
        "buy_quantity": 0,
        "sell_quantity": 0,
        "buy_value": 0.0,
        "sell_value": 0.0,
    }
    row.update(overrides)
    return row


class FakeKite:
    """Just enough of a KiteConnect client to answer a positions() call."""

    def __init__(self, net, day=None):
        self._net = net
        self._day = day if day is not None else net
        self.calls = 0

    def positions(self):
        self.calls += 1
        return {"net": list(self._net), "day": list(self._day)}


@contextlib.contextmanager
def broker_book(rows, day=None):
    """Make broker.positions() read this book, and clear what caches it.

    position_monitor holds the account for a few seconds because the monitor
    polls and Kite rate-limits. A test that swapped the book without clearing
    that cache would assert against the previous test's account, so the cache
    is emptied on the way in and on the way out.
    """
    import broker
    import position_monitor

    client = FakeKite(rows, day)
    with mock.patch.object(broker, "session", return_value=client), \
            mock.patch.object(broker, "_lot_sizes", return_value={}):
        forget_account()
        try:
            yield client
        finally:
            forget_account()


def forget_account():
    import position_monitor
    position_monitor._account_cache.update({"at": 0.0, "value": None})


@contextlib.contextmanager
def empty_local_book(loss_cap=5000.0, cap_enabled=True):
    """An empty local book with a known cap, restored afterwards.

    The local book is the fallback the cap uses when there is no broker
    session, and it is module state, so a test that leaves a leg in it changes
    the answer every later test gets.
    """
    import position_monitor

    was_open = dict(position_monitor._open)
    was_closed = list(position_monitor._closed)
    was_settings = dict(position_monitor._settings)
    position_monitor._open.clear()
    position_monitor._closed = []
    position_monitor._settings.update({"loss_cap": loss_cap, "cap_enabled": cap_enabled})
    try:
        yield
    finally:
        position_monitor._open.clear()
        position_monitor._open.update(was_open)
        position_monitor._closed = was_closed
        position_monitor._settings.update(was_settings)
