# What has been tested, and what it showed

A record of signals this project has measured, so none of them has to be
re-litigated from a chart. Every result here came from `agent/hunt.py` or
`agent/report.py`, under the same protocol: discovery and holdout cut before
any measurement, a permutation null, and a cost hurdle expressed in index
points so the edge and the cost of acting on it are in the same units.

Re-run any of it with:

    ./fo hunt 365d 5m 50        # period, interval, holdout sessions
    ./fo report                 # the full walk-forward backtest

## The headline

**Nineteen candidate signals have been tested. None has cleared its costs.**

The reason is not brokerage and not the spread. It is theta. A weekly
at-the-money option held for sixty minutes loses about **8 index points** of
time value *with a zero spread and zero charges*:

| spread assumed | hurdle at 60m | of which theta | spread | charges |
|---|---|---|---|---|
| 2.0% | 18.08 pts | 4.28 | 4.25 | 1.13 |
| 0.8% (measured) | 13.31 pts | 4.28 | 1.70 | 1.13 |
| 0.5% | 12.12 pts | 4.28 | 1.06 | 1.13 |
| 0.0% | 10.13 pts | 4.28 | 0.00 | 1.13 |

No signal tested has produced an edge above 8 points. The best was 7.92.

## Run of 2026-12-10 — 19 candidates, NIFTY 5m

247 sessions of Kite data: 197 discovery (2025-12-11 to 2026-09-28), 50
holdout (2026-09-29 to 2026-12-10). 38 tests, so chance alone was expected to
deliver about 1.9 false positives at the 5% level.

**Survived discovery: 0.** No holdout test was warranted.

Closest, and worth knowing about:

| candidate | hold | events | edge pts | hit % | p | hurdle |
|---|---|---|---|---|---|---|
| supertrend 10/3 | 60m | 158 | **7.92** | 54.4 | 0.044 | 18.03 |
| opening range fade | 60m | 185 | 8.02 | 49.7 | 0.026 | 18.03 |
| gap continuation | 60m | 196 | 6.90 | 55.6 | 0.039 | 18.03 |
| TWAP follow 1.5x | 60m | 5271 | 2.82 | 52.1 | **0.0007** | 18.03 |
| alphatrend 14/2 | 60m | 867 | 1.75 | 52.4 | 0.164 | 18.03 |
| candle range 1.0x | 60m | 1514 | 1.46 | 50.3 | 0.159 | 18.03 |

Three results landed at p < 0.05, which is what 38 tests produce by chance.
TWAP follow is the one genuine statistical finding — p = 0.0007 on 5,271
events — and its edge is 2.82 points against a hurdle of 18. It is a real
effect that cannot be traded through an option.

The clock control (fire at the same minute daily, always the same way) stayed
flat at p = 0.75, so the period itself did not drift. That matters: it means
the nulls are honest rather than everything inheriting a market trend.

## Earlier runs

- **MACD on the index**, 16 configurations: best edge 5.02 pts against an
  18.06 hurdle; one configuration reached p = 0.0493 where 0.8 was expected by
  chance. A follow-up at longer holds reversed sign at 90 and 120 minutes, so
  the apparent "edge grows with hold" pattern was noise.
- **Walk-forward backtest** of the MACD/RSI rule on options, 60 sessions:
  out-of-sample net -₹42,781 over 95 trades, profit factor 0.58, win rate
  33.7%, drawdown 43.7%. **VERDICT FAILED.**
- **Thirteen candidates, 2026-12-09** on 60 sessions of Yahoo data: `momentum
  30m` (5.27 pts, p = 0.006) and `TWAP follow 1.5x` (7.09 pts, p = 0.0005)
  both cleared discovery and both died on the holdout — momentum fell to 2.12
  pts (p = 0.22), TWAP follow flipped sign to -1.33. On a full year of real
  exchange data TWAP follow measures 2.82, so the 7.09 was small-sample luck.

## What would change the answer

Not more indicators of the same family. The three added on 2026-12-10
(Supertrend, AlphaTrend, Candle Range Theory) were the first structural
departure from moving averages, and CRT landed in the same place as the rest.

What would actually move the hurdle:

- **Shorter holds.** Theta is linear in time; a 15-minute hold costs roughly a
  quarter of a 60-minute one. The edge has to survive the shorter window.
- **Deeper in the money.** A 600-point ITM weekly ran a hurdle of 10.6 points
  against 18.2 for the ATM, because delta rises faster than premium.
- **Futures rather than options.** No theta at all. The hurdle there is 15.5
  points at 0.05% STT and 7.8 at 0.02%.
- **Selling rather than buying.** Theta becomes income. Unbounded loss, and
  the daily cap cannot size it — see `broker.py` and the cap's own notes.

## Data

`agent/recorder.py` has been capturing 1-minute bars and 60-second option
chain snapshots since 2026-12-10. The spread figure above (0.8% median,
near-the-money) came from a single post-close snapshot of 42 legs; read the
recorded distribution with `./fo collect spreads` once a week of sessions has
accumulated. Intraday spreads will be wider than a closing book.
