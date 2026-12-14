"""The suite's own safety rail: no test can reach the live account.

fo_trade trades a real Zerodha account with real money, and `broker.py` says
it plainly -- if a call in that module succeeds, money moved or was about to.
There is no simulation seam behind it. So the thing that keeps a test run away
from the account is not a mock somewhere, it is the absence of a credential,
and that absence deserves to be asserted rather than assumed.

If any of these fail, stop and fix the runner before running anything else:
the suite is talking to the live desk.
"""

import unittest
from pathlib import Path

import broker
import credentials
import data_fetcher
import position_monitor


class NoTestCanReachTheLiveAccount(unittest.TestCase):

    def test_there_is_no_kite_client_to_be_had(self):
        """Every broker path checks for this, and this is why it is None."""
        self.assertIsNone(data_fetcher._kite_client())

    def test_no_credential_answers_under_any_of_its_names(self):
        self.assertIsNone(credentials.credential("KITE_API_KEY", "ZERODHA_API_KEY"))
        self.assertIsNone(credentials.credential("KITE_ACCESS_TOKEN",
                                                 "ZERODHA_ACCESS_TOKEN"))

    def test_asking_for_a_broker_session_raises_rather_than_connecting(self):
        with self.assertRaises(broker.BrokerError):
            broker.session()

    def test_no_env_file_on_this_machine_is_being_read(self):
        """Two belts, because one of them is somebody else's habit.

        The runner points FO_TRADE_ENV at a sandbox, so the .env sitting in
        backend/ with today's token in it is not even opened. And blanking the
        shell name suppresses the file for that name in any case, which is
        what keeps this safe if FO_TRADE_ENV is ever dropped from the runner.
        """
        real = Path(credentials.__file__).with_name(".env")
        self.assertNotEqual(credentials.ENV_PATH.resolve(), real.resolve())
        self.assertFalse(credentials.stored())

    def test_the_trading_book_being_written_to_is_not_the_real_one(self):
        """_save() writes through on every change. Not to positions.json."""
        real = Path(position_monitor.__file__).with_name("positions.json")
        self.assertNotEqual(position_monitor.STORE.resolve(), real.resolve())

    def test_the_env_file_the_auth_helper_would_rewrite_is_not_the_real_one(self):
        """write_token() replaces this file wholesale, token and all.

        agent/__init__ computes ENV_FILE at import, which happens before the
        runner can set FO_TRADE_ENV, so this is repointed by hand. If that
        ever stops happening, a test of the refresh flow overwrites the live
        desk's token and the running desk loses its session.
        """
        import agent
        from agent import auth

        real = Path(position_monitor.__file__).with_name(".env")
        self.assertNotEqual(Path(agent.ENV_FILE).resolve(), real.resolve())
        self.assertNotEqual(Path(auth.ENV_FILE).resolve(), real.resolve())

    def test_the_recorded_market_data_is_not_the_collected_history(self):
        from agent.store import Store
        real = Path(position_monitor.__file__).with_name("market_data")
        self.assertNotEqual(Store().root.resolve(), real.resolve())


if __name__ == "__main__":
    unittest.main()
