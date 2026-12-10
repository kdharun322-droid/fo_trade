"""Check the token before the open and say so on screen if it needs renewing.

Run by launchd on weekday mornings. The login cannot be automated, so the next
best thing is to make forgetting it hard: a recorder that collects bars but no
chain for three weeks because nobody noticed is the expensive failure here, and
it looks exactly like a working recorder from the outside.
"""

import subprocess
import sys

from .auth import check


def notify(title, message):
    """A desktop notification, since nobody reads a log file at 08:45."""
    script = (f'display notification {message!r} with title {title!r} sound name "Ping"')
    subprocess.run(["osascript", "-e", script], capture_output=True)


def main():
    if check():
        return 0
    notify("Kite token expired",
           "Run: python -m agent.auth refresh — the recorder is not collecting the chain.")
    print("Notified. The token needs refreshing before the open.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
