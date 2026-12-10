from datetime import datetime, timedelta
from functools import lru_cache
import os
import re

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


PLACEHOLDER_PREFIXES = ("your_", "<", "changeme", "xxx")


def credential(*names):
    """The first real value among these environment variables, else None.

    A freshly copied .env carries values like `your_access_token_here`, and a
    non-empty string is enough to make every caller believe a broker session
    exists. The UI then reports the broker as connected, the recorder hammers a
    dead endpoint once a minute, and the kill switch offers to send live exit
    orders. A placeholder has to count as absent, not as a credential.
    """
    import os as _os

    for name in names:
        value = (_os.getenv(name) or "").strip()
        if not value or value.lower().startswith(PLACEHOLDER_PREFIXES):
            continue
        return value
    return None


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


def fetch_history(symbol, period="3mo", interval="1d"):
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


def fetch_latest_quote(symbol):
    """Fetch the latest available quote snapshot for an index or NSE stock."""
    normalized = (symbol or "").strip().upper()
    if not normalized:
        raise ValueError("A symbol is required.")

    exchange, trading_symbol = broker_symbol(normalized)

    client = _kite_client()
    if client is not None:
        key = f"{exchange}:{trading_symbol}"
        result = client.quote(key).get(key)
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
