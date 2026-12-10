from datetime import datetime
import statistics

class BacktestEngine:
    def __init__(self, initial_capital=100000, risk_per_trade=2.0):
        self.initial_capital = initial_capital
        self.capital = initial_capital
        self.risk_per_trade = risk_per_trade
        self.trades = []
        self.equity_curve = [initial_capital]
        self.max_drawdown = 0
        self.peak_equity = initial_capital
    
    def execute_trade(self, symbol, entry_price, exit_price, quantity, trade_type='LONG', reason=''):
        """Execute a single trade"""
        if trade_type == 'LONG':
            pnl = (exit_price - entry_price) * quantity
        else:  # SHORT
            pnl = (entry_price - exit_price) * quantity
        
        pnl_percent = (pnl / (entry_price * quantity)) * 100 if entry_price > 0 else 0
        
        self.capital += pnl
        
        trade = {
            'symbol': symbol,
            'entry_price': entry_price,
            'exit_price': exit_price,
            'quantity': quantity,
            'type': trade_type,
            'pnl': pnl,
            'pnl_percent': pnl_percent,
            'reason': reason,
            'timestamp': datetime.now().isoformat()
        }
        
        self.trades.append(trade)
        self.equity_curve.append(self.capital)
        self._update_drawdown()
        
        return trade
    
    def _update_drawdown(self):
        """Update maximum drawdown"""
        if self.capital > self.peak_equity:
            self.peak_equity = self.capital
        
        drawdown = ((self.peak_equity - self.capital) / self.peak_equity) * 100
        if drawdown > self.max_drawdown:
            self.max_drawdown = drawdown
    
    def get_statistics(self):
        """Get backtest statistics"""
        if not self.trades:
            return {
                'total_trades': 0,
                'winning_trades': 0,
                'losing_trades': 0,
                'win_rate': 0,
                'profit_factor': 0,
                'avg_win': 0,
                'avg_loss': 0,
                'largest_win': 0,
                'largest_loss': 0,
                'total_pnl': 0,
                'total_pnl_percent': 0,
                'max_drawdown': 0
            }
        
        winning_trades = [t for t in self.trades if t['pnl'] > 0]
        losing_trades = [t for t in self.trades if t['pnl'] < 0]
        
        total_wins = sum([t['pnl'] for t in winning_trades])
        total_losses = sum([abs(t['pnl']) for t in losing_trades])
        
        profit_factor = total_wins / total_losses if total_losses > 0 else 0
        avg_win = statistics.mean([t['pnl'] for t in winning_trades]) if winning_trades else 0
        avg_loss = statistics.mean([t['pnl'] for t in losing_trades]) if losing_trades else 0
        
        total_pnl = self.capital - self.initial_capital
        total_pnl_percent = (total_pnl / self.initial_capital) * 100
        
        return {
            'total_trades': len(self.trades),
            'winning_trades': len(winning_trades),
            'losing_trades': len(losing_trades),
            'win_rate': (len(winning_trades) / len(self.trades)) * 100 if self.trades else 0,
            'profit_factor': round(profit_factor, 2),
            'avg_win': round(avg_win, 2),
            'avg_loss': round(avg_loss, 2),
            'largest_win': max([t['pnl'] for t in winning_trades]) if winning_trades else 0,
            'largest_loss': min([t['pnl'] for t in losing_trades]) if losing_trades else 0,
            'total_pnl': round(total_pnl, 2),
            'total_pnl_percent': round(total_pnl_percent, 2),
            'max_drawdown': round(self.max_drawdown, 2),
            'final_capital': round(self.capital, 2)
        }
    
    def get_equity_curve(self):
        """Get equity progression"""
        return self.equity_curve
    
    def print_report(self):
        """Print backtest report"""
        stats = self.get_statistics()
        print("\n" + "="*60)
        print("BACKTEST REPORT")
        print("="*60)
        print(f"Initial Capital: ₹{self.initial_capital:,.2f}")
        print(f"Final Capital: ₹{stats['final_capital']:,.2f}")
        print(f"Total P&L: ₹{stats['total_pnl']:,.2f} ({stats['total_pnl_percent']:.2f}%)")
        print(f"\nTotal Trades: {stats['total_trades']}")
        print(f"Winning Trades: {stats['winning_trades']}")
        print(f"Losing Trades: {stats['losing_trades']}")
        print(f"Win Rate: {stats['win_rate']:.2f}%")
        print(f"Profit Factor: {stats['profit_factor']}")
        print(f"\nAvg Win: ₹{stats['avg_win']:,.2f}")
        print(f"Avg Loss: ₹{stats['avg_loss']:,.2f}")
        print(f"Largest Win: ₹{stats['largest_win']:,.2f}")
        print(f"Largest Loss: ₹{stats['largest_loss']:,.2f}")
        print(f"Max Drawdown: {stats['max_drawdown']:.2f}%")
        print("="*60 + "\n")
