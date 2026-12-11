"""A live tick stream, so an index price moves rather than steps.

Kite's REST quote endpoint allows one request a second, which is why the desk
polls and why a price that really changes four times a second arrives looking
like a staircase. The websocket has no such limit: the exchange pushes a tick
roughly every 250ms and we keep the last one per instrument in memory.

Nothing here calls the REST API. /api/ticks reads this dictionary, so the
screen can ask as often as it likes without spending any part of the rate
limit, and the existing REST path stays as the fallback for anything the
stream has not seen yet.
"""

import logging
import threading

from credentials import credential
from data_fetcher import INDEX_MAP, broker_symbol, _instrument_tokens

log = logging.getLogger("fo.ticker")

_lock = threading.Lock()
_latest = {}            # symbol -> payload
_subscribed = {}        # instrument_token -> symbol
_client = None
_connected = False
_token_in_use = None
_last_error = None


def _note_error(message):
    global _last_error
    _last_error = message


def _credentials():
    return (credential("KITE_API_KEY", "ZERODHA_API_KEY"),
            credential("KITE_ACCESS_TOKEN", "ZERODHA_ACCESS_TOKEN"))


def _resolve(symbols):
    """Instrument tokens for these symbols, skipping anything unknown."""
    key, access = _credentials()
    if not key or not access:
        return {}
    wanted = {}
    for symbol in symbols:
        normalized = (symbol or "").strip().upper()
        if not normalized:
            continue
        exchange, trading_symbol = broker_symbol(normalized)
        try:
            tokens = _instrument_tokens(exchange, key, access)
        except Exception as error:
            log.warning("instrument list for %s failed: %s", exchange, error)
            continue
        token = tokens.get(trading_symbol)
        if token:
            wanted[token] = normalized
    return wanted


def _store(ticks):
    import time as _time

    stamp = _time.time()
    with _lock:
        for tick in ticks:
            symbol = _subscribed.get(tick.get("instrument_token"))
            if not symbol:
                continue
            price = tick.get("last_price")
            if price is None:
                continue
            ohlc = tick.get("ohlc") or {}
            previous = float(ohlc.get("close") or 0)
            change = round(float(price) - previous, 2) if previous else 0.0
            _latest[symbol] = {
                "symbol": symbol,
                "price": round(float(price), 2),
                "change": change,
                "change_percent": round(change / previous * 100, 2) if previous else 0.0,
                "at": stamp,
            }


def _start(key, access):
    """Open the stream. Called with the lock held by ensure()."""
    global _client, _connected, _token_in_use, _last_error
    from kiteconnect import KiteTicker

    client = KiteTicker(key, access)

    def on_ticks(ws, ticks):
        _store(ticks)

    def on_connect(ws, response):
        global _connected
        _connected = True
        with _lock:
            tokens = list(_subscribed)
        if tokens:
            ws.subscribe(tokens)
            ws.set_mode(ws.MODE_QUOTE, tokens)

    def on_close(ws, code, reason):
        global _connected
        _connected = False

    def on_error(ws, code, reason):
        global _last_error
        _last_error = f"{code}: {reason}"

    client.on_ticks = on_ticks
    client.on_connect = on_connect
    client.on_close = on_close
    client.on_error = on_error
    client.connect(threaded=True, disable_ssl_verification=False)
    _client, _token_in_use, _last_error = client, access, None


def ensure(symbols=()):
    """Make sure the stream is up and carrying these symbols.

    Safe to call on every request: it does nothing once connected and
    subscribed. A changed access token tears the stream down and rebuilds it,
    because a Kite websocket authenticates once, at connect, and a token
    refreshed mid-session leaves the old stream quietly dead.
    """
    global _client, _connected
    key, access = _credentials()
    if not key or not access:
        return False

    wanted = _resolve(symbols) if symbols else {}
    with _lock:
        if _client is not None and _token_in_use != access:
            # A Kite websocket authenticates once, at connect. After a token
            # refresh the old stream is dead without saying so.
            stale = _client
            _client, _connected = None, False
            try:
                stale.close()
            except Exception:
                pass
        fresh = {t: s for t, s in wanted.items() if t not in _subscribed}
        _subscribed.update(wanted)
        client, connected = _client, _connected
        tokens = list(fresh)

    if client is None:
        with _lock:
            if _client is None:
                try:
                    _start(key, access)
                except Exception as error:
                    _note_error(str(error))
                    log.warning("ticker did not start: %s", error)
                    return False
        return True

    if connected and tokens:
        try:
            client.subscribe(tokens)
            client.set_mode(client.MODE_QUOTE, tokens)
        except Exception as error:
            log.warning("subscribe failed: %s", error)
    return True


def latest(symbols=()):
    """The last tick for each symbol the stream has seen."""
    with _lock:
        if not symbols:
            return dict(_latest)
        return {s: _latest[s] for s in
                ((x or "").strip().upper() for x in symbols) if s in _latest}


def state():
    with _lock:
        return {
            "connected": _connected,
            "streaming": len(_subscribed),
            "known": sorted(_latest),
            "error": _last_error,
        }


def default_symbols():
    return [name for name in ("NIFTY", "BANKNIFTY", "FINNIFTY", "SENSEX") if name in INDEX_MAP]
