"""Run the recorder, or report on what it has collected.

    python -m agent.collect run         # loop through the session
    python -m agent.collect once        # a single pass, for cron or a test
    python -m agent.collect status      # what is on disk

Left running, it polls through market hours and sleeps outside them. Nothing is
kept in memory between passes, so stopping it costs at most the current minute
and starting it again backfills whatever was missed.
"""

import logging
import sys
import time
from datetime import datetime

from .recorder import market_is_open, run_once
from .store import Store

SYMBOLS = ["NIFTY", "BANKNIFTY"]
BAR_SECONDS = 60
CHAIN_SECONDS = 60


def status(store=None):
    store = store or Store()
    rows = store.summary()
    if not rows:
        print(f"Nothing recorded yet. Data will land in {store.root}")
        return
    print(f"{'stream':<8} {'symbol':<12} {'sessions':>9} {'records':>10}  {'from':<12} {'to':<12}")
    print("-" * 68)
    for row in rows:
        print(f"{row['stream']:<8} {row['symbol']:<12} {row['sessions']:>9} "
              f"{row['records']:>10}  {row['first']:<12} {row['last']:<12}")
    print(f"\nStored under {store.root}")


def once(symbols=None, with_chain=True):
    store = Store()
    tally = run_once(symbols or SYMBOLS, store, with_chain=with_chain)
    stamp = datetime.now().strftime("%H:%M:%S")
    added = ", ".join(f"{name} +{count}" for name, count in tally.items() if count) or "nothing new"
    print(f"[{stamp}] {added}")
    return tally


def run(symbols=None, poll_seconds=BAR_SECONDS):
    """Poll while the market is open, idle politely when it is not."""
    symbols = symbols or SYMBOLS
    store = Store()
    logging.info("Recording %s into %s", ", ".join(symbols), store.root)
    waiting = False
    while True:
        if not market_is_open():
            if not waiting:
                logging.info("Market closed. Waiting.")
                waiting = True
            time.sleep(60)
            continue
        waiting = False
        try:
            tally = run_once(symbols, store)
            added = {name: count for name, count in tally.items() if count}
            if added:
                logging.info("recorded %s", added)
        except Exception as error:                      # Never let one bad poll end the day.
            logging.warning("Pass failed, carrying on: %s", error)
        time.sleep(poll_seconds)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    command = sys.argv[1] if len(sys.argv) > 1 else "run"
    if command == "status":
        status()
    elif command == "once":
        once()
    elif command == "run":
        run()
    else:
        print(__doc__)
        sys.exit(1)
