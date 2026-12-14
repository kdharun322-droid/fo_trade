"""The route Kite redirects to, and why it must build its own client.

/api/kite-callback used to assume the browser had passed through
/api/kite-login in this same process, which is the one path that assigns the
module-level `kite`. `./fo auth refresh` opens Kite's login URL directly, so
it never does.

The failure was quiet and expensive. Kite redirects here whoever started the
login, so with the desk running the request token arrived at this route rather
than at the refresh helper's own listener, which could not bind the port the
desk already held. The route then raised AttributeError on a None, returned
400, and the token -- single use, good for a few minutes -- was gone. The
helper sat waiting for a paste with no way to say that the thing it was
waiting for had just been dropped by its own backend.

So the two things worth holding down are: the client gets built when there
isn't one, and the token that comes back gets written to disk rather than
living only in this process's memory.

Nothing here writes a .env: write_token is patched at the name the route
imports it under.
"""

import logging
import unittest
from unittest import mock

import app as desk


A_REQUEST_TOKEN = "single_use_and_expiring"
AN_ACCESS_TOKEN = "todays_access_token"
A_USER = "AB1234"


class TheKiteCallback(unittest.TestCase):

    def setUp(self):
        self.client = desk.app.test_client()
        self._was = desk.kite
        desk.kite = None
        self.addCleanup(self._restore)

        self.exchange = mock.Mock()
        self.exchange.generate_session.return_value = {
            "access_token": AN_ACCESS_TOKEN, "user_id": A_USER}

    def _restore(self):
        desk.kite = self._was

    def quietly(self):
        """The route logs the exception on the way out; a test need not see it.

        _fail() calls logging.exception, which is right in the desk and noise
        in a run that is deliberately provoking the failure.
        """
        was = logging.getLogger().manager.disable
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, was)

    def call(self, request_token=A_REQUEST_TOKEN, built=None):
        """Hit the route with the Kite client and the token writer stubbed."""
        self.stored = mock.Mock(return_value="/sandbox/.env")
        with mock.patch.object(desk, "KiteConnect",
                               return_value=built or self.exchange) as factory, \
                mock.patch.object(desk, "credential", side_effect=lambda *names: "a_credential"), \
                mock.patch("agent.auth.write_token", self.stored):
            self.factory = factory
            return self.client.get(f"/api/kite-callback?request_token={request_token}")

    def test_the_redirect_is_answered_even_though_nobody_logged_in_here(self):
        """The regression, stated as the status code it used to return.

        `kite` is None because the browser went straight to Kite's login URL,
        which is exactly what ./fo auth refresh does.
        """
        self.assertIsNone(desk.kite)
        answer = self.call()
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(answer.get_json()["status"], "authenticated")

    def test_a_client_is_built_when_there_is_not_one(self):
        self.call()
        self.factory.assert_called_once()
        self.assertIsNotNone(desk.kite)

    def test_the_request_token_is_actually_exchanged(self):
        """A request token is single use and expires within minutes."""
        self.call()
        self.exchange.generate_session.assert_called_once()
        self.assertEqual(self.exchange.generate_session.call_args[0][0], A_REQUEST_TOKEN)

    def test_the_access_token_is_written_down_rather_than_only_remembered(self):
        """Holding it in memory meant a restart lost the session, and the
        recorder, which reads .env, never saw it at all."""
        self.call()
        self.stored.assert_called_once_with(AN_ACCESS_TOKEN)

    def test_the_answer_says_who_logged_in_and_that_it_was_stored(self):
        body = self.call().get_json()
        self.assertEqual(body["user_id"], A_USER)
        self.assertTrue(body["stored"])

    def test_the_session_is_set_on_the_client_the_desk_goes_on_using(self):
        self.call()
        self.exchange.set_access_token.assert_called_once_with(AN_ACCESS_TOKEN)

    def test_a_client_already_built_by_the_login_route_is_reused(self):
        """Going through /api/kite-login first must not build a second one."""
        existing = mock.Mock()
        existing.generate_session.return_value = {
            "access_token": AN_ACCESS_TOKEN, "user_id": A_USER}
        desk.kite = existing
        self.call()
        self.factory.assert_not_called()
        existing.generate_session.assert_called_once()

    def test_a_failed_exchange_answers_with_the_reason_and_stores_nothing(self):
        self.quietly()
        broken = mock.Mock()
        broken.generate_session.side_effect = Exception("Token is invalid or has expired.")
        answer = self.call(built=broken)
        self.assertEqual(answer.status_code, 400)
        self.assertIn("expired", answer.get_json()["error"])
        self.stored.assert_not_called()

    def test_a_redirect_carrying_no_token_fails_rather_than_storing_nothing(self):
        self.quietly()
        broken = mock.Mock()
        broken.generate_session.side_effect = Exception("`request_token` is required.")
        answer = self.call(request_token="", built=broken)
        self.assertEqual(answer.status_code, 400)
        self.stored.assert_not_called()


if __name__ == "__main__":
    unittest.main()
