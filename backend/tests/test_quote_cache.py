"""One question to Kite, however many places ask it at once.

Kite allows one quote request a second and three historical ones. A single
refresh of the desk asks for the same handful of instruments from five
different places -- the signal, the scan, the chain, the order ticket, the
position monitor -- and each of those used to be its own request, one per
instrument. That is how "Too many requests" arrives, and it arrives worst
exactly when the market is busy and the screen matters.

Two separate claims are pinned here, and they fail differently:

  * identical asks inside the window share one answer, so the request count
    stops scaling with the number of callers;
  * the window is short, so a scalping desk is never shown a stale price.

Everything runs against a stub client that counts, so a test can state the
request count as an assertion rather than an aspiration.
"""

import threading
import time
import unittest
from unittest import mock

import pandas as pd

import data_fetcher


KEYS = ["NFO:NIFTY26D1125650PE", "NFO:NIFTY26D1125700CE", "NSE:NIFTY 50"]


class CountingKite:
    """Answers quote() and records every call, slowly enough to overlap."""

    def __init__(self, delay=0.0, rate_limit_once=False):
        self.calls = []
        self.delay = delay
        self.rate_limit_once = rate_limit_once

    def quote(self, keys):
        self.calls.append(list(keys))
        if self.rate_limit_once and len(self.calls) == 1:
            raise Exception("Too many requests")
        if self.delay:
            time.sleep(self.delay)
        return {key: {"last_price": 100.0 + index, "oi": 1000, "volume": 500}
                for index, key in enumerate(keys)}

    @property
    def requests(self):
        return len(self.calls)


def a_frame(symbol):
    return pd.DataFrame({"Close": [1.0, 2.0, 3.0], "Open": [1.0, 2.0, 3.0]})


class CountingHistory:
    """Stands in for the fetch underneath fetch_history's cache."""

    def __init__(self, delay=0.0):
        self.calls = []
        self.delay = delay

    def __call__(self, symbol, period="3mo", interval="1d"):
        self.calls.append((symbol, period, interval))
        if self.delay:
            time.sleep(self.delay)
        return a_frame(symbol)

    @property
    def requests(self):
        return len(self.calls)


class QuoteCacheTestCase(unittest.TestCase):
    """Every test starts with an empty cache; module state outlives a test."""

    def setUp(self):
        data_fetcher._quote_cache.clear()
        data_fetcher._history_cache.clear()

    tearDown = setUp

    def age_the_quotes(self, by=None):
        """Push every cached quote back past the window, without sleeping."""
        by = data_fetcher.QUOTE_TTL_SECONDS + 1 if by is None else by
        for key, (stamp, value) in list(data_fetcher._quote_cache.items()):
            data_fetcher._quote_cache[key] = (stamp - by, value)


class AskingKiteForQuotes(QuoteCacheTestCase):

    def test_the_same_question_asked_twice_is_asked_of_kite_once(self):
        client = CountingKite()
        with mock.patch.object(data_fetcher, "_kite_client", return_value=client):
            first = data_fetcher.quote_keys(KEYS)
            second = data_fetcher.quote_keys(KEYS)
        self.assertEqual(client.requests, 1)
        self.assertEqual(first, second)

    def test_six_callers_at_once_still_only_ask_kite_once(self):
        """The scan, the signal, the chain, the ticket and the monitor, together.

        Six concurrent scans asking for the same chain used to send six
        identical requests in the same instant, which is precisely the shape
        the rate limiter rejects.
        """
        client = CountingKite(delay=0.05)
        answers = []
        barrier = threading.Barrier(6)

        def ask():
            barrier.wait()
            answers.append(data_fetcher.quote_keys(KEYS))

        with mock.patch.object(data_fetcher, "_kite_client", return_value=client):
            threads = [threading.Thread(target=ask) for _ in range(6)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

        self.assertEqual(client.requests, 1)
        self.assertEqual(len(answers), 6)
        for answer in answers:
            self.assertEqual(sorted(answer), sorted(KEYS))

    def test_everything_missing_goes_in_one_batched_call_not_one_per_leg(self):
        """A chain is 120 contracts. That is one request, or it is 120."""
        client = CountingKite()
        keys = [f"NFO:NIFTY26D11{strike}CE" for strike in range(25000, 26200, 50)]
        with mock.patch.object(data_fetcher, "_kite_client", return_value=client):
            found = data_fetcher.quote_keys(keys)
        self.assertEqual(client.requests, 1)
        self.assertEqual(client.calls[0], keys)
        self.assertEqual(len(found), len(keys))

    def test_only_what_is_genuinely_missing_is_asked_for(self):
        client = CountingKite()
        with mock.patch.object(data_fetcher, "_kite_client", return_value=client):
            data_fetcher.quote_keys(KEYS[:2])
            found = data_fetcher.quote_keys(KEYS)
        self.assertEqual(client.requests, 2)
        self.assertEqual(client.calls[1], [KEYS[2]])
        self.assertEqual(sorted(found), sorted(KEYS))

    def test_the_same_key_asked_for_twice_in_one_call_is_asked_once(self):
        client = CountingKite()
        with mock.patch.object(data_fetcher, "_kite_client", return_value=client):
            data_fetcher.quote_keys([KEYS[0], KEYS[0], KEYS[1], "", None, KEYS[0]])
        self.assertEqual(client.calls[0], [KEYS[0], KEYS[1]])

    def test_a_price_older_than_the_window_is_fetched_again(self):
        """The window is short on purpose: this is a scalping desk."""
        client = CountingKite()
        with mock.patch.object(data_fetcher, "_kite_client", return_value=client):
            data_fetcher.quote_keys(KEYS)
            self.age_the_quotes()
            data_fetcher.quote_keys(KEYS)
        self.assertEqual(client.requests, 2)

    def test_a_price_is_held_for_seconds_rather_than_minutes(self):
        """A price held longer than a breath is a different kind of wrong."""
        self.assertGreater(data_fetcher.QUOTE_TTL_SECONDS, 0)
        self.assertLessEqual(data_fetcher.QUOTE_TTL_SECONDS, 5.0)

    def test_asking_for_nothing_asks_kite_nothing(self):
        client = CountingKite()
        with mock.patch.object(data_fetcher, "_kite_client", return_value=client):
            self.assertEqual(data_fetcher.quote_keys([]), {})
            self.assertEqual(data_fetcher.quote_keys(["", None]), {})
        self.assertEqual(client.requests, 0)

    def test_with_no_credentials_there_is_nothing_to_ask_and_no_exception(self):
        """Which is how the whole suite runs, and how the desk runs unauthenticated."""
        with mock.patch.object(data_fetcher, "_kite_client", return_value=None):
            self.assertEqual(data_fetcher.quote_keys(KEYS), {})

    def test_a_rate_limit_is_retried_once_after_a_pause(self):
        """The limit is per second and the pause outlasts it."""
        client = CountingKite(rate_limit_once=True)
        with mock.patch.object(data_fetcher, "_kite_client", return_value=client), \
                mock.patch("time.sleep") as slept:
            found = data_fetcher.quote_keys(KEYS)
        self.assertEqual(client.requests, 2)
        self.assertEqual(sorted(found), sorted(KEYS))
        slept.assert_called_once_with(data_fetcher.RATE_LIMIT_PAUSE)

    def test_any_other_failure_is_raised_rather_than_retried(self):
        """A bad token is not a rate limit, and retrying it just wastes a second."""
        client = CountingKite()
        client.quote = mock.Mock(side_effect=Exception("Incorrect `api_key` or `access_token`"))
        with mock.patch.object(data_fetcher, "_kite_client", return_value=client):
            with self.assertRaises(Exception):
                data_fetcher.quote_keys(KEYS)
        self.assertEqual(client.quote.call_count, 1)

    def test_warming_the_quotes_swallows_a_failure(self):
        """It is an optimisation; a broken one must not take the caller down."""
        client = CountingKite()
        client.quote = mock.Mock(side_effect=Exception("Incorrect `api_key`"))
        with mock.patch.object(data_fetcher, "_kite_client", return_value=client):
            self.assertEqual(data_fetcher.warm_quotes(KEYS), {})


class AskingKiteForHistory(QuoteCacheTestCase):

    def test_the_same_bars_asked_for_twice_are_fetched_once(self):
        fetch = CountingHistory()
        with mock.patch.object(data_fetcher, "_fetch_history", fetch):
            data_fetcher.fetch_history("NIFTY", "5d", "5m")
            data_fetcher.fetch_history("NIFTY", "5d", "5m")
        self.assertEqual(fetch.requests, 1)

    def test_concurrent_callers_wait_for_one_fetch_rather_than_racing(self):
        """The second caller waits on the lock and finds the result already there.

        This is the scan, the signal and the monitor all asking for the same
        underlying's bars inside the same moment -- which is how "Too many
        requests" turned up on a scan.
        """
        fetch = CountingHistory(delay=0.05)
        barrier = threading.Barrier(5)
        results = []

        def ask():
            barrier.wait()
            results.append(data_fetcher.fetch_history("NIFTY", "5d", "5m"))

        with mock.patch.object(data_fetcher, "_fetch_history", fetch):
            threads = [threading.Thread(target=ask) for _ in range(5)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

        self.assertEqual(fetch.requests, 1)
        self.assertEqual(len(results), 5)

    def test_a_different_period_or_interval_is_a_different_question(self):
        fetch = CountingHistory()
        with mock.patch.object(data_fetcher, "_fetch_history", fetch):
            data_fetcher.fetch_history("NIFTY", "5d", "5m")
            data_fetcher.fetch_history("NIFTY", "60d", "5m")
            data_fetcher.fetch_history("NIFTY", "5d", "1d")
            data_fetcher.fetch_history("BANKNIFTY", "5d", "5m")
        self.assertEqual(fetch.requests, 4)

    def test_the_symbol_is_read_the_same_however_it_is_typed(self):
        fetch = CountingHistory()
        with mock.patch.object(data_fetcher, "_fetch_history", fetch):
            data_fetcher.fetch_history("nifty", "5d", "5m")
            data_fetcher.fetch_history("  NIFTY  ", "5d", "5m")
        self.assertEqual(fetch.requests, 1)

    def test_bars_older_than_the_window_are_fetched_again(self):
        fetch = CountingHistory()
        with mock.patch.object(data_fetcher, "_fetch_history", fetch):
            data_fetcher.fetch_history("NIFTY", "5d", "5m")
            key = ("NIFTY", "5d", "5m")
            stamp, frame = data_fetcher._history_cache[key]
            data_fetcher._history_cache[key] = (stamp - data_fetcher.HISTORY_TTL_SECONDS - 1,
                                                frame)
            data_fetcher.fetch_history("NIFTY", "5d", "5m")
        self.assertEqual(fetch.requests, 2)

    def test_each_caller_gets_its_own_copy_to_edit(self):
        """Nobody can change the cache from underneath anyone else."""
        fetch = CountingHistory()
        with mock.patch.object(data_fetcher, "_fetch_history", fetch):
            mine = data_fetcher.fetch_history("NIFTY", "5d", "5m")
            mine["Close"] = 999.0
            yours = data_fetcher.fetch_history("NIFTY", "5d", "5m")
        self.assertEqual(fetch.requests, 1)
        self.assertNotEqual(yours["Close"].iloc[0], 999.0)

    def test_the_cache_does_not_grow_without_bound(self):
        """A scan over the F&O universe would otherwise hold every frame it saw."""
        fetch = CountingHistory()
        with mock.patch.object(data_fetcher, "_fetch_history", fetch):
            for index in range(data_fetcher.HISTORY_CACHE_MAX + 4):
                data_fetcher.fetch_history(f"SYMBOL{index}", "5d", "5m")
        self.assertLessEqual(len(data_fetcher._history_cache),
                             data_fetcher.HISTORY_CACHE_MAX)
        self.assertNotIn(("SYMBOL0", "5d", "5m"), data_fetcher._history_cache)


if __name__ == "__main__":
    unittest.main()
