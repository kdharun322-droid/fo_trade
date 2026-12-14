import logging
import os

import pandas as pd
from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
from kiteconnect import KiteConnect

import broker
import forecaster
import ticker
from credentials import credential
from backtest_engine import BacktestEngine
from config_manager import ConfigManager
from data_fetcher import fetch_history, fetch_latest_quote
from options_chain import build_chain, contract_spec, fno_universe
from options_scalper import (PHASE_NOTES, TIMEFRAMES, market_phase, minutes_to_close,
                             scalp_signal, scan)
from options_strategy import get_option_suggestions
from position_monitor import (RiskCapBreached, broker_live, broker_session, close_position, drop_position,
                              flatten_all, history, open_position, risk_state, set_loss_cap,
                              snapshot)
from paper_trading import PaperTradingEngine
from risk_manager import RiskManager
from strategy import generate_signal

load_dotenv()
app = Flask(__name__)

# Only the desk's own pages may call this API from a browser.
#
# A bare CORS(app) reflects whatever Origin it is sent, which means any website
# open in any tab can POST to /api/place-order, /api/portfolio/square-off-all or
# /api/risk/cap and have the browser hand back the reply. Nothing here
# authenticates the caller, and the process holds a live Kite session, so the
# origin list is the whole of the check. The desk is served on port 3000; set
# FO_ALLOWED_ORIGINS (comma separated) if you serve it from somewhere else.
DESK_ORIGINS = [origin.strip() for origin in
                (os.getenv('FO_ALLOWED_ORIGINS')
                 or 'http://localhost:3000,http://127.0.0.1:3000').split(',')
                if origin.strip()]
CORS(app, origins=DESK_ORIGINS, supports_credentials=False)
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


@app.route('/api/forecast', methods=['GET'])
def forecast_reading():
    """Which way the index is leaning, with what that forecast has been worth.

    Never an instruction. The reply carries the measured holdout skill and the
    cost hurdle on every call so the screen cannot show the number alone.
    """
    return jsonify(forecaster.reading(request.args.get('symbol') or 'NIFTY'))


@app.route('/api/ticks', methods=['GET'])
def ticks():
    """The latest streamed tick for each symbol asked for.

    Reads memory. No Kite request is made here however often it is called,
    which is the whole point: the REST quote endpoint allows one request a
    second, and an index that really moves four times a second cannot be shown
    moving through it.
    """
    asked = [s for s in (request.args.get('symbols') or '').split(',') if s.strip()]
    symbols = asked or ticker.default_symbols()
    ticker.ensure(symbols)
    return jsonify({'ticks': ticker.latest(symbols), 'stream': ticker.state()})


@app.route('/api/health', methods=['GET'])
def health():
    # broker_connected means a session that works, not credentials that exist.
    # The header, and the order ticket behind it, are both read off this.
    connected, reason = broker_session()
    phase = market_phase()
    return jsonify({
        'status': 'healthy',
        'mode': config.current_mode,
        'minutes_to_close': minutes_to_close(),
        'market_phase': phase,
        'market_note': PHASE_NOTES.get(phase) or None,
        'broker_connected': connected,
        'broker_credentials': broker_live(),
        'broker_reason': reason or None,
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
        kite = KiteConnect(api_key=credential('ZERODHA_API_KEY', 'KITE_API_KEY'))
        return jsonify({'login_url': kite.login_url()})
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/kite-callback', methods=['GET'])
def kite_callback():
    try:
        global kite
        # Build the client if nothing has yet. This used to assume the browser
        # had passed through /api/kite-login in this same process, which is the
        # one path that assigns `kite` -- and ./fo auth refresh opens Kite's
        # login URL directly, so it never does.
        #
        # The failure was quiet and expensive. Kite redirects to this route
        # whoever started the login, so with the desk running the request token
        # arrived here rather than at the refresh helper's own listener, which
        # could not bind the port the desk already held. This route then threw
        # AttributeError on a None, returned 400, and the token -- single use,
        # good for a few minutes -- was gone. The helper sat waiting for a paste
        # with no way to say that the thing it was waiting for had just been
        # dropped by its own backend.
        if kite is None:
            kite = KiteConnect(api_key=credential('ZERODHA_API_KEY', 'KITE_API_KEY'))
        session = kite.generate_session(request.args.get('request_token'),
                                       api_secret=credential('ZERODHA_API_SECRET', 'KITE_API_SECRET'))
        kite.set_access_token(session['access_token'])
        # Persist it. Holding the token only in memory meant a restart lost the
        # session, and the recorder, which reads .env, never saw it at all.
        from agent.auth import write_token
        write_token(session['access_token'])
        return jsonify({'user_id': session.get('user_id'), 'status': 'authenticated',
                        'stored': True})
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/portfolio', methods=['GET'])
def portfolio():
    """Everything the account holds, in one read."""
    try:
        return jsonify(broker.account())
    except broker.BrokerError as error:
        return jsonify({'error': str(error), 'connected': False}), 409
    except Exception as error:
        return _fail(str(error))


@app.route('/api/portfolio/square-off', methods=['POST'])
def portfolio_square_off():
    """Close some or all of one position held at the broker.

    Distinct from /api/positions/flatten, which acts on the legs this app
    opened and knows the stop and target for. This acts on whatever Zerodha
    says the account is holding, however it got there.
    """
    try:
        body = request.get_json(silent=True) or {}
        return jsonify(broker.square_off(
            tradingsymbol=body.get('tradingsymbol'),
            quantity=body.get('quantity'),
            order_type=(body.get('order_type') or 'MARKET').upper(),
            price=body.get('price'),
        ))
    except broker.BrokerError as error:
        return jsonify({'error': str(error)}), 400
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/portfolio/square-off-all', methods=['POST'])
def portfolio_square_off_all():
    """Get out of every open position the broker is carrying."""
    try:
        return jsonify(broker.square_off_all(
            order_type=((request.get_json(silent=True) or {}).get('order_type') or 'MARKET').upper()))
    except broker.BrokerError as error:
        return jsonify({'error': str(error)}), 409
    except Exception as error:
        return _fail(str(error), 400)


@app.route('/api/broker/orders', methods=['GET'])
def broker_orders():
    """Today's order book, whoever placed the orders."""
    try:
        return jsonify({'orders': broker.order_book()})
    except broker.BrokerError as error:
        return jsonify({'error': str(error), 'connected': False}), 409
    except Exception as error:
        return _fail(str(error))


@app.route('/api/order-margin', methods=['POST'])
def order_margin():
    """What this order would block, before anyone commits to it.

    A preflight, so it answers with nothing rather than an error when the check
    itself fails: being unable to price the margin is not a reason to stop a
    user who knows their own account.
    """
    try:
        body = request.get_json(silent=True) or {}
        return jsonify({'margin': broker.margin_for(
            tradingsymbol=body.get('tradingsymbol'),
            exchange=body.get('exchange', 'NFO'),
            side=(body.get('transaction_type') or 'BUY').upper(),
            quantity=int(body.get('quantity', 0)),
            product=(body.get('product') or 'MIS').upper(),
            order_type=(body.get('order_type') or 'MARKET').upper(),
            price=body.get('price') or 0,
            trigger_price=body.get('trigger_price') or 0,
        )})
    except broker.BrokerError as error:
        return jsonify({'error': str(error), 'connected': False}), 409
    except Exception as error:
        return _fail(str(error), 400)


def _gate_live_order(body, side, quantity, reducing):
    """Hold the daily loss cap over a live order, without ever trapping a trader.

    An order that reduces an existing position is always allowed through: a rule
    meant to stop you opening new trades must never stop you closing an old one.

    For a new long the risk is bounded and known, so it is measured exactly: down
    to the stop if one was given, and down to zero if one was not, because that
    is where a bought option can actually go. A new short has no such bound, so
    the cap cannot size it; it is refused outright once the cap is blown and
    otherwise passed through with that limitation reported, not hidden.
    """
    if reducing:
        return None
    state = risk_state()
    if state['blocked']:
        raise RiskCapBreached(state['reason'])
    if side != 'BUY':
        return 'The daily cap cannot size a short option, whose loss is unbounded. It was not applied.'
    premium = float(body.get('entry_premium') or body.get('price') or 0)
    stop = body.get('stop_premium')
    at_risk = (premium - float(stop)) * quantity if stop else premium * quantity
    if at_risk > 0:
        breached = risk_state(at_risk)
        if breached['blocked']:
            raise RiskCapBreached(breached['reason'])
    return None


@app.route('/api/place-order', methods=['POST'])
def place_order():
    """Send a real order to the exchange.

    Three things happen that the previous version of this route did not do, and
    each of them was a way to lose money quietly: the daily loss cap is applied,
    the order status is read back so a rejection is reported as a rejection, and
    a filled leg can be handed to the position monitor so the exit watch and the
    kill switch know it exists.
    """
    try:
        body = request.get_json(silent=True) or {}
        tradingsymbol = body.get('tradingsymbol') or body.get('symbol')
        side = (body.get('transaction_type') or 'BUY').upper()
        quantity = int(body.get('quantity', 0))
        exchange = body.get('exchange', 'NFO')

        reducing = broker.reduces_position(tradingsymbol, side, quantity)
        note = _gate_live_order(body, side, quantity, reducing)

        order = broker.place(
            tradingsymbol=tradingsymbol,
            exchange=exchange,
            side=side,
            quantity=quantity,
            product=(body.get('product') or 'MIS').upper(),
            order_type=(body.get('order_type') or 'MARKET').upper(),
            price=body.get('price'),
            trigger_price=body.get('trigger_price'),
        )
        order['reduces_position'] = reducing
        if note:
            order['note'] = note

        tracked = _track_if_asked(body, order, side)
        if tracked:
            order['tracked'] = tracked
        return jsonify(order)
    except RiskCapBreached as error:
        return jsonify({'error': str(error), 'risk': risk_state()}), 409
    except broker.BrokerError as error:
        return jsonify({'error': str(error)}), 400
    except Exception as error:
        return _fail(str(error), 400)


def _scaled_exits(body, fill):
    """Move the stop and target with the fill, keeping the distances the user chose.

    A ticket is drawn from a quote and filled at whatever the market gives a
    moment later. Carrying the original levels across unchanged is how a stop
    ends up above the entry: quote 193.70 with a 25% stop is 145.27, and that
    is a profit target, not a stop, on a fill of 137.30. The percentages were
    the intent, so those are what is preserved.
    """
    quote = float(body.get('entry_premium') or 0)
    stop = float(body['stop_premium'])
    target = float(body['target_premium'])
    if quote <= 0 or fill <= 0:
        return stop, target
    scale = float(fill) / quote
    return round(stop * scale, 2), round(target * scale, 2)


def _track_if_asked(body, order, side):
    """Hand a filled long leg to the exit monitor, anchored to the real fill.

    Only when a stop and a target were actually supplied. Inventing them would
    put numbers the user never chose behind a kill switch that acts on them.
    """
    if side != 'BUY' or not order.get('done'):
        return None
    if not (body.get('stop_premium') and body.get('target_premium')):
        return None
    needed = ('underlying', 'strike', 'option_type', 'expiry', 'lot_size')
    if any(not body.get(field) for field in needed):
        return None
    fill = order.get('average_price') or body.get('entry_premium')
    if not fill:
        return None
    stop, target = _scaled_exits(body, fill)
    try:
        return open_position(
            underlying=body['underlying'],
            strike=body['strike'],
            option_type=body['option_type'],
            expiry=body['expiry'],
            entry_premium=fill,
            stop_premium=stop,
            target_premium=target,
            lot_size=body['lot_size'],
            lots=int(body.get('lots', 1)),
            tradingsymbol=order.get('tradingsymbol'),
        )
    except Exception as error:                 # The order is already live; never lose it to this.
        logging.warning("Order %s placed but not tracked: %s", order.get('order_id'), error)
        return None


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
    # Loopback only, and the debugger off.
    #
    # host='0.0.0.0' put an unauthenticated order desk on every interface of
    # the machine: anything on the same Wi-Fi could place an order, square the
    # book off, or POST /api/risk/cap to switch the daily cap off. Nothing was
    # gained by it either -- the frontend asks for http://localhost:5001, so it
    # has only ever worked from this machine anyway.
    #
    # debug=True additionally serves Werkzeug's interactive console on any
    # unhandled exception, inside a process that holds a live Kite access
    # token. The reloader is the part that was actually wanted -- it is what
    # lets a refreshed token take effect without a restart -- so that is kept
    # and the debugger is not.
    #
    # FO_HOST is there for the deliberate case (a tablet on the desk, say).
    # Putting this on a real interface means publishing an order desk that
    # asks nobody for a password, so it has to be typed out on purpose.
    host = os.getenv('FO_HOST') or '127.0.0.1'
    if host not in ('127.0.0.1', 'localhost', '::1'):
        logging.warning(
            "Serving on %s. This API has no authentication and can place "
            "real orders -- anyone who can reach this port can trade your "
            "account.", host)
    # Fit the forecast now rather than on whoever opens the desk first. It
    # returns at once when a current model is already on disk.
    forecaster.warm()
    app.run(debug=False, use_reloader=True, host=host, port=5001)
