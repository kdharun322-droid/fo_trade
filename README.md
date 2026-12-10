# Daybook · Indian options desk

An options scalping platform for NSE and BSE derivatives. It reads the minute
tape on an underlying, picks one call or put leg, and shows the premium entry,
the stop, the target and the capital at risk before anything is sent.

Options are the instrument here, not an afterthought. Every screen talks in
strikes, premiums, lots and expiries.

## What it does

**Minute desk** — the main screen. Pick an underlying and a timeframe (1m, 3m,
5m, 15m) and it returns a single leg to trade:

```
BUY NIFTY 25700 PE          (ATM, expiry 2026-12-10, lot 75)
entry ₹37.44   stop ₹28.08   target ₹56.16   R:R 1:2
₹2,808 capital   ₹702 max loss   ₹1,404 max gain
spot 25,722 → target 25,678 / stop 25,745
hold ~3 min   theta ₹-0.25/min   closes in 0 min
```

It also says *why*: EMA 9/21 position, RSI, VWAP, rate of change and volume.
When the EMAs keep crossing it refuses to trade and says the tape is chopping,
because buying premium into a flat market is how a scalping account bleeds out.

A conviction-ranked scan runs beside it so you can see which underlying is
actually moving, and the whole screen refreshes every 10 seconds on 1-minute.

**Option chain** — the CE | strike | PE ladder with delta, gamma, theta and
vega on every leg, ATM marked.

**Market room** — candlestick charts from 1-minute to daily, with SMA 20 and
volume, across the full F&O universe.

**Paper book** — the same contracts and lot sizes with imaginary money.

**Backtest** — premium in, premium out, with win rate, profit factor and
drawdown.

**Live orders** — NFO/BFO option orders through Zerodha. Disabled until a
broker token exists, and it confirms the exact contract before sending.

## Running it

```bash
git clone https://github.com/kdharun322-droid/fo_trade.git
cd fo_trade

# Backend (needs Python 3.10+)
cd backend
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # add your Zerodha keys
python app.py            # http://localhost:5001

# Frontend, in a second terminal
cd frontend
npm install
npm start                # http://localhost:3000
```

Or with Docker:

```bash
cp backend/.env.example .env
docker-compose up
```

## Broker credentials

Create a **Kite Connect** app at [console.zerodha.com](https://console.zerodha.com)
with redirect URL `http://localhost:3000`, then put the keys in `backend/.env`:

```
ZERODHA_API_KEY=...
ZERODHA_API_SECRET=...
ZERODHA_ACCESS_TOKEN=...
CAPITAL=100000
RISK_PERCENTAGE=2
```

Without a token the platform still runs: it reads delayed public data and
prices options from Black-Scholes instead of the live chain. It labels which
source it used, so you always know whether a premium is traded or modelled.
Access tokens expire daily and have to be regenerated.

## API

| Endpoint | Purpose |
|---|---|
| `GET /api/options/universe` | Tradable F&O underlyings |
| `GET /api/options/contract` | Lot size, strike step, expiries |
| `GET /api/options/chain` | CE/PE ladder with greeks |
| `POST /api/options/scalp` | One leg to trade, with levels |
| `POST /api/options/scan` | Several underlyings, ranked |
| `GET /api/chart` | OHLCV candles, 1m to 1d |
| `GET /api/quote` `GET /api/indices` | Live prices |
| `POST /api/backtest` | Run closed legs through the engine |
| `POST /api/paper-trading/*` | Practice orders and book |
| `POST /api/place-order` | Live NFO/BFO order |

## A caution

Backtests here do not deduct brokerage, STT or slippage. On a scalping book
those costs are the difference between an edge and an expensive hobby. Nothing
in this repository is financial advice, and every signal is a starting point
for your own judgement rather than a reason to click buy.

## License

MIT
