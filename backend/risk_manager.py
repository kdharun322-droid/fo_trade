import math

class RiskManager:
    def __init__(self, capital=100000, risk_percentage=2.0, max_loss_per_day=5.0):
        self.capital = capital
        self.risk_percentage = risk_percentage
        self.max_loss_per_day = max_loss_per_day
        self.daily_loss = 0
        self.positions = []
    
    def calculate_position_size(self, entry_price, stop_loss_price):
        """Calculate position size based on 2% risk rule"""
        risk_amount = (self.risk_percentage / 100) * self.capital
        risk_per_unit = abs(entry_price - stop_loss_price)
        
        if risk_per_unit == 0:
            return 1
        
        position_size = int(risk_amount / risk_per_unit)
        return max(1, position_size)
    
    def calculate_stop_loss(self, entry_price, atr_value, risk_multiple=2.0):
        """Calculate stop loss using ATR (Average True Range)"""
        stop_loss = entry_price - (atr_value * risk_multiple)
        return max(0, stop_loss)
    
    def calculate_take_profit(self, entry_price, stop_loss_price, profit_ratio=2.0):
        """Calculate take profit with profit-to-risk ratio"""
        risk = abs(entry_price - stop_loss_price)
        profit_target = entry_price + (risk * profit_ratio)
        return profit_target
    
    def calculate_position_risk_reward(self, entry, stop_loss, take_profit):
        """Calculate risk-reward ratio for position"""
        risk = abs(entry - stop_loss)
        reward = abs(take_profit - entry)
        
        if risk == 0:
            return 0
        
        return reward / risk
    
    def check_daily_loss_limit(self, realized_pnl):
        """Check if daily loss limit exceeded"""
        self.daily_loss += realized_pnl
        daily_loss_percent = (abs(self.daily_loss) / self.capital) * 100
        
        return daily_loss_percent <= self.max_loss_per_day
    
    def reset_daily_loss(self):
        """Reset daily loss tracking"""
        self.daily_loss = 0
    
    def add_position(self, symbol, entry_price, quantity, stop_loss, take_profit):
        """Add new position to tracking"""
        position = {
            'symbol': symbol,
            'entry_price': entry_price,
            'quantity': quantity,
            'stop_loss': stop_loss,
            'take_profit': take_profit,
            'risk_per_trade': (entry_price - stop_loss) * quantity,
            'potential_profit': (take_profit - entry_price) * quantity
        }
        self.positions.append(position)
        return position
    
    def calculate_max_quantity(self, entry_price, available_capital=None):
        """Calculate max quantity that can be bought with available capital"""
        if available_capital is None:
            available_capital = self.capital
        
        quantity = int(available_capital / entry_price)
        return max(1, quantity)
    
    def get_portfolio_risk(self):
        """Get total portfolio risk from all positions"""
        total_risk = sum([p['risk_per_trade'] for p in self.positions])
        risk_percent = (total_risk / self.capital) * 100
        return {'total_risk': total_risk, 'risk_percent': risk_percent}

class ATRCalculator:
    def __init__(self, period=14):
        self.period = period
    
    def calculate(self, high_prices, low_prices, close_prices):
        """Calculate Average True Range"""
        if len(high_prices) < self.period:
            return 0
        
        trs = []
        for i in range(len(high_prices)):
            if i == 0:
                tr = high_prices[i] - low_prices[i]
            else:
                tr1 = high_prices[i] - low_prices[i]
                tr2 = abs(high_prices[i] - close_prices[i-1])
                tr3 = abs(low_prices[i] - close_prices[i-1])
                tr = max(tr1, tr2, tr3)
            trs.append(tr)
        
        atr = sum(trs[-self.period:]) / self.period
        return atr
