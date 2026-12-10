"""Replay a strategy bar by bar, the way the day actually arrives.

The rules this file exists to enforce:

  A strategy never sees a bar it could not have seen. It is handed the closed
  bars up to now and nothing else, and its order fills at the NEXT bar's open.
  Deciding on a bar's close and filling at that same close is the classic way to
  invent an edge that does not exist.

  Both sides of the spread get paid. Filling at the mid is the most flattering
  assumption available in options and it is never made here.

  When a bar's range covers both the stop and the target, the stop is taken.
  Minute bars hide their own path, and assuming the happy ending is how a
  backtest turns a losing system into a winning one.
"""

from dataclasses import dataclass, field
from datetime import time

from .costs import load_rates, net_pnl
from .pricing import ModelPricer, atm_strike, next_weekly_expiry, spread_cost, years_to_expiry

MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)
SESSION_MINUTES = 375


@dataclass
class SimConfig:
    """Everything the simulation needs that is not the strategy itself."""

    bar_minutes: int = 1              # How many minutes one bar covers.
    lot_size: int = 75
    lots: int = 1
    strike_step: int = 50
    iv: float = 0.18
    spread_percent: float = 2.0        # Round-trip quoted spread, as a percent of premium.
    stop_percent: float = 25.0         # Of premium paid.
    target_percent: float = 50.0
    max_hold_minutes: int = 45
    square_off_minute: int = 15        # Minutes before the close to be flat.
    cooldown_minutes: int = 15         # Enforced wait after any exit.
    max_trades_per_day: int = 3
    daily_profit_target: float = 0.0   # Stop for the day once net profit reaches this. 0 = off.
    daily_loss_cap: float = 5000.0     # Stop for the day once net loss reaches this. 0 = off.
    expiry_weekday: int = 3            # Thursday.
    rates: object = field(default_factory=load_rates)


def _minutes_left(moment):
    return max((MARKET_CLOSE.hour * 60 + MARKET_CLOSE.minute)
               - (moment.hour * 60 + moment.minute), 0)


def _premium_at(pricer, spot, leg, moment):
    years = years_to_expiry(moment, leg["expiry"], _minutes_left(moment))
    return pricer.premium(spot, leg["strike"], leg["option_type"], years)


def simulate(bars, strategy, config=None, pricer=None):
    """Run one strategy over one series of underlying bars.

    `bars` are the index's own OHLC, not the option's: momentum belongs to the
    underlying, while theta and implied volatility distort the premium series
    past the point where an indicator on it means anything.
    """
    config = config or SimConfig()
    pricer = pricer or ModelPricer(iv=config.iv)
    quantity = config.lot_size * config.lots

    trades = []
    equity = 0.0
    curve = []
    position = None
    pending = None
    day = None
    day_pnl = 0.0
    day_trades = 0
    day_halted = None
    cooldown_until = None

    for index, bar in enumerate(bars):
        moment = bar["ts"]

        if day != moment.date():
            day, day_pnl, day_trades, day_halted, cooldown_until = moment.date(), 0.0, 0, None, None

        minutes_left = _minutes_left(moment)
        # A session that ends early in the data is still a session that ended:
        # carrying a leg into the next day would be a position the broker closed.
        last_of_day = (index + 1 >= len(bars)
                       or bars[index + 1]["ts"].date() != moment.date())
        must_be_flat = minutes_left <= config.square_off_minute or last_of_day

        # ---- fill anything decided on the previous bar, at this bar's open ----
        if pending is not None and position is None:
            spot = bar["open"]
            expiry = next_weekly_expiry(moment.date(), config.expiry_weekday)
            strike = atm_strike(spot, config.strike_step)
            leg = {"strike": strike, "option_type": pending["option_type"], "expiry": expiry}
            mid = _premium_at(pricer, spot, leg, moment)
            entry = mid + spread_cost(mid, config.spread_percent)   # You pay the offer.
            if entry > 0:
                position = {
                    **leg,
                    "entry_premium": round(entry, 2),
                    "entry_spot": spot,
                    "entry_ts": moment,
                    "entry_index": index,
                    "reason": pending["reason"],
                    "stop_premium": round(entry * (1 - config.stop_percent / 100), 2),
                    "target_premium": round(entry * (1 + config.target_percent / 100), 2),
                }
            pending = None

        # ---- manage an open leg on this bar ----
        if position is not None:
            low = _premium_at(pricer, bar["low"], position, moment)
            high = _premium_at(pricer, bar["high"], position, moment)
            if position["option_type"] == "PE":
                low, high = high, low   # A put is worth more when the index falls.

            held = (index - position["entry_index"]) * config.bar_minutes
            exit_premium, why = None, None

            if low <= position["stop_premium"]:
                # Stop before target whenever the bar could have hit both.
                exit_premium, why = position["stop_premium"], "stop hit"
            elif high >= position["target_premium"]:
                exit_premium, why = position["target_premium"], "target hit"
            elif must_be_flat:
                exit_premium, why = _premium_at(pricer, bar["close"], position, moment), "square off"
            elif held >= config.max_hold_minutes:
                exit_premium, why = _premium_at(pricer, bar["close"], position, moment), "time stop"

            if exit_premium is not None:
                fill = max(exit_premium - spread_cost(exit_premium, config.spread_percent), 0.05)
                result = net_pnl(position["entry_premium"], fill, quantity, config.rates)
                trades.append({
                    "entry_ts": position["entry_ts"].isoformat(),
                    "exit_ts": moment.isoformat(),
                    "held_minutes": held,
                    "strike": position["strike"],
                    "option_type": position["option_type"],
                    "expiry": position["expiry"].isoformat(),
                    "entry_premium": position["entry_premium"],
                    "exit_premium": round(fill, 2),
                    "entry_spot": position["entry_spot"],
                    "exit_spot": bar["close"],
                    "quantity": quantity,
                    "gross": result["gross"],
                    "charges": result["charges"],
                    "net": result["net"],
                    "exit_reason": why,
                    "entry_reason": position["reason"],
                })
                equity += result["net"]
                day_pnl += result["net"]
                day_trades += 1
                curve.append({"ts": moment.isoformat(), "equity": round(equity, 2)})
                position = None
                cooldown_until = index + max(1, config.cooldown_minutes // config.bar_minutes)

                if config.daily_profit_target and day_pnl >= config.daily_profit_target:
                    day_halted = "profit target reached"
                elif config.daily_loss_cap and day_pnl <= -config.daily_loss_cap:
                    day_halted = "loss cap reached"

        # ---- look for a new entry ----
        if position is None and pending is None and not must_be_flat and day_halted is None:
            blocked = (day_trades >= config.max_trades_per_day
                       or (cooldown_until is not None and index < cooldown_until))
            if not blocked:
                context = {
                    "minutes_left": minutes_left,
                    "trades_today": day_trades,
                    "day_pnl": round(day_pnl, 2),
                    "quantity": quantity,
                    "rates": config.rates,
                }
                action, reason = strategy(bars[: index + 1], context)
                if action in ("BUY_CE", "BUY_PE"):
                    pending = {"option_type": action[-2:], "reason": reason}

    return {
        "trades": trades,
        "equity_curve": curve,
        "net": round(equity, 2),
        "pricer": pricer.name,
        "optimistic": getattr(pricer, "optimistic", False),
        "bars": len(bars),
        "sessions": len({bar["ts"].date() for bar in bars}),
    }
