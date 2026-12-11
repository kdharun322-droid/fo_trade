"""Keep the machine awake while the recorder is actually collecting.

The recorder's two streams are not equally recoverable. Minute bars are
re-fetched a week at a time on every pass, so a laptop shut over a long
weekend backfills itself and loses nothing. The chain is the opposite: open
interest, the bid and ask, and the implied vol solved from the premium are
published live and have no history endpoint behind them. A minute slept
through is gone, and it is the stream the spread measurement is built on.

launchd already restarts a recorder that dies. What it cannot do is stop the
Mac idling out from under one that is perfectly healthy -- which on this
machine happens after fifteen idle minutes, so an afternoon away is an
afternoon of chain data not collected.

So the assertion is held here, by the process that knows whether it is
collecting, rather than wrapped around the job for all twenty-four hours.
Outside market hours the recorder is sleeping sixty seconds at a time and
there is no reason for the Mac to stay up for it.

Two things this deliberately does not do. It does not light the display (-d),
because nobody needs to watch a recorder. And it does not defeat closing the
lid: that is a hardware sleep no assertion overrides, so a shut lid still
stops collection, and bars will backfill while the chain will not.

Set FO_KEEP_AWAKE=0 to turn it off -- on a desktop that never sleeps, the
assertion is pointless rather than harmful.
"""

import logging
import os
import subprocess
from pathlib import Path

CAFFEINATE = Path("/usr/bin/caffeinate")

_holder = None
_complained = False


def wanted():
    """Whether to hold the machine awake at all."""
    return (os.getenv("FO_KEEP_AWAKE") or "1").strip().lower() not in ("0", "false", "no")


def _unavailable():
    """Say once why nothing is being held, then stop saying it."""
    global _complained
    if not _complained:
        logging.info("No %s here, so the machine may idle out mid-session. "
                     "Bars will backfill; the chain will not.", CAFFEINATE)
        _complained = True


def held():
    """Is an assertion live right now?"""
    return _holder is not None and _holder.poll() is None


def hold():
    """Prevent idle sleep until release(), or until this process exits.

    Idempotent, and self-healing: if the helper was killed from outside, the
    next call starts another rather than believing a dead one.

    -w ties the assertion to this pid, which matters more than it looks. A
    recorder stopped with SIGKILL, or by launchd booting the job out, runs no
    atexit handler and gets no chance to clean up -- and an orphaned
    caffeinate would then hold the Mac awake indefinitely with nothing left to
    collect. Asking caffeinate to watch us instead makes that impossible.
    """
    global _holder
    if held() or not wanted():
        return False
    if not CAFFEINATE.exists():
        _unavailable()
        return False
    try:
        _holder = subprocess.Popen(
            [str(CAFFEINATE), "-i", "-s", "-w", str(os.getpid())],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError as error:
        logging.warning("Could not hold the machine awake: %s", error)
        _holder = None
        return False
    logging.info("Holding the machine awake while the market is open.")
    return True


def release():
    """Let it sleep again. Safe to call when nothing is held."""
    global _holder
    if _holder is None:
        return False
    if _holder.poll() is None:
        _holder.terminate()
        try:
            _holder.wait(timeout=5)
        except subprocess.TimeoutExpired:          # Will go when this process does.
            _holder.kill()
        logging.info("Released the machine; it may sleep again.")
    _holder = None
    return True
