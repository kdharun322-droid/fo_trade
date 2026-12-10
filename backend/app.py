from flask import Flask, jsonify, request
from flask_cors import CORS
from kiteconnect import KiteConnect
import os
from dotenv import load_dotenv
from indicators import MACD, RSI, SMA
from strategy import generate_signal, generate_intraday_signal
from options_strategy import get_option_suggestions
from config_manager import ConfigManager
from risk_manager import RiskManager, ATRCalculator
from backtest_engine import BacktestEngine
from paper_trading import PaperTradingEngine
import logging

load_dotenv()
app = Flask(__name__)
CORS(app)
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

config = ConfigManager()
kite = None
risk_manager = RiskManager(capital=int(os.getenv('CAPITAL', 100000)), risk_percentage=float(os.getenv('RISK_PERCENTAGE', 2.0)))
paper_trading = PaperTradingEngine(initial_capital=int(os.getenv('CAPITAL', 100000)))

INDIAN_STOCKS = ['SBIN', 'INFY', 'TCS', 'RELIANCE', 'HDFCBANK', 'LT', 'MARUTI', 'SUNPHARMA', 'WIPRO', 'BAJAJ-AUTO']

@app.route('/api/health', methods=['GET'])
def health():
    return jsonify({'status': 'healthy', 'mode': config.current_mode, 'timestamp': str(__import__('datetime').datetime.now())})

@app.route('/api/symbols', methods=['GET'])
def get_symbols():
    return jsonify({'stocks': INDIAN_STOCKS, 'total': len(INDIAN_STOCKS), 'indices': ['NIFTY', 'SENSEX']})

@app.route('/api/kite-login', methods=['GET'])
def kite_login():
    try:
        global kite
        api_key = os.getenv('ZERODHA_API_KEY')
        kite = KiteConnect(api_key=api_key)
        return jsonify({'login_url': kite.login_url(), 'status': 'ready'})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/kite-callback', methods=['GET'])
def kite_callback():
    try:
        global kite
        request_token = request.args.get('request_token')
        api_secret = os.getenv('ZERODHA_API_SECRET')
        session = kite.generate_session(request_token, api_secret=api_secret)
        return jsonify({'access_token': session['access_token'], 'user_id': session.get('user_id'), 'status': 'authenticated'})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/chart', methods=['GET'])
def get_chart():
    try:
        symbol = request.args.get('symbol', 'SBIN')
        return jsonify({'symbol': symbol, 'bars': [], 'interval': request.args.get('interval', '5m'), 'range': request.args.get('range', '1D')})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/quote', methods=['GET'])
def get_quote():
    try:
        symbol = request.args.get('symbol', 'SBIN')
        return jsonify({'symbol': symbol, 'price': 500.0, 'change_percent': 1.5, 'timestamp': str(__import__('datetime').datetime.now()), 'data_source': 'Kite'})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/indices', methods=['GET'])
def get_indices():
    try:
        return jsonify({'indices': [
            {'symbol': 'NIFTY', 'name': 'NIFTY 50', 'price': 20000.0, 'change_percent': 1.2},
            {'symbol': 'SENSEX', 'name': 'SENSEX', 'price': 65000.0, 'change_percent': 1.5}
        ]})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/signals', methods=['POST'])
def get_signals():
    try:
        data = request.get_json()
        symbol = data.get('symbol', 'SBIN')
        signal = generate_signal(symbol, [100, 101, 102, 101, 103])
        return jsonify(signal)
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/options-suggestions', methods=['POST'])
def get_options_suggestions_endpoint():
    try:
        data = request.get_json()
        symbol = data.get('symbol', 'SBIN')
        suggestions = get_option_suggestions(symbol)
        return jsonify(suggestions)
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/intraday-signals', methods=['POST'])
def get_intraday_signals():
    try:
        data = request.get_json()
        symbol = data.get('symbol', 'SBIN')
        signal = generate_intraday_signal(symbol, [100, 101, 102], data.get('timeframe', '5m'))
        return jsonify(signal)
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/modes', methods=['GET'])
def get_modes():
    return jsonify({
        'LOCAL': {'cost': 0, 'api_calls': 'Unlimited', 'features': ['Backtesting', 'Paper Trading', 'Indicators']},
        'HYBRID': {'cost': 10, 'api_calls': 1000, 'features': ['Real-time Data', 'Limited Live Trading']},
        'CLOUD': {'cost': 25, 'api_calls': 'Unlimited', 'features': ['Full Live Trading', 'Real-time Analytics']}
    })

@app.route('/api/config/mode', methods=['POST'])
def set_mode():
    try:
        data = request.get_json()
        config.set_mode(data.get('mode'))
        return jsonify({'status': 'success', 'mode': data.get('mode')})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/risk-calculate', methods=['POST'])
def calculate_risk():
    try:
        data = request.get_json()
        entry = data.get('entry_price', 100)
        sl = data.get('stop_loss', 95)
        tp = data.get('take_profit', 110)
        
        position_size = risk_manager.calculate_position_size(entry, sl)
        risk_reward = risk_manager.calculate_position_risk_reward(entry, sl, tp)
        
        return jsonify({
            'position_size': position_size,
            'risk_per_trade': (entry - sl) * position_size,
            'potential_profit': (tp - entry) * position_size,
            'risk_reward_ratio': round(risk_reward, 2),
            'available_capital': risk_manager.capital
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/backtest', methods=['POST'])
def run_backtest():
    try:
        data = request.get_json()
        trades = data.get('trades', [])
        
        backtest = BacktestEngine(initial_capital=int(os.getenv('CAPITAL', 100000)))
        
        for trade in trades:
            backtest.execute_trade(
                symbol=trade['symbol'],
                entry_price=trade['entry_price'],
                exit_price=trade['exit_price'],
                quantity=trade['quantity'],
                trade_type=trade.get('type', 'LONG'),
                reason=trade.get('reason', '')
            )
        
        stats = backtest.get_statistics()
        return jsonify({'backtest_results': stats, 'total_trades': len(trades)})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/paper-trading/place-order', methods=['POST'])
def place_paper_order():
    try:
        data = request.get_json()
        order = paper_trading.place_order(
            symbol=data.get('symbol'),
            quantity=data.get('quantity', 1),
            price=data.get('price', 100),
            order_type=data.get('order_type', 'BUY')
        )
        return jsonify(order)
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/paper-trading/execute-order', methods=['POST'])
def execute_paper_order():
    try:
        data = request.get_json()
        result = paper_trading.execute_order(
            order_id=data.get('order_id'),
            executed_price=data.get('executed_price')
        )
        return jsonify(result if result else {'error': 'Order not found'})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/paper-trading/portfolio', methods=['GET'])
def get_paper_portfolio():
    try:
        summary = paper_trading.get_portfolio_summary()
        return jsonify({'portfolio': summary, 'positions': paper_trading.get_open_positions()})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/place-order', methods=['POST'])
def place_order():
    try:
        data = request.get_json()
        if not kite:
            return jsonify({'error': 'Not authenticated with Zerodha'}), 401
        
        order_id = kite.place_order(
            tradingsymbol=data.get('symbol'),
            exchange='NSE',
            quantity=data.get('quantity', 1),
            price=data.get('price', 0),
            order_type=data.get('order_type', 'BUY'),
            variety='regular'
        )
        return jsonify({'order_id': order_id, 'symbol': data.get('symbol'), 'status': 'placed'})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5001)
