"""Run the recorder, or report on what it has collected.

    python -m agent.collect run         # loop through the session
    python -m agent.collect once        # a single pass, for cron or a test
    python -m agent.collect status      # what is on disk
    python -m agent.collect check       # are the broker credentials working
    python -m agent.collect spreads     # what the book actually cost

Left running, it polls through market hours and sleeps outside them. Nothing is
kept in memory between passes, so stopping it costs at most the current minute
and starting it again backfills whatever was missed.
"""

import atexit
import logging
import sys
import time
from datetime import datetime

from . import awake
from .recorder import market_is_open, record_chain, run_once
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


def check(symbol="NIFTY"):
    """Say whether the broker credentials work, without ever printing them.

    Worth its own command because the failure it catches is silent: a recorder
    with no usable token collects bars happily and quietly skips the two streams
    that are actually hard to get back.
    """
    from credentials import credential

    from . import ENV_FILE

    print(f"env file   {ENV_FILE}  {'found' if ENV_FILE.exists() else 'MISSING'}")
    key = credential("ZERODHA_API_KEY", "KITE_API_KEY")
    secret = credential("ZERODHA_API_SECRET", "KITE_API_SECRET")
    token = credential("ZERODHA_ACCESS_TOKEN", "KITE_ACCESS_TOKEN")
    print(f"api key    {'set' if key else 'not set (or still a placeholder)'}")
    print(f"secret     {'set' if secret else 'not set (or still a placeholder)'}")
    print(f"token      {'set' if token else 'not set (or still a placeholder)'}")
    if key and secret and not token:
        print("\nKey and secret are in, so the only thing missing is today's token.")
        print("Get one with:  ./fo auth refresh")
        print("Bars are still being recorded; the chain and book are not.")
        return False
    if not (key and token):
        print("\nAdd ZERODHA_API_KEY and ZERODHA_API_SECRET to backend/.env,")
        print("then run:  ./fo auth refresh")
        print("Bars are still being recorded; the chain and book are not.")
        return False

    from data_fetcher import _kite_client
    client = _kite_client()
    if client is None:
        print("\nCredentials are set but no client could be built.")
        return False

    try:
        profile = client.profile()
        print(f"session    live, logged in as {profile.get('user_id', 'unknown')}")
    except Exception as error:
        print(f"session    REJECTED: {error}")
        print("\nA Kite access token lasts one trading day. If this worked yesterday,")
        print("generate a new one and replace ZERODHA_ACCESS_TOKEN in backend/.env.")
        return False

    store = Store()
    try:
        written = record_chain(symbol, store)
    except Exception as error:
        print(f"chain      FAILED: {error}")
        return False

    if written:
        print(f"chain      working, {written} legs recorded for {symbol}")
        day = datetime.now().date()
        rows = [r for r in store.read("chain", symbol, day) if r.get("spread") is not None]
        if rows:
            spreads = sorted(r["spread_percent"] for r in rows if r.get("spread_percent"))
            if spreads:
                print(f"spreads    median {spreads[len(spreads)//2]}% of premium "
                      f"across {len(spreads)} legs")
                print("           (the backtests assume 2.0%, so this is worth comparing)")
    else:
        print(f"chain      no legs recorded. Outside market hours this is normal,")
        print(f"           since quotes are only published while the market is open.")
    return True


def once(symbols=None, with_chain=True):
    store = Store()
    tally = run_once(symbols or SYMBOLS, store, with_chain=with_chain)
    stamp = datetime.now().strftime("%H:%M:%S")
    added = ", ".join(f"{name} +{count}" for name, count in tally.items() if count) or "nothing new"
    print(f"[{stamp}] {added}")
    return tally


def run(symbols=None, poll_seconds=BAR_SECONDS):
    """Poll while the market is open, idle politely when it is not.

    The machine is held awake only across the open branch. Outside hours this
    is sleeping a minute at a time and there is nothing worth keeping the Mac
    up for; inside them an idle timeout costs chain data that cannot be
    fetched back. See agent.awake.
    """
    symbols = symbols or SYMBOLS
    store = Store()
    logging.info("Recording %s into %s", ", ".join(symbols), store.root)
    atexit.register(awake.release)
    waiting = False
    try:
        while True:
            if not market_is_open():
                if not waiting:
                    logging.info("Market closed. Waiting.")
                    waiting = True
                awake.release()
                time.sleep(60)
                continue
            waiting = False
            awake.hold()
            try:
                tally = run_once(symbols, store)
                added = {name: count for name, count in tally.items() if count}
                if added:
                    logging.info("recorded %s", added)
            except Exception as error:                  # Never let one bad poll end the day.
                logging.warning("Pass failed, carrying on: %s", error)
            time.sleep(poll_seconds)
    finally:
        awake.release()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    command = sys.argv[1] if len(sys.argv) > 1 else "run"
    if command == "status":
        status()
    elif command == "check":
        sys.exit(0 if check() else 1)
    elif command == "spreads":
        from .spreads import report
        report()
    elif command == "once":
        once()
    elif command == "run":
        run()
    else:
        print(__doc__)
        sys.exit(1)
