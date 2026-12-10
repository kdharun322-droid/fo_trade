from indicators import MACD, RSI, SMA

class MACDRSIStrategy:
    def __init__(self):
        self.macd = MACD(fast=12, slow=26, signal=9)
        self.rsi = RSI(period=14)
        self.sma = SMA(period=20)
    
    def generate_signal(self, symbol, prices):
        """Generate BUY/SELL/HOLD signal based on MACD+RSI"""
        if len(prices) < 26:
            return {'signal': 'HOLD', 'macd': 0, 'rsi': 50, 'sma': 0, 'confidence': 0}
        
        macd_data = self.macd.calculate(prices)
        rsi_value = self.rsi.calculate(prices)
        sma_value = self.sma.calculate(prices)
        
        signal = 'HOLD'
        confidence = 0.5
        
        if rsi_value < 30 and macd_data['macd'] > macd_data['signal']:
            signal = 'BUY'
            confidence = 0.8
        elif rsi_value > 70 and macd_data['macd'] < macd_data['signal']:
            signal = 'SELL'
            confidence = 0.8
        elif rsi_value < 50 and macd_data['macd'] > 0:
            signal = 'BUY'
            confidence = 0.6
        elif rsi_value > 50 and macd_data['macd'] < 0:
            signal = 'SELL'
            confidence = 0.6
        
        return {
            'symbol': symbol,
            'signal': signal,
            'macd': round(macd_data['macd'], 4),
            'signal_line': round(macd_data['signal'], 4),
            'histogram': round(macd_data['histogram'], 4),
            'rsi': round(rsi_value, 2),
            'sma20': round(sma_value, 2),
            'confidence': round(confidence, 2),
            'current_price': prices[-1] if prices else 0
        }

def generate_signal(symbol, prices):
    """Generate signal for symbol"""
    strategy = MACDRSIStrategy()
    return strategy.generate_signal(symbol, prices)

def generate_intraday_signal(symbol, prices, timeframe='5m'):
    """Generate intraday scalping signal"""
    rsi = RSI(period=14)
    sma = SMA(period=20)
    
    rsi_value = rsi.calculate(prices)
    sma_value = sma.calculate(prices)
    
    current_price = prices[-1] if prices else 100
    atr = (max(prices) - min(prices)) * 0.02
    
    signal = 'HOLD'
    if rsi_value < 30:
        signal = 'BUY'
    elif rsi_value > 70:
        signal = 'SELL'
    
    return {
        'symbol': symbol,
        'timeframe': timeframe,
        'signal': signal,
        'entry': round(current_price, 2),
        'stop_loss': round(current_price - atr, 2),
        'take_profit': round(current_price + (atr * 2), 2),
        'rsi': round(rsi_value, 2),
        'sma': round(sma_value, 2),
        'confidence': 0.75
    }
