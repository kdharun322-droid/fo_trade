import pandas as pd


def generate_signal(symbol, history):
    """Calculate MACD and RSI from fetched market closing prices."""
    close = history["Close"].astype(float).dropna()
    if len(close) < 26:
        raise ValueError("At least 26 closing prices are needed to calculate a signal.")

    macd_line = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    macd_signal = macd_line.ewm(span=9, adjust=False).mean()
    delta = close.diff()
    average_gain = delta.clip(lower=0).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    average_loss = -delta.clip(upper=0).ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
    relative_strength = average_gain / average_loss.where(average_loss != 0)
    rsi = 100 - (100 / (1 + relative_strength))
    rsi = rsi.fillna(100).where(average_loss != 0, 100)

    last_price = float(close.iloc[-1])
    latest_macd = float(macd_line.iloc[-1])
    latest_macd_signal = float(macd_signal.iloc[-1])
    latest_rsi = float(rsi.iloc[-1])

    signal = "HOLD"
    if latest_macd > latest_macd_signal and latest_rsi < 70:
        signal = "BUY"
    elif latest_macd < latest_macd_signal and latest_rsi > 30:
        signal = "SELL"

    previous_close = float(close.iloc[-2])
    return {
        "symbol": symbol,
        "signal": signal,
        "price": round(last_price, 2),
        "change_percent": round((last_price / previous_close - 1) * 100, 2),
        "macd": round(latest_macd, 4),
        "macd_signal": round(latest_macd_signal, 4),
        "rsi": round(latest_rsi, 2),
        "sma": round(float(close.tail(20).mean()), 2),
        "confidence": round(min(abs(latest_macd - latest_macd_signal) / last_price * 1000, 1), 2),
        "as_of": history.index[-1].isoformat(),
        "data_source": history.attrs.get("data_source", "Unknown"),
    }


def generate_intraday_signal(symbol, history, timeframe):
    """Create an intraday signal and risk levels from recent intraday bars."""
    close = history["Close"].astype(float).dropna()
    if len(close) < 2:
        raise ValueError("Not enough intraday bars to calculate a signal.")

    signal_data = generate_signal(symbol, history)
    price = float(close.iloc[-1])
    recent = history.tail(14)
    if {"High", "Low"}.issubset(recent.columns):
        average_range = float((recent["High"] - recent["Low"]).dropna().mean())
    else:
        average_range = 0
    risk = max(average_range, price * 0.005)
    direction = 1 if signal_data["signal"] == "BUY" else -1 if signal_data["signal"] == "SELL" else 0

    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "signal": signal_data["signal"],
        "entry": round(price, 2),
        "stop_loss": round(price - direction * risk, 2) if direction else round(price - risk, 2),
        "take_profit": round(price + direction * risk * 2, 2) if direction else round(price + risk * 2, 2),
        "risk_reward": 2.0,
        "confidence": signal_data["confidence"],
        "as_of": history.index[-1].isoformat(),
        "data_source": history.attrs.get("data_source", "Unknown"),
    }
