# 📈 F&O Trading Bot

A complete Indian Futures & Options (F&O) trading system with MACD+RSI strategy, intraday scalping, and 3 flexible operating modes.

## ✨ Features

- **MACD + RSI Strategy**: Technical analysis for buy/sell signals
- **Options Trading**: Call/Put signals with Greeks calculation
- **Intraday Scalping**: 5-min and 15-min trading signals
- **3 Operating Modes**:
  - 🟢 LOCAL (₹0/day) - Backtesting & Paper Trading
  - 🟡 HYBRID (₹10/day) - Limited Live Trading
  - 🔴 CLOUD (₹25/day) - Full Live Trading

## 🚀 Quick Start

```bash
# 1. Clone repository
git clone https://github.com/kdharun322-droid/fo_trade.git
cd fo_trade

# 2. Setup backend
cd backend
pip install -r requirements.txt
cp .env.example .env
# Add your Zerodha API credentials to .env

# 3. Setup frontend
cd ../frontend
npm install

# 4. Run both (in separate terminals)
# Terminal 1 - Backend
cd backend && python app.py

# Terminal 2 - Frontend
cd frontend && npm start
```

## 📊 API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/health` | GET | Health check |
| `/api/symbols` | GET | Available stocks |
| `/api/signals` | POST | MACD+RSI signals |
| `/api/options-signals` | POST | Options signals |
| `/api/intraday-signals` | POST | Intraday signals |
| `/api/modes` | GET | Operating modes |
| `/api/config/mode` | POST/GET | Switch mode |

## 🔑 Configuration

Create `.env` file with:
```
ZERODHA_API_KEY=your_key
ZERODHA_API_SECRET=your_secret
CAPITAL=100000
RISK_PERCENTAGE=2
```

## 📈 Trading Stocks

SBIN, INFY, TCS, RELIANCE, HDFC, LT, MARUTI, SUNPHARMA, WIPRO, BAJAJ-AUTO

## 💡 Usage

1. Login with Zerodha credentials
2. Select symbol and operating mode
3. View MACD/RSI signals
4. Place trades with risk management
5. Monitor portfolio

## 🛠️ Docker

```bash
docker-compose up
# Access: http://localhost:3000
```

## 📝 License

MIT License

## 🤝 Support

For issues: https://github.com/kdharun322-droid/fo_trade/issues
