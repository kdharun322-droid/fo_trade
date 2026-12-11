from datetime import datetime, timedelta
from functools import lru_cache
import os
import re
import threading

import pandas as pd
import yfinance as yf
from kiteconnect import KiteConnect


# Index underlyings are not plain NSE tradingsymbols, so each one needs an explicit
# mapping for both data sources.
INDEX_MAP = {
    "NIFTY": {"yahoo": "^NSEI", "kite": "NIFTY 50", "exchange": "NSE"},
    "BANKNIFTY": {"yahoo": "^NSEBANK", "kite": "NIFTY BANK", "exchange": "NSE"},
    "FINNIFTY": {"yahoo": "NIFTY_FIN_SERVICE.NS", "kite": "NIFTY FIN SERVICE", "exchange": "NSE"},
    "MIDCPNIFTY": {"yahoo": "^NSEMDCP50", "kite": "NIFTY MID SELECT", "exchange": "NSE"},
    "SENSEX": {"yahoo": "^BSESN", "kite": "SENSEX", "exchange": "BSE"},
    "BANKEX": {"yahoo": "^BSESN", "kite": "BANKEX", "exchange": "BSE"},
}


def yahoo_symbol(symbol):
    normalized = (symbol or "").strip().upper()
    if not normalized:
        raise ValueError("A stock symbol is required.")
    if normalized in INDEX_MAP:
        return INDEX_MAP[normalized]["yahoo"]
    return normalized if "." in normalized else f"{normalized}.NS"


def broker_symbol(symbol):
    """Return the (exchange, tradingsymbol) pair Kite expects for an underlying."""
    normalized = (symbol or "").strip().upper().removesuffix(".NS")
    if normalized in INDEX_MAP:
        return INDEX_MAP[normalized]["exchange"], INDEX_MAP[normalized]["kite"]
    return "NSE", normalized


# Re-exported so every existing caller keeps working. The definitions live in
# credentials.py, which imports nothing heavier than os, so reading a key does
# not require a working pandas.
from credentials import PLACEHOLDER_PREFIXES, credential  # noqa: F401


def _kite_client():
    api_key = credential("KITE_API_KEY", "ZERODHA_API_KEY")
    access_token = credential("KITE_ACCESS_TOKEN", "ZERODHA_ACCESS_TOKEN")
    if not api_key or not access_token:
        return None

    client = KiteConnect(api_key=api_key)
    client.set_access_token(access_token)
    return client


def get_market_instruments(exchange):
    api_key = credential("KITE_API_KEY", "ZERODHA_API_KEY")
    access_token = credential("KITE_ACCESS_TOKEN", "ZERODHA_ACCESS_TOKEN")
    if not api_key or not access_token:
        raise ValueError("Kite API key and access token are required for this market data.")
    return _cached_instruments(exchange, api_key, access_token)


@lru_cache(maxsize=4)
def _cached_instruments(exchange, api_key, access_token):
    client = KiteConnect(api_key=api_key)
    client.set_access_token(access_token)
    return client.instruments(exchange)


@lru_cache(maxsize=4)
def _instrument_tokens(exchange, api_key, access_token):
    return {
        instrument["tradingsymbol"]: instrument["instrument_token"]
        for instrument in _cached_instruments(exchange, api_key, access_token)
    }


# Kite serves only so many days of history per request, and the limit depends
# on the candle size. Asking for more is a 400, not a truncated answer, so a
# long range has to be walked in windows.
KITE_MAX_DAYS = {"minute": 60, "5minute": 100, "15minute": 200, "day": 2000}

PERIOD_UNITS = {"d": 1, "wk": 7, "mo": 30, "y": 365}


def _period_days(period):
    """Turn a Yahoo-style period such as 60d, 3mo or 2y into a number of days.

    Parsed rather than looked up in a table. The table only held four strings,
    so every research tool in this repo worked on Yahoo data and then failed
    the moment a Kite token existed and the Kite path was taken instead.
    """
    text = str(period or "").strip().lower()
    match = re.fullmatch(r"(\d+)(d|wk|mo|y)", text)
    if not match:
        raise ValueError(
            f"Unsupported history period: {period}. Use a number followed by d, wk, mo or y.")
    return int(match.group(1)) * PERIOD_UNITS[match.group(2)]


def _windows(start, end, span_days):
    """Split a range into consecutive windows no longer than the API allows."""
    out = []
    cursor = start
    step = timedelta(days=span_days)
    while cursor < end:
        stop = min(cursor + step, end)
        out.append((cursor, stop))
        cursor = stop
    return out or [(start, end)]


def _fetch_kite_history(client, symbol, period, interval):
    api_key = credential("KITE_API_KEY", "ZERODHA_API_KEY")
    access_token = credential("KITE_ACCESS_TOKEN", "ZERODHA_ACCESS_TOKEN")
    exchange, normalized = broker_symbol(symbol)
    tokens = _instrument_tokens(exchange, api_key, access_token)
    instrument_token = tokens.get(normalized)
    if instrument_token is None:
        raise ValueError(f"{normalized} is not a tradingsymbol in Kite's {exchange} instrument list.")

    intervals = {"1d": "day", "1m": "minute", "5m": "5minute", "15m": "15minute"}
    kite_interval = intervals.get(interval)
    if kite_interval is None:
        raise ValueError(f"Unsupported data interval: {interval}.")
    days = _period_days(period)

    end = datetime.now()
    start = end - timedelta(days=days)
    records = []
    for window_start, window_end in _windows(start, end, KITE_MAX_DAYS[kite_interval]):
        records.extend(client.historical_data(
            instrument_token, window_start, window_end, kite_interval) or [])
    if not records:
        raise ValueError(f"Kite returned no market data for {normalized}.")

    history = pd.DataFrame(records).rename(columns={
        "date": "Date", "open": "Open", "high": "High", "low": "Low",
        "close": "Close", "volume": "Volume",
    })
    history = history.set_index("Date")
    history.attrs["data_source"] = "Kite Connect"
    return history


HISTORY_TTL_SECONDS = float(os.getenv("FO_HISTORY_TTL") or 15.0)
HISTORY_CACHE_MAX = 16

_history_cache = {}
_history_locks = {}
_history_guard = threading.Lock()


def _history_lock(key):
    with _history_guard:
        return _history_locks.setdefault(key, threading.Lock())


def fetch_history(symbol, period="3mo", interval="1d"):
    """OHLCV history, cached briefly and fetched once per identical request.

    Kite's historical endpoint allows three requests a second. A single scan
    asks for one symbol's bars per symbol, the signal asks again for the one
    on screen, and the monitor asks for every underlying it is watching -- all
    within the same moment, all for bars that change once a minute. Firing
    those concurrently is what produced "Too many requests" on the scan.

    Two things happen here. Identical requests inside the window share one
    answer, and concurrent identical requests share one fetch rather than
    racing: the second caller waits on the lock and finds the result already
    there. A copy goes back to each caller, so nobody can edit the cache from
    underneath anyone else.
    """
    import time as _time

    key = ((symbol or "").strip().upper(), period, interval)
    hit = _history_cache.get(key)
    if hit and _time.time() - hit[0] < HISTORY_TTL_SECONDS:
        return hit[1].copy()

    with _history_lock(key):
        hit = _history_cache.get(key)
        if hit and _time.time() - hit[0] < HISTORY_TTL_SECONDS:
            return hit[1].copy()
        frame = _fetch_history(symbol, period, interval)
        _history_cache[key] = (_time.time(), frame)
        if len(_history_cache) > HISTORY_CACHE_MAX:
            oldest = min(_history_cache, key=lambda k: _history_cache[k][0])
            _history_cache.pop(oldest, None)
        return frame.copy()


def _fetch_history(symbol, period="3mo", interval="1d"):
    """Fetch OHLCV history from Kite when configured, otherwise Yahoo Finance."""
    if not (symbol or "").strip():
        raise ValueError("A stock symbol is required.")

    client = _kite_client()
    if client is not None:
        return _fetch_kite_history(client, symbol, period, interval)

    ticker = yahoo_symbol(symbol)
    history = yf.Ticker(ticker).history(period=period, interval=interval, auto_adjust=False)
    if history.empty or "Close" not in history:
        raise ValueError(f"No market data found for {symbol} ({ticker}). Configure a valid Kite access token or check Yahoo Finance connectivity.")

    history = history.dropna(subset=["Close"])
    if history.empty:
        raise ValueError(f"No usable closing prices found for {symbol} ({ticker}).")
    history.attrs["data_source"] = "Yahoo Finance"
    return history


QUOTE_TTL_SECONDS = float(os.getenv("FO_QUOTE_TTL") or 2.0)
RATE_LIMIT_PAUSE = 0.4

_quote_cache = {}
_quote_lock = threading.Lock()
_quote_fetch_lock = threading.Lock()


def _cached_quotes(keys, now):
    """Whatever is still fresh, and what is left to ask for."""
    have, missing = {}, []
    for key in keys:
        entry = _quote_cache.get(key)
        if entry and now - entry[0] < QUOTE_TTL_SECONDS:
            have[key] = entry[1]
        else:
            missing.append(key)
    return have, missing


def quote_keys(keys):
    """Kite quotes for these instrument keys, batched and briefly cached.

    Kite allows one quote request a second. A single refresh of the desk asks
    for the same handful of instruments from five different places -- the
    signal, the scan, the chain, the order ticket, the position monitor -- and
    each of those used to be its own request, one per instrument. That is how
    "Too many requests" arrives, and it arrives worst exactly when the market
    is busy and the screen matters.

    Identical asks within a couple of seconds now share one answer, and what is
    genuinely needed goes in a single batched call rather than one call per
    leg. The window is short on purpose: this is a scalping desk, and a price
    held longer than a breath is a different kind of wrong.
    """
    import time as _time

    keys = list(dict.fromkeys(k for k in keys if k))
    if not keys:
        return {}
    client = _kite_client()
    if client is None:
        return {}

    now = _time.time()
    with _quote_lock:
        have, missing = _cached_quotes(keys, now)
    if not missing:
        return have

    # One quote request at a time, across the whole process. The limit is one
    # a second, so there is nothing to gain by racing, and six concurrent
    # scans asking for the same chain used to send six identical requests at
    # once. Whoever gets here first fetches; the rest wait a moment and find
    # the answer already cached.
    with _quote_fetch_lock:
        with _quote_lock:
            have, missing = _cached_quotes(keys, _time.time())
        if not missing:
            return have
        try:
            fresh = client.quote(missing) or {}
        except Exception as error:
            # One retry, because the limit is per second and the pause outlasts it.
            if "too many" not in str(error).lower():
                raise
            _time.sleep(RATE_LIMIT_PAUSE)
            fresh = client.quote(missing) or {}

    stamp = _time.time()
    with _quote_lock:
        for key, value in fresh.items():
            _quote_cache[key] = (stamp, value)
    have.update(fresh)
    return have


def warm_quotes(keys):
    """Fetch these in one call so the per-item lookups that follow are free."""
    try:
        return quote_keys(keys)
    except Exception:
        return {}


def fetch_latest_quote(symbol):
    """Fetch the latest available quote snapshot for an index or NSE stock."""
    normalized = (symbol or "").strip().upper()
    if not normalized:
        raise ValueError("A symbol is required.")

    exchange, trading_symbol = broker_symbol(normalized)

    client = _kite_client()
    if client is not None:
        key = f"{exchange}:{trading_symbol}"
        result = quote_keys([key]).get(key)
        if not result:
            raise ValueError(f"Kite returned no latest quote for {trading_symbol}.")
        ohlc = result.get("ohlc", {})
        previous_close = float(ohlc.get("close", 0) or 0)
        price = float(result.get("last_price", 0) or 0)
        return {
            "symbol": normalized,
            "price": round(price, 2),
            "change": round(float(result.get("net_change", price - previous_close) or 0), 2),
            "change_percent": round((price / previous_close - 1) * 100, 2) if previous_close else 0,
            "timestamp": (result.get("timestamp") or result.get("last_trade_time")).isoformat() if (result.get("timestamp") or result.get("last_trade_time")) else None,
            "data_source": "Kite Connect",
        }

    history = fetch_history(normalized, period="1d", interval="1m")
    latest = history.iloc[-1]
    previous_close = float(latest.get("Open", latest["Close"]))
    price = float(latest["Close"])
    return {
        "symbol": normalized,
        "price": round(price, 2),
        "change": round(price - previous_close, 2),
        "change_percent": round((price / previous_close - 1) * 100, 2) if previous_close else 0,
        "timestamp": history.index[-1].isoformat(),
        "data_source": history.attrs.get("data_source", "Yahoo Finance"),
    }
