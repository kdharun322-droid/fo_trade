"""Getting today's Kite token, including when the desk takes the redirect.

Kite redirects to port 5001 whoever started the login. With the desk running
it is the desk that receives the request token: /api/kite-callback does the
exchange and calls write_token, and `./fo auth refresh` never sees the
redirect at all, because it cannot bind a port the desk already holds. It used
to sit asking for a paste that was no longer needed, with no way to tell that
the login had already worked.

So when the port is busy, the helper watches the token file instead of giving
up on it -- and the thing it watches for is a token that is both different
from the one it started with and actually opens a session. Either half alone
is wrong: an unchanged token means nothing has happened yet, and a changed one
that does not work means the exchange failed.

Nothing here writes a .env. `write_token` replaces that file wholesale, and on
this machine the real one holds a live token for a real-money account, so
every test below patches the seam rather than the file. The runner repoints
agent.ENV_FILE at a sandbox as well; tests/test_safety.py asserts it.
"""

import unittest
from unittest import mock

from agent import auth


A_WORKING_TOKEN = "fresh_token_the_desk_stored"
AN_ACCESS_TOKEN = "todays_access_token"
A_REQUEST_TOKEN = "single_use_and_expiring"
THE_OLD_TOKEN = "yesterdays_token"
A_USER = "AB1234"


class InstantClock:
    """Stands in for auth's one-second poll, so a timeout elapses at once.

    _await_stored_token waits on a fresh threading.Event each pass, which is
    how it sleeps. Counting the passes here lets a test say "it returned
    promptly" as a number rather than as a wall-clock measurement that would
    make the suite slow and flaky in equal measure.
    """

    def __init__(self):
        self.passes = 0

    def Event(self):
        return self

    def wait(self, seconds):
        self.passes += 1
        return False


class AwaitingAStoredTokenTestCase(unittest.TestCase):

    def watch(self, tokens, works=True, previous=THE_OLD_TOKEN, timeout=10):
        """Run the wait against a file that reads back these tokens in turn.

        The last value repeats, so a short list describes "and then it stayed
        like that" without having to pad it out to the timeout.
        """
        self.clock = InstantClock()
        reads = list(tokens)

        def stored_token():
            return reads.pop(0) if len(reads) > 1 else reads[0]

        self.works = mock.Mock(side_effect=lambda token: (works, A_USER if works else None))
        with mock.patch.object(auth, "threading", self.clock), \
                mock.patch.object(auth, "_stored_token", side_effect=stored_token), \
                mock.patch.object(auth, "_token_works", self.works):
            return auth._await_stored_token(previous, timeout=timeout)


class WatchingForATokenTheDeskStored(AwaitingAStoredTokenTestCase):

    def test_a_token_landing_mid_wait_gives_back_who_logged_in(self):
        found = self.watch([THE_OLD_TOKEN, THE_OLD_TOKEN, A_WORKING_TOKEN])
        self.assertEqual(found, A_USER)

    def test_a_token_landing_mid_wait_is_not_waited_out_to_the_timeout(self):
        """It returns on the pass that finds it, not when the clock runs down."""
        self.watch([THE_OLD_TOKEN, THE_OLD_TOKEN, A_WORKING_TOKEN], timeout=60)
        self.assertEqual(self.clock.passes, 3)

    def test_the_token_it_started_with_is_not_mistaken_for_a_new_one(self):
        """Nothing has happened yet. The desk has not been through the callback."""
        found = self.watch([THE_OLD_TOKEN], timeout=5)
        self.assertIsNone(found)
        self.assertEqual(self.clock.passes, 5)
        self.works.assert_not_called()

    def test_a_changed_token_that_does_not_work_is_refused(self):
        """The desk reached the callback and the exchange failed.

        Returning here would report a successful login and leave the desk
        holding a token that opens nothing.
        """
        found = self.watch([A_WORKING_TOKEN], works=False, timeout=5)
        self.assertIsNone(found)
        self.assertEqual(self.clock.passes, 5)
        self.assertTrue(self.works.called)

    def test_an_empty_token_file_is_not_a_new_token(self):
        found = self.watch([None], timeout=4)
        self.assertIsNone(found)
        self.works.assert_not_called()

    def test_a_token_that_works_only_once_it_has_settled_is_still_caught(self):
        """The file is rewritten before the exchange finishes often enough to matter."""
        self.clock = InstantClock()
        reads = [THE_OLD_TOKEN, A_WORKING_TOKEN, A_WORKING_TOKEN]
        answers = [(False, None), (True, A_USER)]
        with mock.patch.object(auth, "threading", self.clock), \
                mock.patch.object(auth, "_stored_token",
                                  side_effect=lambda: reads.pop(0) if len(reads) > 1 else reads[0]), \
                mock.patch.object(auth, "_token_works",
                                  side_effect=lambda token: answers.pop(0) if answers else (True, A_USER)):
            self.assertEqual(auth._await_stored_token(THE_OLD_TOKEN, timeout=10), A_USER)
        self.assertEqual(self.clock.passes, 3)

    def test_starting_from_no_token_at_all_still_catches_the_first_one(self):
        """A machine being set up has no previous token to differ from."""
        found = self.watch([None, A_WORKING_TOKEN], previous=None)
        self.assertEqual(found, A_USER)


class AskingWhetherTheStoredTokenWorks(unittest.TestCase):
    """Quiet on purpose: a failure here is the normal case, not news."""

    def test_a_token_that_opens_a_session_answers_with_the_user(self):
        client = mock.Mock()
        client.profile.return_value = {"user_id": A_USER}
        with mock.patch.object(auth, "_credentials", return_value=("key", "secret")), \
                mock.patch("kiteconnect.KiteConnect", return_value=client):
            self.assertEqual(auth._token_works("a_token"), (True, A_USER))

    def test_a_session_without_a_user_id_still_counts_as_working(self):
        client = mock.Mock()
        client.profile.return_value = {}
        with mock.patch.object(auth, "_credentials", return_value=("key", "secret")), \
                mock.patch("kiteconnect.KiteConnect", return_value=client):
            self.assertEqual(auth._token_works("a_token"), (True, "unknown"))

    def test_a_token_kite_rejects_answers_no_without_raising(self):
        client = mock.Mock()
        client.profile.side_effect = Exception("Incorrect `api_key` or `access_token`")
        with mock.patch.object(auth, "_credentials", return_value=("key", "secret")), \
                mock.patch("kiteconnect.KiteConnect", return_value=client):
            self.assertEqual(auth._token_works("a_token"), (False, None))

    def test_no_api_key_means_no_and_nothing_is_asked_of_kite(self):
        with mock.patch.object(auth, "_credentials", return_value=(None, None)), \
                mock.patch("kiteconnect.KiteConnect") as built:
            self.assertEqual(auth._token_works("a_token"), (False, None))
        built.assert_not_called()

    def test_no_token_means_no_and_nothing_is_asked_of_kite(self):
        with mock.patch.object(auth, "_credentials", return_value=("key", "secret")), \
                mock.patch.object(auth, "_stored_token", return_value=None), \
                mock.patch("kiteconnect.KiteConnect") as built:
            self.assertEqual(auth._token_works(), (False, None))
        built.assert_not_called()

    def test_it_falls_back_to_the_stored_token_when_given_none(self):
        client = mock.Mock()
        client.profile.return_value = {"user_id": A_USER}
        with mock.patch.object(auth, "_credentials", return_value=("key", "secret")), \
                mock.patch.object(auth, "_stored_token", return_value="from_the_file"), \
                mock.patch("kiteconnect.KiteConnect", return_value=client) as built:
            self.assertEqual(auth._token_works(), (True, A_USER))
        built.return_value.set_access_token.assert_called_once_with("from_the_file")

    def test_it_never_prints_whatever_the_answer_is(self):
        """refresh() calls this to decide whether there is anything to do."""
        import io
        import contextlib

        client = mock.Mock()
        client.profile.side_effect = Exception("rejected")
        said = io.StringIO()
        with contextlib.redirect_stdout(said), \
                mock.patch.object(auth, "_credentials", return_value=("key", "secret")), \
                mock.patch("kiteconnect.KiteConnect", return_value=client):
            auth._token_works("a_token")
        self.assertEqual(said.getvalue(), "")


class RefreshingWhenThereIsNothingToDo(unittest.TestCase):
    """The token lasts a trading day, so a second run has nothing to get."""

    def refresh(self, working, force=False):
        """Run refresh() with every way out of the building stubbed shut."""
        self.opened = mock.Mock()
        self.bounced = mock.Mock()
        answer = (working, A_USER) if working else (False, None)
        with mock.patch.object(auth, "_credentials", return_value=("key", "secret")), \
                mock.patch.object(auth, "_stored_token", return_value=THE_OLD_TOKEN), \
                mock.patch.object(auth, "_token_works", return_value=answer), \
                mock.patch.object(auth, "restart_recorder", self.bounced), \
                mock.patch.object(auth.webbrowser, "open", self.opened), \
                mock.patch.object(auth, "_catch_redirect", return_value=None), \
                mock.patch.object(auth, "_await_stored_token", return_value=None), \
                mock.patch.object(auth, "_request_token_by_hand", return_value=None), \
                mock.patch("kiteconnect.KiteConnect"), \
                mock.patch("sys.stdout"):
            return auth.refresh(open_browser=True, force=force)

    def test_a_token_that_already_works_ends_the_refresh_there(self):
        """Opening the browser anyway reads as though the first run had failed."""
        self.assertTrue(self.refresh(working=True))
        self.opened.assert_not_called()

    def test_forcing_it_sends_you_to_the_login_even_so(self):
        self.refresh(working=True, force=True)
        self.opened.assert_called_once()

    def test_a_token_that_no_longer_works_sends_you_to_the_login(self):
        self.assertFalse(self.refresh(working=False))
        self.opened.assert_called_once()

    def test_a_refresh_that_had_nothing_to_do_does_not_bounce_the_recorder(self):
        """It reads the token from the file now, so there is nothing to restart.

        The justification in restart_recorder's own docstring -- that the
        recorder reads .env once at import -- stopped being true at bb9f553.
        """
        for working in (True, False):
            self.refresh(working=working)
            self.bounced.assert_not_called()

    def test_a_caught_redirect_is_exchanged_and_the_token_written_down(self):
        """The ordinary successful refresh: this helper caught the redirect itself."""
        exchange = mock.Mock()
        exchange.login_url.return_value = "https://kite.zerodha.com/connect/login"
        exchange.generate_session.return_value = {"access_token": AN_ACCESS_TOKEN,
                                                  "user_id": A_USER}
        with mock.patch.object(auth, "_credentials", return_value=("key", "secret")), \
                mock.patch.object(auth, "_stored_token", return_value=THE_OLD_TOKEN), \
                mock.patch.object(auth, "_token_works", return_value=(False, None)), \
                mock.patch.object(auth, "_catch_redirect", return_value=A_REQUEST_TOKEN), \
                mock.patch.object(auth, "write_token") as wrote, \
                mock.patch.object(auth, "restart_recorder") as bounced, \
                mock.patch("kiteconnect.KiteConnect", return_value=exchange), \
                mock.patch("sys.stdout"):
            self.assertTrue(auth.refresh(open_browser=False))
        exchange.generate_session.assert_called_once()
        self.assertEqual(exchange.generate_session.call_args[0][0], A_REQUEST_TOKEN)
        wrote.assert_called_once_with(AN_ACCESS_TOKEN)
        # Nothing to restart: a running recorder and desk read the file.
        bounced.assert_not_called()

    def test_an_exchange_that_fails_writes_nothing_and_says_why(self):
        """A request token is single-use and expires within minutes."""
        exchange = mock.Mock()
        exchange.login_url.return_value = "https://kite.zerodha.com/connect/login"
        exchange.generate_session.side_effect = Exception("Token is invalid or has expired.")
        with mock.patch.object(auth, "_credentials", return_value=("key", "secret")), \
                mock.patch.object(auth, "_stored_token", return_value=THE_OLD_TOKEN), \
                mock.patch.object(auth, "_token_works", return_value=(False, None)), \
                mock.patch.object(auth, "_catch_redirect", return_value=A_REQUEST_TOKEN), \
                mock.patch.object(auth, "write_token") as wrote, \
                mock.patch.object(auth, "restart_recorder") as bounced, \
                mock.patch("kiteconnect.KiteConnect", return_value=exchange), \
                mock.patch("sys.stdout"):
            self.assertFalse(auth.refresh(open_browser=False))
        wrote.assert_not_called()
        bounced.assert_not_called()

    def test_without_a_key_and_secret_nothing_is_opened_or_changed(self):
        """The secret is needed for the exchange; it is not the access token."""
        opened = mock.Mock()
        with mock.patch.object(auth, "_credentials", return_value=(None, None)), \
                mock.patch.object(auth.webbrowser, "open", opened), \
                mock.patch("sys.stdout"):
            self.assertFalse(auth.refresh(open_browser=True))
        opened.assert_not_called()

    def test_the_desk_catching_the_redirect_counts_as_a_successful_refresh(self):
        """Port busy, nothing caught here, but the token file moved anyway."""
        with mock.patch.object(auth, "_credentials", return_value=("key", "secret")), \
                mock.patch.object(auth, "_stored_token", return_value=THE_OLD_TOKEN), \
                mock.patch.object(auth, "_token_works", return_value=(False, None)), \
                mock.patch.object(auth, "_catch_redirect", return_value=None), \
                mock.patch.object(auth, "_await_stored_token", return_value=A_USER) as waited, \
                mock.patch.object(auth, "_request_token_by_hand") as pasted, \
                mock.patch.object(auth, "restart_recorder") as bounced, \
                mock.patch.object(auth.webbrowser, "open"), \
                mock.patch("kiteconnect.KiteConnect"), \
                mock.patch("sys.stdout"):
            self.assertTrue(auth.refresh(open_browser=False))
        waited.assert_called_once_with(THE_OLD_TOKEN)
        pasted.assert_not_called()
        bounced.assert_not_called()

    def test_only_when_the_file_never_moves_are_you_asked_to_paste(self):
        with mock.patch.object(auth, "_credentials", return_value=("key", "secret")), \
                mock.patch.object(auth, "_stored_token", return_value=THE_OLD_TOKEN), \
                mock.patch.object(auth, "_token_works", return_value=(False, None)), \
                mock.patch.object(auth, "_catch_redirect", return_value=None), \
                mock.patch.object(auth, "_await_stored_token", return_value=None), \
                mock.patch.object(auth, "_request_token_by_hand", return_value=None) as pasted, \
                mock.patch.object(auth.webbrowser, "open"), \
                mock.patch("kiteconnect.KiteConnect"), \
                mock.patch("sys.stdout"):
            self.assertFalse(auth.refresh(open_browser=False))
        pasted.assert_called_once()


class WritingTheTokenDown(unittest.TestCase):
    """Into a sandbox file, never into the .env this machine is trading on."""

    def setUp(self):
        import tempfile
        self.folder = tempfile.mkdtemp(prefix="fo-auth-")
        self.env_file = __import__("pathlib").Path(self.folder) / ".env"

    def test_the_token_line_is_replaced_and_every_other_line_left_alone(self):
        self.env_file.write_text("ZERODHA_API_KEY=abc\n"
                                 f"{auth.TOKEN_KEY}=old\n"
                                 "DAILY_LOSS_CAP=5000\n")
        with mock.patch.dict("os.environ", {}, clear=False):
            auth.write_token("brand_new", env_file=self.env_file)
        self.assertEqual(self.env_file.read_text().splitlines(),
                         ["ZERODHA_API_KEY=abc",
                          f"{auth.TOKEN_KEY}=brand_new",
                          "DAILY_LOSS_CAP=5000"])

    def test_a_file_without_a_token_line_gains_one(self):
        self.env_file.write_text("ZERODHA_API_KEY=abc\n")
        with mock.patch.dict("os.environ", {}, clear=False):
            auth.write_token("brand_new", env_file=self.env_file)
        self.assertIn(f"{auth.TOKEN_KEY}=brand_new", self.env_file.read_text())

    def test_the_credentials_file_is_readable_by_nobody_else(self):
        self.env_file.write_text(f"{auth.TOKEN_KEY}=old\n")
        with mock.patch.dict("os.environ", {}, clear=False):
            auth.write_token("brand_new", env_file=self.env_file)
        self.assertEqual(self.env_file.stat().st_mode & 0o077, 0)

    def test_no_half_written_file_is_left_where_the_env_belongs(self):
        """It is written aside and renamed, so an interruption cannot lock you out."""
        self.env_file.write_text(f"{auth.TOKEN_KEY}=old\n")
        with mock.patch.dict("os.environ", {}, clear=False), \
                mock.patch("pathlib.Path.replace", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                auth.write_token("brand_new", env_file=self.env_file)
        self.assertEqual(self.env_file.read_text(), f"{auth.TOKEN_KEY}=old\n")


if __name__ == "__main__":
    unittest.main()
