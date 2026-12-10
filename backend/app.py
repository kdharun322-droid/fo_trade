from flask import Flask, jsonify, request
from flask_cors import CORS
from kiteconnect import KiteConnect
import os
from dotenv import load_dotenv
import logging
from data_fetcher import fetch_history, fetch_latest_quote
from strategy import generate_signal, generate_intraday_signal
from options_strategy import get_option_suggestions
import pandas as pd

load_dotenv()
app = Flask(__name__)
CORS(app)
logging.basicConfig(level=logging.INFO)

kite = None

INDIAN_STOCKS = ['SBIN', 'INFY', 'TCS', 'RELIANCE', 'HDFCBANK', 'LT', 'MARUTI', 'SUNPHARMA', 'WIPRO', 'BAJAJ-AUTO']

@app.route('/api/health', methods=['GET'])
def health():
    return jsonify({'status': 'healthy', 'mode': 'LOCAL'})

@app.route('/api/symbols', methods=['GET'])
def get_symbols():
    return jsonify({'stocks': INDIAN_STOCKS, 'total': len(INDIAN_STOCKS)})

@app.route('/api/kite-login', methods=['GET'])
def kite_login():
    try:
        global kite
        api_key = os.getenv('KITE_API_KEY') or os.getenv('ZERODHA_API_KEY')
        kite = KiteConnect(api_key=api_key)
        return jsonify({'login_url': kite.login_url()})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/kite-callback', methods=['GET'])
def kite_callback():
    try:
        global kite
        request_token = request.args.get('request_token')
        api_secret = os.getenv('KITE_API_SECRET') or os.getenv('ZERODHA_API_SECRET')
        session = kite.generate_session(request_token, api_secret=api_secret)
        return jsonify({'access_token': session['access_token'], 'status': 'success'})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/fetch-data', methods=['POST'])
def fetch_data():
    try:
        data = request.get_json()
        symbol = (data or {}).get('symbol', '').strip().upper()
        history = fetch_history(symbol)
        latest = history.iloc[-1]
        previous_close = float(history['Close'].iloc[-2]) if len(history) > 1 else float(latest['Close'])
        return jsonify({
            'symbol': symbol,
            'price': round(float(latest['Close']), 2),
            'open': round(float(latest['Open']), 2),
            'high': round(float(latest['High']), 2),
            'low': round(float(latest['Low']), 2),
            'previous_close': round(previous_close, 2),
            'as_of': history.index[-1].isoformat(),
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 502

@app.route('/api/signals', methods=['POST'])
def get_signals():
    try:
        data = request.get_json() or {}
        symbol = data.get('symbol', '').strip().upper()
        history = fetch_history(symbol)
        return jsonify(generate_signal(symbol, history))
    except Exception as e:
        logging.exception('Could not calculate signal')
        return jsonify({'error': str(e)}), 502

@app.route('/api/options-signals', methods=['POST'])
def get_options_signals():
    return jsonify({'call_signal': 'BUY', 'put_signal': 'SELL', 'delta': 0.65, 'theta': -0.05})

@app.route('/api/intraday-signals', methods=['POST'])
def get_intraday_signals():
    try:
        data = request.get_json() or {}
        symbol = data.get('symbol', '').strip().upper()
        timeframe = data.get('timeframe', '5min')
        intervals = {'5min': '5m', '15min': '15m'}
        if timeframe not in intervals:
            return jsonify({'error': 'Timeframe must be 5min or 15min.'}), 400
        history = fetch_history(symbol, period='5d', interval=intervals[timeframe])
        return jsonify(generate_intraday_signal(symbol, history, timeframe))
    except Exception as e:
        logging.exception('Could not calculate intraday signal')
        return jsonify({'error': str(e)}), 502

@app.route('/api/options-suggestions', methods=['POST'])
def options_suggestions():
    try:
        data = request.get_json() or {}
        return jsonify(get_option_suggestions(data.get('symbol', '')))
    except Exception as e:
        logging.exception('Could not load option suggestions')
        return jsonify({'error': str(e)}), 502

@app.route('/api/chart', methods=['GET'])
def market_chart():
    try:
        symbol = request.args.get('symbol', 'NIFTY').strip().upper()
        selected_range = request.args.get('range', '1D').upper()
        intervals = {'1m', '5m', '15m', '1d'}
        if selected_range not in {'1D', '1W', '1M', '3M'}:
            return jsonify({'error': 'Range must be 1D, 1W, 1M, or 3M.'}), 400
        interval = request.args.get('interval', '').lower()
        if interval not in intervals:
            interval = {'1D': '5m', '1W': '15m', '1M': '1d', '3M': '1d'}[selected_range]
        period = {'1D': '1d', '1W': '5d', '1M': '1mo', '3M': '3mo'}[selected_range]
        if selected_range in {'1M', '3M'}:
            interval = '1d'
        history = fetch_history(symbol, period=period, interval=interval)
        close = history['Close'].astype(float)
        sma20 = close.rolling(20, min_periods=1).mean()
        bars = []
        for index, (timestamp, row) in enumerate(history.iterrows()):
            volume = row.get('Volume', 0)
            bars.append({
                'time': timestamp.isoformat(),
                'open': round(float(row['Open']), 2),
                'high': round(float(row['High']), 2),
                'low': round(float(row['Low']), 2),
                'close': round(float(row['Close']), 2),
                'volume': int(volume) if pd.notna(volume) else 0,
                'sma20': round(float(sma20.iloc[index]), 2),
            })
        if not bars:
            raise ValueError(f'No chart data available for {symbol}.')
        first_close = bars[0]['close']
        last_close = bars[-1]['close']
        return jsonify({
            'symbol': symbol,
            'range': selected_range,
            'price': last_close,
            'change_percent': round((last_close / first_close - 1) * 100, 2) if first_close else 0,
            'data_source': history.attrs.get('data_source', 'Unknown'),
            'as_of': bars[-1]['time'],
            'bars': bars,
        })
    except Exception as e:
        logging.exception('Could not load chart data')
        return jsonify({'error': str(e)}), 502

@app.route('/api/quote', methods=['GET'])
def latest_quote():
    try:
        symbol = request.args.get('symbol', 'NIFTY').strip().upper()
        return jsonify(fetch_latest_quote(symbol))
    except Exception as e:
        logging.exception('Could not load latest quote')
        return jsonify({'error': str(e)}), 502

@app.route('/api/indices', methods=['GET'])
def market_indices():
    summaries = []
    for symbol, name in [('NIFTY', 'NIFTY 50'), ('SENSEX', 'SENSEX')]:
        try:
            quote = fetch_latest_quote(symbol)
            summaries.append({
                'symbol': symbol,
                'name': name,
                'price': quote['price'],
                'change_percent': quote['change_percent'],
                'data_source': quote['data_source'],
                'timestamp': quote['timestamp'],
            })
        except Exception as e:
            summaries.append({'symbol': symbol, 'name': name, 'error': str(e)})
    return jsonify({'indices': summaries})

@app.route('/api/modes', methods=['GET'])
def get_modes():
    return jsonify({'LOCAL': {'cost': 0, 'api_calls': 'Unlimited'}, 'HYBRID': {'cost': 10, 'api_calls': 1000}, 'CLOUD': {'cost': 25, 'api_calls': 'Unlimited'}})

@app.route('/api/config/mode', methods=['POST'])
def set_mode():
    data = request.get_json()
    return jsonify({'status': 'success', 'mode': data.get('mode')})

@app.route('/api/place-order', methods=['POST'])
def place_order():
    try:
        data = request.get_json()
        return jsonify({'order_id': '12345', 'symbol': data.get('symbol'), 'status': 'placed'})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5001)
