"""Reading credentials, from the file the project tells you to edit.

Two things live here, and both exist because of how a Kite token behaves.

It imports nothing heavier than os and python-dotenv. Reading an API key needs
no pandas, no numpy and no yfinance, but it used to import all three, because
`credential` sat in the module that fetches market data. That turned a broken
scientific stack into a broken login: `./fo auth refresh` would die on

    ValueError: numpy.dtype size changed, may indicate binary incompatibility

before it ever reached Kite. Refreshing a token is the one thing that has to
work on a machine whose dependencies are not yet right, since it is how a new
machine gets set up in the first place.

And the .env file wins over the process environment, rather than the other way
round. A Kite access token lasts one trading day; the desk is started once and
left running. So the environment a server booted with is a snapshot that goes
stale every single morning, and `load_dotenv` will not replace a variable that
is already set. Before this, refreshing the token left every call failing with
"Incorrect `api_key` or `access_token`" until somebody restarted the process,
while /api/health cheerfully reported the broker as connected. The file is
re-read whenever its modification time changes, so a refresh takes effect on
the next call and costs one stat in between.
"""

import os
from pathlib import Path

# A freshly copied .env carries values like `your_access_token_here`, and a
# non-empty string is enough to make every caller believe a broker session
# exists. The UI then reports the broker as connected, the recorder hammers a
# dead endpoint once a minute, and the kill switch offers to send live exit
# orders. A placeholder has to count as absent, not as a credential.
PLACEHOLDER_PREFIXES = ("your_", "<", "changeme", "xxx")

ENV_PATH = Path(os.getenv("FO_TRADE_ENV")
                or Path(__file__).resolve().parent / ".env")

_cache = {"mtime": None, "values": {}}


def _usable(value):
    value = (value or "").strip()
    if not value or value.lower().startswith(PLACEHOLDER_PREFIXES):
        return None
    return value


def stored():
    """The .env file's own values, re-read whenever the file changes.

    Falls back to an empty mapping if the file is missing or python-dotenv is
    not installed, which leaves the environment as the only source and matches
    the behaviour this module had before.
    """
    try:
        mtime = ENV_PATH.stat().st_mtime
    except OSError:
        _cache["mtime"], _cache["values"] = None, {}
        return _cache["values"]
    if _cache["mtime"] != mtime:
        try:
            from dotenv import dotenv_values
            values = dict(dotenv_values(ENV_PATH))
        except Exception:
            values = {}
        _cache["mtime"], _cache["values"] = mtime, values
    return _cache["values"]


def credential(*names):
    """The first real value among these names, the file preferred over the shell.

    Name order is still what decides between different names; the file only
    wins over the environment for the same name.

    Setting a variable to an empty string suppresses the file for that name.
    Since the file now wins, deleting a variable no longer hides a credential
    that is sitting in .env, and something has to: that is how the desk runs
    with no broker against a real .env, and how the tests do it.
    """
    from_file = stored()
    for name in names:
        override = os.environ.get(name)
        if override is not None and not override.strip():
            continue
        value = _usable(from_file.get(name)) or _usable(override)
        if value:
            return value
    return None


def forget():
    """Drop the cached file, so the next read goes back to disk. For tests."""
    _cache["mtime"], _cache["values"] = None, {}
