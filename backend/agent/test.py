"""Run the regression suite:  ./fo test

Three things are set up here, before a single test module is imported, and all
three exist to keep a test run away from the live account.

Credentials are blanked. agent/__init__.py has just loaded the real .env --
that is how the recorder gets a token under launchd -- so by the time this
module's body runs, today's Kite token is sitting in os.environ. Setting each
credential name to an empty string is this project's way of saying "no such
credential": credentials.credential() skips a name whose environment variable
is set but blank, and because a blank also suppresses the .env file for that
name, there is no second place for a token to come from. _kite_client() then
returns None, which every broker path already treats as "no session".

The book is pointed somewhere disposable. position_monitor reads positions.json
at import and writes it back through _save(), so a run with POSITIONS_FILE
left alone would read, and could overwrite, the real trading book.

Recorded market data is pointed at the same sandbox, so a test that touches
the Store cannot append to the collected history.

And agent.ENV_FILE is repointed by hand, which is the one that is not
obvious. This package's __init__ computes it at import, and that import
happens before this module's body runs, so setting FO_TRADE_ENV alone leaves
it holding the real backend/.env -- the file with today's live token in it,
and the file agent.auth.write_token replaces wholesale. Anything that does
`from . import ENV_FILE` later picks up the sandbox instead.

Nothing stops a test from reaching the network on its own account -- there is
no sandbox for that -- but with no credential there is nothing for Kite to
answer, and every test here stubs its own seam anyway.

    ./fo test              run everything
    ./fo test credentials  run only the modules whose name contains this
"""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]

CREDENTIAL_NAMES = (
    "KITE_API_KEY", "KITE_API_SECRET", "KITE_ACCESS_TOKEN", "KITE_REQUEST_TOKEN",
    "ZERODHA_API_KEY", "ZERODHA_API_SECRET", "ZERODHA_ACCESS_TOKEN",
)


def _sandbox():
    """Blank the credentials and move every file the suite might write."""
    for name in CREDENTIAL_NAMES:
        os.environ[name] = ""
    root = tempfile.mkdtemp(prefix="fo-test-")
    os.environ["POSITIONS_FILE"] = str(Path(root) / "positions.json")
    os.environ["MARKET_DATA_DIR"] = str(Path(root) / "market_data")
    os.environ["FO_TRADE_ENV"] = str(Path(root) / ".env")

    import agent
    agent.ENV_FILE = Path(os.environ["FO_TRADE_ENV"])
    return root


def _suite(patterns):
    loader = unittest.TestLoader()
    found = loader.discover(str(BACKEND / "tests"), pattern="test_*.py",
                            top_level_dir=str(BACKEND))
    if not patterns:
        return found
    return _matching(found, [p.lower() for p in patterns], loader.suiteClass)


def _matching(suite, patterns, suite_class):
    """Keep the tests whose full name mentions one of these words."""
    kept = suite_class()
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            child = _matching(item, patterns, suite_class)
            if child.countTestCases():
                kept.addTest(child)
        elif any(word in item.id().lower() for word in patterns):
            kept.addTest(item)
    return kept


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    root = _sandbox()
    if str(BACKEND) not in sys.path:
        sys.path.insert(0, str(BACKEND))
    try:
        suite = _suite(argv)
        if not suite.countTestCases():
            print(f"No tests match {' '.join(argv)}")
            return 1
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if result.wasSuccessful() else 1
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
