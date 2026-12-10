from datetime import datetime

class PaperTradingEngine:
    def __init__(self, initial_capital=100000):
        self.initial_capital = initial_capital
        self.balance = initial_capital
        self.positions = {}
        self.orders = []
        self.executed_trades = []
        self.portfolio_value = initial_capital
    
    def place_order(self, symbol, quantity, price, order_type='BUY', order_id=None):
        """Place a paper trading order"""
        if order_id is None:
            order_id = f"ORDER_{len(self.orders) + 1}"
        
        order = {
            'order_id': order_id,
            'symbol': symbol,
            'quantity': quantity,
            'price': price,
            'type': order_type,
            'status': 'PENDING',
            'timestamp': datetime.now().isoformat(),
            'executed_price': None,
            'executed_time': None
        }
        
        self.orders.append(order)
        return order
    
    def execute_order(self, order_id, executed_price):
        """Execute a pending order"""
        order = None
        for o in self.orders:
            if o['order_id'] == order_id:
                order = o
                break
        
        if not order or order['status'] != 'PENDING':
            return None
        
        order['status'] = 'EXECUTED'
        order['executed_price'] = executed_price
        order['executed_time'] = datetime.now().isoformat()
        
        trade_amount = order['quantity'] * executed_price
        
        if order['type'] == 'BUY':
            if self.balance < trade_amount:
                order['status'] = 'REJECTED'
                return None
            
            self.balance -= trade_amount
            if order['symbol'] not in self.positions:
                self.positions[order['symbol']] = []
            
            self.positions[order['symbol']].append({
                'quantity': order['quantity'],
                'entry_price': executed_price,
                'entry_time': order['executed_time']
            })
        
        elif order['type'] == 'SELL':
            if order['symbol'] not in self.positions or not self.positions[order['symbol']]:
                order['status'] = 'REJECTED'
                return None
            
            position = self.positions[order['symbol']][0]
            if position['quantity'] < order['quantity']:
                order['status'] = 'REJECTED'
                return None
            
            pnl = (executed_price - position['entry_price']) * order['quantity']
            self.balance += trade_amount + pnl
            position['quantity'] -= order['quantity']
        
        self.executed_trades.append(order)
        self._update_portfolio_value()
        
        return order
    
    def _update_portfolio_value(self):
        """Update total portfolio value"""
        stock_value = 0
        for symbol, positions in self.positions.items():
            for pos in positions:
                stock_value += pos['quantity'] * pos.get('current_price', pos['entry_price'])
        
        self.portfolio_value = self.balance + stock_value
    
    def get_open_positions(self):
        """Get all open positions"""
        open_pos = {}
        for symbol, positions in self.positions.items():
            open_pos[symbol] = [p for p in positions if p['quantity'] > 0]
        
        return open_pos
    
    def get_portfolio_summary(self):
        """Get portfolio summary"""
        self._update_portfolio_value()
        return {
            'initial_capital': self.initial_capital,
            'cash_balance': round(self.balance, 2),
            'portfolio_value': round(self.portfolio_value, 2),
            'total_pnl': round(self.portfolio_value - self.initial_capital, 2),
            'total_pnl_percent': round(((self.portfolio_value - self.initial_capital) / self.initial_capital) * 100, 2),
            'open_positions': len(self.get_open_positions()),
            'total_trades': len(self.executed_trades)
        }
    
    def cancel_order(self, order_id):
        """Cancel a pending order"""
        for order in self.orders:
            if order['order_id'] == order_id and order['status'] == 'PENDING':
                order['status'] = 'CANCELLED'
                return True
        return False
