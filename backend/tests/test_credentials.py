"""Which value wins, and how a token refresh takes effect without a restart.

A Kite access token lasts one trading day; the desk is started once and left
running. So the environment a server booted with is a snapshot that goes stale
every single morning, and load_dotenv will not replace a variable that is
already set. Before the file was preferred, refreshing the token left every
call failing with "Incorrect `api_key` or `access_token`" until somebody
restarted the process, while /api/health cheerfully reported the broker as
connected.

This module imports nothing but `credentials` on purpose. Reading an API key
must not need pandas: `credential` used to live in the module that fetches
market data, which made a broken scientific stack into a broken login, and
`./fo auth refresh` would die on

    ValueError: numpy.dtype size changed, may indicate binary incompatibility

before it ever reached Kite. Refreshing a token is the one thing that has to
work on a machine whose dependencies are not yet right, because it is how a
new machine gets set up in the first place.
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import credentials


# Names of this suite's own invention, so the blanks ./fo test sets on the real
# credential names cannot reach in and decide the answer.
NAME = "FO_TEST_ACCESS_TOKEN"
OTHER = "FO_TEST_ALTERNATE_TOKEN"


class CredentialTestCase(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="fo-credentials-")
        self.env_file = Path(self.folder) / ".env"
        self._real_path = credentials.ENV_PATH
        credentials.ENV_PATH = self.env_file
        credentials.forget()
        self.addCleanup(self._restore)

    def _restore(self):
        credentials.ENV_PATH = self._real_path
        credentials.forget()

    def write_env(self, text, mtime=None):
        """Write the file, with a modification time we can move deliberately.

        Two writes inside the same filesystem tick can land on one mtime, which
        would make a test of the re-read pass or fail on timing rather than on
        behaviour.
        """
        self.env_file.write_text(text)
        if mtime is not None:
            os.utime(self.env_file, (mtime, mtime))
        credentials.forget()

    def environment(self, **values):
        """Set these in the shell environment, and nothing else from it."""
        return mock.patch.dict(os.environ, values, clear=False)


class WhichValueWins(CredentialTestCase):

    def test_the_file_is_preferred_over_the_shell_for_the_same_name(self):
        """This is the whole fix: a refreshed token takes effect on the next call."""
        self.write_env(f"{NAME}=from_the_file\n")
        with self.environment(**{NAME: "stale_from_the_shell"}):
            self.assertEqual(credentials.credential(NAME), "from_the_file")

    def test_the_shell_is_used_when_the_file_does_not_mention_the_name(self):
        self.write_env("SOMETHING_ELSE=x\n")
        with self.environment(**{NAME: "from_the_shell"}):
            self.assertEqual(credentials.credential(NAME), "from_the_shell")

    def test_the_shell_is_used_when_there_is_no_file_at_all(self):
        """Which is what this module did before, and still has to do."""
        credentials.ENV_PATH = Path(self.folder) / "nothing-here"
        credentials.forget()
        with self.environment(**{NAME: "from_the_shell"}):
            self.assertEqual(credentials.credential(NAME), "from_the_shell")

    def test_name_order_still_decides_between_different_names(self):
        """The file only wins over the shell for the same name, not across names."""
        self.write_env(f"{OTHER}=the_second_name\n")
        with self.environment(**{NAME: "the_first_name"}):
            self.assertEqual(credentials.credential(NAME, OTHER), "the_first_name")

    def test_a_later_name_answers_when_the_earlier_one_has_nothing(self):
        self.write_env(f"{OTHER}=the_second_name\n")
        with self.environment():
            os.environ.pop(NAME, None)
            self.assertEqual(credentials.credential(NAME, OTHER), "the_second_name")

    def test_nothing_anywhere_is_None_rather_than_an_empty_string(self):
        self.write_env("")
        with self.environment():
            os.environ.pop(NAME, None)
            self.assertIsNone(credentials.credential(NAME))

    def test_surrounding_whitespace_is_not_part_of_a_token(self):
        self.write_env(f"{NAME}=  spaced_out  \n")
        self.assertEqual(credentials.credential(NAME), "spaced_out")


class SuppressingTheFile(CredentialTestCase):
    """An empty string in the shell means "no such credential"."""

    def test_an_empty_shell_variable_hides_a_real_value_in_the_file(self):
        """How the desk runs with no broker against a real .env, and how tests do.

        Since the file now wins, deleting a variable no longer hides a
        credential sitting in .env, and something had to.
        """
        self.write_env(f"{NAME}=a_real_looking_token\n")
        with self.environment(**{NAME: ""}):
            self.assertIsNone(credentials.credential(NAME))

    def test_a_shell_variable_of_only_spaces_hides_it_too(self):
        self.write_env(f"{NAME}=a_real_looking_token\n")
        with self.environment(**{NAME: "   "}):
            self.assertIsNone(credentials.credential(NAME))

    def test_a_suppressed_name_is_skipped_rather_than_ending_the_search(self):
        """Blanking KITE_ACCESS_TOKEN must not hide ZERODHA_ACCESS_TOKEN."""
        self.write_env(f"{NAME}=hidden\n{OTHER}=still_here\n")
        with self.environment(**{NAME: ""}):
            self.assertEqual(credentials.credential(NAME, OTHER), "still_here")

    def test_blanking_every_name_is_how_this_suite_reaches_no_broker(self):
        """Stated as a test because the whole suite's safety rests on it."""
        self.write_env(f"{NAME}=a_real_looking_token\n{OTHER}=another_one\n")
        with self.environment(**{NAME: "", OTHER: ""}):
            self.assertIsNone(credentials.credential(NAME, OTHER))


class RejectingAPlaceholder(CredentialTestCase):
    """A freshly copied .env carries values like `your_access_token_here`.

    A non-empty string was enough to make every caller believe a broker session
    existed. The UI then reported the broker as connected, the recorder
    hammered a dead endpoint once a minute, and the kill switch offered to send
    live exit orders.
    """

    def test_the_value_a_fresh_env_file_ships_with_counts_as_absent(self):
        for placeholder in ("your_access_token_here", "your_api_key",
                            "<your-token>", "changeme", "xxxxxxxx"):
            self.write_env(f"{NAME}={placeholder}\n")
            with self.environment():
                os.environ.pop(NAME, None)
                self.assertIsNone(credentials.credential(NAME), placeholder)

    def test_a_placeholder_is_rejected_whatever_its_case(self):
        self.write_env(f"{NAME}=YOUR_ACCESS_TOKEN_HERE\n")
        with self.environment():
            os.environ.pop(NAME, None)
            self.assertIsNone(credentials.credential(NAME))

    def test_a_placeholder_in_the_file_falls_through_to_the_shell(self):
        self.write_env(f"{NAME}=your_access_token_here\n")
        with self.environment(**{NAME: "a_real_token"}):
            self.assertEqual(credentials.credential(NAME), "a_real_token")

    def test_a_real_token_that_merely_looks_odd_is_still_a_token(self):
        """The rule is a prefix, not a substring. Kite tokens are opaque strings
        and one of them will eventually contain any short sequence you pick."""
        with self.environment():
            os.environ.pop(NAME, None)
            self.write_env(f"{NAME}=yourstruly_abc123\n")
            self.assertEqual(credentials.credential(NAME), "yourstruly_abc123")
            self.write_env(f"{NAME}=abc123xxx\n")
            self.assertEqual(credentials.credential(NAME), "abc123xxx")


class RereadingTheFile(CredentialTestCase):
    """A refresh takes effect on the next call, and costs one stat in between."""

    def test_a_token_refreshed_on_disk_is_picked_up_without_a_restart(self):
        self.write_env(f"{NAME}=yesterdays_token\n", mtime=1_700_000_000)
        with self.environment():
            os.environ.pop(NAME, None)
            self.assertEqual(credentials.credential(NAME), "yesterdays_token")
            # ./fo auth refresh rewrites the file mid-session.
            self.env_file.write_text(f"{NAME}=todays_token\n")
            os.utime(self.env_file, (1_700_000_060, 1_700_000_060))
            self.assertEqual(credentials.credential(NAME), "todays_token")

    def test_an_unchanged_file_is_not_read_again(self):
        self.write_env(f"{NAME}=steady\n", mtime=1_700_000_000)
        credentials.stored()
        # Patched where the module reaches for it, which is python-dotenv
        # itself: credentials imports the parser inside the function, so a
        # patch on a name in credentials would be a patch on nothing.
        with mock.patch("dotenv.dotenv_values") as parsed:
            self.assertEqual(credentials.stored()[NAME], "steady")
            self.assertEqual(credentials.stored()[NAME], "steady")
            parsed.assert_not_called()

    def test_a_file_that_disappears_leaves_the_shell_as_the_only_source(self):
        self.write_env(f"{NAME}=from_the_file\n")
        self.assertEqual(credentials.credential(NAME), "from_the_file")
        self.env_file.unlink()
        with self.environment(**{NAME: "from_the_shell"}):
            self.assertEqual(credentials.credential(NAME), "from_the_shell")

    def test_an_unreadable_file_is_ignored_rather_than_fatal(self):
        """Reading a key must not be the thing that takes the desk down."""
        self.write_env(f"{NAME}=from_the_file\n")
        with mock.patch("dotenv.dotenv_values", side_effect=Exception("broken")):
            credentials.forget()
            with self.environment(**{NAME: "from_the_shell"}):
                self.assertEqual(credentials.credential(NAME), "from_the_shell")


class ReadingAKeyOnABrokenMachine(unittest.TestCase):

    def test_credentials_imports_with_no_scientific_stack_present(self):
        """The regression that turned a broken numpy into a broken login.

        Run in a subprocess with numpy, pandas, yfinance and kiteconnect made
        unimportable, which is the state a half-installed machine is in. If
        this module ever imports data_fetcher again -- directly or through a
        helper -- this fails and `./fo auth refresh` is broken with it.
        """
        backend = Path(credentials.__file__).resolve().parent
        program = (
            "import sys\n"
            "BLOCKED = {'numpy', 'pandas', 'yfinance', 'kiteconnect', 'flask'}\n"
            "class Refuse:\n"
            "    def find_spec(self, name, path=None, target=None):\n"
            "        if name.split('.')[0] in BLOCKED:\n"
            "            raise ImportError('no ' + name + ' on this machine')\n"
            "        return None\n"
            "sys.meta_path.insert(0, Refuse())\n"
            "import credentials\n"
            "print(credentials.credential('DEFINITELY_NOT_SET') is None)\n"
        )
        done = subprocess.run([sys.executable, "-c", program], cwd=str(backend),
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("True", done.stdout)


if __name__ == "__main__":
    unittest.main()
