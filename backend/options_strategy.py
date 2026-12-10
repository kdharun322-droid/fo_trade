class OptionsStrategy:
    def __init__(self):
        self.strike_step = 100
    
    def generate_options_signal(self, data):
        symbol = data.get('symbol')
        price = data.get('price', 100)
        
        atm_strike = (int(price / self.strike_step) * self.strike_step)
        
        return {
            'symbol': symbol,
            'current_price': price,
            'atm_strike': atm_strike,
            'call_signal': 'BUY' if price < atm_strike else 'SELL',
            'put_signal': 'SELL' if price > atm_strike else 'BUY',
            'delta': 0.65,
            'theta': -0.05,
            'gamma': 0.02,
            'vega': 0.1,
            'confidence': 0.70
        }
