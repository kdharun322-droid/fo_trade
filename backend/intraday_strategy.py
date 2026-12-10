class IntradayStrategy:
    def __init__(self):
        self.rsi_threshold = 14
    
    def generate_intraday_signal(self, data):
        symbol = data.get('symbol')
        price = data.get('price', 100)
        timeframe = data.get('timeframe', '5min')
        
        entry = price
        stop_loss = price * 0.98
        take_profit = price * 1.02
        
        return {
            'symbol': symbol,
            'timeframe': timeframe,
            'signal': 'BUY',
            'entry': round(entry, 2),
            'stop_loss': round(stop_loss, 2),
            'take_profit': round(take_profit, 2),
            'risk_reward': 1 / 2,
            'confidence': 0.72
        }
