from flask import Flask, jsonify, request
from flask_cors import CORS
from kiteconnect import KiteConnect
import os
from dotenv import load_dotenv
import logging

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
        api_key = os.getenv('ZERODHA_API_KEY')
        kite = KiteConnect(api_key=api_key)
        return jsonify({'login_url': kite.login_url()})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/kite-callback', methods=['GET'])
def kite_callback():
    try:
        global kite
        request_token = request.args.get('request_token')
        api_secret = os.getenv('ZERODHA_API_SECRET')
        session = kite.generate_session(request_token, api_secret=api_secret)
        return jsonify({'access_token': session['access_token'], 'status': 'success'})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/fetch-data', methods=['POST'])
def fetch_data():
    try:
        data = request.get_json()
        symbol = data.get('symbol')
        return jsonify({'symbol': symbol, 'price': 100.0, 'high': 102.0, 'low': 98.0})
    except Exception as e:
        return jsonify({'error': str(e)}), 400

@app.route('/api/signals', methods=['POST'])
def get_signals():
    return jsonify({'signal': 'BUY', 'macd': 0.5, 'rsi': 35, 'confidence': 0.75})

@app.route('/api/options-signals', methods=['POST'])
def get_options_signals():
    return jsonify({'call_signal': 'BUY', 'put_signal': 'SELL', 'delta': 0.65, 'theta': -0.05})

@app.route('/api/intraday-signals', methods=['POST'])
def get_intraday_signals():
    return jsonify({'signal': 'BUY', 'entry': 100.5, 'stop_loss': 99.5, 'take_profit': 102.0})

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
    app.run(debug=True, host='0.0.0.0', port=5000)
