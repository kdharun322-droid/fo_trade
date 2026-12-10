from datetime import datetime, timedelta
from functools import lru_cache
import os

import pandas as pd
import yfinance as yf
from kiteconnect import KiteConnect


def yahoo_symbol(symbol):
    normalized = (symbol or "").strip().upper()
    if not normalized:
        raise ValueError("A stock symbol is required.")
    return normalized if "." in normalized else f"{normalized}.NS"


def _kite_client():
    api_key = os.getenv("KITE_API_KEY") or os.getenv("ZERODHA_API_KEY")
    access_token = os.getenv("KITE_ACCESS_TOKEN") or os.getenv("ZERODHA_ACCESS_TOKEN")
    if not api_key or not access_token:
        return None

    client = KiteConnect(api_key=api_key)
    client.set_access_token(access_token)
    return client


@lru_cache(maxsize=1)
def _nse_instrument_tokens(api_key, access_token):
    client = KiteConnect(api_key=api_key)
    client.set_access_token(access_token)
    return {
        instrument["tradingsymbol"]: instrument["instrument_token"]
        for instrument in client.instruments("NSE")
    }


def _fetch_kite_history(client, symbol, period, interval):
    api_key = os.getenv("KITE_API_KEY") or os.getenv("ZERODHA_API_KEY")
    access_token = os.getenv("KITE_ACCESS_TOKEN") or os.getenv("ZERODHA_ACCESS_TOKEN")
    tokens = _nse_instrument_tokens(api_key, access_token)
    normalized = (symbol or "").strip().upper().removesuffix(".NS")
    instrument_token = tokens.get(normalized)
    if instrument_token is None:
        raise ValueError(f"{normalized} is not an NSE tradingsymbol in Kite's instrument list.")

    intervals = {"1d": "day", "5m": "5minute", "15m": "15minute"}
    kite_interval = intervals.get(interval)
    if kite_interval is None:
        raise ValueError(f"Unsupported data interval: {interval}.")
    periods = {"3mo": 90, "5d": 5}
    days = periods.get(period)
    if days is None:
        raise ValueError(f"Unsupported history period: {period}.")

    end = datetime.now()
    start = end - timedelta(days=days)
    records = client.historical_data(instrument_token, start, end, kite_interval)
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
