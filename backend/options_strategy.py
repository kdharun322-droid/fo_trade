import math

class BlackScholesCalculator:
    @staticmethod
    def calculate_greeks(S, K, T, r, sigma, option_type='CALL'):
        """Calculate Greeks using Black-Scholes model"""
        from math import log, sqrt, exp
        from scipy.stats import norm
        
        d1 = (log(S/K) + (r + 0.5*sigma**2)*T) / (sigma*sqrt(T))
        d2 = d1 - sigma*sqrt(T)
        
        if option_type == 'CALL':
            delta = norm.cdf(d1)
            gamma = norm.pdf(d1) / (S * sigma * sqrt(T))
            vega = S * norm.pdf(d1) * sqrt(T) / 100
            theta = (-(S * norm.pdf(d1) * sigma) / (2*sqrt(T)) - r*K*exp(-r*T)*norm.cdf(d2)) / 365
        else:  # PUT
            delta = norm.cdf(d1) - 1
            gamma = norm.pdf(d1) / (S * sigma * sqrt(T))
            vega = S * norm.pdf(d1) * sqrt(T) / 100
            theta = (-(S * norm.pdf(d1) * sigma) / (2*sqrt(T)) + r*K*exp(-r*T)*norm.cdf(-d2)) / 365
        
        return {
            'delta': round(delta, 4),
            'gamma': round(gamma, 6),
            'vega': round(vega, 4),
            'theta': round(theta, 4)
        }

class OptionsStrategy:
    def __init__(self):
        self.strike_step = 100
    
    def get_atm_strike(self, price):
        """Get At-The-Money strike"""
        return (round(price / self.strike_step) * self.strike_step)
    
    def get_option_suggestions(self, symbol, price=None):
        """Get call/put suggestions with Greeks"""
        if price is None:
            price = 500
        
        atm_strike = self.get_atm_strike(price)
        itm_strike = atm_strike - self.strike_step
        otm_strike = atm_strike + self.strike_step
        
        Greeks_atm_call = BlackScholesCalculator.calculate_greeks(price, atm_strike, 0.05, 0.05, 0.25, 'CALL')
        Greeks_atm_put = BlackScholesCalculator.calculate_greeks(price, atm_strike, 0.05, 0.05, 0.25, 'PUT')
        
        return {
            'symbol': symbol,
            'current_price': price,
            'atm_strike': atm_strike,
            'call_suggestion': {
                'strike': atm_strike,
                'type': 'CALL',
                'signal': 'BUY' if price < atm_strike else 'SELL',
                'greeks': Greeks_atm_call
            },
            'put_suggestion': {
                'strike': atm_strike,
                'type': 'PUT',
                'signal': 'SELL' if price > atm_strike else 'BUY',
                'greeks': Greeks_atm_put
            },
            'confidence': 0.72
        }

def get_option_suggestions(symbol, price=None):
    """Get option suggestions for symbol"""
    strategy = OptionsStrategy()
    return strategy.get_option_suggestions(symbol, price)
