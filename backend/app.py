from flask import Flask, jsonify, request
from flask_cors import CORS
from kiteconnect import KiteConnect
import os
from dotenv import load_dotenv
import logging
from data_fetcher import fetch_history
from strategy import generate_signal, generate_intraday_signal

load_dotenv()
app = Flask(__name__)
CORS(app)
logging.basicConfig(level=logging.INFO)

kite = None

INDIAN_STOCKS = ['SBIN', 'INFY', 'TCS', 'RELIANCE', 'HDFC', 'LT', 'MARUTI', 'SUNPHARMA', 'WIPRO', 'BAJAJ-AUTO']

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
