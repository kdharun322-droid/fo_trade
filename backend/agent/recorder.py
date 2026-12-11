"""Collect the market data that no free source will sell you later.

Price history can be bought or scraped. What cannot be recovered after the fact
is the order book and the option chain as they stood at a given minute, and
those carry the information the index's own price has already absorbed.

Three streams, in rough order of how hard they are to get later:

  bars    1-minute OHLC of the underlying. Free sources keep about a week, so
          this exists mainly so a gap in the others can be lined up against price.

  chain   Strikes around the money with their premium, open interest, volume and
          implied volatility. Open interest in particular is only published live;
          nobody sells you a minute-level history of it afterwards.

  quotes  The top of the book, bid and ask, for the strikes being traded. This
          one matters most. The spread is the largest single component of the
          cost of an intraday option trade, and every backtest so far has had to
          guess at it. A month of recorded spreads replaces that guess.

Without a broker session only `bars` can be collected, from a delayed public
source. The recorder says so and carries on rather than failing, because a
partial record started today beats a complete one started in March.
"""

import logging
from datetime import date, datetime, time

from data_fetcher import _kite_client, fetch_history, fetch_latest_quote
from options_chain import (RATE, atm_strike, contract_spec, implied_vol,
                           strike_step_for)

from .store import Store

MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)
STRIKES_EACH_SIDE = 10


def market_is_open(moment=None):
    """Weekday, inside the session. Holidays are not known here and simply
    produce an empty day, which costs nothing and keeps this honest."""
    moment = moment or datetime.now()
    if moment.weekday() >= 5:
        return False
    return MARKET_OPEN <= moment.time() <= MARKET_CLOSE


def record_bars(symbol, store, period="7d", interval="1m"):
    """Append any minute bars not already held.

    Deliberately re-fetches a whole week each time rather than a day. The store
    drops what it has already seen, so the cost is a little bandwidth and the
    return is that a laptop shut for a long weekend backfills every missed
    session the moment it wakes, with no state to keep and nothing to reconcile
    by hand. A week is as far back as free minute data goes, so this recovers
    everything that is still recoverable.
    """
    frame = fetch_history(symbol, period=period, interval=interval)
    source = frame.attrs.get("data_source", "unknown")
    records = []
    for stamp, row in frame.iterrows():
        moment = stamp.to_pydatetime().replace(tzinfo=None)
        close = float(row["Close"])
        if close <= 0:
            continue
        records.append({
            "ts": moment.isoformat(timespec="seconds"),
            "open": float(row["Open"]), "high": float(row["High"]),
            "low": float(row["Low"]), "close": close,
            "volume": float(row.get("Volume", 0) or 0),
            "source": source,
        })
    return store.append("bars", symbol, records)


def _depth(quote):
    """Best bid and ask, and the spread between them, when the feed carries depth."""
    book = (quote or {}).get("depth") or {}
    buyers, sellers = book.get("buy") or [], book.get("sell") or []
    bid = float(buyers[0]["price"]) if buyers and buyers[0].get("price") else None
    ask = float(sellers[0]["price"]) if sellers and sellers[0].get("price") else None
    spread = round(ask - bid, 2) if bid and ask else None
    return bid, ask, spread


def record_chain(symbol, store, expiry=None, strikes_each_side=STRIKES_EACH_SIDE):
    """One snapshot of the strikes around the money, with the book and the open interest.

    Contracts come from the live instrument master rather than from a symbol
    built by hand, because the exchange's naming has changed before and a
    guessed tradingsymbol fails silently by simply returning no quote.

    Needs a broker session. Returns zero without one rather than inventing a
    chain: a modelled snapshot recorded as though it had been observed would
    poison every backtest that later trusts this directory.
    """
    from options_chain import _kite_contracts

    client = _kite_client()
    if client is None:
        logging.info("No Kite credentials, so the chain and book are skipped for %s. "
                     "Set ZERODHA_API_KEY and run ./fo auth refresh", symbol)
        return 0

    spec = contract_spec(symbol)
    expiry = expiry or (spec["expiries"][0] if spec.get("expiries") else None)
    if not expiry:
        return 0

    spot = float(fetch_latest_quote(symbol)["price"])
    step = strike_step_for(symbol, spot, spec.get("strike_step"))
    centre = atm_strike(spot, step)
    wanted = {centre + offset * step
              for offset in range(-strikes_each_side, strikes_each_side + 1)}

    exchange = "BFO" if symbol.upper() in {"SENSEX", "BANKEX"} else "NFO"
    contracts = [row for row in _kite_contracts(symbol.upper())
                 if str(row.get("expiry")) == str(expiry)
                 and float(row.get("strike") or 0) in wanted]
    if not contracts:
        return 0

    keys = [f"{exchange}:{row['tradingsymbol']}" for row in contracts[:240]]
    try:
        quotes = client.quote(keys)
    except Exception as error:
        # A Kite access token lasts one trading day, so the overwhelmingly
        # likely cause here is an expired token rather than a broken feed.
        # Said plainly, because an unattended recorder that quietly collects
        # nothing for a month is the worst outcome available.
        stale = any(word in str(error).lower()
                    for word in ("token", "session", "unauthor", "forbidden", "403"))
        logging.warning(
            "Chain snapshot failed for %s: %s%s", symbol, error,
            "  -- that reads like an expired access token. Kite tokens last one "
            "trading day; refresh ZERODHA_ACCESS_TOKEN in backend/.env." if stale else "")
        return 0

    moment = datetime.now().isoformat(timespec="seconds")
    records = []
    for row in contracts:
        quote = (quotes or {}).get(f"{exchange}:{row['tradingsymbol']}")
        if not quote:
            continue
        bid, ask, spread = _depth(quote)
        last = quote.get("last_price")
        last = float(last) if last else None
        records.append({
            "ts": moment,
            # One snapshot yields a row per strike and side, so uniqueness needs
            # all three. `ts` stays a real timestamp so these still sort by time.
            "key": f"{moment}|{row['strike']}|{row['instrument_type']}",
            "strike": float(row["strike"]),
            "option_type": row["instrument_type"],
            "tradingsymbol": row["tradingsymbol"],
            "expiry": str(expiry),
            "spot": spot,
            "last_price": last,
            "bid": bid, "ask": ask, "spread": spread,
            "spread_percent": round(spread / last * 100, 3) if spread and last else None,
            "oi": quote.get("oi"),
            "volume": quote.get("volume"),
            # Solved from the premium, because Kite does not publish it.
            #
            # This read quote.get("implied_volatility") for the whole of the
            # recorder's life. A Kite option quote has no such key -- it
            # carries last_price, ohlc, depth, oi, volume and the circuit
            # limits, and nothing else -- so every row ever written stored
            # None: 1,260 of 1,260 when this was found. The docstring above
            # names implied volatility as one of the things only published
            # live, which made it the one column that could not be
            # reconstructed afterwards, and the one being thrown away.
            "iv": _implied(spot, row, expiry, last),
        })
    return store.append("chain", symbol, records)


def _implied(spot, contract, expiry, premium):
    """Volatility backed out of the recorded premium, or None if it will not solve.

    Recorded as a percentage, which is how it is read and quoted. None where
    the premium sits at or under intrinsic, so a row says it has no measurement
    rather than carrying a default that looks like one.
    """
    if not premium or not spot:
        return None
    try:
        # Parsed strictly rather than through days_to_expiry, which answers 7
        # for a date it cannot read. On a screen that is a harmless guess; in
        # a file kept to be read back months later it is a vol solved against
        # the wrong tenor, stored as though it had been measured.
        days = max((datetime.fromisoformat(str(expiry)).date() - date.today()).days, 0)
        solved = implied_vol(float(spot), float(contract["strike"]),
                             max(days, 0.25) / 365, RATE,
                             float(premium), contract["instrument_type"], default=None)
    except Exception:
        return None
    return round(solved * 100, 2) if solved else None


def run_once(symbols, store=None, with_chain=True):
    """One pass over every symbol. Failures are logged, never fatal."""
    store = store or Store()
    tally = {}
    for symbol in symbols:
        try:
            tally[f"{symbol} bars"] = record_bars(symbol, store)
        except Exception as error:
            logging.warning("Bar capture failed for %s: %s", symbol, error)
            tally[f"{symbol} bars"] = 0
        if with_chain:
            try:
                tally[f"{symbol} chain"] = record_chain(symbol, store)
            except Exception as error:
                logging.warning("Chain capture failed for %s: %s", symbol, error)
                tally[f"{symbol} chain"] = 0
    return tally
