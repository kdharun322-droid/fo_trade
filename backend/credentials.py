"""Reading credentials out of the environment, and nothing else.

This lives apart from data_fetcher on purpose. Reading an API key needs no
pandas, no numpy and no yfinance, but it used to import all three, because
`credential` sat in the module that fetches market data. That turned a broken
scientific stack into a broken login: `./fo auth refresh` would die on

    ValueError: numpy.dtype size changed, may indicate binary incompatibility

before it ever reached Kite. Refreshing a token is the one thing that has to
work on a machine whose dependencies are not yet right, since it is how a new
machine gets set up in the first place.
"""

import os

# A freshly copied .env carries values like `your_access_token_here`, and a
# non-empty string is enough to make every caller believe a broker session
# exists. The UI then reports the broker as connected, the recorder hammers a
# dead endpoint once a minute, and the kill switch offers to send live exit
# orders. A placeholder has to count as absent, not as a credential.
PLACEHOLDER_PREFIXES = ("your_", "<", "changeme", "xxx")


def credential(*names):
    """The first real value among these environment variables, else None."""
    for name in names:
        value = (os.getenv(name) or "").strip()
        if not value or value.lower().startswith(PLACEHOLDER_PREFIXES):
            continue
        return value
    return None
