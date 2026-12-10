"""Judge a strategy the way a sceptic would.

Three rules here, each guarding against a way a backtest lies.

  Report out-of-sample only. Parameters are chosen on one window and scored on
  the next one, which the chooser never saw. In-sample numbers measure how well
  a search memorised the past and nothing else.

  Compare against random. A strategy that cannot beat entries thrown at the same
  hours, held for the same time, in the same size, is not reading the tape; it is
  collecting the market's drift and paying brokerage for the privilege. This is
  the most informative single number in the whole harness and almost nobody runs it.

  Carry the cost drag everywhere. Gross profit on an intraday option system is
  not an achievement. What survives charges is.
"""

import random
import statistics
from datetime import timedelta
from itertools import product

from .simulator import SimConfig, simulate


def metrics(result, starting_capital=100000):
    """The numbers that decide whether a system is worth risking money on."""
    trades = result["trades"]
    if not trades:
        return {"trades": 0, "net": 0.0, "verdict": "no trades"}

    nets = [trade["net"] for trade in trades]
    wins = [value for value in nets if value > 0]
    losses = [value for value in nets if value <= 0]
    gross_profit = sum(value for value in nets if value > 0)
    gross_loss = -sum(value for value in nets if value <= 0)
    charges = sum(trade["charges"] for trade in trades)
    gross = sum(trade["gross"] for trade in trades)

    equity, peak, drawdown = starting_capital, starting_capital, 0.0
    for value in nets:
        equity += value
        peak = max(peak, equity)
        drawdown = max(drawdown, (peak - equity) / peak * 100)

    sessions = max(result.get("sessions", 1), 1)
    return {
        "trades": len(trades),
        "trades_per_day": round(len(trades) / sessions, 2),
        "sessions": sessions,
        "net": round(sum(nets), 2),
        "gross": round(gross, 2),
        "charges": round(charges, 2),
        "cost_drag_percent": round(charges / abs(gross) * 100, 1) if gross else None,
        "win_rate": round(len(wins) / len(trades) * 100, 1),
        "profit_factor": round(gross_profit / gross_loss, 2) if gross_loss else None,
        "expectancy": round(statistics.mean(nets), 2),
        "avg_win": round(statistics.mean(wins), 2) if wins else 0.0,
        "avg_loss": round(statistics.mean(losses), 2) if losses else 0.0,
        "max_drawdown_percent": round(drawdown, 2),
        "best": round(max(nets), 2),
        "worst": round(min(nets), 2),
    }


def random_null(bars, config=None, trades_per_day=2, seed=0, runs=20):
    """Score random entries matched to the strategy's own habits.

    Same hours, same holding rules, same size, same charges. The only thing
    removed is the signal. Whatever this earns is what the market was handing
    out anyway, and a strategy has to beat it before any of its logic has
    earned the name.
    """
    config = config or SimConfig()
    rng = random.Random(seed)
    sessions = len({bar["ts"].date() for bar in bars}) or 1
    chance = trades_per_day / max(len(bars) / sessions, 1)

    outcomes = []
    for run in range(runs):
        local = random.Random(seed + run)

        def coin_flip(history, context):
            if local.random() > chance:
                return "WAIT", "no draw"
            return ("BUY_CE" if local.random() < 0.5 else "BUY_PE"), "random entry"

        outcomes.append(metrics(simulate(bars, coin_flip, config)))

    nets = [outcome["net"] for outcome in outcomes]
    counts = [outcome["trades"] for outcome in outcomes]
    return {
        "runs": runs,
        "median_net": round(statistics.median(nets), 2),
        "mean_net": round(statistics.mean(nets), 2),
        "best_net": round(max(nets), 2),
        "worst_net": round(min(nets), 2),
        "median_trades": round(statistics.median(counts), 1),
        "beat_threshold": round(max(nets), 2),
    }


def split_by_session(bars, train_days, test_days):
    """Cut the series into train/test blocks along whole trading days.

    Splitting mid-session would let a parameter chosen at 11am be scored on the
    same afternoon it was fitted to.
    """
    days = sorted({bar["ts"].date() for bar in bars})
    blocks = []
    start = 0
    while start + train_days + test_days <= len(days):
        train = set(days[start:start + train_days])
        test = set(days[start + train_days:start + train_days + test_days])
        blocks.append((
            [bar for bar in bars if bar["ts"].date() in train],
            [bar for bar in bars if bar["ts"].date() in test],
        ))
        start += test_days
    return blocks


def walk_forward(bars, build_strategy, grid, config=None, train_days=20, test_days=5,
                 objective=lambda m: m["net"]):
    """Fit on a window, score on the next one, and only ever report the latter.

    `grid` is a dict of parameter name to the values to try. It is kept small on
    purpose: every extra knob is another chance to fit noise, and with a few
    thousand bars there is not enough data to afford many.
    """
    config = config or SimConfig()
    blocks = split_by_session(bars, train_days, test_days)
    if not blocks:
        raise ValueError(
            f"Not enough history: {len({bar['ts'].date() for bar in bars})} sessions "
            f"cannot fill a {train_days}+{test_days} day walk-forward.")

    names = list(grid)
    combinations = [dict(zip(names, values)) for values in product(*(grid[name] for name in names))]

    folds, out_of_sample = [], []
    for number, (train, test) in enumerate(blocks, start=1):
        scored = []
        for params in combinations:
            result = simulate(train, build_strategy(**params), config)
            scored.append((objective(metrics(result)), params))
        scored.sort(key=lambda row: row[0], reverse=True)
        best_score, best_params = scored[0]

        tested = simulate(test, build_strategy(**best_params), config)
        folds.append({
            "fold": number,
            "chose": best_params,
            "in_sample": round(best_score, 2),
            "out_of_sample": metrics(tested),
            "test_sessions": tested["sessions"],
        })
        out_of_sample.extend(tested["trades"])

    combined = metrics({"trades": out_of_sample,
                        "sessions": sum(fold["test_sessions"] for fold in folds)})
    chosen = [fold["chose"] for fold in folds]
    return {
        "folds": folds,
        "out_of_sample": combined,
        "parameter_stability": {
            name: len({str(choice[name]) for choice in chosen}) for name in names
        },
        "combinations_tried": len(combinations),
    }


def verdict(out_of_sample, null, minimum_trades=100):
    """Say plainly whether this cleared the bar, and if not, which one it missed."""
    problems = []
    if out_of_sample["trades"] < minimum_trades:
        problems.append(
            f"only {out_of_sample['trades']} out-of-sample trades, "
            f"fewer than the {minimum_trades} needed to mean anything")
    if out_of_sample["net"] <= 0:
        problems.append("loses money after charges")
    elif null and out_of_sample["net"] <= null["best_net"]:
        problems.append(
            f"net ₹{out_of_sample['net']:,.0f} does not beat the best random run "
            f"(₹{null['best_net']:,.0f}), so the signal is not carrying it")
    factor = out_of_sample.get("profit_factor")
    if factor is not None and factor < 1.3:
        problems.append(f"profit factor {factor} is under 1.3")
    if out_of_sample.get("max_drawdown_percent", 0) > 15:
        problems.append(f"drawdown {out_of_sample['max_drawdown_percent']}% is over 15%")

    return {"passed": not problems, "problems": problems}
