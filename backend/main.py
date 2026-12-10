#!/usr/bin/env python3
"""
Demo script showing all F&O Trading System features
"""

from backtest_engine import BacktestEngine
from paper_trading import PaperTradingEngine
from risk_manager import RiskManager, ATRCalculator
from strategy import MACDRSIStrategy
from options_strategy import get_option_suggestions
from indicators import MACD, RSI, SMA

def demo_indicators():
    """Demo: Calculate technical indicators"""
    print("\n" + "="*60)
    print("DEMO 1: Technical Indicators")
    print("="*60)
    
    prices = [100, 101, 102, 101, 103, 102, 104, 103, 105, 106, 105, 107, 108]
    
    macd = MACD()
    rsi = RSI()
    sma = SMA()
    
    macd_data = macd.calculate(prices)
    rsi_value = rsi.calculate(prices)
    sma_value = sma.calculate(prices)
    
    print(f"Prices: {prices}")
    print(f"MACD: {macd_data['macd']:.4f}")
    print(f"Signal Line: {macd_data['signal']:.4f}")
    print(f"RSI: {rsi_value:.2f}")
    print(f"SMA 20: {sma_value:.2f}")

def demo_strategy():
    """Demo: Generate trading signals"""
    print("\n" + "="*60)
    print("DEMO 2: Trading Signals (MACD+RSI)")
    print("="*60)
    
    strategy = MACDRSIStrategy()
    prices = [95, 97, 99, 101, 100, 102, 103, 102, 104, 105, 103, 106, 107, 105, 108]
    
    signal = strategy.generate_signal("SBIN", prices)
    print(f"Symbol: {signal['symbol']}")
    print(f"Signal: {signal['signal']}")
    print(f"Confidence: {signal['confidence']}")
    print(f"MACD: {signal['macd']}")
    print(f"RSI: {signal['rsi']}")
    print(f"SMA20: {signal['sma20']}")

def demo_options():
    """Demo: Options strategy with Greeks"""
    print("\n" + "="*60)
    print("DEMO 3: Options Strategy (Greeks)")
    print("="*60)
    
    suggestions = get_option_suggestions("SBIN", price=500)
    
    print(f"Symbol: {suggestions['symbol']}")
    print(f"Current Price: ₹{suggestions['current_price']}")
    print(f"ATM Strike: {suggestions['atm_strike']}")
    print(f"\nCall Suggestion:")
    print(f"  Strike: {suggestions['call_suggestion']['strike']}")
    print(f"  Signal: {suggestions['call_suggestion']['signal']}")
    print(f"  Delta: {suggestions['call_suggestion']['greeks']['delta']}")
    print(f"  Theta: {suggestions['call_suggestion']['greeks']['theta']}")
    print(f"\nPut Suggestion:")
    print(f"  Strike: {suggestions['put_suggestion']['strike']}")
    print(f"  Signal: {suggestions['put_suggestion']['signal']}")
    print(f"  Delta: {suggestions['put_suggestion']['greeks']['delta']}")
    print(f"  Theta: {suggestions['put_suggestion']['greeks']['theta']}")

def demo_risk_management():
    """Demo: Risk management calculations"""
    print("\n" + "="*60)
    print("DEMO 4: Risk Management")
    print("="*60)
    
    rm = RiskManager(capital=100000, risk_percentage=2.0)
    
    entry_price = 500
    stop_loss = 490
    take_profit = 520
    
    position_size = rm.calculate_position_size(entry_price, stop_loss)
    risk_reward = rm.calculate_position_risk_reward(entry_price, stop_loss, take_profit)
    
    print(f"Capital: ₹{rm.capital:,.2f}")
    print(f"Risk Per Trade: 2%")
    print(f"\nEntry Price: ₹{entry_price}")
    print(f"Stop Loss: ₹{stop_loss}")
    print(f"Take Profit: ₹{take_profit}")
    print(f"\nPosition Size: {position_size} units")
    print(f"Risk Amount: ₹{(entry_price - stop_loss) * position_size:,.2f}")
    print(f"Profit Target: ₹{(take_profit - entry_price) * position_size:,.2f}")
    print(f"Risk:Reward Ratio: 1:{risk_reward:.2f}")

def demo_backtesting():
    """Demo: Backtest historical trades"""
    print("\n" + "="*60)
    print("DEMO 5: Backtesting Engine")
    print("="*60)
    
    backtest = BacktestEngine(initial_capital=100000)
    
    trades = [
        {'symbol': 'SBIN', 'entry': 500, 'exit': 510, 'qty': 100, 'type': 'LONG'},
        {'symbol': 'INFY', 'entry': 2000, 'exit': 1990, 'qty': 50, 'type': 'LONG'},
        {'symbol': 'TCS', 'entry': 3500, 'exit': 3550, 'qty': 30, 'type': 'LONG'},
        {'symbol': 'SBIN', 'entry': 505, 'exit': 515, 'qty': 100, 'type': 'LONG'},
        {'symbol': 'HDFC', 'entry': 2500, 'exit': 2480, 'qty': 40, 'type': 'LONG'},
    ]
    
    for t in trades:
        backtest.execute_trade(t['symbol'], t['entry'], t['exit'], t['qty'], t['type'])
    
    backtest.print_report()

def demo_paper_trading():
    """Demo: Paper trading (simulation)"""
    print("\n" + "="*60)
    print("DEMO 6: Paper Trading (Simulation)")
    print("="*60)
    
    paper = PaperTradingEngine(initial_capital=100000)
    
    order1 = paper.place_order("SBIN", 100, 500, "BUY")
    print(f"Order 1 Placed: {order1['order_id']}")
    
    paper.execute_order(order1['order_id'], 500)
    print(f"Order 1 Executed at ₹500")
    
    order2 = paper.place_order("SBIN", 100, 510, "SELL")
    paper.execute_order(order2['order_id'], 510)
    print(f"Order 2 Executed (Sell) at ₹510")
    
    summary = paper.get_portfolio_summary()
    print(f"\nPortfolio Summary:")
    print(f"  Initial Capital: ₹{summary['initial_capital']:,.2f}")
    print(f"  Current Value: ₹{summary['portfolio_value']:,.2f}")
    print(f"  P&L: ₹{summary['total_pnl']:,.2f} ({summary['total_pnl_percent']:.2f}%)")
    print(f"  Total Trades: {summary['total_trades']}")

if __name__ == '__main__':
    print("\n" + "🎯 F&O TRADING SYSTEM - FEATURE DEMO")
    print("="*60)
    
    demo_indicators()
    demo_strategy()
    demo_options()
    demo_risk_management()
    demo_backtesting()
    demo_paper_trading()
    
    print("\n" + "="*60)
    print("✅ All features demonstrated successfully!")
    print("="*60 + "\n")
