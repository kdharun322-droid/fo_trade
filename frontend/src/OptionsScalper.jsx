import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import axios from 'axios';
import OptionChain from './OptionChain';
import PositionMonitor from './PositionMonitor';
import OrderTicket from './OrderTicket';

const API = 'http://localhost:5001/api';
const TIMEFRAMES = [['1m', '1 MIN'], ['3m', '3 MIN'], ['5m', '5 MIN'], ['15m', '15 MIN']];
const DEFAULT_WATCH = ['NIFTY', 'BANKNIFTY', 'FINNIFTY', 'SENSEX'];

const rupees = (value) => `₹${Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const whole = (value) => Number(value || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 });

function Countdown({ seconds }) {
  return <span className="scalp-countdown" title="Seconds until the next automatic refresh">{seconds}s</span>;
}

function SignalCard({ signal, lots, onLotsChange, onTake, taking, risk, onLive, buying, liveResult }) {
  const [confirming, setConfirming] = useState(false);
  const [margin, setMargin] = useState(null);

  if (signal.action === 'WAIT') {
    return (
      <section className="market-card scalp-wait">
        <div className="eyebrow">NO TRADE</div>
        <h2>Stand aside<span className="period-mark">.</span></h2>
        <p className="scalp-note">{signal.note}</p>
        <ul className="scalp-reasons">
          {signal.reasons?.map((reason, index) => <li key={index}>{reason}</li>)}
        </ul>
        <div className="scalp-wait-stats">
          <span>SPOT <b>{whole(signal.spot)}</b></span>
          <span>ATM <b>{whole(signal.atm_strike)}</b></span>
          <span>RSI <b>{signal.indicators?.rsi}</b></span>
          <span>SCORE <b>{signal.score}</b></span>
          <span>CLOSES IN <b>{signal.minutes_to_close}m</b></span>
        </div>
      </section>
    );
  }

  const isCall = signal.option_type === 'CE';
  const atRisk = signal.max_loss * Number(lots || 0);
  // Refuse the trade before it is taken, not after the API rejects it.
  const capped = Boolean(risk?.enabled && (risk.blocked || atRisk > risk.headroom));

  return (
    <section className={`market-card scalp-signal ${isCall ? 'scalp-call' : 'scalp-put'}`}>
      <div className="scalp-headline">
        <div>
          <div className="eyebrow">LIVE SETUP · {signal.timeframe.toUpperCase()} <span className="live-dot" /></div>
          <h2>
            BUY {signal.underlying} {whole(signal.strike)} <em>{signal.option_type}</em>
          </h2>
          <p className="scalp-note">
            {signal.moneyness} · expiry {signal.expiry} ({signal.days_to_expiry}d) · lot {signal.lot_size}
          </p>
        </div>
        <div className="scalp-conviction">
          <span className="small-label">CONVICTION</span>
          <strong>{Math.round(signal.confidence * 100)}%</strong>
          <small>score {signal.score > 0 ? `+${signal.score}` : signal.score}</small>
        </div>
      </div>

      <div className="scalp-levels">
        <div className="scalp-level scalp-entry">
          <span className="small-label">ENTRY PREMIUM</span>
          <strong>{rupees(signal.entry_premium)}</strong>
        </div>
        <div className="scalp-level scalp-stop">
          <span className="small-label">STOP LOSS</span>
          <strong>{rupees(signal.stop_premium)}</strong>
          <small>-{rupees(signal.entry_premium - signal.stop_premium)}</small>
        </div>
        <div className="scalp-level scalp-target">
          <span className="small-label">TARGET</span>
          <strong>{rupees(signal.target_premium)}</strong>
          <small>+{rupees(signal.target_premium - signal.entry_premium)}</small>
        </div>
        <div className="scalp-level scalp-rr">
          <span className="small-label">RISK : REWARD</span>
          <strong>1 : {signal.risk_reward}</strong>
        </div>
      </div>

      <div className="scalp-money">
        <span>CAPITAL / LOT <b>{rupees(signal.capital_required)}</b></span>
        <span>MAX LOSS <b className="negative">{rupees(signal.max_loss)}</b></span>
        <span>MAX GAIN <b className="positive">{rupees(signal.max_gain)}</b></span>
        <span>QTY <b>{signal.lot_size}</b></span>
      </div>

      <div className="scalp-spot-rail">
        <div>
          <span className="small-label">SPOT STOP</span>
          <strong className="negative">{whole(signal.spot_stop_level)}</strong>
          <small>{signal.spot_move_for_stop} pts away</small>
        </div>
        <div className="scalp-spot-now">
          <span className="small-label">SPOT NOW</span>
          <strong>{whole(signal.spot)}</strong>
        </div>
        <div>
          <span className="small-label">SPOT TARGET</span>
          <strong className="positive">{whole(signal.spot_target_level)}</strong>
          <small>{signal.spot_move_for_target} pts away</small>
        </div>
      </div>

      <div className="scalp-timing">
        <span>HOLD <b>~{signal.expected_hold_minutes} min</b> at the current pace</span>
        <span>THETA <b className="negative">{rupees(signal.theta_per_minute)}/min</b></span>
        <span>DELTA <b>{signal.greeks?.delta}</b></span>
        <span>CLOSES IN <b>{signal.minutes_to_close} min</b></span>
      </div>

      <div className="scalp-why">
        <span className="small-label">WHY THIS LEG</span>
        <ul className="scalp-reasons">
          {signal.reasons?.map((reason, index) => <li key={index}>{reason}</li>)}
        </ul>
      </div>

      {signal.priced_from === 'model' && (
        <p className="scalp-model-note">
          No live quote for this contract, so the premium, stop, target and outlay below are
          Black-Scholes estimates. Connect Kite to price them off the market.
        </p>
      )}

      {signal.warnings?.length > 0 && (
        <ul className="scalp-warnings">
          {signal.warnings.map((warning, index) => <li key={index}>{warning}</li>)}
        </ul>
      )}

      <div className="take-trade">
        <label>
          <span className="small-label">LOTS</span>
          <input type="number" min="1" value={lots} onChange={(event) => onLotsChange(event.target.value)} />
        </label>
        <div className="take-outlay">
          <span className="small-label">OUTLAY</span>
          <strong>{`₹${(signal.capital_required * Number(lots || 0)).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}</strong>
        </div>
        <div className="take-outlay">
          <span className="small-label">AT RISK</span>
          <strong className="negative">{`₹${(signal.max_loss * Number(lots || 0)).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`}</strong>
        </div>
        <button className="ticket-button take-button" onClick={onTake} disabled={taking || capped}>
          {taking ? 'Tracking…' : capped ? 'Cap reached' : 'Track this leg'}
        </button>
        <button
          className="ticket-button buy-live-button"
          disabled={buying || capped || !signal.tradingsymbol}
          onClick={() => {
            setMargin(null);
            setConfirming(true);
            // Asked once, when the confirm opens. The quote behind it is seconds old
            // either way, and a call on every keystroke would be noise.
            axios.post(`${API}/order-margin`, {
              tradingsymbol: signal.tradingsymbol,
              exchange: signal.underlying === 'SENSEX' || signal.underlying === 'BANKEX' ? 'BFO' : 'NFO',
              transaction_type: 'BUY',
              quantity: signal.lot_size * (Number(lots) || 1),
              product: 'MIS',
              order_type: 'MARKET',
            }).then((response) => setMargin(response.data.margin)).catch(() => setMargin(null));
          }}
        >
          {buying ? 'Sending…' : capped ? 'Cap reached' : 'Buy it live'}
        </button>
      </div>

      {confirming && (
        <div className="live-confirm quick-buy-confirm">
          <p>
            Buy <b>{signal.lot_size * (Number(lots) || 1)}</b> ({lots || 1} lot
            {Number(lots) === 1 ? '' : 's'}) of <b>{signal.tradingsymbol}</b> at market, MIS,
            for about <b>{rupees(signal.capital_required * (Number(lots) || 1))}</b>.
            {margin ? <> Margin blocked: <b>{rupees(margin.total)}</b>.</> : null}
            {' '}It will be watched from <b>{rupees(signal.stop_premium)}</b> to{' '}
            <b>{rupees(signal.target_premium)}</b>, risking{' '}
            <b className="negative">{rupees(atRisk)}</b>. This goes to the exchange immediately.
          </p>
          <div className="live-confirm-actions">
            <button className="live-button" disabled={buying}
                    onClick={() => { setConfirming(false); onLive(); }}>
              {buying ? 'Sending…' : 'Confirm and send'}
            </button>
            <button className="refresh-button" onClick={() => setConfirming(false)}>Cancel</button>
          </div>
        </div>
      )}

      {liveResult && (
        <div className={`order-result ${liveResult.done ? 'result-done' : liveResult.dead ? 'result-dead' : ''}`}>
          <b>{liveResult.status}</b> · order {liveResult.order_id}
          {liveResult.done && liveResult.average_price
            ? <> · filled {liveResult.filled_quantity} at {rupees(liveResult.average_price)}</> : null}
          {liveResult.message ? <><br />{liveResult.message}</> : null}
          {liveResult.tracked ? <><br />Watched by the position monitor as {liveResult.tracked.id}.</> : null}
        </div>
      )}
      {capped ? (
        <p className="cap-blocked-note">
          {risk.blocked
            ? risk.reason
            : `This leg risks ${rupees(atRisk)} and only ${rupees(risk.headroom)} is left under your ` +
              `${rupees(risk.cap)} day cap. Take fewer lots, or close something first.`}
        </p>
      ) : (
        <p className="chain-footnote">
          {signal.tradingsymbol
            ? 'Track watches the leg and sends nothing. Buy it live routes a real market order to Zerodha.'
            : 'Track watches the leg and sends nothing. Live buying needs a Kite session, so the contract can be named.'}
        </p>
      )}
    </section>
  );
}

// Pinned to NIFTY on purpose. The track record shown underneath was measured on
// NIFTY and on nothing else, so drawing this for whatever symbol the desk
// happens to be on would lend another index a hit rate it never earned.
function ForecastCard({ reading }) {
  if (!reading) return null;

  const measured = reading.measured || {};
  const confident = measured.confident || {};
  const everyBar = measured.every_bar || {};

  // A p-value of 0.21 in a parenthesis reads like a footnote. It is the most
  // important number on the card, so it gets its own sentence in plain words.
  const established = Number(confident.p_value) <= 0.05;

  const skill = (
    <div className="forecast-record">
      <p>
        On <b>{measured.holdout_sessions}</b> sessions it was never fitted on
        ({measured.holdout_from} to {measured.holdout_to}), the strongest tenth of
        readings were right <b>{confident.hit_rate}%</b> of the time and moved{' '}
        <b>{confident.edge_points} points</b> the predicted way on average.
        Across every reading: {everyBar.hit_rate}%, {everyBar.edge_points} points.
      </p>
      <p className={established ? 'forecast-stat' : 'forecast-stat forecast-unproven'}>
        {established
          ? `Chance alone does that well about ${Math.round(confident.p_value * 100)} times in 100 (p = ${confident.p_value}).`
          : `Chance alone does that well about ${Math.round(confident.p_value * 100)} times in 100 (p = ${confident.p_value}), so this edge is not established.`}
      </p>
      <p className="forecast-caveat">{measured.note}</p>
    </div>
  );

  if (!reading.ready) {
    return (
      <section className="watch-card forecast-card">
        <div className="watch-heading">
          <div>
            <div className="eyebrow">NEXT 60 MINUTES · NIFTY</div>
            <h2>Forecast</h2>
          </div>
        </div>
        <div className="forecast-body">
          <p className="forecast-waiting">{reading.reason}</p>
          {skill}
        </div>
      </section>
    );
  }

  const up = reading.direction === 'up';
  const down = reading.direction === 'down';
  const points = Number(reading.expected_points || 0);

  return (
    <section className="watch-card forecast-card">
      <div className="watch-heading">
        <div>
          <div className="eyebrow">NEXT {reading.horizon_minutes} MINUTES · NIFTY</div>
          <h2>Forecast</h2>
        </div>
        <span className="watch-count">{reading.at?.slice(11, 16)}</span>
      </div>

      <div className="forecast-body">
        <div className={`forecast-call ${up ? 'forecast-up' : down ? 'forecast-down' : 'forecast-none'}`}>
          <strong>{reading.direction === 'no view' ? 'No view' : up ? 'Up' : down ? 'Down' : 'Flat'}</strong>
          <span className="forecast-points">
            {reading.direction === 'no view'
              ? 'nothing is firing'
              : `${points > 0 ? '+' : ''}${points.toFixed(1)} pts from ${whole(reading.spot)}`}
          </span>
          {reading.direction !== 'no view' && reading.historical_hit_up != null && (
            <small>
              readings this strong closed higher {Number(reading.historical_hit_up).toFixed(1)}% of
              the time ({reading.band_observations} of them)
            </small>
          )}
        </div>

        {reading.firing > 0 && (
          <ul className="forecast-votes">
            {/* The arrow is which way the candidate pushes the reading, not
                which way it fired. A candidate whose measured edge is negative
                fired one way and counts the other, which is worth saying out
                loud rather than drawing an arrow that argues with its number. */}
            {reading.agreeing.map((vote) => {
              const push = Number(vote.measured_edge) * (vote.direction === 'up' ? 1 : -1);
              const inverted = Number(vote.measured_edge) < 0;
              return (
                <li key={vote.candidate}>
                  <span className={push > 0 ? 'vote-up' : 'vote-down'}>{push > 0 ? '▲' : '▼'}</span>
                  {vote.candidate}
                  {inverted && <em title="It fired the other way; historically that was wrong, so it counts this way">read inverted</em>}
                  <b>{Math.abs(push).toFixed(2)}</b>
                </li>
              );
            })}
          </ul>
        )}

        <p className={reading.covers_cost ? 'forecast-hurdle covers' : 'forecast-hurdle'}>
          Trading this costs <b>{Number(reading.cost_hurdle_points || 0).toFixed(1)} index points</b> in
          spread, brokerage and taxes.{' '}
          {reading.covers_cost
            ? 'This reading clears that.'
            : 'This reading does not clear that, so it is information, not a trade.'}
        </p>

        {skill}

        <p className="chain-footnote">
          Fitted through {reading.fitted_through} on {reading.fitted_sessions} sessions.
          Nothing here places an order.
        </p>
      </div>
    </section>
  );
}

export default function OptionsScalper() {
  const [universe, setUniverse] = useState({ indices: DEFAULT_WATCH, stocks: [] });
  const [underlying, setUnderlying] = useState('NIFTY');
  const [timeframe, setTimeframe] = useState('1m');
  const [signal, setSignal] = useState(null);
  const [scanRows, setScanRows] = useState([]);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [tick, setTick] = useState(10);
  const [lots, setLots] = useState(1);
  const [taking, setTaking] = useState(false);
  const [buying, setBuying] = useState(false);
  const [liveResult, setLiveResult] = useState(null);
  const [connected, setConnected] = useState(false);
  const [positionsToken, setPositionsToken] = useState(0);
  const [risk, setRisk] = useState(null);
  const [forecast, setForecast] = useState(null);
  const latest = useRef(0);

  // The server caches a reading for a minute, so this poll is cheap, and the
  // bars behind it are five minutes wide anyway. It is read on its own clock
  // rather than with the scan, because it answers a different question.
  useEffect(() => {
    let alive = true;
    const read = () => axios.get(`${API}/forecast`, { params: { symbol: 'NIFTY' } })
      .then((response) => { if (alive) setForecast(response.data); })
      .catch(() => { if (alive) setForecast(null); });
    read();
    const timer = window.setInterval(read, 60000);
    return () => { alive = false; window.clearInterval(timer); };
  }, []);

  // The cap gates the Track button, so it has to be current before a trade, not after.
  useEffect(() => {
    let alive = true;
    const read = () => axios.get(`${API}/risk/cap`)
      .then((response) => { if (alive) setRisk(response.data); })
      .catch(() => {});
    read();
    const timer = window.setInterval(read, 5000);
    return () => { alive = false; window.clearInterval(timer); };
  }, [positionsToken]);

  const refreshSeconds = timeframe === '1m' ? 10 : timeframe === '3m' ? 20 : 30;
  const watchlist = useMemo(
    () => Array.from(new Set([...(universe.indices || []), underlying])).slice(0, 8),
    [universe.indices, underlying],
  );

  useEffect(() => {
    axios.get(`${API}/options/universe`)
      .then((response) => setUniverse(response.data))
      .catch(() => setUniverse({ indices: DEFAULT_WATCH, stocks: [] }));
  }, []);

  const loadSignal = useCallback(async () => {
    const request = ++latest.current;
    setLoading(true);
    setError('');
    try {
      const response = await axios.post(`${API}/options/scalp`, { underlying, timeframe });
      if (request === latest.current) setSignal(response.data);
    } catch (requestError) {
      if (request === latest.current) {
        setSignal(null);
        setError(requestError.response?.data?.error || 'Could not reach the signal engine.');
      }
    } finally {
      if (request === latest.current) setLoading(false);
    }
  }, [underlying, timeframe]);

  const loadScan = useCallback(async () => {
    try {
      const response = await axios.post(`${API}/options/scan`, { underlyings: watchlist, timeframe });
      setScanRows(response.data.signals || []);
    } catch {
      setScanRows([]);
    }
  }, [watchlist, timeframe]);

  const takeTrade = useCallback(async () => {
    if (!signal || signal.action === 'WAIT') return;
    setTaking(true);
    setError('');
    try {
      await axios.post(`${API}/positions/open`, {
        underlying: signal.underlying,
        strike: signal.strike,
        option_type: signal.option_type,
        expiry: signal.expiry,
        entry_premium: signal.entry_premium,
        stop_premium: signal.stop_premium,
        target_premium: signal.target_premium,
        lot_size: signal.lot_size,
        lots: Number(lots) || 1,
        expected_hold_minutes: signal.expected_hold_minutes,
        entry_score: signal.score,
      });
      setPositionsToken((value) => value + 1);
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Could not start tracking that leg.');
    } finally {
      setTaking(false);
    }
  }, [signal, lots]);

  const buyLive = useCallback(async () => {
    if (!signal || signal.action === 'WAIT' || !signal.tradingsymbol) return;
    setBuying(true);
    setError('');
    try {
      const response = await axios.post(`${API}/place-order`, {
        tradingsymbol: signal.tradingsymbol,
        exchange: signal.underlying === 'SENSEX' || signal.underlying === 'BANKEX' ? 'BFO' : 'NFO',
        transaction_type: 'BUY',
        quantity: signal.lot_size * (Number(lots) || 1),
        product: 'MIS',
        order_type: 'MARKET',
        entry_premium: signal.entry_premium,
        // Sent so a fill is handed straight to the exit monitor, anchored to the
        // real fill price rather than to the quote this card was drawn from.
        underlying: signal.underlying,
        strike: signal.strike,
        option_type: signal.option_type,
        expiry: signal.expiry,
        lot_size: signal.lot_size,
        lots: Number(lots) || 1,
        stop_premium: signal.stop_premium,
        target_premium: signal.target_premium,
      });
      setLiveResult(response.data);
      setPositionsToken((value) => value + 1);
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'The broker rejected that order.');
    } finally {
      setBuying(false);
    }
  }, [signal, lots]);

  // A result belongs to the signal it was sent from, not to whatever is on screen next.
  useEffect(() => { setLiveResult(null); }, [underlying, timeframe]);

  useEffect(() => {
    axios.get(`${API}/health`)
      .then((response) => setConnected(Boolean(response.data.broker_connected)))
      .catch(() => setConnected(false));
  }, []);

  useEffect(() => { loadSignal(); }, [loadSignal]);
  useEffect(() => { loadScan(); }, [loadScan]);

  useEffect(() => {
    if (!autoRefresh) return undefined;
    setTick(refreshSeconds);
    const countdown = window.setInterval(() => setTick((value) => (value <= 1 ? refreshSeconds : value - 1)), 1000);
    const poll = window.setInterval(() => { loadSignal(); loadScan(); }, refreshSeconds * 1000);
    return () => { window.clearInterval(countdown); window.clearInterval(poll); };
  }, [autoRefresh, refreshSeconds, loadSignal, loadScan]);

  return (
    <main className="market-dashboard">
      <div className="market-intro">
        <div>
          <div className="eyebrow">
            OPTIONS SCALPER <span className="session-tag">CE / PE ONLY</span>
          </div>
          <h1>Minute desk<span className="period-mark">.</span></h1>
          <p>One leg at a time, with the premium, the stop and the exit already worked out.</p>
        </div>
        <div className="scalp-controls">
          <button
            className={autoRefresh ? 'refresh-button scalp-live-on' : 'refresh-button'}
            onClick={() => setAutoRefresh(!autoRefresh)}
          >
            <span>{autoRefresh ? '◉' : '○'}</span>
            {autoRefresh ? <>Live <Countdown seconds={tick} /></> : 'Paused'}
          </button>
          <button className="refresh-button" onClick={() => { loadSignal(); loadScan(); }}>
            <span>↻</span> Refresh now
          </button>
        </div>
      </div>

      <div className="scalp-toolbar">
        <label htmlFor="scalp-underlying">UNDERLYING</label>
        <select id="scalp-underlying" value={underlying} onChange={(event) => setUnderlying(event.target.value)}>
          <optgroup label="Indices">
            {(universe.indices || []).map((symbol) => <option key={symbol} value={symbol}>{symbol}</option>)}
          </optgroup>
          <optgroup label={`F&O stocks (${(universe.stocks || []).length})`}>
            {(universe.stocks || []).map((symbol) => <option key={symbol} value={symbol}>{symbol}</option>)}
          </optgroup>
        </select>

        <div className="range-switch interval-switch" aria-label="Scalping timeframe">
          {TIMEFRAMES.map(([value, label]) => (
            <button
              key={value}
              className={timeframe === value ? 'range-active' : ''}
              onClick={() => setTimeframe(value)}
            >
              {label}
            </button>
          ))}
        </div>
        <span className="toolbar-spacer" />
        <span className="chart-instrument">{universe.source || ''}</span>
      </div>

      {error && <div role="alert" className="error-note">{error}</div>}

      <div className="scalp-grid">
        <div className="primary-column">
          {loading && !signal ? (
            <div className="market-card chart-placeholder">Reading the tape…</div>
          ) : signal ? (
            <SignalCard
              signal={signal}
              lots={lots}
              onLotsChange={setLots}
              onTake={takeTrade}
              taking={taking}
              risk={risk}
              onLive={buyLive}
              buying={buying}
              liveResult={liveResult}
            />
          ) : null}

          {/* Always here, whatever the engine thinks. A desk that says "stand
              aside" and offers no way to act is a desk you have to leave. */}
          <OrderTicket
            underlying={underlying}
            connected={connected}
            preset={signal && signal.action !== 'WAIT' ? signal : null}
            eyebrow="QUICK TICKET"
            heading="Buy or sell this leg"
            onPlaced={() => setPositionsToken((value) => value + 1)}
          />
        </div>

        <aside className="secondary-column">
          <ForecastCard reading={forecast} />

          <section className="watch-card">
            <div className="watch-heading">
              <div>
                <div className="eyebrow">WHERE THE MOVE IS</div>
                <h2>Live scan</h2>
              </div>
              <span className="watch-count">{timeframe.toUpperCase()}</span>
            </div>
            <div className="watch-list">
              {scanRows.length === 0 && <div className="inline-loading" style={{ padding: '18px 14px' }}>Scanning…</div>}
              {scanRows.map((row) => (
                <button
                  key={row.underlying}
                  className={`watch-row ${row.underlying === underlying ? 'watch-selected' : ''}`}
                  onClick={() => setUnderlying(row.underlying)}
                >
                  <span className="watch-symbol">{row.underlying.slice(0, 2)}</span>
                  <span className="watch-name">
                    {row.underlying}
                    <small>
                      {row.action === 'BUY'
                        ? `${whole(row.strike)} ${row.option_type} @ ${rupees(row.entry_premium)}`
                        : row.action === 'ERROR' ? 'No data' : 'No setup'}
                    </small>
                  </span>
                  {row.action === 'BUY' && (
                    <span className={`signal-pill ${row.option_type === 'CE' ? 'buy' : 'sell'}`}>
                      {row.option_type}
                    </span>
                  )}
                </button>
              ))}
            </div>
          </section>
        </aside>
      </div>

      <PositionMonitor refreshToken={positionsToken} />

      <OptionChain underlying={underlying} />
    </main>
  );
}
