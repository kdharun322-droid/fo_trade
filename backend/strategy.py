from indicators import MACD, RSI, SMA

class MACDRSIStrategy:
    def __init__(self):
        self.macd = MACD()
        self.rsi = RSI()
        self.sma = SMA()
    
    def generate_signal(self, data):
        symbol = data.get('symbol')
        price = data.get('price', 100)
        
        macd_data = self.macd.calculate([price * 0.98, price * 0.99, price])
        rsi_value = self.rsi.calculate([price * 0.95, price * 0.98, price])
        sma_value = self.sma.calculate([price * 0.98, price * 0.99, price])
        
        signal = 'HOLD'
        if rsi_value < 30 and macd_data['macd'] > macd_data['signal']:
            signal = 'BUY'
        elif rsi_value > 70 and macd_data['macd'] < macd_data['signal']:
            signal = 'SELL'
        
        return {
            'symbol': symbol,
            'signal': signal,
            'macd': round(macd_data['macd'], 2),
            'rsi': round(rsi_value, 2),
            'sma': round(sma_value, 2),
            'confidence': 0.75
        }
