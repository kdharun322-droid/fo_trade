"""Option chain construction for NSE/BSE F&O instruments."""

import math
import os
from datetime import date, datetime, timedelta

from data_fetcher import fetch_latest_quote, get_market_instruments, quote_keys

# Fallback contract specs used only when the Kite instrument master is unavailable.
# Exchange lot sizes are revised periodically, so Kite is always preferred.
# Lots last checked against the instrument master on 2026-12-11, when four of
# the five were stale: NIFTY 75, BANKNIFTY 35, FINNIFTY 65 and MIDCPNIFTY 140
# were all a revision behind. Kite is preferred over this table precisely
# because that keeps happening -- but the research harness reads the table
# when it runs offline, so a stale entry there quietly prices every backtest.
INDEX_SPECS = {
    "NIFTY": {"lot": 65, "strike_step": 50, "exchange": "NFO", "weekly": True, "weekday": 3},
    "BANKNIFTY": {"lot": 30, "strike_step": 100, "exchange": "NFO", "weekly": False, "weekday": 3},
    "FINNIFTY": {"lot": 60, "strike_step": 50, "exchange": "NFO", "weekly": False, "weekday": 1},
    "MIDCPNIFTY": {"lot": 120, "strike_step": 25, "exchange": "NFO", "weekly": False, "weekday": 0},
    "SENSEX": {"lot": 20, "strike_step": 100, "exchange": "BFO", "weekly": True, "weekday": 1},
}

STOCK_LOTS = {
    "SBIN": 750, "INFY": 400, "TCS": 175, "RELIANCE": 500, "HDFCBANK": 550,
    "ICICIBANK": 700, "AXISBANK": 625, "KOTAKBANK": 400, "LT": 150, "MARUTI": 50,
    "SUNPHARMA": 350, "WIPRO": 3000, "BAJAJ-AUTO": 75, "ITC": 1600, "TATAMOTORS": 1425,
    "TATASTEEL": 5500, "ADANIENT": 300, "HINDUNILVR": 300, "BHARTIARTL": 475,
    "ASIANPAINT": 200, "HCLTECH": 350, "TECHM": 600, "TITAN": 175, "ULTRACEMCO": 50,
    "BAJFINANCE": 125, "M&M": 200, "POWERGRID": 1800, "NTPC": 1500, "ONGC": 3850,
    "COALINDIA": 2100, "JSWSTEEL": 675, "HINDALCO": 1400, "GRASIM": 250, "CIPLA": 650,
    "DRREDDY": 625, "DIVISLAB": 100, "NESTLEIND": 250, "BRITANNIA": 125, "EICHERMOT": 175,
    "HEROMOTOCO": 150, "BAJAJFINSV": 500, "INDUSINDBK": 700, "SBILIFE": 375,
    "HDFCLIFE": 1100, "ADANIPORTS": 400, "APOLLOHOSP": 125, "TATACONSUM": 450,
    "UPL": 1300, "BPCL": 1800, "IOC": 4875, "VEDL": 1150, "ZOMATO": 3225,
    "PAYTM": 725, "DLF": 825, "PNB": 8000, "BANKBARODA": 2925, "CANBK": 6750,
}

INDEX_UNIVERSE = ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "SENSEX"]

# Risk-free rate used for discounting. Short-dated options barely notice it.
RATE = 0.065


def _norm_cdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _norm_pdf(x):
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def black_scholes(spot, strike, years, rate, iv, option_type, floor=0.05):
    """Price an option and return its greeks.

    `floor` keeps quoted premiums at a tradable tick; pass 0 when solving for
    implied vol, where a floored price would break the monotonicity bisection needs.
    """
    years = max(float(years), 1.0 / (365 * 24 * 6))
    iv = max(float(iv), 0.01)
    if spot <= 0 or strike <= 0:
        return {"premium": 0.0, "delta": 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0}

    d1 = (math.log(spot / strike) + (rate + 0.5 * iv * iv) * years) / (iv * math.sqrt(years))
    d2 = d1 - iv * math.sqrt(years)
    discount = math.exp(-rate * years)
    gamma = _norm_pdf(d1) / (spot * iv * math.sqrt(years))
    vega = spot * _norm_pdf(d1) * math.sqrt(years) / 100

    if option_type == "CE":
        premium = spot * _norm_cdf(d1) - strike * discount * _norm_cdf(d2)
        delta = _norm_cdf(d1)
        theta = (-(spot * _norm_pdf(d1) * iv) / (2 * math.sqrt(years)) - rate * strike * discount * _norm_cdf(d2)) / 365
    else:
        premium = strike * discount * _norm_cdf(-d2) - spot * _norm_cdf(-d1)
        delta = _norm_cdf(d1) - 1
        theta = (-(spot * _norm_pdf(d1) * iv) / (2 * math.sqrt(years)) + rate * strike * discount * _norm_cdf(-d2)) / 365

    return {
        "premium": round(max(premium, floor), 2),
        "delta": round(delta, 4),
        "gamma": round(gamma, 6),
        "theta": round(theta, 3),
        "vega": round(vega, 3),
    }


def implied_vol(spot, strike, years, rate, premium, option_type, default=0.18):
    """Back the volatility out of a traded premium so re-pricing starts from the fill.

    Without this a position registered at its actual fill would jump in value the
    moment the monitor re-prices it at some assumed vol.

    A premium at or below intrinsic cannot be solved -- the bisection has no
    monotonic range to search. Callers that would rather know than be handed a
    guess pass default=None.
    """
    premium = float(premium)
    intrinsic = max(spot - strike, 0) if option_type == "CE" else max(strike - spot, 0)
    if premium <= intrinsic or premium <= 0.05:
        return default

    low, high = 0.01, 5.0
    for _ in range(64):
        mid = (low + high) / 2
        if black_scholes(spot, strike, years, rate, mid, option_type, floor=0)["premium"] < premium:
            low = mid
        else:
            high = mid
    return round((low + high) / 2, 4)


def _kite_contracts(underlying):
    """Read live F&O contracts for an underlying from the Kite instrument master."""
    exchange = "BFO" if underlying in {"SENSEX", "BANKEX"} else "NFO"
    contracts = [
        row for row in get_market_instruments(exchange)
        if row.get("name") == underlying and row.get("instrument_type") in {"CE", "PE"}
    ]
    if not contracts:
        raise ValueError(f"No option contracts listed for {underlying}.")
    return contracts


def tradingsymbol_for(underlying, expiry, strike, option_type):
    """The exchange's own name for one contract, looked up rather than built.

    Returns None instead of raising when there is no broker session or no such
    contract, because every caller of this wants a name to route an order with
    and would rather be told it has none than be handed a guess. The naming has
    changed before, and a guessed symbol fails by quietly returning no quote.
    """
    try:
        contracts = _kite_contracts(underlying.upper())
    except Exception:
        return None
    for row in contracts:
        if (str(row.get("expiry")) == str(expiry)
                and row.get("instrument_type") == option_type
                and float(row.get("strike") or 0) == float(strike)):
            return row["tradingsymbol"]
    return None


def live_premium(tradingsymbol, exchange="NFO"):
    """What this contract is actually trading at, or None without a session.

    The scalper prices a leg with Black-Scholes at a fixed volatility, which is
    fine for ranking setups and wrong for spending money: on a quiet evening
    that model sat 41% above the real quote. Anything that leads to an order
    should be anchored here instead, and fall back to the model only when there
    is nothing live to anchor to.
    """
    from data_fetcher import _kite_client

    client = _kite_client()
    if client is None or not tradingsymbol:
        return None
    try:
        key = f"{exchange}:{tradingsymbol}"
        quote = quote_keys([key]).get(key)
    except Exception:
        return None
    price = (quote or {}).get("last_price")
    return round(float(price), 2) if price else None


def contract_spec(underlying):
    """Lot size, strike step and expiry list, preferring the live instrument master."""
    underlying = (underlying or "").strip().upper()
    try:
        contracts = _kite_contracts(underlying)
        strikes = sorted({float(row["strike"]) for row in contracts if row.get("strike")})
        gaps = sorted({round(b - a, 2) for a, b in zip(strikes, strikes[1:]) if b > a})
        expiries = sorted({row["expiry"] for row in contracts if row.get("expiry")})
        return {
            "underlying": underlying,
            "lot_size": int(contracts[0]["lot_size"]),
            "strike_step": gaps[0] if gaps else 50,
            "expiries": [e.isoformat() if hasattr(e, "isoformat") else str(e) for e in expiries[:6]],
            "source": "Kite instrument master",
        }
    except Exception:
        pass

    if underlying in INDEX_SPECS:
        spec = INDEX_SPECS[underlying]
        return {
            "underlying": underlying,
            "lot_size": spec["lot"],
            "strike_step": spec["strike_step"],
            "expiries": _computed_expiries(spec["weekday"], spec["weekly"]),
            "source": "fallback table",
        }

    return {
        "underlying": underlying,
        "lot_size": STOCK_LOTS.get(underlying, 1),
        "strike_step": None,
        "expiries": _computed_expiries(3, False),
        "source": "fallback table",
    }


def _computed_expiries(weekday, weekly, count=4):
    """Derive upcoming expiry dates when the instrument master is unavailable."""
    today = date.today()
    results = []
    if weekly:
        cursor = today + timedelta(days=(weekday - today.weekday()) % 7)
        for _ in range(count):
            results.append(cursor)
            cursor = cursor + timedelta(days=7)
        return [d.isoformat() for d in results]

    month_cursor = today.replace(day=1)
    while len(results) < count:
        next_month = (month_cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
        cursor = next_month - timedelta(days=1)
        while cursor.weekday() != weekday:
            cursor -= timedelta(days=1)
        if cursor >= today:
            results.append(cursor)
        month_cursor = next_month
    return [d.isoformat() for d in results]


def strike_step_for(underlying, spot, spec_step=None):
    if spec_step:
        return spec_step
    if underlying in INDEX_SPECS:
        return INDEX_SPECS[underlying]["strike_step"]
    for threshold, step in ((100, 2.5), (250, 5), (500, 10), (1000, 20), (2500, 50), (5000, 100)):
        if spot < threshold:
            return step
    return 100


def atm_strike(spot, step):
    return round(spot / step) * step


def days_to_expiry(expiry_iso):
    try:
        expiry = datetime.fromisoformat(str(expiry_iso)).date()
    except ValueError:
        return 7
    return max((expiry - date.today()).days, 0)


def _live_premiums(underlying, expiry_iso, strikes):
    """Pull traded premiums for the requested strikes from Kite, if authenticated."""
    from data_fetcher import _kite_client

    client = _kite_client()
    if client is None:
        return {}

    exchange = "BFO" if underlying in {"SENSEX", "BANKEX"} else "NFO"
    contracts = [
        row for row in get_market_instruments(exchange)
        if row.get("name") == underlying
        and row.get("instrument_type") in {"CE", "PE"}
        and str(row.get("expiry")) == str(expiry_iso)
        and float(row.get("strike") or 0) in strikes
    ]
    if not contracts:
        return {}

    keys = [f"{exchange}:{row['tradingsymbol']}" for row in contracts[:120]]
    quotes = quote_keys(keys)
    premiums = {}
    for row in contracts:
        quote = quotes.get(f"{exchange}:{row['tradingsymbol']}")
        if not quote:
            continue
        premiums[(float(row["strike"]), row["instrument_type"])] = {
            "premium": round(float(quote.get("last_price") or 0), 2),
            "oi": quote.get("oi", 0),
            "volume": quote.get("volume", 0),
            "tradingsymbol": row["tradingsymbol"],
        }
    return premiums


def _marked(model, live, spot, strike, years, fallback_iv, option_type):
    """Take the live premium and the greeks that go with it.

    Overwriting only the premium leaves delta, gamma, theta and vega describing
    an option priced at the assumed vol, printed beside a premium the market
    set at a different one. Theta is where that hurts: at a measured 13.6% the
    25650 put decays 15.98 a day, while the 18% assumption showed 21.83 -- 37%
    of decay that is not there, on the figure a scalper is racing.

    So the vol is backed out of the premium first, and the greeks recomputed at
    it. Deep in the money a premium at or below intrinsic cannot be solved; the
    model greeks stay and `iv` says None, rather than quietly implying the
    assumption was a measurement.
    """
    solved = implied_vol(spot, strike, years, RATE, live["premium"], option_type, default=None)
    greeks = (black_scholes(spot, strike, years, RATE, solved, option_type)
              if solved else model)
    return {**greeks,
            "premium": live["premium"],
            "iv": round(solved * 100, 2) if solved else None,
            "iv_source": "solved from the premium" if solved else "assumed",
            "oi": live["oi"],
            "volume": live["volume"],
            "tradingsymbol": live["tradingsymbol"]}


def build_chain(underlying, expiry=None, depth=7, iv=0.18):
    """Build a CE/PE strike ladder around the money with greeks for each leg."""
    underlying = (underlying or "").strip().upper()
    quote = fetch_latest_quote(underlying)
    spot = quote["price"]

    spec = contract_spec(underlying)
    step = strike_step_for(underlying, spot, spec.get("strike_step"))
    expiry = expiry or (spec["expiries"][0] if spec["expiries"] else None)
    dte = days_to_expiry(expiry)
    years = max(dte, 0.25) / 365

    centre = atm_strike(spot, step)
    strikes = [centre + (i - depth) * step for i in range(depth * 2 + 1)]
    live = _live_premiums(underlying, expiry, set(strikes))

    rows = []
    for strike in strikes:
        call = black_scholes(spot, strike, years, RATE, iv, "CE")
        put = black_scholes(spot, strike, years, RATE, iv, "PE")
        call_live = live.get((float(strike), "CE"))
        put_live = live.get((float(strike), "PE"))
        if call_live and call_live["premium"] > 0:
            call = _marked(call, call_live, spot, strike, years, iv, "CE")
        if put_live and put_live["premium"] > 0:
            put = _marked(put, put_live, spot, strike, years, iv, "PE")
        rows.append({
            "strike": strike,
            "moneyness": "ATM" if strike == centre else ("ITM" if strike < centre else "OTM"),
            "call": call,
            "put": put,
        })

    return {
        "underlying": underlying,
        "spot": spot,
        "change_percent": quote.get("change_percent", 0),
        "atm_strike": centre,
        "strike_step": step,
        "lot_size": spec["lot_size"],
        "expiry": expiry,
        "expiries": spec["expiries"],
        "days_to_expiry": dte,
        "premium_source": "Kite live" if live else "Black-Scholes estimate",
        "spec_source": spec["source"],
        "rows": rows,
    }


def fno_universe():
    """List tradable F&O underlyings, preferring the live instrument master."""
    try:
        names = sorted({
            row["name"] for row in get_market_instruments("NFO")
            if row.get("instrument_type") in {"CE", "PE"} and row.get("name")
        })
        indices = [n for n in INDEX_UNIVERSE if n in names or n == "SENSEX"]
        stocks = [n for n in names if n not in INDEX_UNIVERSE]
        return {"indices": indices, "stocks": stocks, "source": "Kite instrument master"}
    except Exception:
        return {
            "indices": INDEX_UNIVERSE,
            "stocks": sorted(STOCK_LOTS),
            "source": "fallback table",
        }
