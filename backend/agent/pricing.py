"""What the option was worth at a given moment of a backtest.

There is no free history of Indian option premiums, and the broker's own
historical feed drops expired contracts quickly, so a minute-level options
backtest has to model the premium from the index rather than read it.

That is a real compromise and it points one way: a modelled premium holds
implied volatility fixed, so it misses the crush that follows a sharp move and
the collapse on expiry day. Both of those hurt a buyer. Results from the model
pricer are therefore optimistic, and the harness says so in its own output
rather than letting a reader assume otherwise.
"""

from datetime import date, timedelta

from options_chain import black_scholes

SESSION_MINUTES = 375
RATE = 0.065
MIN_TRADING_MINUTES = 10


def next_weekly_expiry(day, weekday=3):
    """The next weekly expiry on or after a date. Thursday by default.

    Expiry distance drives theta, and theta is most of what a premium buyer
    fights, so a backtest that assumes a constant days-to-expiry quietly
    misprices every trade taken near the end of a week.
    """
    ahead = (weekday - day.weekday()) % 7
    return day + timedelta(days=ahead)


def years_to_expiry(moment, expiry, session_minutes_left):
    """Time left, counting only the tradable part of today.

    Floored a few minutes short of zero: an at-the-money option priced with no
    time remaining has unbounded theta and would report absurd decay on an
    expiry-day trade.
    """
    whole_days = (expiry - moment.date()).days
    remaining = max(session_minutes_left, 0) / SESSION_MINUTES
    return max(whole_days + remaining, MIN_TRADING_MINUTES / SESSION_MINUTES) / 365


class ModelPricer:
    """Premium from the index by Black-Scholes, at a fixed implied volatility."""

    name = "Black-Scholes from the index"
    optimistic = True

    def __init__(self, iv=0.18, rate=RATE):
        self.iv = iv
        self.rate = rate

    def premium(self, spot, strike, option_type, years):
        return black_scholes(spot, strike, years, self.rate, self.iv, option_type)["premium"]


class HistoricalPricer:
    """Premium read from real option bars, once you have them.

    Kept as a seam rather than a promise: the moment a Kite historical
    subscription or a locally recorded option series exists, the simulator can
    take this instead of the model and nothing else has to change.
    """

    name = "recorded option bars"
    optimistic = False

    def __init__(self, bars_by_contract):
        self.bars = bars_by_contract

    def premium(self, spot, strike, option_type, years, moment=None):
        series = self.bars.get((strike, option_type))
        if not series:
            raise KeyError(f"No recorded bars for {strike}{option_type}")
        if moment is None:
            return series[-1]["close"]
        usable = [bar for bar in series if bar["ts"] <= moment]
        if not usable:
            raise KeyError(f"No recorded bar for {strike}{option_type} at {moment}")
        return usable[-1]["close"]


def atm_strike(spot, step):
    """The strike a trader would actually be filled at."""
    return round(float(spot) / step) * step


def spread_cost(premium, spread_percent):
    """Half the quoted spread, which is what you give up on each side.

    Options quote wide, especially away from the money and late in the session.
    Filling a backtest at the mid is the single most flattering assumption
    available, so the simulator never does it.
    """
    return float(premium) * spread_percent / 100 / 2
