#!/usr/bin/env python3
"""Walk through an options scalp end to end, from the tape to the order ticket."""

from backtest_engine import BacktestEngine
from options_chain import build_chain, contract_spec
from options_scalper import scalp_signal, scan
from paper_trading import PaperTradingEngine
from risk_manager import RiskManager

UNDERLYING = "NIFTY"


def rule(title):
    print(f"\n{title}\n{'-' * len(title)}")


def show_contract():
    rule(f"1. What {UNDERLYING} options actually trade as")
    spec = contract_spec(UNDERLYING)
    print(f"lot size      {spec['lot_size']}")
    print(f"strike step   {spec['strike_step']}")
    print(f"expiries      {', '.join(spec['expiries'][:3])}")
    print(f"source        {spec['source']}")


def show_chain():
    rule("2. The strike ladder around the money")
    chain = build_chain(UNDERLYING, depth=3)
    print(f"spot {chain['spot']}   ATM {chain['atm_strike']}   {chain['days_to_expiry']}d to expiry")
    print(f"premiums: {chain['premium_source']}\n")
    print(f"{'CE':>10} {'delta':>8}  | {'STRIKE':^9} |  {'PE':<10} {'delta':<8}")
    for row in chain["rows"]:
        call, put = row["call"], row["put"]
        print(f"{call['premium']:>10} {call['delta']:>8}  | {row['strike']:^9.0f} |  {put['premium']:<10} {put['delta']:<8}")
    return chain


def show_signal():
    rule("3. The 1-minute signal")
    signal = scalp_signal(UNDERLYING, timeframe="1m")
    if signal["action"] == "WAIT":
        print(f"WAIT — {signal['note']}")
        for reason in signal["reasons"]:
            print(f"  · {reason}")
        return None

    print(f"BUY {signal['underlying']} {signal['strike']:.0f} {signal['option_type']} ({signal['moneyness']})")
    print(f"  entry  ₹{signal['entry_premium']}")
    print(f"  stop   ₹{signal['stop_premium']}   target ₹{signal['target_premium']}   R:R 1:{signal['risk_reward']}")
    print(f"  qty {signal['lot_size']}  →  ₹{signal['capital_required']} in, ₹{signal['max_loss']} at risk")
    print(f"  spot {signal['spot']} needs {signal['spot_move_for_target']} pts (~{signal['expected_hold_minutes']} min)")
    print(f"  theta ₹{signal['theta_per_minute']}/min · {signal['minutes_to_close']} min to close")
    for reason in signal["reasons"]:
        print(f"  + {reason}")
    for warning in signal["warnings"]:
        print(f"  ! {warning}")
    return signal


def show_sizing(signal):
    rule("4. How many lots the account can carry")
    manager = RiskManager(capital=100000, risk_percentage=2.0)
    risk_per_lot = (signal["entry_premium"] - signal["stop_premium"]) * signal["lot_size"]
    budget = manager.capital * manager.risk_percentage / 100
    lots = max(1, int(budget // risk_per_lot))
    print(f"capital ₹{manager.capital:,}  ·  2% risk budget ₹{budget:,.0f}")
    print(f"risk per lot ₹{risk_per_lot:,.0f}  →  {lots} lot(s), ₹{risk_per_lot * lots:,.0f} at risk")
    return lots


def show_paper(signal, lots):
    rule("5. Taking it in the paper book")
    book = PaperTradingEngine(initial_capital=100000)
    label = f"{signal['underlying']} {signal['strike']:.0f} {signal['option_type']}"
    quantity = signal["lot_size"] * lots

    entry = book.place_order(label, quantity, signal["entry_premium"], "BUY")
    book.execute_order(entry["order_id"], signal["entry_premium"])
    print(f"bought {quantity} of {label} at ₹{signal['entry_premium']}")

    exit_order = book.place_order(label, quantity, signal["target_premium"], "SELL")
    book.execute_order(exit_order["order_id"], signal["target_premium"])
    print(f"sold   {quantity} of {label} at ₹{signal['target_premium']}")

    summary = book.get_portfolio_summary()
    print(f"book: ₹{summary['portfolio_value']:,.2f}  ·  P&L ₹{summary['total_pnl']:,.2f} ({summary['total_pnl_percent']}%)")


def show_backtest():
    rule("6. What a week of these legs looks like")
    engine = BacktestEngine(initial_capital=100000)
    legs = [
        ("NIFTY 25700 CE", 68, 102, 75),
        ("NIFTY 25650 PE", 55, 41, 75),
        ("BANKNIFTY 57400 CE", 240, 318, 35),
        ("NIFTY 25750 CE", 44, 66, 75),
        ("FINNIFTY 23400 PE", 118, 95, 65),
    ]
    for symbol, entry, exit_price, quantity in legs:
        engine.execute_trade(symbol, entry, exit_price, quantity, "LONG")
    engine.print_report()


def show_scan():
    rule("7. Where the move is right now")
    for row in scan(["NIFTY", "BANKNIFTY", "FINNIFTY", "SENSEX"], timeframe="1m")["signals"]:
        if row["action"] == "BUY":
            print(f"  {row['underlying']:<12} BUY {row['option_type']} {row['strike']:>8.0f} @ ₹{row['entry_premium']:<9} score {row['score']:+d}")
        elif row["action"] == "WAIT":
            print(f"  {row['underlying']:<12} no setup (score {row['score']:+d})")
        else:
            print(f"  {row['underlying']:<12} {row['error'][:52]}")


if __name__ == "__main__":
    print("DAYBOOK · options scalping walkthrough")
    show_contract()
    show_chain()
    signal = show_signal()
    if signal:
        show_paper(signal, show_sizing(signal))
    show_backtest()
    show_scan()
    print("\nNothing above placed a real order.")
