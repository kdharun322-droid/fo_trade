"""Run the harness end to end and print a report you can argue with.

    python -m agent.report            # 5-minute bars, 60 sessions
    python -m agent.report 7d 1m 1    # whatever your data allows

Prints the in-sample run, the random-entry null, and the walk-forward result,
in that order and clearly labelled, because only the last of the three is
evidence of anything.
"""

import sys

from data_fetcher import fetch_history

from . import evaluate
from .rules import macd_rsi
from .simulator import SimConfig, simulate


def load_bars(symbol="NIFTY", period="60d", interval="5m"):
    """Underlying OHLC as plain dicts, from whichever source is configured."""
    frame = fetch_history(symbol, period=period, interval=interval)
    bars = []
    for stamp, row in frame.iterrows():
        moment = stamp.to_pydatetime().replace(tzinfo=None)
        bars.append({"ts": moment, "open": float(row["Open"]), "high": float(row["High"]),
                     "low": float(row["Low"]), "close": float(row["Close"]),
                     "volume": float(row.get("Volume", 0) or 0)})
    return [bar for bar in bars if bar["close"] > 0]


def _show(title, found):
    print(f"\n  {title}")
    if not found.get("trades"):
        print("    no trades")
        return
    print(f"    trades {found['trades']}  ({found['trades_per_day']}/day "
          f"over {found['sessions']} sessions)")
    print(f"    net ₹{found['net']:,.0f}   gross ₹{found['gross']:,.0f}   "
          f"charges ₹{found['charges']:,.0f}   drag {found['cost_drag_percent']}%")
    print(f"    win rate {found['win_rate']}%   profit factor {found['profit_factor']}   "
          f"expectancy ₹{found['expectancy']}")
    print(f"    max drawdown {found['max_drawdown_percent']}%   "
          f"best ₹{found['best']}   worst ₹{found['worst']}")


def run(symbol="NIFTY", period="60d", interval="5m", bar_minutes=5):
    bars = load_bars(symbol, period, interval)
    sessions = len({bar["ts"].date() for bar in bars})
    print("=" * 74)
    print(f"{symbol} {interval} — {len(bars)} bars over {sessions} sessions "
          f"({bars[0]['ts'].date()} to {bars[-1]['ts'].date()})")
    print("=" * 74)

    config = SimConfig(bar_minutes=bar_minutes, max_trades_per_day=3,
                       daily_profit_target=3000, daily_loss_cap=5000)

    plain = simulate(bars, macd_rsi(), config)
    _show("Default settings, IN-SAMPLE — not evidence, just a sighting shot:",
          evaluate.metrics(plain))

    null = evaluate.random_null(bars, config, trades_per_day=2, runs=15)
    print(f"\n  Random entries, same rules, {null['runs']} runs:")
    print(f"    median net ₹{null['median_net']:,.0f}   best ₹{null['best_net']:,.0f}   "
          f"worst ₹{null['worst_net']:,.0f}   median trades {null['median_trades']}")

    try:
        forward = evaluate.walk_forward(
            bars, macd_rsi,
            {"fast": [6, 12], "slow": [19, 26], "rsi_veto": [70, 75],
             "min_edge_multiple": [2.0, 3.0]},
            config, train_days=20, test_days=5)
        _show("WALK-FORWARD, out-of-sample — the only number that counts:",
              forward["out_of_sample"])
        print(f"    folds {len(forward['folds'])}   "
              f"combinations tried {forward['combinations_tried']}")
        print(f"    parameter stability (distinct picks per fold): "
              f"{forward['parameter_stability']}")
        decision = evaluate.verdict(forward["out_of_sample"], null)
        print(f"\n  VERDICT: {'PASSED' if decision['passed'] else 'FAILED'}")
        for problem in decision["problems"]:
            print(f"    - {problem}")
    except ValueError as error:
        print(f"\n  WALK-FORWARD: not possible. {error}")

    if plain["optimistic"]:
        print(f"\n  Priced by {plain['pricer']}. No IV crush is modelled, so real "
              f"results would be worse than these, not better.")
    print()


if __name__ == "__main__":
    arguments = sys.argv[1:]
    run(period=arguments[0] if arguments else "60d",
        interval=arguments[1] if len(arguments) > 1 else "5m",
        bar_minutes=int(arguments[2]) if len(arguments) > 2 else 5)
