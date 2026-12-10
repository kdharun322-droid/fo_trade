class MACD:
    def __init__(self, fast=12, slow=26, signal=9):
        self.fast = fast
        self.slow = slow
        self.signal = signal
    
    def calculate(self, prices):
        if len(prices) < self.slow:
            return {'macd': 0, 'signal': 0, 'histogram': 0}
        
        ema_fast = sum(prices[-self.fast:]) / self.fast
        ema_slow = sum(prices[-self.slow:]) / self.slow
        macd = ema_fast - ema_slow
        signal = sum([macd] * self.signal) / self.signal if macd else 0
        
        return {'macd': macd, 'signal': signal, 'histogram': macd - signal}

class RSI:
    def __init__(self, period=14):
        self.period = period
    
    def calculate(self, prices):
        if len(prices) < self.period:
            return 50
        
        deltas = [prices[i] - prices[i-1] for i in range(1, len(prices))]
        gains = sum([d for d in deltas if d > 0]) / self.period
        losses = -sum([d for d in deltas if d < 0]) / self.period
        
        rs = gains / losses if losses else 0
        rsi = 100 - (100 / (1 + rs))
        return rsi

class SMA:
    def __init__(self, period=20):
        self.period = period
    
    def calculate(self, prices):
        if len(prices) < self.period:
            return sum(prices) / len(prices)
        return sum(prices[-self.period:]) / self.period
