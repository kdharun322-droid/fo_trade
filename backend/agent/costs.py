"""What a round trip actually costs, so a backtest cannot flatter itself.

Charges on Indian options are close to fixed per trade: brokerage is a flat fee
per order and dominates everything else at small size. That single fact decides
how an intraday system should be built, so the whole harness is written on top
of this module rather than bolting costs on at the end.

Every rate is configurable and none is treated as gospel. The published rates
move with each budget, and the broker's own pages have disagreed with each other
on exchange transaction charges, so check these against a real contract note
before trusting a backtest that depends on them.
"""

import json
import os
from dataclasses import asdict, dataclass, replace
from pathlib import Path

RATES_FILE = Path(os.getenv("CHARGE_RATES_FILE") or Path(__file__).with_name("charge_rates.json"))


@dataclass(frozen=True)
class ChargeRates:
    """Rates as human-readable percentages, so 0.15 means 0.15 percent.

    Keeping them in the same units the broker publishes makes them checkable at
    a glance. Converting to fractions here is a one-line job; converting in your
    head while reading a pricing page is how a wrong rate survives review.
    """

    brokerage_per_order: float = 20.0      # Flat, per executed order, each leg.
    stt_sell_percent: float = 0.15         # On sell-side premium. Rose from 0.10 on 2026-04-01.
    exchange_txn_percent: float = 0.03553  # On premium, both sides. NSE. Verify: pages disagree.
    sebi_per_crore: float = 10.0           # On premium turnover, both sides.
    stamp_buy_percent: float = 0.003       # On buy-side premium only.
    gst_percent: float = 18.0              # On brokerage + transaction + SEBI.
    slippage_percent: float = 0.0          # Optional padding; the simulator models spread itself.

    @property
    def label(self):
        return f"₹{self.brokerage_per_order:.0f}/order, STT {self.stt_sell_percent}%"


def load_rates():
    """Rates from disk when they have been checked and saved, else the defaults."""
    if not RATES_FILE.exists():
        return ChargeRates()
    try:
        stored = json.loads(RATES_FILE.read_text())
    except (OSError, ValueError):
        return ChargeRates()
    known = {field: stored[field] for field in ChargeRates.__dataclass_fields__ if field in stored}
    return replace(ChargeRates(), **known)


def save_rates(rates):
    """Write the rates you have verified, so a backtest records which ones it used."""
    RATES_FILE.write_text(json.dumps(asdict(rates), indent=2))
    return rates


def round_trip(buy_premium, sell_premium, quantity, rates=None):
    """Every charge on one buy-then-sell option trade, itemised.

    Itemised rather than totalled because the breakdown is the argument: once you
    see brokerage dwarfing the statutory charges at one lot, the case for fewer
    and larger trades makes itself.
    """
    rates = rates or load_rates()
    buy_turnover = float(buy_premium) * quantity
    sell_turnover = float(sell_premium) * quantity
    turnover = buy_turnover + sell_turnover

    brokerage = 2 * rates.brokerage_per_order
    stt = sell_turnover * rates.stt_sell_percent / 100
    exchange = turnover * rates.exchange_txn_percent / 100
    sebi = turnover * rates.sebi_per_crore / 1e7
    stamp = buy_turnover * rates.stamp_buy_percent / 100
    gst = (brokerage + exchange + sebi) * rates.gst_percent / 100
    slippage = turnover * rates.slippage_percent / 100

    total = brokerage + stt + exchange + sebi + stamp + gst + slippage
    return {
        "brokerage": round(brokerage, 2),
        "stt": round(stt, 2),
        "exchange": round(exchange, 2),
        "sebi": round(sebi, 2),
        "stamp": round(stamp, 2),
        "gst": round(gst, 2),
        "slippage": round(slippage, 2),
        "total": round(total, 2),
        "turnover": round(turnover, 2),
    }


def break_even_exit(buy_premium, quantity, rates=None):
    """The exit premium at which the trade nets exactly zero.

    Worth solving rather than guessing, because most of the charges scale with
    the sell price, so the break-even is not simply entry plus a fixed fee. Any
    signal whose expected move does not clear this comfortably is a donation to
    the exchange.
    """
    rates = rates or load_rates()
    gst = rates.gst_percent / 100
    txn = rates.exchange_txn_percent / 100
    sebi = rates.sebi_per_crore / 1e7
    buy_turnover = float(buy_premium) * quantity

    # Charges that scale with the sell turnover, as a fraction of it.
    on_sell = rates.stt_sell_percent / 100 + txn + sebi + rates.slippage_percent / 100
    on_sell += gst * (txn + sebi)

    # Charges fixed once the entry is known.
    fixed = 2 * rates.brokerage_per_order * (1 + gst)
    fixed += buy_turnover * (txn + sebi + rates.stamp_buy_percent / 100 + rates.slippage_percent / 100)
    fixed += gst * buy_turnover * (txn + sebi)

    if on_sell >= 1:
        raise ValueError("These rates consume the whole sell value; check them.")
    return (buy_turnover + fixed) / (quantity * (1 - on_sell))


def break_even_move(buy_premium, quantity, rates=None):
    """How far the premium has to travel before you have made a single rupee."""
    return break_even_exit(buy_premium, quantity, rates) - float(buy_premium)


def net_pnl(buy_premium, sell_premium, quantity, rates=None):
    """Gross move less every charge, which is the only number that matters."""
    charges = round_trip(buy_premium, sell_premium, quantity, rates)
    gross = (float(sell_premium) - float(buy_premium)) * quantity
    return {
        "gross": round(gross, 2),
        "charges": charges["total"],
        "net": round(gross - charges["total"], 2),
        "cost_drag_percent": round(charges["total"] / abs(gross) * 100, 2) if gross else None,
        "breakdown": charges,
    }


def cost_table(buy_premium, lot_size, lot_counts=(1, 2, 5, 10), move=10.0, rates=None):
    """The same trade at several sizes, to show how the flat fee amortises.

    This is the table that answers "why minimal trades": the cost per lot falls
    by two thirds between one lot and five, because the brokerage does not move.
    """
    rates = rates or load_rates()
    rows = []
    for lots in lot_counts:
        quantity = lot_size * lots
        result = net_pnl(buy_premium, buy_premium + move, quantity, rates)
        rows.append({
            "lots": lots,
            "quantity": quantity,
            "charges": result["charges"],
            "per_lot": round(result["charges"] / lots, 2),
            "gross": result["gross"],
            "net": result["net"],
            "cost_drag_percent": result["cost_drag_percent"],
            "break_even_move": round(break_even_move(buy_premium, quantity, rates), 2),
        })
    return rows
