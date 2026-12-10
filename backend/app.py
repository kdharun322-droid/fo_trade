import logging
import os

import pandas as pd
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
from kiteconnect import KiteConnect

from backtest_engine import BacktestEngine
from config_manager import ConfigManager
from data_fetcher import fetch_history, fetch_latest_quote
from options_chain import build_chain, contract_spec, fno_universe
from options_scalper import TIMEFRAMES, minutes_to_close, scalp_signal, scan
from options_strategy import get_option_suggestions
from position_monitor import (RiskCapBreached, broker_live, close_position, drop_position,
                              flatten_all, history, open_position, risk_state, set_loss_cap,
                              snapshot)
from paper_trading import PaperTradingEngine
from risk_manager import RiskManager
from strategy import generate_signal

load_dotenv()
app = Flask(__name__)
CORS(app)
logging.basicConfig(level=logging.INFO)

config = ConfigManager()
kite = None
CAPITAL = int(os.getenv('CAPITAL', 100000))
risk_manager = RiskManager(capital=CAPITAL, risk_percentage=float(os.getenv('RISK_PERCENTAGE', 2.0)))
paper_trading = PaperTradingEngine(initial_capital=CAPITAL)

WATCHLIST = ['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'SENSEX']


def _fail(message, status=502):
    logging.exception(message)
    return jsonify({'error': message}), status


@app.route('/api/health', methods=['GET'])
def health():
    return jsonify({
        'status': 'healthy',
        'mode': config.current_mode,
        'minutes_to_close': minutes_to_close(),
        'broker_connected': bool(os.getenv('ZERODHA_ACCESS_TOKEN') or os.getenv('KITE_ACCESS_TOKEN')),
    })


# --------------------------------------------------------------------------
# Options
# --------------------------------------------------------------------------

@app.route('/api/options/universe', methods=['GET'])
def options_universe():
    try:
        return jsonify(fno_universe())
    except Exception as error:
        return _fail(str(error))


@app.route('/api/options/contract', methods=['GET'])
def options_contract():
    try:
        underlying = request.args.get('underlying', 'NIFTY').strip().upper()
        return jsonify(contract_spec(underlying))
    except Exception as error:
        return _fail(str(error))


@app.route('/api/options/chain', methods=['GET'])
def options_chain():
    try:
        underlying = request.args.get('underlying', 'NIFTY').strip().upper()
        expiry = request.args.get('expiry') or None
        depth = max(1, min(int(request.args.get('depth', 7)), 15))
        iv = float(request.args.get('iv', 0.18))
        return jsonify(build_chain(underlying, expiry=expiry, depth=depth, iv=iv))
    except Exception as error:
        return _fail(str(error))


@app.route('/api/options/scalp', methods=['POST'])
def options_scalp():
    try:
        body = request.get_json(silent=True) or {}
        return jsonify(scalp_signal(
            body.get('underlying', 'NIFTY'),
            timeframe=body.get('timeframe', '1m'),
            expiry=body.get('expiry'),
            stop_pct=float(body.get('stop_pct', 25)),
            target_pct=float(body.get('target_pct', 50)),
            iv=float(body.get('iv', 0.18)),
        ))
    except Exception as error:
        return _fail(str(error))


@app.route('/api/options/scan', methods=['POST'])
def options_scan():
    try:
        body = request.get_json(silent=True) or {}
        symbols = body.get('underlyings') or WATCHLIST
        return jsonify(scan(symbols[:12], timeframe=body.get('timeframe', '1m'), iv=float(body.get('iv', 0.18))))
    except Exception as error:
        return _fail(str(error))


@app.route('/api/options/timeframes', methods=['GET'])
def options_timeframes():
    return jsonify({'timeframes': list(TIMEFRAMES), 'default': '1m'})


# --------------------------------------------------------------------------
# Open positions
# --------------------------------------------------------------------------

@app.route('/api/positions', methods=['GET'])
def positions():
    try:
        return jsonify(snapshot())
    except Exception as error:
        return _fail(str(error))


@app.route('/api/positions/open', methods=['POST'])
def positions_open():
    try:
        body = request.get_json(silent=True) or {}
        return jsonify(open_position(
            underlying=body['underlying'],
            strike=body['strike'],
            option_type=body['option_type'],
            expiry=body['expiry'],
            entry_premium=body['entry_premium'],
            stop_premium=body['stop_premium'],
            target_premium=body['target_premium'],
            lot_size=body['lot_size'],
            lots=int(body.get('lots', 1)),
            tradingsymbol=body.get('tradingsymbol'),
            expected_hold_minutes=body.get('expected_hold_minutes'),
            entry_score=body.get('entry_score'),
        ))
    except RiskCapBreached as error:
        return jsonify({'error': str(error), 'risk': risk_state()}), 409
    except KeyError as error:
        return jsonify({'error': f'Missing field: {error.args[0]}'}), 400
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/risk/cap', methods=['GET', 'POST'])
def risk_cap():
    """Read or change the daily loss cap that gates new legs."""
    try:
        if request.method == 'GET':
            return jsonify(risk_state())
        body = request.get_json(silent=True) or {}
        return jsonify(set_loss_cap(amount=body.get('cap'), enabled=body.get('enabled')))
    except ValueError as error:
        return jsonify({'error': str(error)}), 400
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/positions/close', methods=['POST'])
def positions_close():
    try:
        body = request.get_json(silent=True) or {}
        return jsonify(close_position(body.get('id'), body.get('exit_premium')))
    except ValueError as error:
        return jsonify({'error': str(error)}), 404
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/positions/discard', methods=['POST'])
def positions_discard():
    """Remove a leg without recording a trade, for one that was never really open."""
    try:
        body = request.get_json(silent=True) or {}
        return jsonify({'discarded': drop_position(body.get('id'))['id']})
    except ValueError as error:
        return jsonify({'error': str(error)}), 404
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/positions/flatten', methods=['POST'])
def positions_flatten():
    """Close every live leg at once.

    Exit orders go out only when send_orders is set and a broker session exists.
    Without one this flattens the book alone, which leaves any real position
    untouched at the broker, so the caller is told exactly which happened.
    """
    try:
        body = request.get_json(silent=True) or {}
        send_orders = bool(body.get('send_orders'))
        if send_orders and not broker_live():
            return jsonify({'error': 'Not logged in to Kite, so no exit order can be sent. '
                                     'Log in first, or flatten the book alone and exit by hand.'}), 401
        return jsonify(flatten_all(send_orders=send_orders, product=body.get('product', 'MIS')))
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/positions/history', methods=['GET'])
def positions_history():
    return jsonify(history())


# --------------------------------------------------------------------------
# Market data
# --------------------------------------------------------------------------

@app.route('/api/chart', methods=['GET'])
def market_chart():
    try:
        symbol = request.args.get('symbol', 'NIFTY').strip().upper()
        selected_range = request.args.get('range', '1D').upper()
        if selected_range not in {'1D', '1W', '1M', '3M'}:
            return jsonify({'error': 'Range must be 1D, 1W, 1M, or 3M.'}), 400
        interval = request.args.get('interval', '').lower()
        if interval not in {'1m', '3m', '5m', '15m', '1d'}:
            interval = {'1D': '1m', '1W': '15m', '1M': '1d', '3M': '1d'}[selected_range]
        period = {'1D': '1d', '1W': '5d', '1M': '1mo', '3M': '3mo'}[selected_range]
        if selected_range in {'1M', '3M'}:
            interval = '1d'

        source_interval = '1m' if interval == '3m' else interval
        history = fetch_history(symbol, period=period, interval=source_interval)
        if interval == '3m':
            history = history.resample('3min').agg({
                'Open': 'first', 'High': 'max', 'Low': 'min', 'Close': 'last', 'Volume': 'sum',
            }).dropna(subset=['Close'])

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

        first_close, last_close = bars[0]['close'], bars[-1]['close']
        return jsonify({
            'symbol': symbol,
            'range': selected_range,
            'interval': interval,
            'price': last_close,
            'change_percent': round((last_close / first_close - 1) * 100, 2) if first_close else 0,
            'data_source': history.attrs.get('data_source', 'Unknown'),
            'as_of': bars[-1]['time'],
            'bars': bars,
        })
    except Exception as error:
        return _fail(str(error))


@app.route('/api/quote', methods=['GET'])
def latest_quote():
    try:
        return jsonify(fetch_latest_quote(request.args.get('symbol', 'NIFTY').strip().upper()))
    except Exception as error:
        return _fail(str(error))


@app.route('/api/indices', methods=['GET'])
def market_indices():
    names = {'NIFTY': 'NIFTY 50', 'BANKNIFTY': 'BANK NIFTY', 'FINNIFTY': 'FIN NIFTY', 'SENSEX': 'SENSEX'}
    summaries = []
    for symbol in WATCHLIST:
        try:
            quote = fetch_latest_quote(symbol)
            summaries.append({
                'symbol': symbol, 'name': names[symbol], 'price': quote['price'],
                'change_percent': quote['change_percent'],
                'data_source': quote['data_source'], 'timestamp': quote['timestamp'],
            })
        except Exception as error:
            summaries.append({'symbol': symbol, 'name': names[symbol], 'error': str(error)})
    return jsonify({'indices': summaries})


@app.route('/api/signals', methods=['POST'])
def underlying_signal():
    try:
        body = request.get_json(silent=True) or {}
        symbol = body.get('symbol', 'NIFTY').strip().upper()
        return jsonify(generate_signal(symbol, fetch_history(symbol)))
    except Exception as error:
        return _fail(str(error))


@app.route('/api/options-suggestions', methods=['POST'])
def options_suggestions():
    try:
        body = request.get_json(silent=True) or {}
        return jsonify(get_option_suggestions(body.get('symbol', '')))
    except Exception as error:
        return _fail(str(error))


# --------------------------------------------------------------------------
# Risk, backtest, paper trading
# --------------------------------------------------------------------------

@app.route('/api/risk-calculate', methods=['POST'])
def calculate_risk():
    try:
        body = request.get_json(silent=True) or {}
        entry = float(body.get('entry_premium', body.get('entry_price', 100)))
        stop = float(body.get('stop_premium', body.get('stop_loss', 75)))
        target = float(body.get('target_premium', body.get('take_profit', 150)))
        lot_size = int(body.get('lot_size', 1))

        per_lot_risk = (entry - stop) * lot_size
        budget = risk_manager.capital * risk_manager.risk_percentage / 100
        lots = max(1, int(budget // per_lot_risk)) if per_lot_risk > 0 else 1
        return jsonify({
            'lots': lots,
            'quantity': lots * lot_size,
            'capital_required': round(entry * lot_size * lots, 2),
            'max_loss': round(per_lot_risk * lots, 2),
            'max_gain': round((target - entry) * lot_size * lots, 2),
            'risk_reward_ratio': round((target - entry) / (entry - stop), 2) if entry > stop else 0,
            'risk_budget': round(budget, 2),
            'available_capital': risk_manager.capital,
        })
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/backtest', methods=['POST'])
def run_backtest():
    try:
        body = request.get_json(silent=True) or {}
        trades = body.get('trades', [])
        engine = BacktestEngine(initial_capital=CAPITAL)
        for trade in trades:
            engine.execute_trade(
                symbol=trade['symbol'],
                entry_price=float(trade['entry_price']),
                exit_price=float(trade['exit_price']),
                quantity=int(trade['quantity']),
                trade_type=trade.get('type', 'LONG'),
                reason=trade.get('reason', ''),
            )
        return jsonify({'backtest_results': engine.get_statistics(), 'total_trades': len(trades)})
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/paper-trading/place-order', methods=['POST'])
def place_paper_order():
    try:
        body = request.get_json(silent=True) or {}
        return jsonify(paper_trading.place_order(
            symbol=body.get('symbol'),
            quantity=int(body.get('quantity', 1)),
            price=float(body.get('price', 0)),
            order_type=body.get('order_type', 'BUY'),
        ))
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/paper-trading/execute-order', methods=['POST'])
def execute_paper_order():
    try:
        body = request.get_json(silent=True) or {}
        result = paper_trading.execute_order(body.get('order_id'), float(body.get('executed_price', 0)))
        if result is None:
            return jsonify({'error': 'Order could not be executed.'}), 400
        return jsonify(result)
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/paper-trading/portfolio', methods=['GET'])
def paper_portfolio():
    return jsonify({'portfolio': paper_trading.get_portfolio_summary(), 'positions': paper_trading.get_open_positions()})


# --------------------------------------------------------------------------
# Broker
# --------------------------------------------------------------------------

@app.route('/api/kite-login', methods=['GET'])
def kite_login():
    try:
        global kite
        kite = KiteConnect(api_key=os.getenv('ZERODHA_API_KEY'))
        return jsonify({'login_url': kite.login_url()})
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/kite-callback', methods=['GET'])
def kite_callback():
    try:
        global kite
        session = kite.generate_session(request.args.get('request_token'), api_secret=os.getenv('ZERODHA_API_SECRET'))
        kite.set_access_token(session['access_token'])
        # Persist it. Holding the token only in memory meant a restart lost the
        # session, and the recorder, which reads .env, never saw it at all.
        from agent.auth import write_token
        write_token(session['access_token'])
        return jsonify({'user_id': session.get('user_id'), 'status': 'authenticated',
                        'stored': True})
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/place-order', methods=['POST'])
def place_order():
    """Place a live F&O order. Requires an authenticated Kite session."""
    try:
        if kite is None:
            return jsonify({'error': 'Not authenticated with Zerodha.'}), 401
        body = request.get_json(silent=True) or {}
        tradingsymbol = body.get('tradingsymbol') or body.get('symbol')
        exchange = body.get('exchange', 'NFO')
        order_id = kite.place_order(
            variety='regular',
            tradingsymbol=tradingsymbol,
            exchange=exchange,
            transaction_type=body.get('transaction_type', 'BUY'),
            quantity=int(body.get('quantity', 1)),
            order_type=body.get('order_type', 'MARKET'),
            product=body.get('product', 'MIS'),
            price=float(body['price']) if body.get('order_type') == 'LIMIT' else None,
        )
        return jsonify({'order_id': order_id, 'tradingsymbol': tradingsymbol, 'exchange': exchange, 'status': 'placed'})
    except Exception as error:
        return _fail(str(error), 400)


# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------

@app.route('/api/modes', methods=['GET'])
def get_modes():
    return jsonify(config.get_all_modes())


@app.route('/api/config/mode', methods=['GET', 'POST'])
def mode():
    if request.method == 'GET':
        return jsonify({'mode': config.current_mode})
    body = request.get_json(silent=True) or {}
    if not config.set_mode(body.get('mode')):
        return jsonify({'error': f"Unknown mode: {body.get('mode')}"}), 400
    return jsonify({'status': 'success', 'mode': config.current_mode})


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5001)
