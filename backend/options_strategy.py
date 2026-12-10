from datetime import date

from data_fetcher import _kite_client, fetch_history, get_market_instruments
from strategy import generate_signal


def get_option_suggestions(symbol):
    """Return a near-ATM call/put quote and a signal-aligned educational idea."""
    client = _kite_client()
    if client is None:
        raise ValueError("Set KITE_API_KEY and a fresh KITE_ACCESS_TOKEN to load option contracts.")

    normalized = (symbol or "").strip().upper()
    if not normalized:
        raise ValueError("A stock symbol is required.")

    underlying_history = fetch_history(normalized, period="3mo", interval="1d")
    signal = generate_signal(normalized, underlying_history)
    underlying_price = signal["price"]
    contracts = [
        item for item in get_market_instruments("NFO")
        if (item.get("name") or "").upper() == normalized
        and item.get("instrument_type") in {"CE", "PE"}
        and item.get("expiry")
        and item["expiry"] >= date.today()
    ]
    if not contracts:
        raise ValueError(f"No live NSE options contracts were found for {normalized}.")

    expiry = min(item["expiry"] for item in contracts)
    expiry_contracts = [item for item in contracts if item["expiry"] == expiry]
    strike = min({float(item["strike"]) for item in expiry_contracts}, key=lambda value: abs(value - underlying_price))
    at_strike = [item for item in expiry_contracts if float(item["strike"]) == strike]
    by_type = {item["instrument_type"]: item for item in at_strike}

    quote_keys = [f"NFO:{item['tradingsymbol']}" for item in by_type.values()]
    quotes = client.ltp(*quote_keys) if quote_keys else {}
    option_quotes = {}
    for option_type, contract in by_type.items():
        key = f"NFO:{contract['tradingsymbol']}"
        quote = quotes.get(key, {})
        option_quotes[option_type] = {
            "tradingsymbol": contract["tradingsymbol"],
            "strike": float(contract["strike"]),
            "expiry": expiry.isoformat(),
            "lot_size": int(contract["lot_size"]),
            "last_price": round(float(quote.get("last_price", contract.get("last_price", 0))), 2),
            "instrument_token": contract["instrument_token"],
        }

    bias = signal["signal"]
    suggested_type = "CE" if bias == "BUY" else "PE" if bias == "SELL" else None
    suggestion = option_quotes.get(suggested_type) if suggested_type else None
    return {
        "symbol": normalized,
        "underlying_price": underlying_price,
        "underlying_signal": bias,
        "rsi": signal["rsi"],
        "macd": signal["macd"],
        "expiry": expiry.isoformat(),
        "atm_strike": strike,
        "suggested_type": suggested_type,
        "suggestion": suggestion,
        "options": {"call": option_quotes.get("CE"), "put": option_quotes.get("PE")},
        "data_source": "Kite Connect",
        "as_of": signal["as_of"],
    }
