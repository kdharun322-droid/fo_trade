import React, { useCallback, useEffect, useState } from 'react';
import axios from 'axios';

const API = 'http://localhost:5001/api';
const REFRESH_MS = 5000;

const rupees = (value) => `₹${Number(value || 0).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const whole = (value) => Number(value || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 });
const clamp = (value) => Math.max(0, Math.min(100, value));

/** Where the premium sits between the stop and the target, with the entry marked. */
function LevelRail({ position }) {
  const span = position.target_premium - position.stop_premium;
  const at = clamp(((position.premium - position.stop_premium) / span) * 100);
  const entry = clamp(((position.entry_premium - position.stop_premium) / span) * 100);
  const winning = position.premium >= position.entry_premium;

  return (
    <div className="rail">
      <div className="rail-track">
        <div className={`rail-fill ${winning ? 'rail-up' : 'rail-down'}`} style={{ width: `${at}%` }} />
        <div className="rail-entry" style={{ left: `${entry}%` }} title={`Entry ${rupees(position.entry_premium)}`} />
        <div className={`rail-now ${winning ? 'rail-up-dot' : 'rail-down-dot'}`} style={{ left: `${at}%` }} />
      </div>
      <div className="rail-ends">
        <span className="negative">STOP {rupees(position.stop_premium)}</span>
        <span className="positive">TARGET {rupees(position.target_premium)}</span>
      </div>
    </div>
  );
}

/** A leg restored from an earlier session cannot still be open, so it is reconciled, not priced. */
function StaleRow({ position, onClose, onDiscard, busy }) {
  const [exitPremium, setExitPremium] = useState('');

  return (
    <article className="position-card tone-warning position-stale">
      <div className="position-head">
        <div>
          <h3>
            {position.underlying} {whole(position.strike)} <em>{position.option_type}</em>
            <small> · {position.lots} lot{position.lots > 1 ? 's' : ''} · entry {rupees(position.entry_premium)}</small>
          </h3>
          <p className="scalp-note">opened {position.opened_at?.replace('T', ' ')} · expiry {position.expiry}</p>
        </div>
      </div>

      <div className="position-verdict verdict-warning">
        <span className="verdict-tag">{position.action}</span>
        <span>{position.note}</span>
      </div>

      <div className="stale-actions">
        <label>
          <span className="small-label">EXIT PREMIUM</span>
          <input
            type="number"
            step="0.05"
            placeholder="what you got"
            value={exitPremium}
            onChange={(event) => setExitPremium(event.target.value)}
          />
        </label>
        <button
          className="position-close"
          disabled={busy || exitPremium === ''}
          onClick={() => onClose(position, Number(exitPremium))}
        >
          Close and record
        </button>
        <button className="position-close discard-button" disabled={busy} onClick={() => onDiscard(position)}>
          Discard
        </button>
      </div>
    </article>
  );
}

/**
 * Get out of everything at once.
 *
 * Armed in two steps on purpose: it closes every live leg and cannot be undone.
 * Without a broker session it can only clear the book, and says so plainly —
 * believing you are flat when the position is still live is the expensive mistake.
 */
function KillSwitch({ count, atRisk, broker, onFlatten, running }) {
  const [armed, setArmed] = useState(false);
  const [sendOrders, setSendOrders] = useState(true);

  if (!count) return null;

  if (!armed) {
    return (
      <button className="kill-switch" onClick={() => setArmed(true)} disabled={running}>
        Flatten everything
      </button>
    );
  }

  return (
    <div className="kill-confirm">
      <p>
        <b>Close {count} leg{count > 1 ? 's' : ''} now</b> · {rupees(atRisk)} at risk
      </p>
      {broker ? (
        <label className="kill-option">
          <input
            type="checkbox"
            checked={sendOrders}
            onChange={(event) => setSendOrders(event.target.checked)}
          />
          <span>Send market exit orders to Kite</span>
        </label>
      ) : (
        <p className="kill-warning">
          No Kite session, so this clears the book only. If these legs are live at your
          broker, square them off there yourself.
        </p>
      )}
      <div className="kill-actions">
        <button
          className="kill-switch"
          disabled={running}
          onClick={async () => { await onFlatten(broker && sendOrders); setArmed(false); }}
        >
          {running ? 'Flattening…' : (broker && sendOrders ? 'Sell everything at market' : 'Clear the book')}
        </button>
        <button className="position-close discard-button" disabled={running} onClick={() => setArmed(false)}>
          Cancel
        </button>
      </div>
    </div>
  );
}

/** What the kill switch actually managed to do, kept on screen until dismissed. */
function FlattenReport({ report, onDismiss }) {
  const tone = report.failed.length ? 'error-note' : 'kill-report';
  return (
    <div className={tone} role="status">
      <div>
        <b>
          {report.closed.length
            ? `Closed ${report.closed.length} leg${report.closed.length > 1 ? 's' : ''} for ${rupees(report.realised)}`
            : 'Nothing was closed'}
        </b>
        {report.orders_sent && report.closed.length > 0 && ' · exit orders sent to Kite'}
        {!report.orders_sent && report.closed.length > 0 && ' · book only, no orders were sent'}
      </div>
      {report.closed.some((row) => !row.priced) && (
        <div>Some legs could not be priced and were booked at their entry — correct those in your records.</div>
      )}
      {report.failed.map((row) => (
        <div key={row.id}>{row.id} is still open: {row.error}</div>
      ))}
      {report.skipped.map((row) => (
        <div key={row.id}>{row.id} left for you to reconcile: {row.reason}</div>
      ))}
      <button className="position-close discard-button" onClick={onDismiss}>Dismiss</button>
    </div>
  );
}

function PositionRow({ position, onClose, closing }) {
  if (position.error) {
    return (
      <article className="position-card">
        <div className="position-head">
          <h3>{position.underlying} {whole(position.strike)} {position.option_type}</h3>
        </div>
        <div className="error-note">Could not price this leg: {position.error}</div>
      </article>
    );
  }

  const winning = position.pnl >= 0;
  return (
    <article className={`position-card tone-${position.tone}`}>
      <div className="position-head">
        <div>
          <h3>
            {position.underlying} {whole(position.strike)} <em>{position.option_type}</em>
            <small> · {position.lots} lot{position.lots > 1 ? 's' : ''} · {position.quantity} qty</small>
          </h3>
          <p className="scalp-note">
            entry {rupees(position.entry_premium)} · in trade {position.minutes_in}m · {position.premium_source}
          </p>
        </div>
        <div className="position-pnl">
          <strong className={winning ? 'positive' : 'negative'}>{rupees(position.pnl)}</strong>
          <small className={winning ? 'positive' : 'negative'}>
            {rupees(position.premium)} ({position.pnl_percent > 0 ? '+' : ''}{position.pnl_percent}%)
          </small>
        </div>
      </div>

      <LevelRail position={position} />

      <div className={`position-verdict verdict-${position.tone}`}>
        <span className="verdict-tag">{position.action}</span>
        <span>{position.note}</span>
      </div>

      <div className="position-stats">
        <span>TO STOP <b className="negative">{rupees(position.to_stop)}</b> <i>{position.spot_to_stop} pts</i></span>
        <span>TO TARGET <b className="positive">{rupees(position.to_target)}</b> <i>{position.spot_to_target} pts</i></span>
        <span>THETA PAID <b className="negative">{rupees(position.theta_paid)}</b></span>
        <span>SPOT <b>{whole(position.spot)}</b></span>
        <span>SCORE <b>{position.momentum_score > 0 ? '+' : ''}{position.momentum_score}</b></span>
      </div>

      <button className="position-close" onClick={() => onClose(position)} disabled={closing}>
        {closing ? 'Closing…' : `Close at ${rupees(position.premium)}`}
      </button>
    </article>
  );
}

export default function PositionMonitor({ refreshToken }) {
  const [data, setData] = useState(null);
  const [past, setPast] = useState(null);
  const [closing, setClosing] = useState('');
  const [error, setError] = useState('');
  const [flattening, setFlattening] = useState(false);
  const [report, setReport] = useState(null);

  const load = useCallback(async () => {
    try {
      const [live, done] = await Promise.all([
        axios.get(`${API}/positions`),
        axios.get(`${API}/positions/history`),
      ]);
      setData(live.data);
      setPast(done.data);
      setError('');
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Could not read open positions.');
    }
  }, []);

  useEffect(() => { load(); }, [load, refreshToken]);
  useEffect(() => {
    const timer = window.setInterval(load, REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  const closePosition = async (position, exitPremium) => {
    setClosing(position.id);
    try {
      await axios.post(`${API}/positions/close`, {
        id: position.id,
        exit_premium: exitPremium ?? position.premium,
      });
      await load();
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Could not close that leg.');
    } finally {
      setClosing('');
    }
  };

  const discardPosition = async (position) => {
    setClosing(position.id);
    try {
      await axios.post(`${API}/positions/discard`, { id: position.id });
      await load();
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Could not discard that leg.');
    } finally {
      setClosing('');
    }
  };

  const flattenAll = async (sendOrders) => {
    setFlattening(true);
    setReport(null);
    try {
      const response = await axios.post(`${API}/positions/flatten`, { send_orders: sendOrders });
      setReport(response.data);
      setError('');
      await load();
    } catch (requestError) {
      setError(requestError.response?.data?.error || 'Could not flatten the book.');
    } finally {
      setFlattening(false);
    }
  };

  const positions = data?.positions || [];
  const totals = data?.totals;
  const needsAction = totals?.needs_action > 0;
  const liveLegs = positions.filter((position) => !position.stale && !position.error);

  if (!positions.length && !past?.count && !report) return null;

  return (
    <section className={`market-card monitor-card ${needsAction ? 'monitor-alert' : ''}`} id="open-positions">
      <div className="section-heading">
        <div>
          <div className="eyebrow">
            OPEN RISK {positions.length > 0 && <span className="live-dot" />}
          </div>
          <h2>{positions.length ? 'In the trade' : 'Flat'}</h2>
        </div>
        {totals && (
          <div className="monitor-totals">
            <span>P&L <b className={totals.pnl >= 0 ? 'positive' : 'negative'}>{rupees(totals.pnl)}</b></span>
            <span>AT RISK <b>{rupees(totals.at_risk)}</b></span>
            {totals.stale > 0 && <span className="monitor-flag">{totals.stale} TO RECONCILE</span>}
            {needsAction && totals.stale === 0 && <span className="monitor-flag">{totals.needs_action} NEED ACTION</span>}
          </div>
        )}
      </div>

      <KillSwitch
        count={liveLegs.length}
        atRisk={totals?.at_risk}
        broker={Boolean(data?.broker)}
        onFlatten={flattenAll}
        running={flattening}
      />

      {error && <div role="alert" className="error-note">{error}</div>}
      {report && <FlattenReport report={report} onDismiss={() => setReport(null)} />}

      {positions.length > 0 && (
        <div className="position-list">
          {positions.map((position) => (position.stale ? (
            <StaleRow
              key={position.id}
              position={position}
              onClose={closePosition}
              onDiscard={discardPosition}
              busy={closing === position.id}
            />
          ) : (
            <PositionRow
              key={position.id}
              position={position}
              onClose={closePosition}
              closing={closing === position.id}
            />
          )))}
        </div>
      )}

      {past?.count > 0 && (
        <div className="monitor-history">
          <span className="small-label">CLOSED TODAY</span>
          <span>{past.count} trade{past.count > 1 ? 's' : ''}</span>
          <span>win rate <b>{past.win_rate}%</b></span>
          <span>realised <b className={past.realised_pnl >= 0 ? 'positive' : 'negative'}>{rupees(past.realised_pnl)}</b></span>
        </div>
      )}
    </section>
  );
}
